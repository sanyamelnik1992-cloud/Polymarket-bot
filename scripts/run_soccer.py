"""Paper logger of the soccer totals that are almost decided (pmbot/soccer.py, reports/172): NO orders, no keys, public data only.

    python scripts/run_soccer.py config/soccer.toml [--seconds N]

The machine is the one of the college basketball logger (scripts/run_hoops.py): journal, order books, virtual orders, results. Here: the games and
their "O/U" markets from Gamma (one tag for all leagues), one ESPN scoreboard for all leagues, the minute counted from the moment ESPN shows the
second half, the wait for a second fitting offer, and after each game ESPN's own times of the goals: how late did they arrive here.

Files (out_dir): the ones of run_hoops; state.json also holds the strengths of the teams that played since the table was made (elo), the finished games
already counted (seen) and the delays of the last goals (lag).
"""
import argparse
import asyncio
import logging
import os
import sys
import time
from datetime import datetime

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import run_hoops as RH                                         # noqa: E402
from pmbot import soccer as S                                  # noqa: E402
from pmbot.config import GAMMA                                 # noqa: E402

log = RH.log
API = f"{RH.ESPN}/soccer/all"
LAG_KEEP = 600


class Live(RH.Live):
    def __init__(self):
        super().__init__(None)
        self.start2 = None           # when the second half started, as we saw it
        self.last = ("", 0.0)        # ESPN's status before this answer, and when
        self.goals = []              # [(goals of both sides, when ESPN's answer first showed them)]
        self.xgoals = []             # the same for the exchange's own score
        self.minute = None
        self.strength = None         # (home side's strength, games known of the lesser known team), fixed at the first look


