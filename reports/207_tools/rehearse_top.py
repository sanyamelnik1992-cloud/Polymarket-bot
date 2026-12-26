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
S = SimpleNamespace(c=c); clos = tb.Traps.closing
print(len(U), "markets,", len({m["ev"] for m in U.values()}), "games;", collections.Counter(m["fam"] for m in U.values()).most_common(8))
half = collections.Counter(m["typ"] for m in U.values() if m["fam"] == "soccer" and any(x in m["typ"] for x in T.FIRST_HALF)); print("first-half kinds:", dict(half))
print("other soccer kinds:", dict(collections.Counter(m["typ"] for m in U.values() if m["fam"] == "soccer" and not any(x in m["typ"] for x in T.FIRST_HALF)).most_common(40)))
for h in ("12:35", "13:06", "14:01", "15:30", "15:36", "16:29", "16:31", "17:35", "18:06", "19:01", "20:30", "21:31"):
    now = at(h); live = [m for m in U.values() if m["start"] <= now and m["start"] >= now - 14 * 3600 and m["fam"] not in c.skip_fams and m["typ"] not in c.skip_types and m.get("hold", 1.) >= 1.]
    k = [0, 0, 0]
    for m in live:
        if m["fam"] == "soccer":
            if clos(S, m, now): k[1] += 1; continue
            k[0] += 1
        for s in (0, 1):
            b = m["bid"] if s == 0 else 1 - m["ask"]; k[2] += sum(b >= max(d + c.gap, c.lo) - 1e-9 for d in (.60, .50, .40, .30))
    print(f"{h}: soccer markets with bids {k[0]:5d}, closed by the rule {k[1]:5d}, places wanted by all sports {k[2]:5d}, games {len({m['ev'] for m in live if m['fam'] == 'soccer' and not clos(S, m, now)})}")
