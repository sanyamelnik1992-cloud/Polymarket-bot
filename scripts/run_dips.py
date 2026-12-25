#!/usr/bin/env python3
"""PAPER bot of the sudden dips in quiet markets (pmbot/dips.py, reports/171): no orders, no keys, public data only.

Every 3 h: the list of the open markets (Gamma). Every 45 s: every new public trade of the exchange (Data API); the trades of our markets go to their tapes, a market without a tape
first gets its older trades. A signal is bought from the asks of the book 1 to 60 minutes later. Every 5 min: our resting asks, the books and the results of what we hold.
python scripts/run_dips.py config/dips.toml [--seconds N]

Files in out_dir: state.json, positions.csv, summary.txt / .json, status.json (the line for /status), rows/<UTC date>.jsonl (.gz when the day is over): what was seen and done:
  s a signal (g = its group)    f the top of its book when we first looked    b a purchase    k not bought: two purchases of the event are open    x not bought within the hour
  m the book of a purchase 1, 6 and 24 h later    o shares gone (target / bid / paid; h = the second result "held")"""
import argparse
import asyncio
import bisect
import csv
import json
import logging
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import run_dates as base                                       # noqa: E402
from pmbot import dips as P                                    # noqa: E402
from pmbot.config import GAMMA                                 # noqa: E402
from pmbot.dates import DAY, js, take, ts                      # noqa: E402

log = logging.getLogger("dips")
TRADES = base.TRADES
PAGES = 30                                                     # of 1000 trades: more than half an hour of the whole exchange
OVERLAP = 30                                                   # seconds read twice: the feed is not strictly in order
MARKS = ((3600, "h1"), (21600, "h6"), (86400, "h24"))
HELD = 9e12                                                    # "no new signal while we hold the side"
COLS = ("t", "q", "out", "f", "g", "v", "a0", "burst", "ask", "n", "cost", "fee", "spread", "tg", "how", "t_out", "got", "held", "h_out", "h1", "h6", "h24", "id", "slug")


