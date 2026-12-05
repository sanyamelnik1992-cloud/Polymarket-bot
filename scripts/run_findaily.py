"""Finance daily paper logger (reports/118, reports/119): NO orders, no keys. Reads the day's finance markets from Gamma, their books
from 20 min before each end, makes the virtual FAK of pmbot/findaily.py and settles it by Gamma's result.

    python scripts/run_findaily.py config/findaily.toml

Files (out_dir): state.json (markets watched, every entry with its result), books/<UTC date>.jsonl.gz (top of every watched book on
change), summary.txt / summary.json / entries.csv (rewritten after every change), status.json (the /status note).

Pyth (reports/121): only with a key in the environment variable named by `pyth_key_env` (PYTH_API_KEY; the unit reads it from the
optional /etc/pmbot/pyth.env). Without it the logger runs exactly as before and says so once. With it: pyth/<UTC date>.jsonl.gz holds
{"t", "py": {feed: [price, conf, publish_time]}} every poll and {"t", "z": {condition: [z, S, ref, sigma_bp, tau]}} in the entry zone.
Those prices come with the key's licence, so they stay on the server: scripts/research_export.py copies books/ and the summaries only
(entries.csv has the z-rule's entries without the feed's prices).
"""
import argparse
import asyncio
import csv
import gzip
import json
import logging
import math
import os
import signal
import sys
import time

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import findaily as F                # noqa: E402
from pmbot.config import CLOB, GAMMA           # noqa: E402

log = logging.getLogger("findaily")
MAX_REF_DEV = 0.25          # |ln(S / ref)| above this = a wrong reference (another unit, a label that is not the strike): no z
REF_TRIES = 5               # failed requests for one previous close before it is given up


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def norm_id(fid):
    """Hermes ids come with and without 0x: compare them lower-case without it."""
    s = str(fid or "").lower()
    return s[2:] if s.startswith("0x") else s


