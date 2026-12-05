"""Finance daily paper logger (reports/118, reports/119): NO orders, no keys. Reads the day's finance markets from Gamma, their books
from 20 min before each end, makes the virtual FAK of pmbot/findaily.py and settles it by Gamma's result.

    python scripts/run_findaily.py config/findaily.toml

Files (out_dir): state.json (markets watched, every entry with its result), books/<UTC date>.jsonl.gz (top of every watched book on
change), summary.txt / summary.json / entries.csv (rewritten after every change), status.json (the /status note).
"""
import argparse
import asyncio
import csv
import gzip
import json
import logging
import os
import signal
import sys
import time

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import findaily as F                # noqa: E402
from pmbot.config import CLOB, GAMMA           # noqa: E402

log = logging.getLogger("findaily")


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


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
        self.dirty = True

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
            if (open_ask or open_mid) and now > e["end"] + 60:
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
            new_ask = None if has_ask else F.decide_ask(m, books, now, self.cfg)
            new_mid = None if has_mid else F.decide_mid(m, books, now, self.cfg)
            if new_ask and new_ask.get("thin"):
                m["thin"] = m.get("thin", 0) + 1
                m["thin_depth"] = new_ask["depth"]
                new_ask = None
            if new_ask or new_mid:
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
                self.dirty = True

    # ------------------------------------------------------------------ outputs
    def save(self, now):
        if not self.dirty:
            return
        self.dirty = False
        F.atomic_json(self.path, {"markets": self.markets, "entries": self.entries})
        s = F.summarize(list(self.entries.values()), self.cfg, now)
        F.atomic_json(os.path.join(self.dir, "summary.json"), s)
        open(os.path.join(self.dir, "summary.txt"), "w").write(F.format_summary(s) + "\n")
        with open(os.path.join(self.dir, "entries.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["end_utc", "slug", "label", "group", "side", "t_rel_s", "ask", "avg", "shares", "cost", "depth_usd", "ask_after",
                        "thin_polls", "pay", "pnl", "mid", "mid_cost", "mid_pay"])
            for e in sorted(self.entries.values(), key=lambda x: x["end"]):
                a, r, md, rm = e.get("ask") or {}, e.get("res_ask") or {}, e.get("mid") or {}, e.get("res_mid") or {}
                side = a.get("side", md.get("side"))
                w.writerow([iso(e["end"]), e["slug"], e.get("label", ""), e.get("group", ""),
                            e["outs"][side] if side is not None else "", a.get("rel", ""), a.get("ask", ""), a.get("avg", ""),
                            a.get("shares", ""), a.get("cost", ""), a.get("depth", ""), a.get("after", ""), e.get("thin_polls", ""),
                            r.get("pay", ""), r.get("pnl", ""), md.get("mid", ""), md.get("cost1", ""), rm.get("pay", "")])
        nxt = min((m["end"] for m in self.markets.values() if m["end"] > now), default=None)
        F.atomic_json(os.path.join(self.dir, "status.json"), {"t": now, "note": F.status_note(s, nxt, now)})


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
            if ms:
                wait = cfg.every_s - (time.time() - now) % cfg.every_s
            else:
                nxt = min((m["end"] - cfg.watch_s for m in lg.markets.values() if m["end"] - cfg.watch_s > now), default=now + 60)
                wait = max(1.0, min(60.0, nxt - time.time()))
            try:
                await asyncio.wait_for(stop.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
        lg.dirty = True
        lg.save(time.time())
        if lg.books_f:
            lg.books_f.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)        # one line per request every 10 s otherwise
    asyncio.run(main(a.config))
