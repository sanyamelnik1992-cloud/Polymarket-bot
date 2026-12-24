"""Paper logger of the almost decided college basketball games (pmbot/hoops.py, reports/168): NO orders, no keys, public data only.

    python scripts/run_hoops.py config/hoops.toml [--seconds N]

Sources: Gamma (the games of the day and their results), ESPN's public scoreboard (score, clock, its own live chance), the exchange's public
order book socket and its public score socket (recorded next to ESPN's score, not traded on).

Files (out_dir): state.json (games and positions), games/<UTC date>.jsonl (books, scores, orders of every watched game; packed when the day is over,
see Bot.pack), summary.txt / .json / positions.csv, status.json (the /status note). Rows of the games file: g = slug, k = "b" book of the first outcome (bids, asks,
five levels), "s" score state, "x" the exchange's score message, "t" a public trade, "o" a virtual order, "f" its result, "r" what was offered 0-300 s
after an order, "m" the ESPN game found, "e" the result.
"""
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
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import websockets

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from pmbot import hoops as H                                   # noqa: E402
from pmbot.config import GAMMA, WS_CLOB_MARKET                 # noqa: E402

log = logging.getLogger("hoops")
ESPN = "https://site.api.espn.com/apis/site/v2/sports"
WS_SPORTS = "wss://sports-api.polymarket.com/ws"
NY = ZoneInfo("America/New_York")
RACE_S = (0.0, 0.3, 1.0, 2.0, 5.0, 15.0, 60.0, 300.0)          # what is left of an offer this long after we saw it; the last one marks the position
CHUNK = 200                                                    # tokens a book connection


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Live:
    """What we know of one running game (rebuilt after a restart; positions and the price before the tip-off are in the state file)."""

    def __init__(self):
        self.books = [{"b": {}, "a": {}}, {"b": {}, "a": {}}]
        self.rx = 0.0                # last message of its book
        self.espn = None             # (espn id, which of our outcomes plays at home)
        self.st = None               # last score state: dict of hoops.espn_games
        self.st_t = 0.0              # when ESPN last answered with this game in it
        self.key = None
        self.changes = 0
        self.changed_t = 0.0
        self.final_t = None
        self.eaten = [{}, {}]
        self.last_order = 0.0
        self.busy = False
        self.last_row = None
        self.last_row_t = 0.0
        self.x = None