class Pyth:
    """Hermes with an API key (Authorization: Bearer; reports/121). Feed ids come from the metadata endpoint, prices from
    /v2/updates/price/latest (one request a poll for every sampled feed), the previous close from /v2/updates/price/<time>."""

    def __init__(self, cfg, key):
        self.cfg, self.key = cfg, key
        self.ids = {}            # feed symbol -> Hermes id (None: not found)
        self.sym_of = {}         # id -> symbol
        self.samples = {}        # symbol -> [(publish_time, price)], the last pyth_watch_s + 10 min
        self.last = {}           # symbol -> (price, conf, publish_time)
        self.refs = {}           # "symbol|end" -> [previous close, its publish time] or None (not found)
        self.ref_err = {}        # "symbol|end" -> failed requests so far
        self.err = 0
        self.last_err = ""

    def _h(self):
        return {"Authorization": f"Bearer {self.key}"}

    async def _get(self, client, path, params, none_404=False):
        """JSON of a Hermes answer; None on an error; {} for a 404 when none_404 (a historical time without an update)."""
        try:
            r = await client.get(self.cfg.pyth_url + path, params=params, headers=self._h(), timeout=20)
        except httpx.HTTPError as e:
            self.err += 1
            self.last_err = type(e).__name__
            return None
        if r.status_code == 404 and none_404:
            return {}
        if r.status_code != 200:
            self.err += 1
            self.last_err = f"HTTP {r.status_code}"
            return None
        try:
            return r.json()
        except ValueError:
            self.err += 1
            self.last_err = "bad json"
            return None

    async def resolve(self, client, syms):
        for sym in sorted(s for s in syms if s not in self.ids):
            base = sym.rsplit(".", 1)[-1].split("/")[0]           # Equity.US.AAPL/USD -> AAPL, FX.USDXY -> USDXY, Metal.XAU/USD -> XAU
            rows = await self._get(client, "/v2/price_feeds", {"query": base})
            if rows is None:
                return                                            # try again next poll
            fid = next((f.get("id") for f in rows if isinstance(f, dict) and (f.get("attributes") or {}).get("symbol") == sym), None)
            self.ids[sym] = fid
            if fid:
                self.sym_of[norm_id(fid)] = sym
            await asyncio.sleep(0.2)

    async def latest(self, client, syms, now):
        ids = sorted({self.ids[s] for s in syms if self.ids.get(s)})
        if not ids:
            return {}
        d = await self._get(client, "/v2/updates/price/latest", [("ids[]", i) for i in ids] + [("parsed", "true")])
        out = {}
        for p in (d or {}).get("parsed") or ():
            sym = self.sym_of.get(norm_id(p.get("id")))
            v = F.pyth_value(p)
            if not sym or not v:
                continue
            out[sym] = v
            self.last[sym] = v
            smp = self.samples.setdefault(sym, [])
            if not smp or v[2] > smp[-1][0]:
                smp.append((v[2], v[0]))
            cut = now - self.cfg.pyth_watch_s - 600
            while smp and smp[0][0] < cut:
                smp.pop(0)
        return out

    async def _at(self, client, fid, t):
        """The feed's first update at or after t if it came within 60 s; False when Hermes answered and none did (the market was
        closed then); None on an error."""
        d = await self._get(client, f"/v2/updates/price/{int(t)}", [("ids[]", fid), ("parsed", "true")], none_404=True)
        if d is None:
            return None
        v = F.pyth_value(((d.get("parsed") or [None])[0]) or {})
        return v if v and abs(v[2] - t) <= 60 else False

    async def prev_close(self, client, sym, end):
        """The feed's price at the end of the previous trading session: end - k days - 2 s for the first k = 1..5 at which the feed
        published within 60 s AND did so 4 minutes earlier too (else a closed day, or the first print of a new session, e.g. FX on a
        Sunday evening, would pass for the close). Half days (24 Dec, the day after Thanksgiving) still get a wrong reference: the
        journal keeps S and ref, so such days can be taken out. Two to ten requests a market a day, cached; an error is asked again
        on the next poll, REF_TRIES times."""
        key = f"{sym}|{int(end)}"
        fid = self.ids.get(sym)
        if key in self.refs or not fid:
            return
        for k in range(1, 6):
            t = end - k * 86400 - 2
            before = await self._at(client, fid, t - 240)
            v = None if before is None else (await self._at(client, fid, t) if before else False)
            if v is None:
                self.ref_err[key] = self.ref_err.get(key, 0) + 1
                if self.ref_err[key] >= REF_TRIES:
                    self.refs[key] = None
                return
            if v:
                self.refs[key] = [v[0], v[2]]
                return
            await asyncio.sleep(0.2)
        self.refs[key] = None

    def ref_for(self, m):
        if m.get("k"):
            return m["k"]
        r = self.refs.get(f"{m.get('sym')}|{int(m['end'])}")
        return r[0] if r else None

    def z_for(self, m, now):
        """(z, S, ref, sigma, tau) of a market now, None while a number is missing or the feed's last price is over 60 s old."""
        sym = m.get("sym")
        v = self.last.get(sym)
        if not sym or not v or now - v[2] > 60:
            return None
        ref = self.ref_for(m)
        if not ref or ref <= 0 or v[0] <= 0 or abs(math.log(v[0] / ref)) > MAX_REF_DEV:
            return None
        sig = F.sigma_per_s(self.samples.get(sym) or [], self.cfg.sigma_min_n)
        tau = m["end"] - now
        z = F.z_of(v[0], ref, sig, tau)
        return None if z is None else (z, v[0], ref, sig, tau)


