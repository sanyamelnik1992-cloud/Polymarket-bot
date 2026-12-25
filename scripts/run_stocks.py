#!/usr/bin/env python3
"""PAPER bot of the US stocks on the last session of their market (pmbot/stocks.py, reports/170): no orders, no keys, public data only.

Every 30 min: the markets that a session's close decides (Gamma). In the regular session every 10 s: the prices of the stocks (index prices of the exchange's perpetuals and
Hyperliquid's oracle prices), the chance of every market, the best asks of the sides at 99.5 % or more (POST /prices) and, where the rule wants to buy, a second later the book.
After the close: the day joins the usual day of each stock, the closing prices are kept for the next "up or down", results come from Gamma.
python scripts/run_stocks.py config/stocks.toml [--seconds N]

Files in out_dir: state.json, curves.npz, positions.csv, summary.txt / .json, status.json (the line for /status), rows/<UTC date>.jsonl (.gz when the day is over):
  b a purchase    o what was offered on a market during the day (first and last time, polls, best ask)    p paid out    g a stock whose two prices disagreed    d the end of a day"""
import argparse
import asyncio
import csv
import gzip
import json
import logging
import math
import os
import shutil
import signal
import sys
import time

import httpx
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import stocks as S                                  # noqa: E402
from pmbot.buys import note_buy                                # noqa: E402
from pmbot.config import CLOB, GAMMA                           # noqa: E402
from pmbot.dates import js, take                               # noqa: E402

log = logging.getLogger("stocks")
UA = "Mozilla/5.0 (compatible; research-script)"
PERPS = "https://api.perpetuals.polymarket.com/v1/info/tickers"
HYPER = "https://api.hyperliquid.xyz/info"
CHUNK = 400                                                    # tokens a request
PREV_BP = 8.0                                                  # error of a closing price we did not see ourselves (last trade of Hyperliquid's perpetual)
SPLIT = 0.25                                                   # a price so far (in logs) from the last close: a split or a mistake, no trade
HYPER_NAME = {"usa500": "SP500", "usa500-etf": "SP500", "spx": "SP500"}       # only for the shape of a morning we missed: this one is ~10 bp off the index
COLS = ("t", "day", "g", "f", "u", "out", "q", "ask", "n", "cost", "fee", "ch", "left", "dir", "bid", "depth", "pay", "own", "slug")