class Bot(base.Bot):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.n = {"rounds": 0, "errors": 0, "trades": 0, "ours": 0, "signals": 0, "holes": 0}
        self.sig, self.free = {}, {}                           # "cid|side" -> a signal we may still buy; -> time from which a new one counts
        self.last, self.turn, self.trimmed, self.results = time.time() - 60, 0, 0.0, 0.0
        if os.path.exists(self.path):
            with open(self.path) as f:
                s = json.load(f)
            self.sig, self.free, self.last = s["sig"], s["free"], max(s["last"], time.time() - 1200)

    # ------------------------------------------------------------------------------------------------------------------ files
    def save(self):
        now = time.time()
        self.free = {k: t for k, t in self.free.items() if t > now - DAY}
        self.write("state.json", json.dumps({"t": now, "pos": self.pos, "sig": self.sig, "free": self.free, "last": self.last}, ensure_ascii=False))
        s = P.summarize(self.pos, now)
        s["n"] = dict(self.n, markets=len(self.mk), tapes=len(self.tape))
        self.write("summary.json", json.dumps(s))
        self.write("summary.txt", P.text(s, self.pos))
        a = s["groups"]["quiet"]
        self.write("status.json", json.dumps({"t": now, "note": f"рынков {len(self.mk)}, куплено {a['bought']}, открыто {a['open']}, закрыто {a['closed']}"
                                              + (f" ({a['cents']:+.1f} ц на акцию, ${a['usd']:+.2f})" if a["closed"] else "") + ("; сделки не приходят" if now - self.polled > 900 else "")}, ensure_ascii=False))
        p = os.path.join(self.dir, "positions.csv")
        with open(p + ".tmp", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for x in sorted(self.pos.values(), key=lambda x: x["t"]):
                w.writerow([x.get(c) for c in COLS])
        os.replace(p + ".tmp", p)

    # ------------------------------------------------------------------------------------------------------------------ requests
    async def listing(self, client):
        """All open events of the exchange but the excluded kinds, page by page; an interrupted list changes nothing."""
        now, cur, new, n = time.time(), None, {}, 0
        q = {"closed": "false", "limit": 50, "end_date_min": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "exclude_tag_id": P.EXCLUDE_TAGS}
        while not self.stop.is_set():
            d = await self.ask(client, "GET", GAMMA + "/events/keyset", params={**q, **({"after_cursor": cur} if cur else {})})
            if d is None:
                return False
            ev = d.get("events") or []
            for e in ev:
                n += 1
                try:
                    for m in P.markets(e, self.cfg, now):
                        new[m["cid"]] = m
                except (KeyError, TypeError, ValueError) as x:
                    log.warning("event %s: %r", e.get("slug"), x)
            cur = d.get("next_cursor")
            if not ev or not cur:
                break
            await asyncio.sleep(0.2)                               # let the rounds through
        self.mk, self.listed = new, time.time()
        log.info("list: %d events, %d markets", n, len(new))
        return True

    async def feed(self, client):
        """(all public trades of the exchange since the last round, True when nothing is missing); None = the exchange did not answer, the next round asks again"""
        got, cur, whole = [], None, False
        self.turn = (self.turn + 1) % 97
        q = {"limit": 1000 - self.turn, "taker_only": "true"}      # another address every time: an answer stays in the exchange's cache for five minutes
        for _ in range(PAGES):
            d = await self.ask(client, "GET", TRADES, params={**q, **({"cursor": cur} if cur else {})})
            if d is None:
                return None, False
            r = d.get("data") or []
            got += r
            cur = (d.get("pagination") or {}).get("next_cursor")
            if r and int(r[-1]["timestamp"]) < self.last - OVERLAP:
                whole = True
                break
            if not r or not cur:
                break
        if got:
            self.last = max(self.last, max(int(r["timestamp"]) for r in got))
        return got, whole

    async def load(self, client, cid, until=None):
        """The older trades of a market: 500, more while the last ask or the last bid of an hour ago is missing (or a trade before `until`)."""
        tp, cur = P.Tape(), None
        for _ in range(4):
            d = await self.ask(client, "GET", TRADES, params={"condition": cid, "limit": 500 - self.turn, "taker_only": "true", **({"cursor": cur} if cur else {})})
            if d is None:
                return
            tp.add(d.get("data") or [])
            pg = d.get("pagination") or {}
            cur = pg.get("next_cursor")
            if None not in tp.old(time.time()) and (until is None or tp.t[0] <= until) or not d.get("data") or not pg.get("has_more") or not cur:
                break
        self.tape[cid] = tp

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def open(self):
        return [p for p in self.pos.values() if p["left"] or p["hleft"]]

    async def poll(self, client):
        """One round: new trades -> tapes -> signals -> purchases."""
        c = self.cfg
        if not self.mk:
            return
        rows, whole = await self.feed(client)
        if rows is None:
            return
        if not whole and self.n["rounds"]:                         # a hole: every tape has to be read again
            self.n["holes"] += 1
            self.tape.clear()
            log.warning("a hole in the trades: %d read", len(rows))
        held, by = {}, {}
        for p in self.open():
            held[p["cid"]] = min(held.get(p["cid"], 9e12), p["seen"])
        for r in rows:
            if (r.get("condition_id") in self.mk or r.get("condition_id") in held) and r.get("outcome_index") in (0, 1):
                by.setdefault(r["condition_id"], []).append(r)
        want = [i for i in {**by, **held} if i not in self.tape]
        await asyncio.gather(*[self.load(client, i, held.get(i)) for i in want])
        now, fresh = time.time(), set(want)
        for i, rs in by.items():
            if i in self.tape:
                new = self.tape[i].add(rs)
                if i in self.mk and (new or i in fresh):
                    self.signals(self.mk[i], now - DAY if i in fresh else new[0], now)
        self.n.update(rounds=self.n["rounds"] + 1, trades=len(rows), ours=sum(map(len, by.values())))
        self.polled = now
        await self.buy(client)
        if now - self.trimmed > 600:
            self.trimmed = now
            for i in list(self.tape):
                if i not in held and (not self.tape[i].t or self.tape[i].t[-1] < now - 12 * P.HOUR):
                    del self.tape[i]
                else:
                    self.tape[i].trim(min(now, held.get(i, now)))

    def signals(self, m, since, now):
        """The signals in the trades of a market from `since` on; a trade that was looked at before changes nothing."""
        c, tp = self.cfg, self.tape[m["cid"]]
        for i in range(bisect.bisect_left(tp.t, since), len(tp.t)):
            t = tp.t[i]
            if t > m["T"] - c.end_h * P.HOUR:
                break
            d = tp.dip(i, c)
            if d:
                b = tp.burst(t)
                self.signal(m, i, d, b, "quiet" if b < c.quiet else "loud", now)
            elif c.small and (d := tp.dip(i, c, c.small)) and (b := tp.burst(t)) < c.quiet:
                self.signal(m, i, d, b, "small", now)

    @staticmethod
    def key(cid, s, g):
        """a side of a market; the small dips have places of their own"""
        return f"{cid}|{s}" + ("|small" if g == "small" else "")

    def signal(self, m, i, d, b, g, now):
        tp, (s, v, a) = self.tape[m["cid"]], d
        t, k = tp.t[i], self.key(m["cid"], s, g)
        if t < self.free.get(k, 0):
            return
        self.free[k] = t + DAY
        if now - t > self.cfg.expire_s:
            return
        self.sig[k] = {"t": t, "s": s, "v": round(v, 4), "a0": round(a, 4), "n0": tp.n[i], "burst": b, "g": g, "two": None not in tp.old(t)}
        self.n["signals"] += 1
        self.row("s", id=m["id"], out=m["outs"][s], f=m["f"], q=m["q"], left_h=round((m["T"] - t) / P.HOUR, 1), **self.sig[k])

    async def buy(self, client):
        c, now = self.cfg, time.time()
        for k in [k for k, x in self.sig.items() if now - x["t"] > c.expire_s or k.split("|")[0] not in self.mk]:
            x = self.sig.pop(k)
            self.row("x", id=(self.mk.get(k.split("|")[0]) or {}).get("id"), s=x["s"], g=x["g"], best=x.get("best"))
        if not self.sig:
            return
        tok = {k: self.mk[k.split("|")[0]]["toks"][x["s"]] for k, x in self.sig.items()}
        bk = await self.books(client, list(tok.values()))
        now = time.time()
        for k, x in list(self.sig.items()):
            b, m = bk.get(tok[k]), self.mk[k.split("|")[0]]
            if b is None:
                continue
            ask, bid = min((p for p, _ in b["asks"]), default=None), max((p for p, _ in b["bids"]), default=None)
            if ask is not None:
                x["best"] = min(ask, x.get("best", 1.0))
            if "first" not in x:
                x["first"] = round(now - x["t"])
                self.row("f", id=m["id"], s=x["s"], g=x["g"], after=x["first"], bid=bid, asks=sorted(b["asks"])[:4])
            a = P.offers(b["asks"], x["v"], c, c.small if x["g"] == "small" else c.drop) if now - x["t"] >= c.wait_s else []
            got = take(a, c.shares)
            n = sum(q for _, q in got)
            if n < c.min_shares:
                continue
            del self.sig[k]
            if sum(p["ev"] == m["ev"] and p["g"] == x["g"] and p["left"] > 0 for p in self.pos.values()) >= c.per_event:
                self.row("k", id=m["id"], s=x["s"], g=x["g"], ask=a[0][0], n=n)
                continue
            fee = sum(P.fee(m["fee"], p, q) for p, q in got)
            self.free[k] = HELD
            cost = round(sum(p * q for p, q in got) + fee, 5)
            self.pos[f"{k}|{int(x['t'])}"] = p = {
                "cid": m["cid"], "id": m["id"], "ev": m["ev"], "slug": m["slug"], "q": m["q"], "f": m["f"], "s": x["s"], "out": m["outs"][x["s"]], "tok": tok[k], "T": m["T"], "rate": m["fee"], "g": x["g"],
                "t": round(now, 1), "t0": x["t"], "v": x["v"], "a0": x["a0"], "burst": x["burst"], "ask": a[0][0], "n": n, "cost": cost, "fee": round(fee, 5), "spread": round(ask - bid, 4) if bid is not None else None,
                "bid": bid, "mid": round((ask + bid) / 2, 4) if bid is not None else None, "tg": P.target(x["v"], c), "seen": round(now, 1), "left": n, "got": 0.0, "hleft": n, "held": 0.0, "how": None}
            self.row("b", id=m["id"], s=x["s"], g=x["g"], px=got, cost=cost, bid=bid, v=x["v"], tg=p["tg"], burst=x["burst"], after=round(now - x["t"]))
            log.info("%s: %d x %s at %.3f, an hour ago %.2f, %d trades: %s", x["g"], n, p["out"], cost / n, x["v"], x["burst"], m["q"])

    def out(self, p, n, usd, how, t, held=False):
        """n shares are gone for usd dollars"""
        a, b, z = ("hleft", "held", "h_out") if held else ("left", "got", "t_out")
        p[a] -= n
        p[b] = round(p[b] + usd, 5)
        p[z] = round(t, 1)
        if not held:
            p["how"] = how
            if not p["left"]:
                self.free[self.key(p["cid"], p["s"], p["g"])] = t
                log.info("%s %s: $%+.2f, %s", p["g"], how, p["got"] - p["cost"], p["q"])
        self.row("o", id=p["id"], s=p["s"], g=p["g"], how=how, n=n, usd=round(usd, 3), h=int(held))

    async def slow(self, client):
        """What we hold: our resting ask, then (a day later) the bids, then the results."""
        c, hold = self.cfg, self.open()
        for p in hold:                                             # somebody bought above our resting ask
            tp = self.tape.get(p["cid"])
            if tp is None:
                continue
            for t, n in tp.above(p["s"], p["seen"], p["tg"], c):
                for held in (False, True):
                    k = min(p["hleft" if held else "left"], int(n))
                    if k:
                        self.out(p, k, k * p["tg"], "target", t, held)
            if tp.t:
                p["seen"] = max(p["seen"], tp.t[-1])
        bk, now = await self.books(client, sorted({p["tok"] for p in hold if p["left"] or p["hleft"]})), time.time()
        for p in hold:
            b = bk.get(p["tok"])
            if b is None or not (b["bids"] or b["asks"]):
                continue
            bid, ask = max((x for x, _ in b["bids"]), default=0.0), min((x for x, _ in b["asks"]), default=1.0)
            p.update(bid=bid, mid=round((bid + ask) / 2, 4))
            for s, k in MARKS:
                if k not in p and now >= p["t"] + s:
                    p[k] = p["mid"]
                    self.row("m", id=p["id"], s=p["s"], g=p["g"], after=k, bid=bid, ask=ask)
            at = int(sum(n for x, n in b["bids"] if x >= p["tg"] - 1e-9))
            for held in (False, True):                             # somebody bids what our resting ask wants
                k = min(p["hleft" if held else "left"], at)
                if k:
                    self.out(p, k, k * p["tg"], "target", now, held)
            if p["left"] and now >= p["t"] + c.exit_h * P.HOUR and (ask - bid <= c.spread + 1e-9 or now >= p["t"] + c.last_h * P.HOUR):
                usd, k = P.sell([x for x in b["bids"] if x[0] >= bid - 0.05 - 1e-9], p["left"], p["rate"])
                if k >= min(c.min_shares, p["left"]):
                    self.out(p, k, usd, "bid", now)
        if now - self.results < 600:
            return
        self.results = now
        by = {}
        for p in self.open():
            by.setdefault(p["cid"], []).append(p)
        ids = list(by)
        for i in range(0, len(ids), 40):
            for m in await self.ask(client, "GET", GAMMA + "/markets", params={"condition_ids": ids[i:i + 40], "closed": "true", "limit": 40}) or []:
                px = [float(x) for x in js(m.get("outcomePrices"))]
                if not m.get("closed") or len(px) != 2 or sorted(px) not in ([0.0, 1.0], [0.5, 0.5]):
                    continue
                for p in by.get(m.get("conditionId"), []):
                    t = max(ts(m.get("closedTime")) or 0, p["t"])
                    for held in (False, True):
                        k = p["hleft" if held else "left"]
                        if k:
                            self.out(p, k, k * px[p["s"]], "paid", t, held)

    def loops(self, client):
        c = self.cfg
        return ("list", c.list_s, lambda: self.listing(client)), ("trades", c.tape_s, lambda: self.poll(client)), ("hold", c.slow_s, lambda: self.slow(client))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--seconds", type=float)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(Bot(P.load_cfg(a.config)).run(a.seconds))


if __name__ == "__main__":
    main()
