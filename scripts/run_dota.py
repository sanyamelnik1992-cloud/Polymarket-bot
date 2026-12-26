"""Paper logger of the almost decided Dota 2 games (pmbot/dota.py, reports/187): NO orders, no keys, public data only.

    python scripts/run_dota.py config/dota.toml [--seconds N]

The machine is the one of the college basketball logger (scripts/run_hoops.py): journal, order books, virtual orders, results. Here: the series and
their markets from Gamma, the running game from OpenDota's public list of live league games (once a minute), the score of the series from the
exchange's own line of scores, the price right before every game from the order books, and two rules side by side, each with positions of its own.

Files (out_dir): the ones of run_hoops; the games file has two more kinds of rows: "s" = the running game as OpenDota shows it (m = its number there,
n = which game of the series, gt = seconds played, lead, kl = kills, all of the radiant side; x = our outcome on that side; q = the chance of our
first outcome, raw = the same with the lead as it is), "y" = the score of the series changed. state.json also holds how many series were seen.
"""
import argparse
import asyncio
import logging
import os
import sys
import time
from collections import deque

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import run_hoops as RH                                         # noqa: E402
from pmbot import dota as D                                    # noqa: E402
from pmbot.config import GAMMA                                 # noqa: E402

log = logging.getLogger("dota")
OPENDOTA = "https://api.opendota.com/api/live"


class Leg(RH.Leg):
    """A market of a series under one of the two rules; its twin is the same market under the other one: the same books, orders and positions of its own."""

    def __init__(self, slug, m, rule, rules, twin=None):
        super().__init__(slug, m, m["kind"])
        self.rule, self.rules, self.twin = rule, rules, None
        self.key = f"{slug}|{m['cid'][:14]}|{rule}"
        self.tag = {"c": m["cid"][:12], "ru": rule}
        if twin is not None:
            self.books, twin.twin = twin.books, self


class Live(RH.Live):
    def __init__(self):
        super().__init__(None)
        self.maps = None             # games won by our two outcomes, from the exchange's line
        self.won = {}                # number of a game -> 0 / 1, the outcome that won it
        self.runs = {}               # OpenDota's games of this series: {match id: dict of on_match}
        self.mids = {}               # number of a game (0 = the series) -> [(time, middle of its book)], for the price right before a game
        self.playing = False         # the exchange calls it live