class Bot:
    def __init__(self, cfg):
        self.cfg, self.dir = cfg, cfg.out_dir
        os.makedirs(os.path.join(self.dir, "rows"), exist_ok=True)
        self.model = S.Model(cfg.model)
        self.path = os.path.join(self.dir, "state.json")
        self.pos, self.mk = {}, {}                             # "condition id|group" -> position; condition id -> market of the last list
        self.day, self.bars, self.hi, self.lo = None, {}, {}, {}                 # today: minute closes and extremes of every stock, our own prices
        self.prev = {u: [self.model.close_day, p, PREV_BP] for u in S.STOCKS if (p := self.model.close.get(S.CURVE.get(u, u))) and math.isfinite(p)}       # [day, close, error in bp]
        self.quote, self.moved, self.why = {}, {}, {}          # u -> (time, price, error); time of the last change; why there is no price
        self.offer = {}                                        # (condition id, side) -> what was offered today
        self.ended = None                                      # the last day whose end was worked out
        self.stop = asyncio.Event()
        self.n = {"polls": 0, "errors": 0, "asked": 0, "likely": 0, "gap": 0, "late": 0}
        self.listed = self.priced = self.filled = 0.0
        self.f, self.f_day = None, None
        self.sem = asyncio.Semaphore(3)
        if os.path.exists(self.path):
            with open(self.path) as f:
                s = json.load(f)
            self.pos, self.day, self.bars, self.hi, self.lo, self.ended = s["pos"], s["day"], s["bars"], s["hi"], s["lo"], s["ended"]
            self.prev.update(s["prev"])
            log.info("state: %d positions, last end of day %s", len(self.pos), self.ended)
        a = os.path.join(self.dir, "curves.npz")
        if os.path.exists(a):
            with np.load(a, allow_pickle=False) as z:
                for i, u in enumerate(str(x) for x in z["sym"]):
                    self.model.curves[u] = S.Curve(z["R"][i], z["L"][i], z["n"][i])

    # ------------------------------------------------------------------------------------------------------------------ files
    def row(self, k, **kw):
        d = time.strftime("%Y-%m-%d", time.gmtime())
        if d != self.f_day:
            if self.f:
                self.f.close()
            self.f_day = d
            self.f = open(os.path.join(self.dir, "rows", d + ".jsonl"), "a")
            self.pack()
        self.f.write(json.dumps({"t": round(time.time(), 1), "k": k, **kw}, separators=(",", ":"), ensure_ascii=False) + "\n")
        self.f.flush()

    def pack(self):
        """gzip the files of the days that are over"""
        p = os.path.join(self.dir, "rows")
        for f in sorted(os.listdir(p)):
            if f.endswith(".jsonl") and f[:10] < self.f_day:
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
        now = time.time()
        self.write("state.json", json.dumps({"t": now, "pos": self.pos, "day": self.day, "bars": self.bars, "hi": self.hi, "lo": self.lo, "prev": self.prev, "ended": self.ended}, ensure_ascii=False))
        s = S.summarize(self.pos, now)
        s["n"] = dict(self.n, markets=len(self.mk))
        self.write("summary.json", json.dumps(s))
        self.write("summary.txt", S.text(s, self.pos))
        a = s["exam_f"]
        x = self.running(now)
        blind = x and now > x[0] + 300 and now - self.priced > 300
        self.write("status.json", json.dumps({"t": now, "note": f"рынков {len(self.mk)}, ставок {a['bought']}, закрыто {a['closed']} (проиграно {a['lost']}), ${a['usd']:+.2f}, открыто {a['open']}"
                                              + ("; цены акций не приходят" if blind else "")}, ensure_ascii=False))
        p = os.path.join(self.dir, "positions.csv")
        with open(p + ".tmp", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for x in sorted(self.pos.values(), key=lambda x: x["t"]):
                w.writerow([x.get(c) for c in COLS])
        os.replace(p + ".tmp", p)

    def save_curves(self):
        c = self.model.curves
        a = os.path.join(self.dir, "curves.npz")
        with open(a + ".tmp", "wb") as f:
            np.savez_compressed(f, sym=np.array(list(c)), R=np.array([x.r for x in c.values()]), L=np.array([x.last for x in c.values()]), n=np.array([x.n for x in c.values()]))
        os.replace(a + ".tmp", a)

    # ------------------------------------------------------------------------------------------------------------------ requests
    async def ask(self, client, method, url, tries=3, **kw):
        """JSON of a public request, None after the last failure"""
        for k in range(tries):
            try:
                async with self.sem:
                    r = await client.request(method, url, timeout=20, **kw)
                if r.status_code == 200:
                    return r.json()
                log.warning("%s: HTTP %d %s", url.split("?")[0], r.status_code, r.text[:80])
            except (httpx.HTTPError, ValueError) as e:
                log.warning("%s: %s %s", url.split("?")[0], type(e).__name__, str(e)[:80])
            if k + 1 < tries:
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
        """The markets that end within the next day and a half; an interrupted list changes nothing."""
        now, cur, new = time.time(), None, {}
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))      # noqa: E731
        q = {"closed": "false", "limit": 100, "tag_slug": "finance", "end_date_min": iso(now), "end_date_max": iso(now + 40 * 3600)}
        while not self.stop.is_set():
            d = await self.ask(client, "GET", GAMMA + "/events/keyset", params={**q, **({"after_cursor": cur} if cur else {})})
            if d is None:
                return False
            ev = d.get("events") or []
            for e in ev:
                try:
                    for m in S.markets(e, now):
                        new[m["cid"]] = m
                except (KeyError, TypeError, ValueError) as x:
                    log.warning("event %s: %r", e.get("slug"), x)
            cur = d.get("next_cursor")
            if not ev or not cur:
                break
        self.mk, self.listed = new, time.time()
        c = {}
        for m in new.values():
            c[m["day"], m["f"]] = c.get((m["day"], m["f"]), 0) + 1
        log.info("list: %d markets %s", len(new), {f"{a} {b}": n for (a, b), n in sorted(c.items())})
        return True

    # ------------------------------------------------------------------------------------------------------------------ prices
    @staticmethod
    def running(now):
        """(open, close, day) of the session that runs now (with 2 minutes before it and 1 after), else None"""
        day = S.ny_day(now)
        x = S.session(day)
        return (*x, day) if x and x[0] - 120 <= now <= x[1] + 60 else None

    async def prices(self, client):
        """One look at both sources -> self.quote, the minute and the extremes of today"""
        a, b = await asyncio.gather(self.ask(client, "GET", PERPS, tries=1), self.ask(client, "POST", HYPER, tries=1, json={"type": "metaAndAssetCtxs", "dex": "xyz"}))
        now, c = time.time(), self.cfg
        pa, pb = {}, {}
        for x in a or ():
            if x.get("index_price") and now - float(x.get("timestamp") or 0) / 1000 < 60:
                pa[x["symbol"].removesuffix("-USD")] = float(x["index_price"])
        if b:
            pb = {u["name"].split(":")[-1]: float(k["oraclePx"]) for u, k in zip(b[0]["universe"], b[1]) if k.get("oraclePx")}
        x = self.running(now)
        for u, (sa, sb, _, _) in S.STOCKS.items():
            p, e = S.blend(pa.get(sa), pb.get(sb), c)
            if p is None:
                if e == "gap" and self.why.get(u) != "gap":
                    self.n["gap"] += 1
                    self.row("g", u=u, bp=round(1e4 * math.log(pa[sa] / pb[sb]), 1))
                self.why[u] = e
                self.quote.pop(u, None)
                continue
            self.why.pop(u, None)
            if u == "usa500-etf":
                p /= c.spy_ratio
            if u not in self.quote or self.quote[u][1] != p:
                self.moved[u] = now
            self.quote[u] = (now, p, e)
            self.priced = now
            if x and x[0] <= now < x[1]:
                m = int((now - x[0]) // 60)
                self.bars[u][m] = p
                self.hi[u], self.lo[u] = max(self.hi.get(u, p), p), min(self.lo.get(u, p), p)

    async def morning(self, client, x):
        """A new session: empty minutes. Whatever we missed of it (and of the close before it) comes from the trades of Hyperliquid's perpetuals."""
        o, T, day = x
        if day != self.day:
            self.day, self.bars, self.hi, self.lo = day, {u: [None] * int((T - o) // 60) for u in S.STOCKS}, {}, {}
            self.offer, self.moved = {}, {}
        self.filled = time.time()
        await self.prices(client)
        before = S.before(day)
        t1 = S.session(before)[1]
        m = int((min(time.time(), T) - o) // 60)               # finished minutes
        for u, (_, sb, _, _) in S.STOCKS.items():
            name = HYPER_NAME.get(u, sb)
            if (self.prev.get(u) or [None])[0] != before:
                k = await self.candles(client, name, t1 - 900, t1)
                if k:
                    r = 1 / self.cfg.spy_ratio if u == "usa500-etf" else 1
                    self.prev[u] = [before, k[max(k)][0] * r, PREV_BP + (4 if u in HYPER_NAME else 0)]
                    log.info("close of %s on %s taken from the perpetual: %s", u, before, self.prev[u][1])
            if self.holes(u, m) and u in self.quote:
                k = await self.candles(client, name, o, time.time())
                have = [i for i in k if 0 <= i < len(self.bars[u]) and self.bars[u][i] is not None]
                if not k:
                    continue
                ref = self.bars[u][have[0]] / k[have[0]][0] if have else self.quote[u][1] / k[max(k)][0]
                x = k[min(k)]
                for i in range(m):                             # a minute without a trade keeps the last price
                    x = k.get(i, (x[0],) * 3)
                    if self.bars[u][i] is None:
                        self.bars[u][i] = x[0] * ref
                        self.hi[u], self.lo[u] = max(self.hi.get(u, 0), x[1] * ref), min(self.lo.get(u, 1e18), x[2] * ref)
                log.info("%s: %d minutes of today taken from the perpetual", u, len(k))

    def holes(self, u, m):
        """are the first m minutes of today too poorly known for the rule?"""
        b = self.bars[u][:m]
        return sum(v is None for v in b[-90:]) > 9 or sum(v is None for v in b) > 30

    async def candles(self, client, name, t0, t1):
        """{minute after t0: (close, high, low)} of a perpetual of Hyperliquid"""
        d = await self.ask(client, "POST", HYPER, json={"type": "candleSnapshot", "req": {"coin": "xyz:" + name, "interval": "1m", "startTime": int(t0 * 1000), "endTime": int(t1 * 1000) - 1}})
        await self._sleep(0.3)
        return {int((x["t"] / 1000 - t0) // 60): (float(x["c"]), float(x["h"]), float(x["l"])) for x in d or ()}

    def sigma(self, u, m):
        """size of the move from the last finished minute m to the close; None = too little seen today"""
        b = self.bars[u][:m + 1]
        if self.holes(u, m + 1):
            return None
        k = next((v for v in b if v is not None), None)
        x = []
        for v in b:
            k = v if v is not None else k
            x.append(k)
        s = self.model.curves[S.CURVE.get(u, u)].sigma(x)
        return s if s > 0 else None

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def likely(self, x, now):
        """The sides with the chance the rule wants: [(market, side, chance, direction, price, sigma)]"""
        o, T, day = x
        c, m, out, sg = self.cfg, int((now - x[0]) // 60) - 1, [], {}
        if not S.traded(day) or not o + c.first_s <= now <= T - c.last_s:
            return out
        for k in self.mk.values():
            u = k["u"]
            if k["day"] != day or u == "usa500-etf" and day > c.spy_until:
                continue
            q = self.quote.get(u)
            if not q or now - q[0] > 30 or now - self.moved.get(u, 0) > c.frozen_s:
                continue
            if u not in sg:
                sg[u] = self.sigma(u, m)
            if not sg[u]:
                continue
            err, prev, p = q[2], None, self.prev.get(u)
            if p and abs(math.log(q[1] / p[1])) > SPLIT:
                continue
            if k["f"] == "ud":
                if not p or p[0] != S.before(day):
                    continue
                prev, err = p[1], math.hypot(err, p[2] / 1e4 if p[2] > 1e4 * err else 0.0)
            elif k["f"] in S.HIT:
                e = self.hi.get(u) if k["hi"] > 0 else self.lo.get(u)
                if e is None or math.log(k["lo"] / e) * k["hi"] * 1e4 < c.touch_bp:
                    continue
            s = math.hypot(sg[u], err)
            r = self.model.chance(k, q[1], s, S.N - 1 - m, prev)
            if r is None:
                continue
            for side, ch in ((0, r[0]), (1, 1 - r[0])):
                if ch >= c.chance and not (side == 0 and k["f"] in S.HIT):
                    out.append((k, side, ch, r[1], q[1], s))
        return out

    async def look(self, client, x):
        c, now = self.cfg, time.time()
        cand = self.likely(x, now)
        self.n["likely"] = len(cand)
        px = {}
        for i in range(0, len(cand), CHUNK):
            d = await self.ask(client, "POST", CLOB + "/prices", tries=1, json=[{"token_id": k["toks"][s], "side": "SELL"} for k, s, *_ in cand[i:i + CHUNK]])
            px.update({t: float(v["SELL"]) for t, v in (d or {}).items() if v.get("SELL")})
        self.n["asked"] += len(px)
        want = []
        for r in cand:
            k, side, ch = r[:3]
            a = px.get(k["toks"][side])
            if a is None or not S.worth(ch, a, k["fee"], c):
                continue
            z = self.offer.setdefault((k["cid"], side), {"u": k["u"], "f": k["f"], "first": round(now), "polls": 0, "ask": a})
            z.update(last=round(now), polls=z["polls"] + 1, ask=min(z["ask"], a))
            if f"{k['cid']}|{S.group(a, c)}" not in self.pos:
                want.append(r)
        if not want:
            return
        await self._sleep(c.order_s - (time.time() - now))
        books = {}
        for i in range(0, len(want), CHUNK):
            for b in await self.ask(client, "POST", CLOB + "/books", tries=1, json=[{"token_id": k["toks"][s]} for k, s, *_ in want[i:i + CHUNK]]) or []:
                books[b["asset_id"]] = {j: [(float(v["price"]), float(v["size"])) for v in b.get(j) or []] for j in ("bids", "asks")}
        now = time.time()
        if now > x[1] - c.last_s:
            return
        for r in want:
            if r[0]["toks"][r[1]] in books:
                self.buy(r, books[r[0]["toks"][r[1]]], now)

    def buy(self, r, book, now):
        k, side, ch, way, price, sig = r
        g, off = S.offers(book["asks"], ch, k["fee"], self.cfg)
        bid = max((p for p, _ in book["bids"]), default=0.0)
        got = take(off, self.cfg.shares)
        n, key = sum(v for _, v in got), f"{k['cid']}|{g}"
        if n < self.cfg.min_shares or key in self.pos:
            self.n["late"] += 1
            return
        if g == "main" and k["f"] in S.HIT and bid < self.cfg.min_bid:
            return                                             # nobody believes in "not touched" any more: an abandoned offer
        fee = sum(v * k["fee"] * p * (1 - p) for p, v in got)
        cost = sum(p * v for p, v in got) + fee
        out = (("Up", "Down") if k["f"] == "ud" else ("Yes", "No"))[side]
        self.pos[key] = {"cid": k["cid"], "g": g, "t": round(now, 1), "day": k["day"], "T": k["T"], "left": round(k["T"] - now), "f": k["f"], "u": k["u"], "side": side, "out": out, "lo": k["lo"], "hi": k["hi"], "dir": way, "q": k["q"],
                              "slug": k["slug"], "ask": round(sum(p * v for p, v in got) / n, 4), "n": n, "cost": round(cost, 5), "fee": round(fee, 5), "rate": k["fee"], "ch": round(ch, 5), "bid": bid,
                              "depth": round(sum(v for _, v in off), 1), "off": [(p, round(v, 1)) for p, v in off[:12]], "pay": None}
        note_buy(self.cfg.out_dir, t=round(now, 3), id=f"{k['cid'][:14]}-{side}-{g}", g=g, ev=f"{k['u']}|{k['day']}|{way}", cid=k["cid"], tok=k["toks"][side], s=side, out=out, q=k["q"], ask=got[0][0], cap=off[-1][0], rate=k["fee"],
                 nr=bool(k.get("nr")), tgt=None, end=k["T"])
        self.row("b", c=k["cid"][:14], g=g, u=k["u"], f=k["f"], o=out, n=n, px=got, ch=round(ch, 5), left=round(k["T"] - now), depth=self.pos[key]["depth"], bid=bid, q=k["q"])
        log.info("%s: %d x %s at %.3f, chance %.2f %%, %d min left: %s", g, n, out, self.pos[key]["ask"], 100 * ch, (k["T"] - now) / 60, k["q"])

    # ------------------------------------------------------------------------------------------------------------------ the end of a day
    def finish(self, day):
        """After the close: today's last prices become the "previous close", a full day joins the usual day, our own view of the results"""
        o, T = S.session(day)
        n = int((T - o) // 60)
        full = 0
        for u in S.STOCKS:
            b = self.bars[u]
            seen = [i for i, v in enumerate(b) if v is not None]
            if not seen or seen[-1] < n - 2:
                continue                                       # we did not see the close
            for p in self.pos.values():
                if p["day"] == day and p["u"] == u and p.get("own") is None:
                    p["own"] = S.payout(p, p["side"], b[seen[-1]], self.prev[u][1] if (self.prev.get(u) or [None])[0] == S.before(day) else None, self.hi.get(u), self.lo.get(u))
            self.prev[u] = [day, b[seen[-1]], self.cfg.err_bp if S.STOCKS[u][0] and S.STOCKS[u][1] else self.cfg.err1_bp]
            if n == S.N and len(seen) >= n - 10 and u == {"spx": "usa500", "spy": "usa500-etf"}.get(S.CURVE.get(u, u), u):
                k, x = b[seen[0]], []
                for v in b:
                    k = v if v is not None else k
                    x.append(k)
                self.model.curves[S.CURVE.get(u, u)].add(x)
                full += 1
        if full:
            self.save_curves()
        for (cid, side), z in self.offer.items():
            self.row("o", c=cid[:14], side=side, bought=any(f"{cid}|{g}" in self.pos for g in ("main", "cheap")), **z)
        self.row("d", day=day, full=full, offers=len(self.offer), bought=sum(p["day"] == day for p in self.pos.values()))
        log.info("end of %s: %d full days added, %d markets with an offer", day, full, len(self.offer))
        self.offer, self.ended = {}, day

    async def slow(self, client):
        """Results of what we hold"""
        now = time.time()
        due = sorted({p["cid"] for p in self.pos.values() if p.get("pay") is None and now > p["T"] + 300})
        for i in range(0, len(due), 40):
            for m in await self.ask(client, "GET", GAMMA + "/markets", params={"condition_ids": due[i:i + 40], "closed": "true", "limit": 40}) or []:
                px = [float(v) for v in js(m.get("outcomePrices"))]
                if not m.get("closed") or sorted(px) not in ([0.0, 1.0], [0.5, 0.5]):
                    continue
                for p in [p for g in ("main", "cheap") if (p := self.pos.get(f"{m.get('conditionId')}|{g}"))]:
                    p["pay"] = px[p["side"]]
                    self.row("p", c=p["cid"][:14], g=p["g"], pay=p["pay"], own=p.get("own"), usd=round(S.pnl(p), 3))
                    log.info("%s $%+.2f: %s %s", "won" if p["pay"] == 1 else "LOST" if p["pay"] == 0 else "split", S.pnl(p), p["out"], p["q"])

    # ------------------------------------------------------------------------------------------------------------------
    async def poll(self, client):
        """-> seconds until the next poll"""
        now = time.time()
        x = self.running(now)
        if self.day and self.ended != self.day and now >= S.session(self.day)[1] + 1:
            self.finish(self.day)
            self.save()
        if not x:
            return min(60.0, max(1.0, self.next_open(now) - 120 - now))
        o, T, day = x
        m = int((now - o) // 60)
        if now >= T:                                           # the day is over: today's prices are already the "previous close"
            return 60.0
        if day != self.day or not self.n["polls"] or now > o and now - self.filled > 600 and any(self.holes(u, m) for u in S.STOCKS):
            await self.morning(client, x)
        else:
            await self.prices(client)
        self.n["polls"] += 1
        if o <= time.time() < T:
            await self.look(client, x)
        left = T - time.time()
        return max(0.5, left + 1.5) if left < 2 else 2.0 if left < 25 else min(self.cfg.poll_s, left - 20)

    @staticmethod
    def next_open(now):
        for k in range(12):
            x = S.session(S.ny_day(now + k * 86400))
            if x and x[0] > now:
                return x[0]
        return now + 3600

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
            await self._sleep((300 if ok is False else ok if isinstance(ok, float) else s) - (time.time() - t))

    async def run(self, seconds=None):
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop.set)
        if seconds:
            loop.call_later(seconds, self.stop.set)
        c = self.cfg
        async with httpx.AsyncClient(headers={"User-Agent": UA}, limits=httpx.Limits(max_connections=6, max_keepalive_connections=4), follow_redirects=True) as client:
            async def save():
                self.save()
            ts = [asyncio.create_task(self.every(*x)) for x in (("list", c.list_s, lambda: self.listing(client)), ("poll", c.poll_s, lambda: self.poll(client)), ("slow", c.slow_s, lambda: self.slow(client)), ("save", 60, save))]
            await self.stop.wait()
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
    asyncio.run(Bot(S.load_cfg(a.config)).run(a.seconds))


if __name__ == "__main__":
    main()