class Bot(RH.Bot):
    M = S
    COLS = ("slug", "lg", "line", "day", "t", "side", "team", "n", "cost", "chance", "minute", "goals", "lead", "men", "strength", "vol", "orders", "filled", "mark", "pay", "unseen", "closed_t")
    SETTLE_S = 100 * 60

    def load_models(self):
        self.lg, self.lines_on = {}, True
        self.model = S.GoalModel(self.cfg.model)

    def __init__(self, cfg):
        super().__init__(cfg)
        self.ratings = S.Ratings(cfg.model, self.old.get("elo"))
        self.seen = {k: v for k, v in (self.old.get("seen") or {}).items() if v > time.time() - 7 * 86400}      # finished games already in the ratings
        self.lag = list(self.old.get("lag") or ())
        self.due = []                                             # finished games whose goal times are still to be asked for
        self.next_results = 0.0

    def more(self):
        return {"elo": self.ratings.since, "seen": self.seen, "lag": self.lag[-LAG_KEEP:]}

    def summary(self, now):
        return S.summarize(self.pos, self.cfg, now, sum(1 for L in self.live.values() if L.st and L.st["st"] == "in"), self.lag)

    def event_of(self, slug):
        return self.games.get(slug, {}).get("ev") or slug + "-more-markets"

    def loops(self, client):
        return [("gamma", lambda: self.gamma_loop(client)), ("scores", self.sports_loop), ("lines", self.one_book), ("espn", lambda: self.score_loop(client)),
                ("delays", lambda: self.lag_loop(client))]

    # ------------------------------------------------------------------------------------------------------------------ Gamma
    async def discover(self, client):
        now, new, cur = time.time(), 0, None
        for _ in range(80):
            q = {"limit": 100, "closed": "false", "tag_id": self.cfg.tag, "end_date_min": RH.iso(now - 4 * 3600), "end_date_max": RH.iso(now + self.cfg.horizon_h * 3600)}
            try:
                r = await client.get(f"{GAMMA}/events/keyset", params={**q, **({"after_cursor": cur} if cur else {})}, timeout=30)
                j = r.json() if r.status_code == 200 else {}
            except (httpx.HTTPError, ValueError) as e:
                log.warning("gamma: %s", type(e).__name__)
                break
            for s, g in S.games_of(j.get("events") or ()).items():
                self.lines[s] = g.pop("legs")
                if s in self.games:
                    self.games[s].update(start=g["start"], ev=g["ev"], ids=g["ids"])
                else:
                    self.games[s] = g
                    new += 1
            cur = j.get("next_cursor")
            if not cur or not j.get("events"):
                break
        self.tidy(now, new)

    def watch(self):
        """The games we follow now: from before the kick-off to final_s after the end (4 h at most). Their books come later: `aim`."""
        now, n = time.time(), len(self.live)
        for s, g in self.games.items():
            L = self.live.get(s)
            on = g["start"] - self.cfg.before_s <= now <= g["start"] + 4 * 3600 and not (L and L.final_t and now - L.final_t > self.cfg.final_s)
            if on and L is None and self.lines.get(s) and not g.get("over"):
                L = self.live[s] = Live()
            elif not on and L is not None:
                self.drop(s)
                g["over"] = True
            if on and L is not None:
                for m in self.lines.get(s, ()):
                    if m["cid"] not in L.legs:
                        leg = L.legs[m["cid"]] = RH.Leg(s, m, m["kind"])
                        leg.seen = [[], []]                       # when a fitting offer of either side stood there: [(time, best ask)]
                    else:
                        L.legs[m["cid"]].vol = m["vol"]
        for s in [s for s in self.live if s not in self.games]:
            self.drop(s)
        if len(self.live) != n:
            log.info("watching %d games", len(self.live))

    def drop(self, s):
        for leg in self.live.pop(s).legs.values():
            self.listen(leg, None)

    # ------------------------------------------------------------------------------------------------------------------ ESPN
    async def score_loop(self, client):
        while not self.stop.is_set():
            t0 = time.time()
            days = {datetime.fromtimestamp(self.games[s]["start"], RH.NY).strftime("%Y%m%d") for s in self.live if s in self.games}
            if t0 >= self.next_results:                           # once an hour the results of the last two days, for the strengths
                self.next_results = t0 + 3600
                days |= {datetime.fromtimestamp(t0 - k * 86400, RH.NY).strftime("%Y%m%d") for k in (0, 1)}
            games, whole = [], True
            for d in sorted(days):
                try:
                    r = await client.get(f"{API}/scoreboard", params={"dates": d, "limit": 1000}, timeout=20)
                    if r.status_code != 200:
                        raise ValueError(f"HTTP {r.status_code}")
                    games += S.board(r.json())
                    self.n["espn_ok"] += 1
                except (httpx.HTTPError, ValueError) as e:
                    self.n["espn_err"] += 1
                    whole = False
                    log.warning("espn %s: %s", d, str(e)[:80] or type(e).__name__)
            if games:
                self.on_board(games, time.time(), whole)
            fast = any(L.st and L.st["st"] == "in" and (L.st["per"] >= 2 or "HALF" in L.st["name"] and L.st["name"] != "STATUS_FIRST_HALF") for L in self.live.values())
            some = any(L.st is None or L.st["st"] != "post" for L in self.live.values())
            await self._sleep(max(0.5, (self.cfg.espn_every_s if fast else 20 if some else 60) - (time.time() - t0)))

    def on_board(self, games, now, whole=True):
        """One look at all games of ESPN; whole = no day of it is missing."""
        by = {e["id"]: e for e in games}
        for s, L in list(self.live.items()):
            g = self.games.get(s)
            if g is None:
                continue
            if L.espn is None:
                e = S.match(g, games)
                if e is None or any(o.espn and o.espn[0] == e["id"] for o in self.live.values()):
                    if whole and not g.get("nomatch"):
                        g["nomatch"] = True
                        self.n["unmatched"] += 1
                        self.row(s, "m", found=None, outs=[t[0] for t in g["teams"]])
                    continue
                L.espn = (e["id"], 0)
                g["nomatch"] = False
                d, n = self.ratings.pair(e["hid"], e["aid"])
                L.strength = (round(d, 3), n)
                self.row(s, "m", found=e["id"], names=[e["hn"][0], e["an"][0]], outs=[t[0] for t in g["teams"]], strength=L.strength)
            e = by.get(L.espn[0])
            if e is not None:
                self.on_score(s, L, e, now)
        for e in games:                                           # every finished game counts for the strengths, once
            if e["done"] and e["full"] and e["id"] not in self.seen and e["t"] and e["t"] > self.ratings.as_of:
                self.seen[e["id"]] = e["t"]
                self.ratings.result(e["hid"], e["aid"], e["home"], e["away"])
                self.dirty = True

    def on_score(self, s, L, e, now):
        was, L.last = L.last, (e["name"], now)
        L.st, L.st_t = e, now
        key = (e["st"], e["name"], e["per"], e["disp"], e["home"], e["away"], e["hr"], e["ar"])
        if key != L.key:
            L.key = key
            L.changes += 1
            L.changed_t = now
            self.row(s, "s", st=e["st"], name=e["name"], per=e["per"], clock=e["clock"], disp=e["disp"], home=e["home"], away=e["away"], men=e["ar"] - e["hr"])
        n = e["home"] + e["away"]
        if not L.goals or n != L.goals[-1][0]:
            L.goals.append((n, now if len(L.goals) or e["per"] < 2 else 0.0))       # (0: we came later, the goal is older)
        if S.second_half(e) and L.start2 is None:
            m = S.shown_minute(e["disp"])
            if was[0] in ("STATUS_HALFTIME", "STATUS_FIRST_HALF") and now - was[1] <= 90 and (m is None or m <= 4):
                L.start2 = now                                    # we saw it start (late by ESPN's delay: the minute is counted too low, never too high)
            elif m is not None:
                L.start2 = now - 60 * max(0, m - 1)               # we came in the middle of it: the minute shown is the one being played
        if e["done"] and L.final_t is None:
            L.final_t = now
            if len(L.goals) > 1 and L.start2:
                self.due.append((now + self.cfg.lag_after_s, s, e["id"], list(L.goals), list(L.xgoals), L.start2))
        self.aim(s, L)
        for leg in L.legs.values():
            if leg.hot is not None:
                self.decide(leg)

    def state(self, L):
        """May this score be used now: ("play", "") or (None, why)."""
        e, c, now = L.st, self.cfg, time.time()
        if e is None or L.espn is None or now - L.st_t > c.fetch_age_s:
            return None, "no score"
        if not S.second_half(e):
            return None, "not the second half"
        if L.start2 is None or L.strength is None or L.strength[1] < c.min_games:
            return None, "unknown"
        if L.changes < c.min_changes:
            return None, "few updates"
        if now - L.changed_t > c.stale_s:
            return None, "stale"
        m, x = S.shown_minute(e["disp"]), S.goals_of((L.x or {}).get("score"))
        if m is None or abs(now - L.start2 - 60 * m) > c.clock_gap_s:
            return None, "clock"
        if x is not None and x > e["home"] + e["away"]:
            return None, "other score"                            # the exchange knows a goal that ESPN does not show yet
        L.minute = min((now - L.start2) / 60, float(m))
        return ("play", "") if c.from_min <= L.minute < c.to_min else (None, "minute")

    def aim(self, s, L):
        """The chances of the totals in the present state of the game, and which books we want to hear (one side of a total, from `hot` on)."""
        c, e = self.cfg, L.st
        phase, _ = self.state(L)
        for leg in L.legs.values():
            leg.p, side = None, None
            if phase == "play":
                u = self.model.under(leg.line, e["home"] + e["away"], L.minute, e["home"] - e["away"], L.strength[0], e["ar"] - e["hr"])
                leg.p = (1 - u, 1 - u)
                side = 1 if c.hot <= u < c.decided else 0 if c.hot <= 1 - u < c.decided else None
                if side is None and leg.hot is not None and c.hot - 0.02 <= (u if leg.hot == 1 else 1 - u) < c.hot:
                    side = leg.hot                                # no coming and going around the limit
            p = self.pos.get(leg.key) or {}
            if p.get("n") and p["cid"] == leg.cid:
                side = p["side"]                                  # what we hold is followed to the end
            self.listen(leg, side)

    # ------------------------------------------------------------------------------------------------------------------ the rule
    def chance(self, leg, L):
        phase, why = self.state(L)
        if phase is None or leg.p is None:
            return None, 0.0, why or "no chance yet"
        over = leg.p[0]
        side, ch = (0, over) if over >= 0.5 else (1, 1 - over)
        if ch >= self.cfg.decided:
            return None, 0.0, "decided"
        e = L.st
        return side, ch, {"minute": round(L.minute, 1), "goals": e["home"] + e["away"], "lead": abs(e["home"] - e["away"]), "men": e["ar"] - e["hr"], "strength": L.strength[0]}

    def ready(self, leg, side, best, asks, band, now):
        """An offer that fits is written down; it is bought when a fitting one stood there a minute before too."""
        c, seen = self.cfg, leg.seen[side]
        if sum(z for q, z in asks.items() if q <= band[1] + 1e-9) < c.min_shares:
            return False
        ok = S.waited(seen, now, best, c)
        if not seen or now - seen[-1][0] >= 5 or best != seen[-1][1]:
            seen.append((now, best))
            while seen[0][0] < now - c.wait_max_s:
                seen.pop(0)
        return ok

    @staticmethod
    def facts(x):
        return dict(x)

    # ------------------------------------------------------------------------------------------------------------------ how late the scores are
    def row(self, slug, k, **kw):
        super().row(slug, k, **kw)
        if k == "x":                                              # a message of the exchange's own score socket
            L, n = self.live.get(slug), S.goals_of(kw.get("score"))
            if L is not None and n is not None and (not L.xgoals or n != L.xgoals[-1][0]):
                L.xgoals.append((n, time.time() if L.xgoals else 0.0))

    async def lag_loop(self, client):
        """A quarter of an hour after a game: ESPN's own wall clock of its goals against the moment they arrived here."""
        while not self.stop.is_set():
            now = time.time()
            for d in [d for d in self.due if d[0] <= now][:5]:
                self.due.remove(d)
                _, slug, i, goals, xgoals, start2 = d
                try:
                    r = await client.get(f"{API}/summary", params={"event": i}, timeout=30)
                    first, times, end = S.goal_times(r.json() if r.status_code == 200 else {})
                except (httpx.HTTPError, ValueError, AttributeError) as e:
                    log.warning("espn report %s: %s", i, type(e).__name__)
                    continue
                self.delays(slug, goals, xgoals, start2, first, times)
                await self._sleep(2)
            await self._sleep(20)

    def delays(self, slug, goals, xgoals, start2, first, times):
        out = []
        if first:
            out.append({"h": round(start2 - first, 1)})           # our start of the second half against the real one
        for k, t in enumerate(times, 1):
            v = {}
            for name, g in (("d", goals), ("x", xgoals)):
                if g and max(n for n, _ in g) <= len(times):      # (a goal that was taken back shifts the count: no figure)
                    seen = next((w for n, w in g if n >= k), None)
                    if seen:
                        v[name] = round(seen - t, 1)
            if v:
                out.append(v)
        for v in out:
            self.lag.append({**v, "t": round(time.time())})
            self.row(slug, "d", **v)
        p = self.pos.get(f"{slug}|total") or {}
        if p.get("n"):                                            # did we buy after a goal we did not know of?
            at = p["t"] + self.cfg.exec_ms / 1000
            p["unseen"] = int(any(t <= at and (next((w for n, w in goals if n >= k), None) or 1e12) > p["t"] for k, t in enumerate(times, 1)))
        self.dirty = True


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