class Bot(RH.Bot):
    M = D
    COLS = ("slug", "lg", "rule", "group", "kind", "line", "day", "t", "side", "team", "n", "cost", "chance", "raw", "game", "minute", "lead", "maps", "before", "vol", "orders", "filled", "mark", "pay",
            "closed_t")
    SETTLE_S = 1800

    def load_models(self):
        self.lg, self.lines_on = {}, True
        self.model = D.Model(self.cfg.model)

    def __init__(self, cfg):
        super().__init__(cfg)
        self.cover = dict(self.old.get("cover") or {"series": 0, "seen": 0, "lines": 0})
        self.live_ok = 0.0                                        # when OpenDota last answered with a list
        self.n.update(od_ok=0, od_err=0)

    def more(self):
        return {"cover": self.cover}

    def summary(self, now):
        return D.summarize(self.pos, self.cfg, now, sum(1 for L in self.live.values() if L.playing or any(not r["over"] and r["n"] for r in L.runs.values())), self.cover)

    def loops(self, client):
        return [("gamma", lambda: self.gamma_loop(client)), ("books", self.books_loop), ("lines", self.one_book), ("scores", self.sports_loop),
                ("live", lambda: self.live_loop(client)), ("prices", self.price_loop)]

    # ------------------------------------------------------------------------------------------------------------------ Gamma
    async def discover(self, client):
        now, new, cur = time.time(), 0, None
        for _ in range(20):
            try:
                r = await client.get(f"{GAMMA}/events/keyset", params={"limit": 100, "closed": "false", "tag_id": self.cfg.tag, **({"after_cursor": cur} if cur else {})}, timeout=30)
                j = r.json() if r.status_code == 200 else {}
            except (httpx.HTTPError, ValueError) as e:
                log.warning("gamma: %s", type(e).__name__)
                break
            for e in j.get("events") or ():
                g = D.series_of(e)
                if g is None or not now - self.cfg.long_h * 3600 <= g["start"] <= now + self.cfg.horizon_h * 3600:
                    continue
                s = g["slug"]
                self.lines[s] = g.pop("legs")
                if s in self.games:
                    self.games[s].update(start=g["start"], ids=g["ids"], names=g["names"])
                else:
                    self.games[s] = {**g, "p": {}}                # p: number of a game (0: before the first one, for the later ones) -> price of our first outcome
                    new += 1
                if s in self.live and e.get("score"):             # Gamma repeats the line of scores: enough to join a series in the middle
                    t = {x.get("ordering"): x.get("name") for x in e.get("teams") or ()}
                    self.on_line(s, self.live[s], {"score": e["score"], "homeTeam": t.get("home"), "awayTeam": t.get("away"), "live": e.get("live"), "ended": e.get("ended")})
            cur = j.get("next_cursor")
            if not cur or not j.get("events"):
                break
        self.tidy(now, new)

    def watch(self):
        """The series we follow now: from before its planned start to final_s after its end. The books of the winners' markets are heard all the time
        (their price right before a game is needed), the others when a side is nearly certain (`aim`)."""
        now, c, ch = time.time(), self.cfg, False
        for s, g in self.games.items():
            L = self.live.get(s)
            on = g["start"] - c.before_s <= now <= g["start"] + c.long_h * 3600 and not g.get("over") and not (L and L.final_t and now - L.final_t > c.final_s)
            if on and L is None and self.lines.get(s):
                L, ch = self.live.setdefault(s, Live()), True
            elif not on and L is not None:
                g["over"], ch = True, True
                self.count(g)
                self.drop(s)
                L = None
            for m in self.lines.get(s, ()) if L else ():
                leg = L.legs.get(m["cid"])
                if leg is None:
                    leg = L.legs[m["cid"]] = Leg(s, m, "F", c.rules)
                    Leg(s, m, "W", c.wide, twin=leg)
                    if m["kind"] in ("series", "game"):
                        for i, t in enumerate(m["toks"]):
                            self.tok[t] = (leg, i)
                        ch = True
                leg.vol = leg.twin.vol = m["vol"]
        for s in [s for s in self.live if s not in self.games]:
            self.drop(s)
            ch = True
        if ch:
            log.info("watching %d series", len(self.live))
            self.resub.set()

    def drop(self, s):
        for leg in self.live.pop(s).legs.values():
            for t in leg.toks:
                self.tok.pop(t, None)
            self.listen(leg, None)

    def count(self, g):
        """A series is over: could we follow it?"""
        if g.get("seen") or g.get("line"):
            self.cover["series"] += 1
            self.cover["seen"] += bool(g.get("seen"))
            self.cover["lines"] += bool(g.get("line"))
            self.dirty = True

    # ------------------------------------------------------------------------------------------------------------------ prices before a game
    def pre_price(self, s, L):
        """(Done by price_loop: here every game has a price before it, not only the first.)"""

    async def price_loop(self):
        while not self.stop.is_set():
            now = time.time()
            for L in self.live.values():
                self.sample(L, now)
            await self._sleep(10)

    def sample(self, L, now):
        for leg in L.legs.values():
            if leg.kind not in ("series", "game"):
                continue
            b = leg.books[0]
            if b["b"] and b["a"]:
                x, y = max(b["b"]), min(b["a"])
                if 0 < y - x <= self.cfg.pre_spread + 1e-9:
                    L.mids.setdefault(leg.line or 0, deque(maxlen=1000)).append((now, round((x + y) / 2, 4)))

    def before(self, s, L, n, t0):
        """The price of our first outcome in the market of game n right before it began at t0, kept with the series; None when no fair one was seen. The
        last game possible has no market of its own: there the winner of the series is its winner."""
        g = self.games[s]
        if str(n) not in g["p"]:
            v = [m for t, m in L.mids.get(0 if n == g["bo"] else n, ()) if t0 - 3 * 3600 <= t <= t0 + 30]
            if v:
                g["p"][str(n)] = v[-1]
                self.dirty = True
        return g["p"].get(str(n))

    # ------------------------------------------------------------------------------------------------------------------ the score of the series
    def on_line(self, s, L, j):
        g, v = self.games.get(s), None
        if g is None:
            return
        v = D.line_of(j, g["outs"])
        if v is None or v[2] != g["bo"]:
            return
        kills, maps, _ = v
        L.playing = bool(j.get("live")) and not j.get("ended")
        if L.playing or sum(maps):
            g["line"] = True
        if j.get("ended") and L.final_t is None or max(maps) >= (g["bo"] + 1) // 2 and L.final_t is None:
            L.final_t = time.time()
        if maps == L.maps:
            return
        old, L.maps = L.maps, maps
        if old is not None and sum(maps) == sum(old) + 1 and min(maps[0] - old[0], maps[1] - old[1]) == 0:
            L.won[sum(maps)] = 0 if maps[0] > old[0] else 1
        else:                                                     # we came in the middle of it, or the line was corrected: only what the score alone says
            L.won = {k: 0 if maps[1] == 0 else 1 for k in range(1, sum(maps) + 1)} if min(maps) == 0 else {}
        self.row(s, "y", maps=maps, won=L.won, kills=kills)
        self.name_runs(s, L)
        self.moved(s, L)

    # ------------------------------------------------------------------------------------------------------------------ the running game
    async def live_loop(self, client):
        c = self.cfg
        while not self.stop.is_set():
            now = time.time()
            if any(self.games[s]["start"] - 300 <= now and L.final_t is None for s, L in self.live.items() if s in self.games):
                wait = 0
                try:
                    r = await client.get(OPENDOTA, timeout=25)
                    if r.status_code != 200:
                        wait = 600 if r.status_code == 429 else 0
                        raise ValueError(f"HTTP {r.status_code}")
                    rows = r.json()
                    if not isinstance(rows, list):
                        raise ValueError("no list")
                    self.n["od_ok"] += 1
                    self.on_list(rows, time.time())
                except (httpx.HTTPError, ValueError) as e:
                    self.n["od_err"] += 1
                    log.warning("opendota: %s", str(e)[:80] or type(e).__name__)
                await self._sleep(wait)
            now = time.time()
            await self._sleep(max(1.0, c.live_every_s - (now - c.live_at_s) % c.live_every_s))

    def on_list(self, rows, now):
        self.live_ok = now
        rows = [r for r in rows if r.get("league_id") and r.get("team_name_radiant") and r.get("team_name_dire")]
        for s, L in list(self.live.items()):
            g = self.games.get(s)
            if g is None:
                continue
            hit = [(r, x) for r in rows for x in [D.side_of(g["names"], r)] if x is not None]
            for r, x in hit:
                self.on_match(s, L, r, x, now)
            if hit:
                self.name_runs(s, L)
                self.moved(s, L)

    def on_match(self, s, L, r, x, now):
        """One game of OpenDota's list that is one of ours."""
        mid, over = str(r.get("match_id")), bool(r.get("deactivate_time"))
        gt, lead, kl = int(r.get("game_time") or 0), float(r.get("radiant_lead") or 0), [int(r.get(k) or 0) for k in ("radiant_score", "dire_score")]
        m = L.runs.get(mid)
        if m is None:
            m = L.runs[mid] = {"id": mid, "n": None, "x": x, "gt": None, "lead": 0.0, "moved": now, "over": over, "old": over}      # old: it had ended before we saw it
            self.row(s, "m", found=mid, league=r.get("league_id"), radiant=r.get("team_name_radiant"), dire=r.get("team_name_dire"), x=x, delay=r.get("delay"), over=over)
        m["over"] = over
        if gt != m["gt"] and not m["old"]:
            m.update(gt=gt, lead=lead, kl=kl, moved=now, x=x)
            if gt > 0:
                self.games[s]["seen"] = True
            m["new"] = True

    def name_runs(self, s, L):
        """Which game of the series is it: the one after the games the exchange has counted. A second one before the exchange counts the first stays
        without a number until it does."""
        if L.maps is not None:
            n = sum(L.maps) + 1
            for m in L.runs.values():
                if m["n"] is None and not m["over"] and (m["gt"] or 0) > 0 and not any(o["n"] == n for o in L.runs.values()):
                    m["n"] = n
                    t0 = m["moved"] - self.cfg.lag_s - m["gt"]
                    p = self.before(s, L, n, t0)
                    if n == 1 and p is not None:
                        self.games[s]["p"].setdefault("0", p)
                    log.info("%s: game %d is %s, price before it %s", s, n, m["id"], p)
        for m in L.runs.values():
            if m.pop("new", False):
                q, x = self.running(s, L, m)
                self.row(s, "s", m=m["id"], n=m["n"], gt=m["gt"], lead=m["lead"], kl=m["kl"], x=m["x"], over=m["over"], maps=L.maps, q=q, raw=x.get("raw") if isinstance(x, dict) else None)

    def running(self, s, L, m=None):
        """(chance of our first outcome in the running game, facts) or (None, why)."""
        c, now = self.cfg, time.time()
        if L.maps is None:
            return None, "no score"
        n = sum(L.maps) + 1
        m = m or next((m for m in L.runs.values() if m["n"] == n), None)
        if m is None or m["n"] != n:
            return None, "no game"
        if now - self.live_ok > c.fetch_age_s:
            return None, "no list"
        if now - m["moved"] > c.stale_s:
            return None, "stands still"
        minute = m["gt"] / 60
        if minute < c.min_minute:
            return None, "too early"
        lead, p = self.model.gold(minute, m["lead"]), self.games[s]["p"].get(str(n))
        pr = [p if m["x"] == 0 else 1 - p] if p is not None else [c.weak_p, 1 - c.weak_p]
        up = m["lead"] > 0

        def side(v):                                              # of the radiant side; without a price before the game the one that is worse for the leader
            w = [self.model.radiant(minute, v, x) for x in pr]
            return min(w) if up else max(w)
        a, b = side(lead), side(m["lead"])
        return round(a if m["x"] == 0 else 1 - a, 5), {"game": n, "minute": round(minute, 1), "lead": round(m["lead"] if m["x"] == 0 else -m["lead"]), "raw": round(b if m["x"] == 0 else 1 - b, 5), "before": p}

    def moved(self, s, L):
        """Something about the series is new: which books do we want, and is there anything to buy?"""
        self.aim(s, L)
        for leg in L.legs.values():
            if leg.kind in ("series", "game") or leg.hot is not None:
                self.decide(leg)

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def odds(self, s, L, leg):
        """(chance of the first outcome of this market, facts) or (None, why)."""
        g = self.games[s]
        if L.maps is None:
            return None, "no score"
        q, x = self.running(s, L)
        p = D.chance(leg.m, q, *L.maps, g["bo"], g["p"].get("0"), L.won)
        if p is None or q is None and D.EPS < p < 1 - D.EPS:
            return None, x if isinstance(x, str) else "not yet"    # (without the running game only what the score has decided)
        decided = p <= D.EPS or p >= 1 - D.EPS                    # by the score of the series alone
        return p, {**(x if isinstance(x, dict) else {}), "maps": list(L.maps), "group": "over" if q is None or decided else D.group(leg.m, *L.maps, g["bo"])}

    def aim(self, s, L):
        c = self.cfg
        for leg in L.legs.values():
            if leg.kind in ("series", "game"):
                continue
            p, _ = self.odds(s, L, leg)
            side = None if p is None else 0 if p >= c.hot else 1 if 1 - p >= c.hot else None
            if side is None and p is not None and leg.hot is not None and (p if leg.hot == 0 else 1 - p) >= c.hot - 0.02:
                side = leg.hot                                    # no coming and going around the limit
            for k in (leg.key, leg.twin.key):
                if (self.pos.get(k) or {}).get("n"):
                    side = self.pos[k]["side"]                    # what we hold is followed to the end
            self.listen(leg, side)

    def chance(self, leg, L):
        p, x = self.odds(leg.slug, L, leg)
        if p is None:
            return None, 0.0, x
        side, ch = (0, p) if p >= 0.5 else (1, 1 - p)
        raw = x.pop("raw", None)
        if raw is not None:
            r = D.chance(leg.m, raw, *L.maps, self.games[leg.slug]["bo"], self.games[leg.slug]["p"].get("0"), L.won)
            x["raw"] = None if r is None else round(r if side == 0 else 1 - r, 5)
        return side, min(ch, self.cfg.final_chance), {**x, "rule": leg.rule}

    def ready(self, leg, side, best, asks, band, now):
        return sum(z for q, z in asks.items() if q <= band[1] + 1e-9) >= self.cfg.min_shares

    def decide(self, leg):
        super().decide(leg)
        if leg.twin is not None and leg.rule == "F":
            super().decide(leg.twin)

    @staticmethod
    def facts(x):
        return dict(x)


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