class Bot:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lg = {x.name: x for x in cfg.leagues}
        self.model = H.Model(cfg.model)
        self.dir = cfg.out_dir
        os.makedirs(os.path.join(self.dir, "games"), exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        try:
            st = json.load(open(self.path))
        except (OSError, ValueError):
            st = {}
        self.games = st.get("games", {})
        self.pos = st.get("pos", {})
        self.live = {}
        self.tok = {}
        self.stop = asyncio.Event()
        self.dirty = True
        self.saved = 0.0
        self.f = None
        self.f_day = None
        self.f_flush = 0.0
        self.to_pack = True
        self.resub = asyncio.Event()
        self.n = {"espn_ok": 0, "espn_err": 0, "ws_msgs": 0, "x_msgs": 0, "unmatched": 0}
        self.board_t = {}

    # ------------------------------------------------------------------------------------------------------------------ the journal
    def row(self, slug, k, **kw):
        """One line of the games file of this UTC day: plain text while the day runs, gzipped when it is over (a cut gzip member hides all after it)."""
        now = time.time()
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if day != self.f_day:
            if self.f:
                self.f.close()
            self.f = open(os.path.join(self.dir, "games", day + ".jsonl"), "a")
            self.f_day = day
            self.to_pack = True
        self.f.write(json.dumps({"t": round(now, 3), "g": slug, "k": k, **kw}, separators=(",", ":")) + "\n")
        if now - self.f_flush > 30:
            self.f_flush = now
            self.f.flush()

    def pack(self):
        """Gzip the files of the days that are over (in a thread: a full day is ~100 MB of text): <date>.jsonl.gz with everything, which stays on the
        server, and <date>.pub.jsonl.gz without ESPN's score rows for the public report branch (the exchange's books and trades, our paper orders)."""
        d = os.path.join(self.dir, "games")
        today = time.strftime("%Y-%m-%d", time.gmtime())
        for f in sorted(os.listdir(d)):
            if not f.endswith(".jsonl") or f[:10] >= today or f[:-6] == self.f_day:
                continue
            src, outs = os.path.join(d, f), [os.path.join(d, f + ".gz"), os.path.join(d, f[:-6] + ".pub.jsonl.gz")]
            with open(src, "rb") as i, gzip.open(outs[0] + ".tmp", "wb", compresslevel=6) as full, gzip.open(outs[1] + ".tmp", "wb", compresslevel=6) as pub:
                for x in i:
                    full.write(x)
                    if b'"k":"s"' not in x:
                        pub.write(x)
            for dst in outs:
                if os.path.exists(dst):                       # the day was packed before (a restart around midnight): keep both parts
                    with open(dst, "ab") as o, open(dst + ".tmp", "rb") as i:
                        shutil.copyfileobj(i, o, 1 << 20)
                    os.remove(dst + ".tmp")
                else:
                    os.replace(dst + ".tmp", dst)
            os.remove(src)

    def save(self):
        tmp = self.path + ".tmp"
        json.dump({"games": self.games, "pos": self.pos}, open(tmp, "w"))
        os.replace(tmp, self.path)
        now = time.time()
        s = H.summarize(self.pos, self.cfg, now, sum(1 for L in self.live.values() if L.st and L.st["st"] == "in"))
        s["n"] = self.n
        for name, body in (("summary.txt", H.text(s, self.cfg)), ("summary.json", json.dumps(s, indent=1))):
            with open(os.path.join(self.dir, name + ".tmp"), "w") as f:
                f.write(body)
            os.replace(os.path.join(self.dir, name + ".tmp"), os.path.join(self.dir, name))
        cols = ("slug", "lg", "day", "t", "phase", "side", "team", "n", "cost", "chance", "lead", "left", "strength", "vol", "orders", "filled", "mark", "pay", "closed_t")
        with open(os.path.join(self.dir, "positions.csv.tmp"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for p in sorted((p for p in self.pos.values() if p.get("n")), key=lambda p: p["t"]):
                w.writerow([p.get(c) for c in cols])
        os.replace(os.path.join(self.dir, "positions.csv.tmp"), os.path.join(self.dir, "positions.csv"))
        a = s.get("all")
        note = f"матчей с покупкой {s['games'] + s['open']}, идёт {s['live']}" + (f"; итог {a['pnl']:+.2f}$, проиграно {a['lost']} из {a['games']}" if a else "")
        json.dump({"t": round(now), "note": note, "err": self.n["espn_err"]}, open(os.path.join(self.dir, "status.json"), "w"), ensure_ascii=False)
        self.dirty = False

    # ------------------------------------------------------------------------------------------------------------------ Gamma
    async def discover(self, client):
        now, new = time.time(), 0
        for lg in self.cfg.leagues:
            off = 0
            while off < 1000:
                try:
                    r = await client.get(f"{GAMMA}/events", params={"series_id": lg.series, "closed": "false", "limit": 50, "offset": off, "order": "startTime", "ascending": "true",
                                                                     "start_time_min": iso(now - 5 * 3600), "start_time_max": iso(now + self.cfg.horizon_h * 3600)}, timeout=30)
                    evs = r.json() if r.status_code == 200 else []
                except (httpx.HTTPError, ValueError) as e:
                    log.warning("gamma %s: %s", lg.name, type(e).__name__)
                    evs = []
                for e in evs if isinstance(evs, list) else ():
                    g = H.game_of(e, lg)
                    if not g:
                        continue
                    old = self.games.get(g["slug"])
                    if old is None:
                        self.games[g["slug"]] = g
                        new += 1
                    else:
                        old.update(vol=g["vol"], start=g["start"])
                if not isinstance(evs, list) or len(evs) < 50:
                    break
                off += 50
        for s in [s for s, g in self.games.items() if g["start"] < now - self.cfg.keep_days * 86400 and not (self.pos.get(s, {}).get("n") and self.pos[s].get("pay") is None)]:
            self.games.pop(s, None)
            self.live.pop(s, None)
        if new:
            log.info("%d new games, %d watched", new, len(self.games))
            self.dirty = True

    async def settle(self, client):
        for slug, p in list(self.pos.items()):
            if not p.get("n") or p.get("pay") is not None or time.time() < self.games.get(slug, {}).get("start", 0) + 3600:
                continue
            try:
                r = await client.get(f"{GAMMA}/events", params={"slug": slug}, timeout=30)
                ev = r.json()[0] if r.status_code == 200 and r.json() else None
            except (httpx.HTTPError, ValueError, KeyError):
                continue
            for m in (ev or {}).get("markets") or ():
                if m.get("conditionId") != p["cid"] or not m.get("closed"):
                    continue
                pay = H.payout(H._list(m.get("outcomePrices")), p["side"])
                if pay is None:
                    continue
                p.update(pay=pay, closed_t=H.parse_t(m.get("closedTime")), score=(ev or {}).get("score"))
                self.row(slug, "e", pay=pay, pnl=round(p["n"] * pay - p["cost"], 3), score=p["score"])
                log.info("%s: %s, %+.2f$ on %d shares", slug, "won" if pay == 1 else "LOST" if pay == 0 else "split", p["n"] * pay - p["cost"], p["n"])
                self.dirty = True
            await asyncio.sleep(0.2)

    async def gamma_loop(self, client):
        next_d = next_s = 0.0
        while not self.stop.is_set():
            now = time.time()
            if now >= next_d:
                next_d = now + self.cfg.discover_every_s
                await self.discover(client)
                self.watch()
            if now >= next_s:
                next_s = now + self.cfg.settle_every_s
                await self.settle(client)
            self.watch()
            for s in list(self.live):
                self.book_row(s, self.live[s])                    # the last change of a book that went quiet
            if self.to_pack:
                self.to_pack = False
                await asyncio.to_thread(self.pack)
            if self.dirty or now - self.saved > 300:
                self.saved = now
                self.save()
            await self._sleep(20)

    async def _sleep(self, s):
        try:
            await asyncio.wait_for(self.stop.wait(), s)
        except asyncio.TimeoutError:
            pass

    def watch(self):
        """The games whose books we want now: from before_s before the tip-off to final_s after the end (6 h at most)."""
        now, ch = time.time(), False
        for s, g in self.games.items():
            L = self.live.get(s)
            on = g["start"] - self.cfg.before_s <= now <= g["start"] + 6 * 3600 and not (L and L.final_t and now - L.final_t > self.cfg.final_s)
            if on and L is None:
                self.live[s] = Live()
                for i, t in enumerate(g["toks"]):
                    self.tok[t] = (s, i)
                ch = True
            elif not on and L is not None:
                self.live.pop(s)
                for t in g["toks"]:
                    self.tok.pop(t, None)
                ch = True
        if ch:
            log.info("watching %d games", len(self.live))
            self.resub.set()

    # ------------------------------------------------------------------------------------------------------------------ ESPN
    async def espn_loop(self, client, lg):
        while not self.stop.is_set():
            mine = [s for s in self.live if self.games[s]["lg"] == lg.name]
            days = {datetime.fromtimestamp(self.games[s]["start"], NY).strftime("%Y%m%d") for s in mine}     # ESPN files a game under its New York date
            hot = any(self.live[s].st and self.live[s].st["st"] == "in" for s in mine) or any(self.games[s]["start"] - 120 < time.time() < self.games[s]["start"] + 1800 for s in mine)
            t0 = time.time()
            board = []
            for d in sorted(days):
                try:
                    r = await client.get(f"{ESPN}/{lg.espn}/scoreboard", params={"dates": d, "limit": 400, **({"groups": lg.groups} if lg.groups else {})}, timeout=20)
                    if r.status_code != 200:
                        raise ValueError(f"HTTP {r.status_code}")
                    board += H.espn_games(r.json())
                    self.n["espn_ok"] += 1
                except (httpx.HTTPError, ValueError) as e:
                    self.n["espn_err"] += 1
                    log.warning("espn %s %s: %s", lg.name, d, str(e)[:80] or type(e).__name__)
                    board = None
                    break
            if board:
                by = {e["id"]: e for e in board}
                now = time.time()
                for s in mine:
                    L = self.live.get(s)
                    if L is None or s not in self.games:
                        continue
                    if L.espn is None:
                        m = H.match(self.games[s], board)
                        if m is None:
                            if not self.games[s].get("nomatch"):
                                self.games[s]["nomatch"] = True
                                self.n["unmatched"] += 1
                                self.row(s, "m", found=None, outs=self.games[s]["outs"])
                            continue
                        L.espn = (m[0]["id"], m[1])
                        self.games[s]["nomatch"] = False
                        self.row(s, "m", found=m[0]["id"], home=m[1], names=sorted(m[0]["names"]["home"])[:2] + sorted(m[0]["names"]["away"])[:2])
                    e = by.get(L.espn[0])
                    if e is not None:
                        self.on_score(s, L, e, now)
            await self._sleep(max(0.5, (self.cfg.espn_every_s if hot else 60) - (time.time() - t0)))

    def on_score(self, s, L, e, now):
        L.st, L.st_t = e, now
        key = (e["st"], e["per"], e["clock"], e["home"], e["away"], e["done"])
        if key != L.key:
            L.key = key
            L.changes += 1
            L.changed_t = now
            self.row(s, "s", st=e["st"], per=e["per"], clock=e["clock"], home=e["home"], away=e["away"], p=e["p"], brk=e["name"])
        if e["done"] and L.final_t is None:
            L.final_t = now
        self.decide(s, L)

    # ------------------------------------------------------------------------------------------------------------------ the exchange's score socket (recorded)
    async def sports_loop(self):
        while not self.stop.is_set():
            try:
                async with websockets.connect(WS_SPORTS, open_timeout=15, ping_interval=None, compression=None, user_agent_header=H.UA) as ws:
                    while not self.stop.is_set():
                        try:
                            m = await asyncio.wait_for(ws.recv(), 60)
                        except asyncio.TimeoutError:
                            break
                        if m == "ping":
                            await ws.send("pong")
                            continue
                        j = json.loads(m)
                        L = self.live.get(j.get("slug"))
                        if L is None:
                            continue
                        self.n["x_msgs"] += 1
                        v = {k: j.get(k) for k in ("score", "period", "elapsed", "live", "ended", "status", "last_update", "turn") if j.get(k) not in (None, "")}
                        if v != L.x:
                            L.x = v
                            self.row(j["slug"], "x", **v)
            except Exception as e:  # noqa: BLE001
                log.warning("score socket: %s %s", type(e).__name__, str(e)[:80])
            await self._sleep(5)

    # ------------------------------------------------------------------------------------------------------------------ books
    async def books_loop(self):
        while not self.stop.is_set():
            self.resub.clear()
            toks = sorted(self.tok)
            if not toks:
                try:
                    await asyncio.wait_for(self.resub.wait(), 30)
                except asyncio.TimeoutError:
                    pass
                continue
            parts = [toks[i:i + CHUNK] for i in range(0, len(toks), CHUNK)]
            tasks = [asyncio.create_task(self.one_book(p)) for p in parts]
            await self.resub.wait()                               # the set of games changed: new connections (a full book comes with each)
            await asyncio.sleep(1)
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def one_book(self, toks):
        while not self.stop.is_set():
            ping = None
            try:
                async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2 ** 24, ping_interval=None, max_queue=None, compression=None) as ws:
                    await ws.send(json.dumps({"assets_ids": toks, "type": "market"}))
                    ping = asyncio.create_task(self._ping(ws))
                    while not self.stop.is_set():
                        m = await asyncio.wait_for(ws.recv(), 30)
                        if m == "PONG":
                            continue
                        self.n["ws_msgs"] += 1
                        d = json.loads(m)
                        for ev in d if isinstance(d, list) else [d]:
                            self.on_book(ev)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.warning("books: %s %s", type(e).__name__, str(e)[:80])
            finally:
                if ping:
                    ping.cancel()
                for t in toks:                                    # a book we no longer hear is no book
                    v = self.tok.get(t)
                    L = self.live.get(v[0]) if v else None
                    if L:
                        L.books[v[1]] = {"b": {}, "a": {}}
            await self._sleep(2)

    @staticmethod
    async def _ping(ws):
        while True:
            await asyncio.sleep(10)
            await ws.send("PING")

    def on_book(self, ev):
        k, touched = ev.get("event_type"), set()
        if k == "book":
            v = self.tok.get(ev.get("asset_id"))
            L = self.live.get(v[0]) if v else None
            if L:
                L.books[v[1]] = {"b": {float(x["price"]): float(x["size"]) for x in ev.get("bids") or () if float(x["size"]) > 0},
                                 "a": {float(x["price"]): float(x["size"]) for x in ev.get("asks") or () if float(x["size"]) > 0}}
                touched.add(v[0])
        elif k == "price_change":
            for c in ev.get("price_changes") or ():
                v = self.tok.get(c.get("asset_id"))
                L = self.live.get(v[0]) if v else None
                if not L:
                    continue
                side = L.books[v[1]]["b" if c["side"] == "BUY" else "a"]
                p, s = float(c["price"]), float(c["size"])
                if s <= 0:
                    side.pop(p, None)
                else:
                    side[p] = s
                touched.add(v[0])
        elif k == "last_trade_price":
            v = self.tok.get(ev.get("asset_id"))
            if v and v[0] in self.live:
                self.row(v[0], "t", o=v[1], sd=ev.get("side"), p=float(ev["price"]), s=float(ev["size"]), ts=int(ev.get("timestamp") or 0))
        for s in touched:
            L = self.live[s]
            L.rx = time.time()
            self.pre_price(s, L)
            self.book_row(s, L)
            self.decide(s, L)

    def book_row(self, s, L):
        now = time.time()
        b = L.books[0]
        v = [sorted(((p, round(z, 2)) for p, z in b["b"].items()), reverse=True)[:5], sorted((p, round(z, 2)) for p, z in b["a"].items())[:5]]
        if v != L.last_row and now - L.last_row_t >= 1.0:
            L.last_row, L.last_row_t = v, now
            self.row(s, "b", b=v[0], a=v[1])

    def pre_price(self, s, L):
        """The middle of the first outcome's book before the tip-off, from a book at most pre_spread wide: the strength of the sides."""
        g = self.games[s]
        if (L.st and L.st["st"] != "pre") or time.time() > g["start"] + (0 if L.st is None else 1800):
            return
        b = L.books[0]
        if b["b"] and b["a"]:
            x, y = max(b["b"]), min(b["a"])
            if 0 < y - x <= self.cfg.pre_spread:
                g["p0"] = round((x + y) / 2, 4)

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def chance(self, s, L):
        """(side, chance, extra) of the side the score favours now, or (None, 0, why)."""
        g, e, c, now = self.games[s], L.st, self.cfg, time.time()
        if e is None or L.espn is None or now - L.st_t > c.fetch_age_s:
            return None, 0.0, "no score"
        lead_h = e["home"] - e["away"]
        if lead_h == 0:
            return None, 0.0, "tie"
        home = L.espn[1]
        side = home if lead_h > 0 else 1 - home
        x = {"lead": abs(lead_h), "phase": "play"}
        if e["done"] or e["st"] == "post":
            if not e["done"] or L.final_t is None or now - L.final_t > c.final_s:
                return None, 0.0, "over"
            return side, c.final_chance, {**x, "left": 0, "phase": "final", "strength": None}
        if e["st"] != "in" or e["per"] < 1:
            return None, 0.0, "not started"
        if L.changes < c.min_changes:
            return None, 0.0, "few updates"
        brk = "HALFTIME" in e["name"] or "END_PERIOD" in e["name"]
        if now - L.changed_t > (1800 if brk else c.stale_s):
            return None, 0.0, "stale"
        left = H.seconds_left(self.lg[g["lg"]], e["per"], e["clock"])
        p0 = g.get("p0")
        if p0 is None:
            sh = -math.copysign(c.weak_s, lead_h)
        else:
            sh = H.probit(min(0.997, max(0.003, p0 if home == 0 else 1 - p0)))
        ph = self.model.home(lead_h, left, sh)
        own = ph if lead_h > 0 else 1 - ph
        ch = own
        if e["p"] is not None:
            pe = e["p"] if lead_h > 0 else 1 - e["p"]
            x["espn"] = round(pe, 4)
            if c.espn_agree:
                ch = min(own, pe)
        return side, ch, {**x, "left": round(left), "own": round(own, 5), "strength": round(sh if lead_h > 0 else -sh, 3)}

    def decide(self, s, L):
        if L.busy or time.time() - L.last_order < self.cfg.retry_s:
            return
        side, ch, x = self.chance(s, L)
        if side is None:
            return
        g = self.games[s]
        band = H.allowed(ch, self.cfg.rules, g["fee"])
        asks = L.books[side]["a"]
        if band is None or not asks or not L.books[side]["b"] and min(asks) < 0.5:
            return
        best = min(asks)
        if not band[0] - 1e-9 <= best <= band[1] + 1e-9:
            return
        p = self.pos.get(s) or {}
        if p.get("side") is not None and p["side"] != side and p.get("n"):
            return                                               # one side a game
        want = self.cfg.shares - (p.get("n") or 0)
        open_usd = sum(q["cost"] for q in self.pos.values() if q.get("n") and q.get("pay") is None)
        want = min(want, math.floor((self.cfg.max_open_usd - open_usd) / band[1]))
        if want < 1:
            return
        got = H.take(asks, band[1], want, dict(L.eaten[side]))    # (a copy: only to see whether there is anything new to buy)
        if sum(n * q for q, n in got) < self.cfg.min_usd:
            return
        seen = sum(z for q, z in asks.items() if q <= band[1] + 1e-9)
        L.busy = True
        asyncio.create_task(self.order(s, L, side, ch, x, band[1], best, seen, want))

    async def order(self, s, L, side, ch, x, limit, best, seen, want):
        """A virtual FAK order: what is in the book exec_ms later, at our limit or better. Then the race record: [seconds, bid, ask, shares at our
        limit] of our side, and the middle of the book at the end of it as the mark of the position."""
        t0, g = time.time(), self.games[s]
        race, got = [], 0
        try:
            p = self.pos.setdefault(s, {"slug": s, "lg": g["lg"], "cid": g["cid"], "day": time.strftime("%Y-%m-%d", time.gmtime(g["start"])), "n": 0, "cost": 0.0, "orders": 0, "filled": 0})
            p["orders"] += 1
            first = p["orders"] == 1
            self.row(s, "o", o=side, ch=round(ch, 5), lim=limit, ask=best, seen=round(seen, 1), want=want, held=p["n"], vol=g["vol"], **x)
            steps = sorted([(q, 0) for q in (RACE_S if first else RACE_S[:6])] + [(self.cfg.exec_ms / 1000, 1)])
            for q, act in steps:
                w = t0 + q - time.time()
                if w > 0:
                    await asyncio.sleep(w)
                if s not in self.live:
                    break
                b, asks = L.books[side]["b"], L.books[side]["a"]
                if act:
                    got = self.fill(s, L, side, ch, x, limit, asks, want, t0, p)
                    L.last_order = time.time()
                    L.busy = False
                else:
                    race.append([q, max(b) if b else None, min(asks) if asks else None, round(sum(z for r, z in asks.items() if r <= limit + 1e-9), 1)])
                    if q == RACE_S[-1] and p["n"] and (b or asks):
                        p["mark"] = round(((max(b) if b else 0.0) + (min(asks) if asks else 1.0)) / 2, 4)
                        self.dirty = True
        finally:
            L.busy = False
            self.row(s, "r", o=side, lim=limit, n=got, race=race)

    def fill(self, s, L, side, ch, x, limit, asks, want, t0, p):
        fee = self.games[s]["fee"]
        got = H.take(asks, limit, want, L.eaten[side])
        n = sum(k for _, k in got)
        if n and sum(k * q for q, k in got) < self.cfg.min_usd:
            n, got = 0, []
        c = H.cost_of(got, fee)
        self.row(s, "f", o=side, n=n, cost=round(c, 4), px=got, ms=round(1000 * (time.time() - t0)))
        if not n:
            return 0
        if not p["n"]:
            p.update(t=round(t0, 1), side=side, team=self.games[s]["outs"][side], chance=round(ch, 5), phase=x["phase"], lead=x["lead"], left=x["left"], strength=x.get("strength"),
                     vol=self.games[s]["vol"])
        p["n"] += n
        p["cost"] = round(p["cost"] + c, 5)
        p["filled"] += 1
        self.dirty = True
        log.info("%s: %d x %s at %.3f (chance %.4f, lead %g, %s s left)", s, n, self.games[s]["outs"][side], c / n, ch, x["lead"], x["left"])
        return n

    # ------------------------------------------------------------------------------------------------------------------
    async def keep(self, name, make):
        """Run a loop; one that fails is logged, counted and started again."""
        while not self.stop.is_set():
            try:
                await make()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                self.n["crashed"] = self.n.get("crashed", 0) + 1
                log.exception("loop %s failed", name)
                await self._sleep(5)

    async def run(self, seconds=None):
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop.set)
        if seconds:
            loop.call_later(seconds, self.stop.set)
        lim = httpx.Limits(max_connections=8, max_keepalive_connections=4)
        async with httpx.AsyncClient(headers={"User-Agent": H.UA}, limits=lim, follow_redirects=True) as client:
            await self.discover(client)
            self.watch()
            loops = [("gamma", lambda: self.gamma_loop(client)), ("books", self.books_loop), ("scores", self.sports_loop)]
            loops += [("espn " + lg.name, lambda lg=lg: self.espn_loop(client, lg)) for lg in self.cfg.leagues]
            ts = [asyncio.create_task(self.keep(n, f)) for n, f in loops]
            await self.stop.wait()
            self.resub.set()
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
    asyncio.run(Bot(H.load_cfg(a.config)).run(a.seconds))


if __name__ == "__main__":
    main()
