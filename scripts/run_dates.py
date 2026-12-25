#!/usr/bin/env python3
"""PAPER bot of the questions with a date (pmbot/dates.py, reports/169): no orders, no keys, public data only.

Every 6 h: the list of the open questions with a date (Gamma). Every minute: the best ask of the side "nothing happens" of each (POST /prices), the books of those in the
band 0.65-0.85 and, where the last trade a day ago was at 0.90 or more, the newest public trades: a signal is bought from the asks of the book. Every 10 min: trades and
results of what we hold.  python scripts/run_dates.py config/dates.toml [--seconds N]

Files in out_dir: state.json, positions.csv, summary.txt / .json, status.json (the line for /status), rows/<UTC date>.jsonl (.gz when the day is over): what was seen and done:
  c a question whose S fell into the band after 0.90 a day before: top of the book    b a purchase    m the book of a position 1 h and 1 day later    s sold at 0.93    p paid out"""
import argparse
import asyncio
import csv
import gzip
import json
import logging
import os
import shutil
import signal
import sys
import time

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import dates as D                                   # noqa: E402
from pmbot.buys import note_buy                                # noqa: E402
from pmbot.config import CLOB, GAMMA                           # noqa: E402

log = logging.getLogger("dates")
UA = "Mozilla/5.0 (compatible; research-script)"
TRADES = "https://data-api.polymarket.com/v2/trades"
CHUNK = 400                                                    # tokens a request (24 Dec: 500 are answered, 1000 refused)
PAGES = 12                                                     # of 500 trades, back from now until one is a day old
MARKS = ((3600, "h1"), (86400, "d1"))
COLS = ("t", "q", "side", "group", "topic", "T", "signal_t", "signal", "day", "ask", "n", "cost", "fee", "bid0", "how", "t_out", "got", "h1", "d1", "id", "slug")


