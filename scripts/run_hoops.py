"""Paper logger of the almost decided college basketball games (pmbot/hoops.py, reports/173): NO orders, no keys, public data only.

    python scripts/run_hoops.py config/hoops.toml [--seconds N]

Sources: Gamma (the games of the day and their results), ESPN's public scoreboard (score, clock, its own live chance), the exchange's public
order book socket and its public score socket (recorded next to ESPN's score, not traded on).

Files (out_dir): state.json (games and positions), buys.jsonl (every virtual order the moment it leaves: read by the version with money when there is one, reports/190), games/<UTC date>.jsonl (books, scores, orders of every watched game; packed when the day is over,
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
from pmbot.buys import note_buy                                # noqa: E402
from pmbot.config import GAMMA, WS_CLOB_MARKET                 # noqa: E402

log = logging.getLogger("hoops")
ESPN = "https://site.api.espn.com/apis/site/v2/sports"
WS_SPORTS = "wss://sports-api.polymarket.com/ws"
NY = ZoneInfo("America/New_York")
RACE_S = (0.0, 0.3, 1.0, 2.0, 5.0, 15.0, 60.0, 300.0)          # what is left of an offer this long after we saw it; the last one marks the position
CHUNK = 200                                                    # tokens a message to the exchange (24 Dec: 600 in one are answered, 800 get no books and no error)
PUB = tuple(f'"k":"{k}"'.encode() for k in ("o", "f", "r", "e", "m", "l"))


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Leg:
    """One market of a game: its moneyline ("game"), a spread or a total, with the books of both outcomes."""

    def __init__(self, slug, m, kind="game"):
        self.slug, self.kind, self.cid, self.toks, self.outs, self.fee, self.vol = slug, kind, m["cid"], m["toks"], m["outs"], m["fee"], m["vol"]
        self.m, self.line = m, m.get("line")
        self.key = slug if kind == "game" else f"{slug}|{kind}"       # of its position: one bet a game and kind
        self.tag = {} if kind == "game" else {"c": m["cid"][:12]}     # in the rows of the journal
        self.books = [{"b": {}, "a": {}}, {"b": {}, "a": {}}]
        self.eaten = [{}, {}]
        self.last_order = 0.0
        self.last_row = None
        self.last_row_t = 0.0
        self.p = None                # a line: (lowest, highest) chance of its outcome 0 in the present state of the game
        self.hot = None              # a line: the outcome whose book we listen to
        self.noted = False
        self.rules = None            # rules of its own instead of those of the config (scripts/run_dota.py)


class Live:
    """What we know of a game while it is watched."""

    def __init__(self, ml):
        self.ml = ml                 # its moneyline
        self.legs = {}               # its spreads and totals: {condition id: Leg}
        self.busy = set()            # positions with a virtual order on its way
        self.rx = 0.0                # last message of a book
        self.espn = None             # (espn id, which of our outcomes plays at home)
        self.st = None               # last score state: dict of hoops.espn_games
        self.st_t = 0.0              # when ESPN last answered with this game in it
        self.key = None
        self.changes = 0
        self.changed_t = 0.0
        self.final_t = None
        self.x = None


class Bot:
    """The logger; scripts/run_soccer.py runs the same machine with another sport (its own M, scores, chances and rule)."""
    M = H                                                         # where summarize() and text() of this sport live
    COLS = ("slug", "lg", "kind", "line", "day", "t", "phase", "side", "team", "n", "cost", "chance", "lead", "left", "strength", "vol", "orders", "filled", "mark", "pay", "closed_t")
    SETTLE_S = 3600                                               # no result is asked for earlier after the start of a game

    def __init__(self, cfg):
        self.cfg = cfg
        self.load_models()
        self.dir = cfg.out_dir
        os.makedirs(os.path.join(self.dir, "games"), exist_ok=True)
        self.path = os.path.join(self.dir, "state.json")
        try:
            st = json.load(open(self.path))
        except (OSError, ValueError):
            st = {}
        self.games = st.get("games", {})
        self.pos = st.get("pos", {})
        self.old = st                                             # (whatever else this sport keeps there)
        self.live = {}
        self.lines = {}                                           # slug -> its spreads and totals (not kept on disk: Gamma has them)
        self.tok = {}                                             # token of a moneyline -> (Leg, outcome)
        self.ltok = {}                                            # ... of a hot line
        self.lchange = asyncio.Event()
        self.stop = asyncio.Event()
        self.dirty = True
        self.saved = 0.0
        self.f = None
        self.f_day = None
        self.f_flush = 0.0
        self.to_pack = True
        self.resub = asyncio.Event()
        self.tasks = set()                                        # the virtual orders on their way
        self.n = {"espn_ok": 0, "espn_err": 0, "ws_msgs": 0, "x_msgs": 0, "unmatched": 0}

    def load_models(self):
        cfg = self.cfg
        self.lg = {x.name: x for x in cfg.leagues}
        self.model = H.Model(cfg.model)
        self.lines_on = any(x.lines for x in cfg.leagues)
        self.lmodel = H.LineModel(cfg.lines_model) if self.lines_on else None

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
        server, and <date>.pub.jsonl.gz with our paper orders, their results and the matching of the games only: that one goes to the public report branch."""
        d = os.path.join(self.dir, "games")
        today = time.strftime("%Y-%m-%d", time.gmtime())
        for f in sorted(os.listdir(d)):
            if not f.endswith(".jsonl") or f[:10] >= today or f[:-6] == self.f_day:
                continue
            src, outs = os.path.join(d, f), [os.path.join(d, f + ".gz"), os.path.join(d, f[:-6] + ".pub.jsonl.gz")]
            with open(src, "rb") as i, gzip.open(outs[0] + ".tmp", "wb", compresslevel=6) as full, gzip.open(outs[1] + ".tmp", "wb", compresslevel=6) as pub:
                for x in i:
                    full.write(x)
                    if any(k in x for k in PUB):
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
        json.dump({"games": self.games, "pos": self.pos, **self.more()}, open(tmp, "w"))
        os.replace(tmp, self.path)
        now = time.time()
        s = self.summary(now)
        s["n"] = self.n
        for name, body in (("summary.txt", self.M.text(s, self.cfg)), ("summary.json", json.dumps(s, indent=1))):
            with open(os.path.join(self.dir, name + ".tmp"), "w") as f:
                f.write(body)
            os.replace(os.path.join(self.dir, name + ".tmp"), os.path.join(self.dir, name))
        with open(os.path.join(self.dir, "positions.csv.tmp"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(self.COLS)
            for p in sorted((p for p in self.pos.values() if p.get("n")), key=lambda p: p["t"]):
                w.writerow([p.get(c) for c in self.COLS])
        os.replace(os.path.join(self.dir, "positions.csv.tmp"), os.path.join(self.dir, "positions.csv"))
        a = s.get("all")
        note = f"ставок {s['games'] + s['open']}, матчей идёт {s['live']}" + (f"; итог {a['pnl']:+.2f}$, проиграно {a['lost']} из {a['games']}" if a else "")
        json.dump({"t": round(now), "note": note, "err": self.n["espn_err"]}, open(os.path.join(self.dir, "status.json"), "w"), ensure_ascii=False)
        self.dirty = False

    def summary(self, now):
        return self.M.summarize(self.pos, self.cfg, now, sum(1 for L in self.live.values() if L.st and L.st["st"] == "in"))

    def more(self):
        """What else goes into the state file."""
        return {}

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
                    if lg.lines:
                        self.lines[g["slug"]] = H.lines_of(e, g)
                    old = self.games.get(g["slug"])
                    if old is None:
                        self.games[g["slug"]] = g
                        new += 1
                    else:
                        old.update(vol=g["vol"], start=g["start"], ids=g["ids"])
                if not isinstance(evs, list) or len(evs) < 50:
                    break
                off += 50
        self.tidy(now, new)

    def tidy(self, now, new):
        """Forget the games of the past days (but those with an open position)."""
        waits = {p["slug"] for p in self.pos.values() if p.get("n") and p.get("pay") is None}
        for s in [s for s, g in self.games.items() if g["start"] < now - self.cfg.keep_days * 86400 and s not in waits]:
            self.games.pop(s, None)
        for s in [s for s in self.lines if s not in self.games or self.games[s]["start"] < now - 12 * 3600]:
            self.lines.pop(s)
        if new:
            log.info("%d new games, %d watched", new, len(self.games))
            self.dirty = True

    async def settle(self, client):
        now, due = time.time(), {}
        for p in self.pos.values():
            if p.get("n") and p.get("pay") is None and now >= self.games.get(p["slug"], {}).get("start", 0) + self.SETTLE_S:
                due.setdefault(p["slug"], []).append(p)
        for slug, ps in due.items():
            try:
                r = await client.get(f"{GAMMA}/events", params={"slug": self.event_of(slug)}, timeout=30)
                ev = r.json()[0] if r.status_code == 200 and r.json() else None
            except (httpx.HTTPError, ValueError, KeyError):
                continue
            by = {m.get("conditionId"): m for m in (ev or {}).get("markets") or ()}
            for p in ps:
                m = by.get(p["cid"])
                pay = H.payout(H._list(m.get("outcomePrices")), p["side"]) if m and m.get("closed") else None
                if pay is None:
                    continue
                p.update(pay=pay, closed_t=H.parse_t(m.get("closedTime")), score=ev.get("score"))
                self.row(slug, "e", what=p.get("kind", "game"), pay=pay, pnl=round(p["n"] * pay - p["cost"], 3), score=p["score"])
                log.info("%s %s %s: %s, %+.2f$ on %d shares", slug, p.get("kind", "game"), p.get("line") or "", "won" if pay == 1 else "LOST" if pay == 0 else "split", p["n"] * pay - p["cost"], p["n"])
                self.dirty = True
            await asyncio.sleep(0.2)

    def event_of(self, slug):
        """The event of the exchange that holds the markets of a game."""
        return slug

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
            for L in list(self.live.values()):
                for leg in [*([L.ml] if L.ml else []), *(g for g in L.legs.values() if g.hot is not None)]:
                    self.book_row(leg)                            # the last change of a book that went quiet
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
                L = self.live[s] = Live(Leg(s, g))
                for i, t in enumerate(g["toks"]):
                    self.tok[t] = (L.ml, i)
                ch = True
            elif not on and L is not None:
                self.live.pop(s)
                for t in g["toks"]:
                    self.tok.pop(t, None)
                for leg in L.legs.values():
                    self.listen(leg, None)
                ch = True
            if on:
                for m in self.lines.get(s, ()):
                    if m["cid"] not in L.legs:
                        L.legs[m["cid"]] = Leg(s, m, m["kind"])
                    else:
                        L.legs[m["cid"]].vol = m["vol"]
        for s in [s for s in self.live if s not in self.games]:
            L = self.live.pop(s)
            for t in L.ml.toks:
                self.tok.pop(t, None)
            for leg in L.legs.values():
                self.listen(leg, None)
            ch = True
        if ch:
            log.info("watching %d games", len(self.live))
            self.resub.set()

    def listen(self, leg, side):
        """Which outcome's book of a line we want to hear (None = none of them)."""
        if side == leg.hot:
            return
        if leg.hot is not None:
            self.ltok.pop(leg.toks[leg.hot], None)
            leg.books[leg.hot] = {"b": {}, "a": {}}                # a book we no longer hear is no book
        leg.hot = side
        if side is not None:
            self.ltok[leg.toks[side]] = (leg, side)
            if not leg.noted:
                leg.noted = True
                self.row(leg.slug, "l", c=leg.cid[:12], what=leg.kind, line=leg.line, of=leg.outs[0], vol=leg.vol)
        self.lchange.set()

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
        self.decide(L.ml)
        if L.legs:
            self.aim(s, L)
            for leg in L.legs.values():
                if leg.hot is not None:
                    self.decide(leg)

    # ------------------------------------------------------------------------------------------------------------------ the exchange's score socket (recorded)
    def game_of(self, j):
        """Which of our games a message of the score socket is about."""
        if j.get("slug") in self.live:
            return j["slug"]
        ks = {f"{a}{j[k]}" for a, k in (("g", "gameId"), ("e", "id")) if j.get(k)}
        return next((s for s in self.live if ks.intersection(self.games.get(s, {}).get("ids", ()))), None)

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
                        s = self.game_of(j)
                        if s is None:
                            continue
                        L = self.live[s]
                        self.n["x_msgs"] += 1
                        v = {k: j.get(k) for k in ("score", "period", "elapsed", "live", "ended", "status", "last_update", "turn", "liveState", "finishedTimestamp") if j.get(k) not in (None, "")}
                        if v != L.x:
                            L.x = v
                            self.row(s, "x", **v)
                        self.on_line(s, L, j)
            except Exception as e:  # noqa: BLE001
                log.warning("score socket: %s %s", type(e).__name__, str(e)[:80])
            await self._sleep(5)

    def on_line(self, s, L, j):
        """A message of the exchange's score socket about a watched game, for a sport that lives on it."""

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

    async def one_book(self, toks=None):
        """One connection to the order books: the given tokens, or (None) the hot lines, which come and go while it stays open."""
        while not self.stop.is_set():
            have, helpers = set(self.ltok if toks is None else toks), []
            if not have:
                self.lchange.clear()
                try:
                    await asyncio.wait_for(self.lchange.wait(), 30)
                except asyncio.TimeoutError:
                    pass
                continue
            try:
                async with websockets.connect(WS_CLOB_MARKET, open_timeout=15, max_size=2 ** 24, ping_interval=None, max_queue=None, compression=None) as ws:
                    await self._ask(ws, sorted(have), None)
                    helpers.append(asyncio.create_task(self._ping(ws)))
                    if toks is None:
                        helpers.append(asyncio.create_task(self._follow(ws, have)))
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
                log.warning("books%s: %s %s", " of the lines" if toks is None else "", type(e).__name__, str(e)[:80])
            finally:
                for h in helpers:
                    h.cancel()
                for t in have:                                    # a book we no longer hear is no book
                    leg, i = self.leg_of(t)
                    if leg:
                        leg.books[i] = {"b": {}, "a": {}}
            await self._sleep(2)

    @staticmethod
    async def _ask(ws, toks, op):
        """(Un)subscribe in parts; op None = the first message of a connection, which has to come before any other."""
        for i in range(0, len(toks), CHUNK):
            await ws.send(json.dumps({"assets_ids": toks[i:i + CHUNK], **({"type": "market"} if op is None and i == 0 else {"operation": op or "subscribe"})}))

    @staticmethod
    async def _ping(ws):
        while True:
            await asyncio.sleep(10)
            await ws.send("PING")

    async def _follow(self, ws, have):
        """Tell the exchange which lines became hot and which cooled down (a token asked for again comes with a fresh full book: checked 24 Dec)."""
        while True:
            await self.lchange.wait()
            self.lchange.clear()
            want = set(self.ltok)
            for op, toks in (("subscribe", want - have), ("unsubscribe", have - want)):
                await self._ask(ws, sorted(toks), op)
            have.clear()
            have.update(want)
            await asyncio.sleep(0.2)

    def leg_of(self, token):
        return self.tok.get(token) or self.ltok.get(token) or (None, 0)

    def on_book(self, ev):
        k, touched = ev.get("event_type"), []
        if k == "book":
            leg, i = self.leg_of(ev.get("asset_id"))
            if leg:
                leg.books[i] = {"b": {float(x["price"]): float(x["size"]) for x in ev.get("bids") or () if float(x["size"]) > 0},
                                "a": {float(x["price"]): float(x["size"]) for x in ev.get("asks") or () if float(x["size"]) > 0}}
                touched.append(leg)
        elif k == "price_change":
            for c in ev.get("price_changes") or ():
                leg, i = self.leg_of(c.get("asset_id"))
                if not leg:
                    continue
                side = leg.books[i]["b" if c["side"] == "BUY" else "a"]
                p, z = float(c["price"]), float(c["size"])
                if z <= 0:
                    side.pop(p, None)
                else:
                    side[p] = z
                if leg not in touched:
                    touched.append(leg)
        elif k == "last_trade_price":
            leg, i = self.leg_of(ev.get("asset_id"))
            if leg:
                self.row(leg.slug, "t", **leg.tag, o=i, sd=ev.get("side"), p=float(ev["price"]), s=float(ev["size"]), ts=int(ev.get("timestamp") or 0))
        for leg in touched:
            L = self.live.get(leg.slug)
            if L is None:
                continue
            L.rx = time.time()
            if leg.kind == "game":
                self.pre_price(leg.slug, L)
            self.book_row(leg)
            self.decide(leg)

    def book_row(self, leg):
        """The first five levels of the first outcome's book, of a line the ones of the side we listen to; once a second at most."""
        now, i = time.time(), leg.hot or 0
        b = leg.books[i]
        v = [sorted(((p, round(z, 2)) for p, z in b["b"].items()), reverse=True)[:5], sorted((p, round(z, 2)) for p, z in b["a"].items())[:5]]
        if v != leg.last_row and now - leg.last_row_t >= 1.0:
            leg.last_row, leg.last_row_t = v, now
            self.row(leg.slug, "b", **leg.tag, **({"o": i} if leg.tag else {}), b=v[0], a=v[1])

    def pre_price(self, s, L):
        """The middle of the first outcome's book before the tip-off, from a book at most pre_spread wide: the strength of the sides."""
        g = self.games[s]
        if (L.st and L.st["st"] != "pre") or time.time() > g["start"] + (0 if L.st is None else 1800):
            return
        b = L.ml.books[0]
        if b["b"] and b["a"]:
            x, y = max(b["b"]), min(b["a"])
            if 0 < y - x <= self.cfg.pre_spread:
                g["p0"] = round((x + y) / 2, 4)

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def state(self, L):
        """May this score be used now: ("play" / "final", "") or (None, why)."""
        e, c, now = L.st, self.cfg, time.time()
        if e is None or L.espn is None or now - L.st_t > c.fetch_age_s:
            return None, "no score"
        if e["done"] or e["st"] == "post":
            return (None, "over") if not e["done"] or L.final_t is None or now - L.final_t > c.final_s else ("final", "")
        if e["st"] != "in" or e["per"] < 1:
            return None, "not started"
        if L.changes < c.min_changes:
            return None, "few updates"
        brk = "HALFTIME" in e["name"] or "END_PERIOD" in e["name"]
        if now - L.changed_t > (1800 if brk else c.stale_s):
            return None, "stale"
        return "play", ""

    def strength(self, s, L):
        """Probit of the home side's chance before the tip-off, None when there was no price."""
        p0 = self.games[s].get("p0")
        return None if p0 is None else H.probit(min(0.997, max(0.003, p0 if L.espn[1] == 0 else 1 - p0)))

    def chance(self, leg, L):
        """(side, chance, extra) of the outcome the score favours now, or (None, 0, why)."""
        s, e, c = leg.slug, L.st, self.cfg
        phase, why = self.state(L)
        if leg.kind != "game":
            if phase is None:
                return None, 0.0, why
            over = H.line_lead(leg.m, L.espn[1], e["home"], e["away"])
            if phase == "final":
                return (0 if over > 0 else 1), c.final_chance, {"lead": abs(over), "left": 0, "phase": "final", "strength": None}
            if leg.p is None:
                return None, 0.0, "no chance yet"
            lo, hi = leg.p
            side, ch = (0, lo) if lo >= 1 - hi else (1, 1 - hi)
            sh = self.strength(s, L)
            return side, ch, {"lead": over if side == 0 else -over, "left": round(H.seconds_left(self.lg[self.games[s]["lg"]], e["per"], e["clock"])), "phase": "play",
                              "strength": None if sh is None else round(sh, 3)}
        if why == "no score":
            return None, 0.0, why
        lead_h = e["home"] - e["away"]
        if lead_h == 0:
            return None, 0.0, "tie"
        if phase is None:
            return None, 0.0, why
        home = L.espn[1]
        side = home if lead_h > 0 else 1 - home
        x = {"lead": abs(lead_h), "phase": phase}
        if phase == "final":
            return side, c.final_chance, {**x, "left": 0, "strength": None}
        left = H.seconds_left(self.lg[self.games[s]["lg"]], e["per"], e["clock"])
        sh = self.strength(s, L)
        if sh is None:
            sh = -math.copysign(c.weak_s, lead_h)
        ph = self.model.home(lead_h, left, sh)
        own = ph if lead_h > 0 else 1 - ph
        ch = own
        if e["p"] is not None:
            pe = e["p"] if lead_h > 0 else 1 - e["p"]
            x["espn"] = round(pe, 4)
            if c.espn_agree:
                ch = min(own, pe)
        return side, ch, {**x, "left": round(left), "own": round(own, 5), "strength": round(sh if lead_h > 0 else -sh, 3)}

    def aim(self, s, L):
        """After a new score: the chances of the game's lines, and which of their books we want to hear (one side of a line, from `hot` on)."""
        c, e, lg = self.cfg, L.st, self.lg[self.games[s]["lg"]]
        phase, _ = self.state(L)
        if phase == "play":
            left, sh = H.seconds_left(lg, e["per"], e["clock"]), self.strength(s, L)
            ps = H.line_chances(self.lmodel, [g.m for g in L.legs.values()], L.espn[1], e["home"], e["away"], left, int(e["per"] > lg.periods),
                                (-c.weak_s, c.weak_s) if sh is None else (sh,), H.elapsed(lg, e["per"], left))
        for leg in L.legs.values():
            leg.p, side = None, None
            if phase == "play":
                leg.p = lo, hi = ps[leg.cid]
                side = 0 if lo >= c.hot else 1 if 1 - hi >= c.hot else None
                if side is None and leg.hot is not None and (lo if leg.hot == 0 else 1 - hi) >= c.hot - 0.02:
                    side = leg.hot                                # no coming and going around the limit
            elif phase == "final":
                side = 0 if H.line_lead(leg.m, L.espn[1], e["home"], e["away"]) > 0 else 1
            p = self.pos.get(leg.key) or {}
            if p.get("n") and p["cid"] == leg.cid:
                side = p["side"]                                  # what we hold is followed to the end
            self.listen(leg, side)

    def decide(self, leg):
        L, now = self.live.get(leg.slug), time.time()
        if L is None or leg.key in L.busy or now - leg.last_order < self.cfg.retry_s:
            return
        side, ch, x = self.chance(leg, L)
        if side is None:
            return
        band = H.allowed(ch, leg.rules or self.cfg.rules, leg.fee)
        bids, asks = leg.books[side]["b"], leg.books[side]["a"]
        if band is None or not asks or not bids and min(asks) < 0.5:
            return
        best = min(asks)
        if not band[0] - 1e-9 <= best <= band[1] + 1e-9 or not self.ready(leg, side, best, asks, band, now):
            return
        p = self.pos.get(leg.key) or {}
        if p.get("n") and (p["side"] != side or p["cid"] != leg.cid):
            return                                               # one bet a game and kind of market
        want = self.cfg.shares - (p.get("n") or 0)
        open_usd = sum(q["cost"] for q in self.pos.values() if q.get("n") and q.get("pay") is None)
        want = min(want, math.floor((self.cfg.max_open_usd - open_usd) / band[1]))
        if want < 1:
            return
        got = H.take(asks, band[1], want, dict(leg.eaten[side]))  # (a copy: only to see whether there is anything new to buy)
        if sum(n * q for q, n in got) < self.cfg.min_usd:
            return
        seen = sum(z for q, z in asks.items() if q <= band[1] + 1e-9)
        L.busy.add(leg.key)
        t = asyncio.create_task(self.order(leg, L, side, ch, x, band[1], best, seen, want))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    def ready(self, leg, side, best, asks, band, now):
        """A further condition of the sport on an offer that fits the rule."""
        return True

    async def order(self, leg, L, side, ch, x, limit, best, seen, want):
        """A virtual FAK order: what is in the book exec_ms later, at our limit or better. Then the race record: [seconds, bid, ask, shares at our
        limit] of our side, and the middle of the book at the end of it as the mark of the position."""
        t0, s = time.time(), leg.slug
        g = self.games[s]
        race, got = [], 0
        try:
            p = self.pos.setdefault(leg.key, {"slug": s, "lg": g["lg"], "kind": leg.kind, "cid": leg.cid, "day": time.strftime("%Y-%m-%d", time.gmtime(g["start"])), "n": 0, "cost": 0.0,
                                              "orders": 0, "filled": 0})
            p["orders"] += 1
            first = p["orders"] == 1
            self.row(s, "o", **leg.tag, o=side, ch=round(ch, 5), lim=limit, ask=best, seen=round(seen, 1), want=want, held=p["n"], vol=leg.vol, **x)
            note_buy(self.cfg.out_dir, t=round(t0, 3), id=f"{leg.cid[:14]}-{side}-{int(t0 * 1000)}", g=leg.kind, ev=s, cid=leg.cid, tok=leg.toks[side], s=side, out=leg.outs[side], q=leg.m.get("q") or s, ask=best,
                     cap=limit, rate=leg.fee, nr=bool(leg.m.get("nr")), tgt=None, end=0)
            steps = sorted([(q, 0) for q in (RACE_S if first else RACE_S[:6])] + [(self.cfg.exec_ms / 1000, 1)])
            for q, act in steps:
                w = t0 + q - time.time()
                if w > 0:
                    await asyncio.sleep(w)
                if s not in self.live:
                    break
                b, asks = leg.books[side]["b"], leg.books[side]["a"]
                if act:
                    got = self.fill(leg, side, ch, x, limit, asks, want, t0, p)
                    leg.last_order = time.time()
                    L.busy.discard(leg.key)
                else:
                    race.append([q, max(b) if b else None, min(asks) if asks else None, round(sum(z for r, z in asks.items() if r <= limit + 1e-9), 1)])
                    if q == RACE_S[-1] and p["n"] and p["cid"] == leg.cid and (b or asks):
                        p["mark"] = round(((max(b) if b else 0.0) + (min(asks) if asks else 1.0)) / 2, 4)
                        self.dirty = True
        finally:
            L.busy.discard(leg.key)
            self.row(s, "r", **leg.tag, o=side, lim=limit, n=got, race=race)

    def fill(self, leg, side, ch, x, limit, asks, want, t0, p):
        got = H.take(asks, limit, want, leg.eaten[side])
        n = sum(k for _, k in got)
        if n and sum(k * q for q, k in got) < self.cfg.min_usd:
            n, got = 0, []
        c = H.cost_of(got, leg.fee)
        self.row(leg.slug, "f", **leg.tag, o=side, n=n, cost=round(c, 4), px=got, ms=round(1000 * (time.time() - t0)))
        if not n:
            return 0
        if not p["n"]:
            line = None if leg.line is None else -leg.line if leg.kind == "spread" and side == 1 else leg.line      # as our side sees it
            p.update(cid=leg.cid, t=round(t0, 1), side=side, team=leg.outs[side], line=line, chance=round(ch, 5), vol=leg.vol, **self.facts(x))
        p["n"] += n
        p["cost"] = round(p["cost"] + c, 5)
        p["filled"] += 1
        self.dirty = True
        log.info("%s: %d x %s %s at %.3f (chance %.4f, %s)", leg.slug, n, leg.outs[side], "" if p.get("line") is None else p["line"], c / n, ch,
                 ", ".join(f"{k} {v}" for k, v in x.items() if v is not None))
        return n

    @staticmethod
    def facts(x):
        """The state of the game a position keeps (the columns of positions.csv)."""
        return {"phase": x["phase"], "lead": x["lead"], "left": x["left"], "strength": x.get("strength")}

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

    def loops(self, client):
        out = [("gamma", lambda: self.gamma_loop(client)), ("books", self.books_loop), ("scores", self.sports_loop)] + ([("lines", self.one_book)] if self.lines_on else [])
        return out + [("espn " + lg.name, lambda lg=lg: self.espn_loop(client, lg)) for lg in self.cfg.leagues if lg.espn]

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
            ts = [asyncio.create_task(self.keep(n, f)) for n, f in self.loops(client)]
            await self.stop.wait()
            self.resub.set()
            ts += self.tasks                                      # (an order on its way ends here: its record is written before the file is closed)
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
