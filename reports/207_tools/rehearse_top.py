"""Rehearsal of the prepared rule on today's real list of games (read only, no orders): which markets would have bids of the upper ladder at every half hour. python rehearse_top.py"""
import sys, time, calendar, collections
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/m5_wt")
from types import SimpleNamespace
from pmbot.bot import traps as tb
from pmbot import traps as T
from pmbot.http import get_json
c = tb.load_config("/tmp/claude-0/s/591621585521/scratchpad/m5_wt/config/traps_top_live.toml", live_flag=True).traps
print("skip", c.skip_fams, c.skip_types, "gaps", c.gap_fams, "until", c.until_fams, "pace", c.pace, "places", c.max_bids, "money", c.max_positions_usd)
at = lambda h: calendar.timegm(time.strptime("2026-12-26 " + h, "%Y-%m-%d %H:%M")); U = {}
for h in ("13:30", "15:30", "17:30", "20:30"):
    for m in T.fetch_ingame(get_json, at(h), c.back_h, c.max_volume, c.tags): U[m["cid"]] = m
class R(tb.Traps):
    """The real ranking of the bot on a list of markets, without orders, feeds and files."""
    def __init__(self, c, M, now):
        self.c, self.M, self.sides, self.dirty, self.order, self.rungs, self.now = c, M, {}, set(), [], [tuple(r) for r in c.rungs], now
        self.feed, self.cfg = SimpleNamespace(top={}), SimpleNamespace(mode="paper", state_file="")
    def clock(self): return self.now
    def listed(self, n): return n
print(len(U), "markets,", len({m["ev"] for m in U.values()}), "games;", collections.Counter(m["fam"] for m in U.values()).most_common(8))
for h in ("12:35", "13:06", "14:01", "15:30", "15:36", "16:29", "16:31", "17:35", "18:06", "19:01", "20:30", "21:31"):
    now = at(h); r = R(c, {k: m for k, m in U.items() if m["start"] <= now and m["start"] >= now - 14 * 3600}, now); r.rank_ingame()
    g, k = collections.Counter(), collections.Counter()
    for x in r.order:
        m = r.M[x[0]]; b = m["bid"] if x[1] == 0 else 1 - m["ask"]
        if b >= r.line(r.rungs[x[2] if len(x) > 2 else 0][0], x[0]) - 1e-9: g[m["ev"]] += 1; k["soccer half" if m["fam"] == "soccer" and any(y in m["typ"] for y in T.FIRST_HALF) else m["fam"]] += 1
    mk = len({x[0] for x in r.order}); v = sorted((n for e, n in g.items()), reverse=True)
    print(f"{h}: markets asked for prices {mk:5d}, bids wanted {r.wants:5d}, of them {dict(k.most_common(7))} | bids in the largest games {v[:5]}")