class Logger:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = cfg.out_dir
        os.makedirs(os.path.join(self.dir, "books"), exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        try:
            st = json.load(open(self.path))
        except (OSError, ValueError):
            st = {}
        self.markets = st.get("markets", {})
        self.entries = st.get("entries", {})
        self.last_top = {}                       # token -> (bids, asks) last written
        self.day = None
        self.books_f = None
        self.py_day = None
        self.py_f = None
        self.dirty = True
        key = os.environ.get(cfg.pyth_key_env, "").strip() if cfg.pyth else ""
        self.pyth = Pyth(cfg, key) if key else None
        if cfg.pyth and not key:
            log.info("Pyth: no API key in $%s (Hermes asks for one since 26 Aug 2026): the z-rule is off", cfg.pyth_key_env)

    # ------------------------------------------------------------------ discovery and settlement (Gamma)
    async def discover(self, client, now):
        found = {}
        for tag in self.cfg.tags:
            off = 0
            while off < 2000:
                try:
                    r = await client.get(f"{GAMMA}/events", params={"tag_slug": tag, "closed": "false", "limit": 100, "offset": off,
                                                                     "end_date_min": iso(now - 3600),
                                                                     "end_date_max": iso(now + self.cfg.horizon_h * 3600)}, timeout=30)
                    evs = r.json() if r.status_code == 200 else []
                except (httpx.HTTPError, ValueError) as e:
                    log.warning("gamma %s: %s", tag, e)
                    evs = []
                for e in evs:
                    found[e.get("id")] = e
                if len(evs) < 100:
                    break
                off += 100
        n = 0
        for e in found.values():
            for m in F.markets_of(e, self.cfg.fee_rate):
                if m["cid"] not in self.markets and m["end"] > now - 60:
                    self.markets[m["cid"]] = m
                    n += 1
                elif m["cid"] in self.markets and "sym" not in self.markets[m["cid"]]:     # watched before reports/121
                    self.markets[m["cid"]].update(sym=m["sym"], k=m["k"])
                    self.dirty = True
        # forget markets long gone (their entries stay)
        for cid in [c for c, m in self.markets.items() if m["end"] < now - self.cfg.keep_days * 86400]:
            self.markets.pop(cid, None)
        if n:
            self.dirty = True
            log.info("discovered %d new markets (%d watched)", n, len(self.markets))
        return n

    async def settle(self, client, now):
        todo = {}
        for cid, e in self.entries.items():
            open_ask = e.get("ask") and e.get("res_ask") is None
            open_mid = e.get("mid") and e.get("res_mid") is None
            open_z = e.get("zr") and e["zr"].get("shares") and e.get("res_z") is None
            if (open_ask or open_mid or open_z) and now > e["end"] + 60:
                if now > e["end"] + self.cfg.settle_give_up_h * 3600:
                    e["res_give_up"] = True
                    continue
                todo.setdefault(e["slug"], []).append(e)
        for slug, es in todo.items():
            try:
                r = await client.get(f"{GAMMA}/events", params={"slug": slug}, timeout=30)
                evs = r.json() if r.status_code == 200 else []
            except (httpx.HTTPError, ValueError):
                continue
            if not evs:
                continue
            by_cid = {m.get("conditionId"): m for m in evs[0].get("markets") or ()}
            for e in es:
                m = by_cid.get(e["cid"])
                if not m or not m.get("closed"):
                    continue
                if F.settle(e, F._list(m.get("outcomePrices"))):
                    e["closed_t"] = F.parse_t(m.get("closedTime"))
                    self.dirty = True
            await asyncio.sleep(0.2)

    # ------------------------------------------------------------------ books
    def watched(self, now):
        c = self.cfg
        return [m for m in self.markets.values() if m["end"] - c.watch_s <= now <= m["end"] + c.after_s]

    def pyth_watched(self, now):
        """Markets whose feed is sampled now (reports/121): from pyth_watch_s before the end to the end; none without a key."""
        if not self.pyth:
            return []
        return [m for m in self.markets.values() if m.get("sym") and m["end"] - self.cfg.pyth_watch_s <= now <= m["end"]]

    def wake_at(self, m):
        lead = self.cfg.pyth_watch_s if (self.pyth and m.get("sym")) else self.cfg.watch_s
        return m["end"] - max(lead, self.cfg.watch_s)

    async def sample_pyth(self, client, pms, now):
        syms = {m["sym"] for m in pms}
        await self.pyth.resolve(client, syms)
        got = await self.pyth.latest(client, syms, now)
        for m in pms:
            if not m.get("k"):
                await self.pyth.prev_close(client, m["sym"], m["end"])
        if got:
            self.write_pyth({"t": round(now, 2), "py": {s: [v[0], v[1], v[2]] for s, v in sorted(got.items())}}, now)

    def write_pyth(self, row, now):
        """One row of the Pyth file of the day (kept on the server, never exported: the key's licence)."""
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if day != self.py_day:
            if self.py_f:
                self.py_f.close()
            os.makedirs(os.path.join(self.dir, "pyth"), exist_ok=True)
            self.py_f = gzip.open(os.path.join(self.dir, "pyth", f"{day}.jsonl.gz"), "at", compresslevel=6)
            self.py_day = day
        self.py_f.write(json.dumps(row, separators=(",", ":")) + "\n")
        self.py_f.flush()

    async def books(self, client, toks):
        out = {}
        toks = sorted(toks)
        for i in range(0, len(toks), 100):
            chunk = toks[i:i + 100]
            try:
                r = await client.post(f"{CLOB}/books", json=[{"token_id": t} for t in chunk], timeout=15)
                rows = r.json() if r.status_code == 200 else []
            except (httpx.HTTPError, ValueError) as e:
                log.warning("books: %s", e)
                rows = []
            for b in rows if isinstance(rows, list) else ():
                a = str(b.get("asset_id") or "")
                if a:
                    out[a] = {"b": F.top(b.get("bids"), 3, True), "k": F.top(b.get("asks"), 5, False)}
        return out

    def write_books(self, books, now):
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if day != self.day:
            if self.books_f:
                self.books_f.close()
            self.books_f = gzip.open(os.path.join(self.dir, "books", f"{day}.jsonl.gz"), "at", compresslevel=6)
            self.day = day
        for a, bk in books.items():
            key = (json.dumps(bk["b"]), json.dumps(bk["k"]))
            if self.last_top.get(a) == key:
                continue
            self.last_top[a] = key
            self.books_f.write(json.dumps({"t": round(now, 2), "a": a, "b": bk["b"], "k": bk["k"]}, separators=(",", ":")) + "\n")
        self.books_f.flush()

    def on_books(self, ms, books, now):
        zrows = {}
        for m in ms:
            e = self.entries.get(m["cid"])
            if e is not None and e.get("ask") and e["ask"].get("after") is None and now - e["ask"]["t"] >= self.cfg.every_s * 0.8:
                tok = m["toks"][e["ask"]["side"]]
                e["ask"]["after"] = F.best(books.get(tok) or {}, "k")       # the side's best ask one poll later (was it still there?)
                self.dirty = True
            if not self.cfg.zone_hi_s <= m["end"] - now <= self.cfg.zone_lo_s:
                continue
            if not any(t in books for t in m["toks"]):
                continue
            m["zone_polls"] = m.get("zone_polls", 0) + 1
            has_ask = e is not None and e.get("ask")
            has_mid = e is not None and e.get("mid")
            has_z = e is not None and e.get("zr")
            new_ask = None if has_ask else F.decide_ask(m, books, now, self.cfg)
            new_mid = None if has_mid else F.decide_mid(m, books, now, self.cfg)
            zs = self.pyth.z_for(m, now) if self.pyth else None
            if zs:
                zrows[m["cid"]] = [round(zs[0], 3), zs[1], zs[2], round(zs[3] * 1e4, 4), round(zs[4], 1)]
            new_z = None if (has_z or not zs) else F.decide_z(m, books, now, self.cfg, zs[0])
            if new_z and new_z.get("thin"):
                new_z = None
            elif new_z:
                new_z.update(S=zs[1], ref=zs[2], sigma_bp=round(zs[3] * 1e4, 4))
            if new_ask and new_ask.get("thin"):
                m["thin"] = m.get("thin", 0) + 1
                m["thin_depth"] = new_ask["depth"]
                new_ask = None
            if new_ask or new_mid or new_z:
                if e is None:
                    e = {k: m[k] for k in ("cid", "slug", "q", "label", "group", "end", "outs", "fee")}
                    self.entries[m["cid"]] = e
                if new_ask:
                    e["ask"] = new_ask
                    e["thin_polls"] = m.get("thin", 0)
                    log.info("entry %s %s @ %.3f x %.1f ($%.2f, depth $%.0f)", m["slug"], m["outs"][new_ask["side"]], new_ask["avg"],
                             new_ask["shares"], new_ask["cost"], new_ask["depth"])
                if new_mid:
                    e["mid"] = new_mid
                if new_z:
                    e["zr"] = new_z
                    log.info("z entry %s %s z=%.2f @ %.3f x %.1f", m["slug"], m["outs"][new_z["side"]], new_z["z"], new_z["avg"],
                             new_z["shares"])
                self.dirty = True
        if zrows:
            self.write_pyth({"t": round(now, 2), "z": zrows}, now)

    # ------------------------------------------------------------------ outputs
    def save(self, now):
        if not self.dirty:
            return
        self.dirty = False
        F.atomic_json(self.path, {"markets": self.markets, "entries": self.entries})
        s = F.summarize(list(self.entries.values()), self.cfg, now)
        s["pyth"] = self.pyth_note()
        F.atomic_json(os.path.join(self.dir, "summary.json"), s)
        open(os.path.join(self.dir, "summary.txt"), "w").write(F.format_summary(s) + "\n")
        with open(os.path.join(self.dir, "entries.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["end_utc", "slug", "label", "group", "side", "t_rel_s", "ask", "avg", "shares", "cost", "depth_usd", "ask_after",
                        "thin_polls", "pay", "pnl", "mid", "mid_cost", "mid_pay", "z_side", "z", "z_rel_s", "z_avg", "z_cost", "z_pay",
                        "z_pnl"])
            for e in sorted(self.entries.values(), key=lambda x: x["end"]):
                a, r, md, rm = e.get("ask") or {}, e.get("res_ask") or {}, e.get("mid") or {}, e.get("res_mid") or {}
                zr, rz = e.get("zr") or {}, e.get("res_z") or {}
                side = a.get("side", md.get("side"))
                w.writerow([iso(e["end"]), e["slug"], e.get("label", ""), e.get("group", ""),
                            e["outs"][side] if side is not None else "", a.get("rel", ""), a.get("ask", ""), a.get("avg", ""),
                            a.get("shares", ""), a.get("cost", ""), a.get("depth", ""), a.get("after", ""), e.get("thin_polls", ""),
                            r.get("pay", ""), r.get("pnl", ""), md.get("mid", ""), md.get("cost1", ""), rm.get("pay", ""),
                            e["outs"][zr["side"]] if "side" in zr else "", zr.get("z", ""), zr.get("rel", ""), zr.get("avg", ""),
                            zr.get("cost", ""), rz.get("pay", ""), rz.get("pnl", "")])
        nxt = min((m["end"] for m in self.markets.values() if m["end"] > now), default=None)
        F.atomic_json(os.path.join(self.dir, "status.json"), {"t": now, "note": F.status_note(s, nxt, now) + " · " + s["pyth"]})

    def pyth_note(self):
        if not self.cfg.pyth:
            return "Pyth выключен"
        if not self.pyth:
            return f"Pyth: нет ключа (${self.cfg.pyth_key_env}), правило по z не считается"
        n = sum(1 for v in self.pyth.ids.values() if v)
        note = f"Pyth: лент {n}, цен {len(self.pyth.last)}"
        if self.pyth.err:
            note += f", ошибок {self.pyth.err} (последняя {self.pyth.last_err})"
        return note


async def main(path):
    cfg = F.load_cfg(path)
    lg = Logger(cfg)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    last_disc = last_settle = 0.0
    headers = {"User-Agent": F.UA, "Accept": "application/json"}
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        while not stop.is_set():
            now = time.time()
            if now - last_disc >= cfg.discover_every_s:
                last_disc = now
                await lg.discover(client, now)
            ms = lg.watched(now)
            pms = lg.pyth_watched(now)
            if pms:
                await lg.sample_pyth(client, pms, now)
                now = time.time()
            if ms:
                books = await lg.books(client, {t for m in ms for t in m["toks"]})
                now = time.time()
                if books:
                    lg.write_books(books, now)
                    lg.on_books(ms, books, now)
            if now - last_settle >= cfg.settle_every_s:
                last_settle = now
                await lg.settle(client, now)
            lg.save(time.time())
            if ms or pms:
                wait = cfg.every_s - (time.time() - now) % cfg.every_s
            else:
                nxt = min((lg.wake_at(m) for m in lg.markets.values() if lg.wake_at(m) > now), default=now + 60)
                wait = max(1.0, min(60.0, nxt - time.time()))
            try:
                await asyncio.wait_for(stop.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
        lg.dirty = True
        lg.save(time.time())
        for f in (lg.books_f, lg.py_f):
            if f:
                f.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)        # one line per request every 10 s otherwise
    asyncio.run(main(a.config))
