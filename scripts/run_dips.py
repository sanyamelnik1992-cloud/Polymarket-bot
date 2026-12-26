#!/usr/bin/env python3
"""PAPER bot of the sudden dips in quiet markets (pmbot/dips.py, reports/171): no orders, no keys, public data only.

Every 3 h: the list of the open markets (Gamma). Every 45 s: every new public trade of the exchange (Data API); the trades of our markets go to their tapes, a market without a tape
first gets its older trades. A signal is bought from the asks of the book 1 to 60 minutes later. Every 5 min: our resting asks, the books and the results of what we hold.
Being first: a few requests a second bring the last trades of every market (less than an hour after a cold start), and every 10 s the best prices of all of them (at the ends every 60 s)
show an ask that has fallen far under the value of the last trades and that nobody has taken yet: what is still in the book a second later is bought at once.
python scripts/run_dips.py config/dips.toml [--seconds N]

Files in out_dir: state.json, tapes.json (the last trades of all markets), positions.csv, summary.txt / .json, status.json (the line for /status), buys.jsonl (every purchase at once: read by
the version with money when there is one, reports/190), rows/<UTC date>.jsonl (.gz when the day is over): what was seen and done:
  s a signal = somebody's cheap purchase (g = its group, seen = for how many seconds we had seen that offer, null = never)    f the top of its book when we first looked
  a an offer nobody had taken, tried by us (n = shares still there a second later)    e how long such an offer stood    z the trades of all markets are known
  b a purchase    k not bought: two purchases of the event are open    x not bought within the hour
  m the book of a purchase 1, 6 and 24 h later    o shares gone (target / bid / paid; a = in which of the three results: got, held, taker)"""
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
from pmbot.buys import note_buy                                # noqa: E402
from pmbot.config import CLOB, GAMMA                           # noqa: E402
from pmbot.dates import DAY, js, take, ts                      # noqa: E402

log = logging.getLogger("dips")
TRADES = base.TRADES
PAGES = 30                                                     # of 1000 trades: more than half an hour of the whole exchange
OVERLAP = 30                                                   # seconds read twice: the feed is not strictly in order
LOOK = 400                                                     # prices a request
KEEP = 1200                                                    # saved trades older than this many seconds are read again: the feed of all trades does not reach back further
HALF = 1800                                                    # seconds: the lowest ask of a side is kept by half hours
BLIND = 600                                                    # ... and forgotten when we have not looked for so long
FRESH = 120                                                    # a fall may come in steps: for so long an offer is compared with the time before its first step
MARKS = ((3600, "h1"), (21600, "h6"), (86400, "h24"))
HELD = 9e12                                                    # "no new signal while we hold the side"
COLS = ("t", "q", "out", "f", "g", "v", "a0", "burst", "ask", "n", "cost", "fee", "spread", "ap", "fell", "b0", "tg", "how", "t_out", "got", "held", "h_out", "taker", "k_out", "h1", "h6", "h24", "id", "slug")