class Bot:
    def __init__(self, cfg):
        self.cfg, self.dir = cfg, cfg.out_dir
        os.makedirs(os.path.join(self.dir, "rows"), exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        self.pos, self.mk = {}, {}                             # "id|group" -> position; id -> question of the last list
        self.tape = {}                                         # id -> Tape
        self.cand = {}                                         # id -> time a candidate was noted last
        self.stop = asyncio.Event()
        self.n = {"polls": 0, "errors": 0, "prices": 0, "band": 0, "cand": 0}
        self.listed = self.polled = 0.0
        self.cut = 0                                           # so many lists in a row were less than half as long as the present one
        self.f, self.day = None, None
        self.sem = asyncio.Semaphore(3)
        self.jobs = set()                                      # purchases on their way (scripts/run_dips.py)
        if os.path.exists(self.path):
            with open(self.path) as f:
                s = json.load(f)
            self.pos = s["pos"]
            log.info("state: %d positions", len(self.pos))

    # ------------------------------------------------------------------------------------------------------------------ files
    def row(self, k, **kw):
        d = time.strftime("%Y-%m-%d", time.gmtime())
        if d != self.day:
            if self.f:
                self.f.close()
            self.day = d
            self.f = open(os.path.join(self.dir, "rows", d + ".jsonl"), "a")
            self.pack()
        self.f.write(json.dumps({"t": round(time.time(), 1), "k": k, **kw}, separators=(",", ":"), ensure_ascii=False) + "\n")
        self.f.flush()

    def pack(self):
        """gzip the files of the days that are over"""
        p = os.path.join(self.dir, "rows")
        for f in sorted(os.listdir(p)):
            if f.endswith(".jsonl") and f[:10] < self.day:
                a = os.path.join(p, f)
                with open(a, "rb") as x, gzip.GzipFile(a + ".gz.tmp", "wb", mtime=0) as y:
                    shutil.copyfileobj(x, y)
                os.replace(a + ".gz.tmp", a + ".gz")
                os.remove(a)

    def write(self, name, data):
        a = os.path.join(self.dir, name)
        with open(a + ".tmp", "w") as f:
            f.write(data)
        os.replace(a + ".tmp", a)

    def save(self):
        self.write("state.json", json.dumps({"t": time.time(), "pos": self.pos}, ensure_ascii=False))
        s = D.summarize(self.pos, time.time())
        s["n"] = dict(self.n, questions=len(self.mk))
        self.write("summary.json", json.dumps(s))
        self.write("summary.txt", D.text(s, self.pos))
        a = s["groups"]["trade"]
        late = time.time() - self.polled > 900
        self.write("status.json", json.dumps({"t": time.time(), "note": f"вопросов {len(self.mk)}, куплено {a['bought']}, открыто {a['open']}, закрыто {a['closed']} (проиграно {a['lost']}), ${a['usd']:+.2f}"
                                              + ("; цены не приходят" if late else "")}, ensure_ascii=False))
        p = os.path.join(self.dir, "positions.csv")
        with open(p + ".tmp", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for x in sorted((x for x in self.pos.values() if x.get("n")), key=lambda x: x["t"]):
                w.writerow([x.get(c) if c != "side" else ("No" if x["s"] else "Yes") for c in COLS])
        os.replace(p + ".tmp", p)

    # ------------------------------------------------------------------------------------------------------------------ requests
    async def ask(self, client, method, url, **kw):
        """JSON of a public request, None after three failures"""
        for k in range(3):
            try:
                async with self.sem:
                    r = await client.request(method, url, timeout=40, **kw)
                if r.status_code == 200:
                    return r.json()
                log.warning("%s: HTTP %d %s", url.split("?")[0], r.status_code, r.text[:80])
            except (httpx.HTTPError, ValueError) as e:
                log.warning("%s: %s %s", url.split("?")[0], type(e).__name__, str(e)[:80])
            await self._sleep(2 * 3 ** k)
            if self.stop.is_set():
                break
        self.n["errors"] += 1
        return None

    async def _sleep(self, s):
        try:
            await asyncio.wait_for(self.stop.wait(), max(0.0, s))
        except asyncio.TimeoutError:
            pass

    async def listing(self, client):
        """All open events with some volume, page by page; an interrupted list changes nothing."""
        now, cur, new, n = time.time(), None, {}, 0
        q = {"closed": "false", "limit": 50, "volume_min": int(self.cfg.event_volume), "end_date_min": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "exclude_tag_id": D.EXCLUDE_TAGS}
        while not self.stop.is_set():
            d = await self.ask(client, "GET", GAMMA + "/events/keyset", params={**q, **({"after_cursor": cur} if cur else {})})
            if d is None:
                return False
            ev = d.get("events") or []
            for e in ev:
                n += 1
                try:
                    for m in D.family(e, self.cfg, now):
                        new[m["id"]] = m
                except (KeyError, TypeError, ValueError) as x:
                    log.warning("event %s: %r", e.get("slug"), x)
            cur = d.get("next_cursor")
            if not ev or not cur:
                break
            await asyncio.sleep(0.2)                               # let the polls through
        if len(new) < len(self.mk) / 2 and self.cut < 3:           # a cut answer? believed only when it comes four times in a row
            self.cut += 1
            log.warning("list: %d questions instead of %d", len(new), len(self.mk))
            return False
        self.mk, self.listed, self.cut = new, time.time(), 0
        for i in list(self.tape):
            if i not in new and not self.held(i):
                del self.tape[i]
        log.info("list: %d events, %d questions", n, len(new))
        return True

    def held(self, i):
        return [p for g in D.GROUPS if (p := self.pos.get(f"{i}|{g}")) and p.get("n") and not D.closed(p)]

    async def prices(self, client, want):
        """want = [(token, "SELL" for the best ask | "BUY" for the best bid)] -> {(token, side): price}"""
        out = {}
        for i in range(0, len(want), CHUNK):
            d = await self.ask(client, "POST", CLOB + "/prices", json=[{"token_id": t, "side": s} for t, s in want[i:i + CHUNK]])
            for t, x in (d or {}).items():
                for s, p in x.items():
                    out[t, s] = float(p)
        return out

    async def books(self, client, toks):
        out = {}
        for i in range(0, len(toks), CHUNK):
            for b in await self.ask(client, "POST", CLOB + "/books", json=[{"token_id": t} for t in toks[i:i + CHUNK]]) or []:
                out[b["asset_id"]] = {k: [(float(x["price"]), float(x["size"])) for x in b.get(k) or []] for k in ("bids", "asks")}
        return out

    async def trades(self, client, m):
        """New public trades of a question; the first time back to one that is a day older than the oldest signal we may use."""
        tp = self.tape.setdefault(m["id"], D.Tape(m["s"]))
        until = tp.t[-1] if tp.t else time.time() - D.DAY - self.cfg.expire_s
        got, cur = [], None
        for _ in range(PAGES):
            d = await self.ask(client, "GET", TRADES, params={"condition": m["cid"], "limit": 500, "taker_only": "true", **({"cursor": cur} if cur else {})})
            if d is None:
                return False                                       # nothing half read: the hole would never be filled
            r = [x for x in d.get("data") or [] if x.get("outcome_index") in (0, 1)]
            got += r
            pg = d.get("pagination") or {}
            cur = pg.get("next_cursor")
            if not r or int(r[-1]["timestamp"]) <= until or not pg.get("has_more") or not cur:
                break
        tp.add(got)
        tp.read = time.time()
        return True

    # ------------------------------------------------------------------------------------------------------------------ the rule
    async def poll(self, client):
        c, now = self.cfg, time.time()
        mk = {i: m for i, m in self.mk.items() if now + c.days_from * D.DAY <= m["T"] <= now + c.days_to * D.DAY}
        hold = [p for p in self.pos.values() if p.get("n") and not D.closed(p)]
        px = await self.prices(client, [(m["tok"], "SELL") for m in mk.values()] + [(p["tok"], "BUY") for p in hold])
        if not px:
            return
        self.polled = now
        for p in hold:
            b = px.get((p["tok"], "BUY"))
            if b is None:
                continue
            p["bid"] = b
            for s, k in MARKS:
                if k not in p and now >= p["t"] + s:
                    p[k] = b
                    self.row("m", id=p["id"], g=p["group"], after=k, bid=b)
            if b >= c.target - 1e-9:                               # somebody bids what our resting ask wants
                self.close(p, now, c.target * p["n"], "sold", bid=b)
        band = [m for i, m in mk.items() if c.lo - 1e-9 <= px.get((m["tok"], "SELL"), 0) < c.hi - 1e-9 and not all(f"{i}|{g}" in self.pos for g in D.GROUPS)]

        async def base(m):
            tp = self.tape.get(m["id"])
            if tp is None or not tp.read or now - tp.read > 0.8 * D.DAY:
                await self.trades(client, m)
        await asyncio.gather(*[base(m) for m in band])
        cand = [m for m in band if (tp := self.tape.get(m["id"])) and tp.read and (tp.day_before(time.time()) or 0) >= c.before - 1e-9]
        self.n.update(polls=self.n["polls"] + 1, prices=len(px), band=len(band), cand=len(cand))
        if not cand:
            return
        ok = await asyncio.gather(*[self.trades(client, m) for m in cand])
        bk = await self.books(client, [m["tok"] for m in cand])
        for m, fresh in zip(cand, ok):
            if fresh and m["tok"] in bk:
                self.look(m, bk[m["tok"]], time.time())

    def look(self, m, book, now):
        """A question whose S was at >= 0.90 a day ago and is offered in the band now: buy what the rule allows."""
        c, i, tp = self.cfg, m["id"], self.tape[m["id"]]
        day = tp.day_before(now)
        a = D.offers(book["asks"], c)
        if not a or day is None or day < c.before - 1e-9:
            return
        bid = max((p for p, _ in book["bids"]), default=0.0)
        s = D.armed(tp, c, now)
        if now - self.cand.get(i, 0) > 1800:                       # at most twice an hour
            self.cand[i] = now
            self.row("c", id=i, q=m["q"], s=m["s"], day=day, bid=bid, asks=a[:5], last=tp.p[-1], last_t=tp.t[-1], signal=s, T=m["T"], vol=m["vol"])
        first = m.setdefault("seen", now)
        if now - first > c.expire_s:
            m["seen"] = first = now
        for g, ready in (("trade", s is not None), ("book", now - first >= c.wait_s)):
            k = f"{i}|{g}"
            if not ready or k in self.pos:
                continue
            got = D.take(a, c.shares)
            n = sum(x for _, x in got)
            if n < c.min_shares:
                continue
            fee = sum(x * m["fee"] * p * (1 - p) for p, x in got)
            self.pos[k] = {"id": i, "cid": m["cid"], "slug": m["slug"], "q": m["q"], "tok": m["tok"], "s": m["s"], "T": m["T"], "topic": m["topic"], "theme": m["theme"], "group": g, "t": round(now, 1),
                           "signal_t": s[0] if s else None, "signal": s[1] if s else None, "day": day, "ask": a[0][0], "bid0": bid, "bid": bid, "n": n, "cost": round(sum(p * x for p, x in got) + fee, 5), "fee": round(fee, 5)}
            self.row("b", id=i, g=g, n=n, px=got, cost=self.pos[k]["cost"], day=day, bid=bid, signal=s, left=round((m["T"] - now) / D.DAY, 1))
            note_buy(c.out_dir, t=round(now, 3), id=k, g=g, ev=m["theme"] or i, cid=m["cid"], tok=m["tok"], s=m["s"], out="No" if m["s"] else "Yes", q=m["q"], ask=a[0][0], cap=round(c.hi - 1e-4, 4),
                     rate=m["fee"], nr=m["nr"], tgt=c.target, end=m["T"])                  # (one open position a theme, like the wallet of the summary)
            log.info("%s: %d x %s at %.3f, a day ago %.2f: %s", g, n, "No" if m["s"] else "Yes", self.pos[k]["cost"] / n, day, m["q"])

    def close(self, p, t, got, how, **kw):
        p.update(got=round(got, 5), t_out=round(t, 1), how=how)
        self.row("s" if how == "sold" else "p", id=p["id"], g=p["group"], usd=round(got - p["cost"], 3), **kw)
        log.info("%s %s: $%+.2f, %s", p["group"], how, got - p["cost"], p["q"])

    async def slow(self, client):
        """Positions: a trade above our ask = sold; a question that is decided = paid."""
        hold = {}
        for p in self.pos.values():
            if p.get("n") and not D.closed(p):
                hold.setdefault(p["id"], []).append(p)
        for i, ps in hold.items():
            m = {"id": i, "cid": ps[0]["cid"], "s": ps[0]["s"]}
            if self.tape.get(i) is None:                           # after a restart: from the purchase on
                self.tape[i] = D.Tape(m["s"])
                self.tape[i].t, self.tape[i].p, self.tape[i].n, self.tape[i].b = [int(ps[0]["t"])], [ps[0]["cost"] / ps[0]["n"]], [0.0], [False]
            if not await self.trades(client, m):
                continue
            for p in ps:
                t = D.sold_at_target(self.tape[i], self.cfg, p["t"])
                if t:
                    self.close(p, t, self.cfg.target * p["n"], "sold")
        ids = [ps[0]["cid"] for ps in hold.values() if not all(D.closed(p) for p in ps)]
        for i in range(0, len(ids), 40):
            for m in await self.ask(client, "GET", GAMMA + "/markets", params={"condition_ids": ids[i:i + 40], "closed": "true", "limit": 40}) or []:
                px = [float(x) for x in D.js(m.get("outcomePrices"))]
                if not m.get("closed") or len(px) != 2 or sorted(px) not in ([0.0, 1.0], [0.5, 0.5]):
                    continue
                for p in hold.get(str(m["id"]), []):
                    if not D.closed(p):
                        self.close(p, max(D.ts(m.get("closedTime")) or 0, p["t"]), px[p["s"]] * p["n"], "paid", yes=px[0])

    # ------------------------------------------------------------------------------------------------------------------
    async def every(self, name, s, fn):
        """Run fn every s seconds; a failure is logged and the next round comes as usual (after a list that failed: in 5 minutes)."""
        while not self.stop.is_set():
            t, ok = time.time(), None
            try:
                ok = await fn()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                self.n["errors"] += 1
                log.exception("%s failed", name)
            await self._sleep((300 if ok is False else s) - (time.time() - t))

    def loops(self, client):
        c = self.cfg
        return ("list", c.list_s, lambda: self.listing(client)), ("poll", c.poll_s, lambda: self.poll(client)), ("slow", c.slow_s, lambda: self.slow(client))

    async def run(self, seconds=None):
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop.set)
        if seconds:
            loop.call_later(seconds, self.stop.set)
        async with httpx.AsyncClient(headers={"User-Agent": UA}, limits=httpx.Limits(max_connections=6, max_keepalive_connections=4), follow_redirects=True) as client:
            async def save():
                self.save()
            ts = [asyncio.create_task(self.every(*x)) for x in (*self.loops(client), ("save", 60, save))]
            await self.stop.wait()
            ts += self.jobs
            for t in ts:
                t.cancel()
            await asyncio.gather(*ts, return_exceptions=True)
        self.save()
        if self.f:
            self.f.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--seconds", type=float)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(Bot(D.load_cfg(a.config)).run(a.seconds))


if __name__ == "__main__":
    main()