class Bot(base.Bot):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.n = {"rounds": 0, "errors": 0, "trades": 0, "ours": 0, "signals": 0, "holes": 0, "looks": 0, "looked": 0, "offers": 0}
        self.val, self.trying = {}, set()                      # cid -> (value, distance of its two trades, good until); keys being bought now
        self.low, self.offered = {}, {}                        # (cid, side) -> what lowest() needs; -> an offer: [first seen, last seen, value, lowest ask, lowest ask before it, ended]
        self.gate, self.ends_t, self.saved, self.full = asyncio.Semaphore(3), 0.0, time.time(), False
        self.sig, self.free = {}, {}                           # "cid|side" -> a signal we may still buy; -> time from which a new one counts
        self.last, self.turn, self.trimmed, self.results = time.time() - 60, 0, 0.0, 0.0
        if os.path.exists(self.path):
            with open(self.path) as f:
                s = json.load(f)
            self.sig, self.free, self.last = s["sig"], s["free"], max(s["last"], time.time() - 1200)
        p = os.path.join(self.dir, "tapes.json")
        if cfg.look_s and os.path.exists(p):
            with open(p) as f:
                s = json.load(f)
            if time.time() - s["last"] < KEEP:
                self.tape, self.last = {k: P.Tape.of(x) for k, x in s["tape"].items()}, s["last"]
                log.info("the trades of %d markets are known", len(self.tape))

    # ------------------------------------------------------------------------------------------------------------------ files
    def save(self):
        now = time.time()
        self.free = {k: t for k, t in self.free.items() if t > now - DAY}
        self.write("state.json", json.dumps({"t": now, "pos": self.pos, "sig": self.sig, "free": self.free, "last": self.last}, ensure_ascii=False))
        s = P.summarize(self.pos, now)
        s["n"] = dict(self.n, markets=len(self.mk), tapes=len(self.tape))
        if self.cfg.look_s and self.tape and (now - self.saved > 600 or self.stop.is_set()):
            self.saved = now
            self.write("tapes.json", json.dumps({"last": self.last, "tape": {k: x.dump() for k, x in self.tape.items()}}, separators=(",", ":")))
        self.write("summary.json", json.dumps(s))
        self.write("summary.txt", P.text(s, self.pos))
        part = [f"{w}: куплено {x['bought']}, закрыто {x['closed']}" + (f" ({x['cents']:+.1f} ц на акцию, ${x['usd']:+.2f})" if x["closed"] else "")
                for w, x in (("первым", s["groups"]["first"]), ("вслед", s["groups"]["quiet"]))]
        self.write("status.json", json.dumps({"t": now, "note": f"рынков {len(self.mk)}; " + "; ".join(part) + ("; сделки не приходят" if now - self.polled > 900 else "")}, ensure_ascii=False))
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
        if len(new) < len(self.mk) / 2 and self.cut < 3:           # a cut answer? believed only when it comes four times in a row
            self.cut += 1
            log.warning("list: %d markets instead of %d", len(new), len(self.mk))
            return False
        self.mk, self.listed, self.cut = new, time.time(), 0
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

    async def load(self, client, cid, until=None, n=500):
        """The older trades of a market: n, more while the last ask or the last bid of an hour ago is missing (or a trade before `until`)."""
        tp, cur = P.Tape(), None
        for _ in range(4):
            d = await self.ask(client, "GET", TRADES, params={"condition": cid, "limit": n - self.turn, "taker_only": "true", **({"cursor": cur} if cur else {})})
            if d is None:
                return
            tp.add(d.get("data") or [])
            pg = d.get("pagination") or {}
            cur = pg.get("next_cursor")
            if None not in tp.old(time.time()) and (until is None or tp.t[0] <= until) or not d.get("data") or not pg.get("has_more") or not cur:
                break
        self.tape[cid] = tp
        self.val.pop(cid, None)

    async def fill(self, client):
        """The trades of the markets we know nothing of yet, a few a second: the value of a market has to be known before somebody offers a side cheaply."""
        want = [i for i in self.mk if i not in self.tape]
        for i in want:
            if self.stop.is_set():
                return
            if i in self.mk and i not in self.tape:
                await self.load(client, i, n=150)
                if i in self.tape and i in self.mk:                # what the feed will call old news
                    self.signals(self.mk[i], time.time() - DAY, time.time())
                    self.tape[i].trim(time.time())
                await self._sleep(0.1)
        full = bool(self.mk) and all(i in self.tape for i in self.mk)
        if full and not self.full:
            self.row("z", markets=len(self.mk))
        self.full = full

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def open(self):
        return [p for p in self.pos.values() if any(p[a] for a, _, _ in P.ACC.values())]

    async def poll(self, client):
        """One round: new trades -> tapes -> signals -> purchases."""
        c = self.cfg
        if not self.mk:
            return
        rows, whole = await self.feed(client)
        if rows is None:
            return
        if not whole and (self.n["rounds"] or self.tape):          # a hole: every tape has to be read again
            self.n["holes"] += 1
            self.tape.clear()
            self.val.clear()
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
                if new:
                    self.val.pop(i, None)
                if i in self.mk and (new or i in fresh):
                    self.signals(self.mk[i], now - DAY if i in fresh else new[0], now)
        self.n.update(rounds=self.n["rounds"] + 1, trades=len(rows), ours=sum(map(len, by.values())))
        self.polled = now
        await self.buy(client)
        if now - self.trimmed > 600:
            self.trimmed = now
            for i in list(self.tape):
                if i not in held and (i not in self.mk if c.look_s else not self.tape[i].t or self.tape[i].t[-1] < now - 12 * P.HOUR):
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
        """a side of a market; the small dips and the offers we take first have places of their own"""
        return f"{cid}|{s}" + ("" if g in ("quiet", "loud") else "|" + g)

    def signal(self, m, i, d, b, g, now):
        tp, (s, v, a) = self.tape[m["cid"]], d
        t, k = tp.t[i], self.key(m["cid"], s, g)
        if t < self.free.get(k, 0):
            return
        self.free[k] = t + DAY
        if now - t > self.cfg.expire_s:
            return
        self.sig[k] = {"t": t, "s": s, "v": round(v, 4), "a0": round(a, 4), "n0": tp.n[i], "burst": b, "g": g, "ap": tp.apart(t)}
        self.n["signals"] += 1
        o = self.offered.get((m["cid"], s))
        self.row("s", id=m["id"], out=m["outs"][s], f=m["f"], q=m["q"], left_h=round((m["T"] - t) / P.HOUR, 1), seen=round(t - o[0]) if o and o[0] <= t <= o[1] + 3 * self.cfg.look_s else None,
                 **self.sig[k])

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
            if self.full_event(m, x["g"]):
                self.row("k", id=m["id"], s=x["s"], g=x["g"], ask=a[0][0], n=n)
                continue
            self.enter(k, m, x, got, b, now)

    def enter(self, k, m, x, got, b, now):
        """A purchase: got = [(price, shares)] of the side x["s"], out of the book b."""
        n, tok = sum(q for _, q in got), m["toks"][x["s"]]
        ask, bid = min((p for p, _ in b["asks"]), default=None), max((p for p, _ in b["bids"]), default=None)
        fee = sum(P.fee(m["fee"], p, q) for p, q in got)
        self.free[k] = HELD
        cost = round(sum(p * q for p, q in got) + fee, 5)
        self.pos[f"{k}|{int(x['t'])}"] = p = {
            "cid": m["cid"], "id": m["id"], "ev": m["ev"], "slug": m["slug"], "q": m["q"], "f": m["f"], "s": x["s"], "out": m["outs"][x["s"]], "tok": tok, "T": m["T"], "rate": m["fee"], "g": x["g"],
            "t": round(now, 1), "t0": x["t"], "v": x["v"], "a0": x["a0"], "burst": x["burst"], "ask": got[0][0], "n": n, "cost": cost, "fee": round(fee, 5), "spread": round(ask - bid, 4) if bid is not None else None,
            "bid": bid, "mid": round((ask + bid) / 2, 4) if bid is not None else None, "tg": P.target(x["v"], self.cfg), "seen": round(now, 1), "left": n, "got": 0.0, "hleft": n, "held": 0.0, "tleft": n, "taker": 0.0, "how": None,
            "ap": x.get("ap"), "fell": x.get("fell"), "b0": x.get("b0")}
        self.row("b", id=m["id"], s=x["s"], g=x["g"], px=got, cost=cost, bid=bid, v=x["v"], tg=p["tg"], burst=x["burst"], after=round(now - x["t"]))
        note_buy(self.cfg.out_dir, t=round(now, 3), id=f"{m['id']}-{x['s']}-{x['g']}-{int(now)}", g=x["g"], ev=m["ev"], cid=m["cid"], tok=tok, s=x["s"], out=p["out"], q=m["q"], ask=got[0][0],
                 cap=round(x["v"] - (self.cfg.small if x["g"] in ("small", "first10") else self.cfg.drop), 4), rate=m["fee"], nr=m.get("nr", False), tgt=round(x["v"] - self.cfg.take, 4), end=m["T"], bid=bid, ap=None if x.get("ap") is None else round(x["ap"], 4))
        log.info("%s: %d x %s at %.3f, an hour ago %.2f, %d trades: %s", x["g"], n, p["out"], cost / n, x["v"], x["burst"], m["q"])

    def full_event(self, m, g):
        return sum(p["ev"] == m["ev"] and p["g"] == g and p["left"] > 0 for p in self.pos.values()) >= self.cfg.per_event

    # ------------------------------------------------------------------------------------------------------------------ being first
    def fair(self, i, now):
        """(value of outcome 0, distance of the last ask trade from the last bid trade) of a market, worked out again when one more trade has become an hour old"""
        x = self.val.get(i)
        if x is None or now >= x[2]:
            tp = self.tape[i]
            j = bisect.bisect_right(tp.t, now - P.HOUR)
            self.val[i] = x = (tp.value(now), tp.apart(now), tp.t[j] + P.HOUR if j < len(tp.t) else 9e12)
        return x[0], x[1]

    async def look(self, client):
        """The best prices of every market whose value we know: an ask that has fallen far enough under it and that nobody has taken yet is tried at once."""
        c, now, val, want = self.cfg, time.time(), {}, []
        least = c.lo + (c.small or c.drop)                         # a side worth less cannot fall that far; its best ask is asked once a minute: it is 1 - the best bid of the other side
        ends = now - self.ends_t >= c.ends_s - 1
        if ends:
            self.ends_t = now
        for i, m in self.mk.items():
            if i in self.tape and now < m["T"] - c.end_h * P.HOUR:
                v, _ = self.fair(i, now)
                if v is not None and (ends or c.ends < v < 1 - c.ends):
                    x = [(k, s, u) for k, s, u in (("SELL", 0, v), ("BUY", 1, 1 - v)) if ends or u >= least]           # the best bid of outcome 0 is the best ask of outcome 1
                    val[m["toks"][0]] = (i, x)
                    want += [(m["toks"][0], k[0]) for k in x]

        none = 0

        async def part(q):
            nonlocal none
            async with self.gate:
                d = await self.ask(client, "POST", CLOB + "/prices", json=[{"token_id": t, "side": s} for t, s in q])
            if d is None:
                return
            t, asked = time.time(), set(q)
            for tok in {t for t, _ in q}:
                i, x = val[tok]
                r = d.get(tok) or {}
                for w, s, v in x:
                    if (tok, w) in asked:
                        a = float(r.get(w) or 0)
                        none += not a and v >= least
                        a = (a or 1.0) if s == 0 else 1 - a
                        if c.lo - 1e-9 <= a < c.hi - 1e-9 and v - a >= least - c.lo - 1e-9:
                            self.offer(client, i, s, v, a, t)
                        self.note((i, s), a, t)
        await asyncio.gather(*[part(want[k:k + LOOK]) for k in range(0, len(want), LOOK)])
        if none > sum(u >= least for _, x in val.values() for _, _, u in x) / 2:           # (every sixth is missing on a usual day) the exchange stands still: what comes back is no news
            self.low.clear()
        self.n.update(looks=self.n["looks"] + 1, looked=len(val), prices=len(want))
        await asyncio.gather(*self.jobs, return_exceptions=True)
        now = time.time()
        for (i, s), o in list(self.offered.items()):
            m, old = self.mk.get(i), now - o[1]
            if old > 2.5 * self.gap(o[2]) and not o[5]:
                o[5] = True
                self.row("e", id=(m or {}).get("id"), s=s, v=round(o[2], 4), low=round(o[3], 4), fell=None if o[4] is None else round(o[4] - o[3], 4), stood=round(o[1] - o[0]),
                         f=(m or {}).get("f"), q=(m or {}).get("q"))
            if old > 900:
                del self.offered[(i, s)]

    def gap(self, v):
        """seconds between two looks at a market"""
        return self.cfg.look_s if self.cfg.ends < v < 1 - self.cfg.ends else self.cfg.ends_s

    def note(self, k, a, now):
        """Remember the best ask of a side: [start of the running half hour, lowest ask in it, lowest ask of the half hour before, last look]."""
        x = self.low.get(k)
        if x is None or now - x[3] > BLIND:                        # new, or not watched for a while: from the beginning
            self.low[k] = [now, a, None, now]
        elif now - x[0] >= HALF:
            self.low[k] = [x[0] + HALF, a, x[1], now]
        else:
            x[1], x[3] = min(x[1], a), now

    def lowest(self, k, now):
        """The lowest best ask of a side in the last half hour at least (an hour at most); None = not watched that long. Books flicker: an ask that goes away and comes back is no dip."""
        x = self.low.get(k)
        if x is None or now - x[3] > BLIND:
            return None
        return min(x[1], x[2]) if x[2] is not None else x[1] if now - x[0] >= HALF else None

    def offer(self, client, i, s, w, a, now):
        """An ask a far under the value w that nobody has taken."""
        c, m, o = self.cfg, self.mk.get(i), self.offered.get((i, s))
        if m is None or i not in self.tape or self.tape[i].burst(now) >= c.quiet:
            return
        deep = w - a >= c.drop - 1e-9
        if o is None or o[5]:
            self.offered[(i, s)] = o = [now, now, w, a, self.lowest((i, s), now), False]
            self.n["offers"] += 1
        o[1], o[3] = now, min(o[3], a)
        before = o[4] if now - o[0] <= FRESH else self.lowest((i, s), now)
        fell = None if before is None else round(before - a, 4)
        if fell is None or fell < c.fell * (c.drop if deep else c.small) - 1e-9:
            return
        d, x = self.fair(i, now)[1], self.lowest((i, 1 - s), now)
        b0 = None if x is None else round(1 - x, 4)                # the highest bid of the last half hour: was somebody ready to pay what the side costs now?
        sure = d is not None and d <= c.apart + 1e-9
        g = ("first" if sure and b0 is not None and b0 >= a - 1e-9 else "firstx") if deep else "first10" if sure else None
        k = g and self.key(i, s, g)
        if g and now >= self.free.get(k, 0) and k not in self.trying:
            self.trying.add(k)
            t = asyncio.create_task(self.first(client, k, m, s, w, a, g, now - o[0], fell, d, b0))
            self.jobs.add(t)
            t.add_done_callback(self.jobs.discard)

    async def first(self, client, k, m, s, w, a, g, age, fell, ap, b0):
        """What stands in the book now and also a second later is ours."""
        c, tok, drop = self.cfg, m["toks"][s], self.cfg.small if g == "first10" else self.cfg.drop
        try:
            b1 = (await self.books(client, [tok])).get(tok)
            await self._sleep(c.again_s)
            b2 = (await self.books(client, [tok])).get(tok) if b1 else None
            now = time.time()
            self.free[k] = now + 60
            if not b1 or not b2:
                return
            x1, x2 = (P.offers(b["asks"], w, c, drop) for b in (b1, b2))
            got = take(P.both(x1, x2), c.shares)
            n, burst = sum(q for _, q in got), self.tape[m["cid"]].burst(now)
            self.row("a", id=m["id"], s=s, g=g, v=round(w, 4), ap=ap, ask=round(a, 4), fell=fell, b0=b0, age=round(age), n=n, a1=x1[:4], a2=x2[:4], bid=max((p for p, _ in b2["bids"]), default=None), burst=burst,
                     f=m["f"], q=m["q"])
            if n < c.min_shares or burst >= c.quiet:
                self.free[k] = now + 30
            elif self.full_event(m, g):
                self.free[k] = now + P.HOUR
                self.row("k", id=m["id"], s=s, g=g, ask=got[0][0], n=n)
            else:
                self.enter(k, m, {"t": now, "s": s, "v": round(w, 4), "a0": round(a, 4), "burst": burst, "g": g, "ap": ap, "fell": fell, "b0": b0}, got, b2, now)
        except Exception:  # noqa: BLE001
            self.n["errors"] += 1
            log.exception("%s: an offer failed", m["id"])
        finally:
            self.trying.discard(k)

    def out(self, p, n, usd, how, t, acc="got"):
        """n shares are gone for usd dollars, in one of the three results"""
        a, b, z = P.ACC[acc]
        p[a] -= n
        p[b] = round(p[b] + usd, 5)
        p[z] = round(t, 1)
        if acc == "got":
            p["how"] = how
            if not p["left"]:
                self.free[self.key(p["cid"], p["s"], p["g"])] = t
                log.info("%s %s: $%+.2f, %s", p["g"], how, p["got"] - p["cost"], p["q"])
        self.row("o", id=p["id"], s=p["s"], g=p["g"], how=how, n=n, usd=round(usd, 3), a=acc)

    async def slow(self, client):
        """What we hold: our resting ask, then (a day later) the bids, then the results."""
        c, hold = self.cfg, self.open()
        for p in hold:                                             # somebody bought above our resting ask
            tp = self.tape.get(p["cid"])
            if tp is None:
                continue
            for t, n in tp.above(p["s"], p["seen"], p["tg"], c):
                for acc in ("got", "held"):
                    k = min(p[P.ACC[acc][0]], int(n))
                    if k:
                        self.out(p, k, k * p["tg"], "target", t, acc)
            if tp.t:
                p["seen"] = max(p["seen"], tp.t[-1])
        bk, now = await self.books(client, sorted({p["tok"] for p in self.open()})), time.time()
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
            for acc in ("got", "held"):                            # somebody bids what our resting ask wants
                k = min(p[P.ACC[acc][0]], at)
                if k:
                    self.out(p, k, k * p["tg"], "target", now, acc)
            late = now >= p["t"] + c.exit_h * P.HOUR and (ask - bid <= c.spread + 1e-9 or now >= p["t"] + c.last_h * P.HOUR)
            for acc, low in ("got", bid - 0.05 if late else 9.0), ("taker", bid - 0.05 if late else p["v"] - c.take):
                n = p[P.ACC[acc][0]]
                usd, k = P.sell([x for x in b["bids"] if x[0] >= low - 1e-9], n, p["rate"]) if n else (0, 0)
                if k and k >= min(c.min_shares, n):
                    self.out(p, k, usd, "bid", now, acc)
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
                    for acc, (a, _, _) in P.ACC.items():
                        if p[a]:
                            self.out(p, p[a], p[a] * px[p["s"]], "paid", t, acc)

    def loops(self, client):
        c = self.cfg
        x = ("list", c.list_s, lambda: self.listing(client)), ("trades", c.tape_s, lambda: self.poll(client)), ("hold", c.slow_s, lambda: self.slow(client))
        return x + ((("fill", 60, lambda: self.fill(client)), ("look", c.look_s, lambda: self.look(client))) if c.look_s else ())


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
