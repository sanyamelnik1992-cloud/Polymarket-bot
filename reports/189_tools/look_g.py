"""F and W with the chance from minute + gold lead + price before the game only (what a live bot has), by period and market kind"""
import sys, pickle, calendar, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/scripts"); sys.argv = ["x"]
import os; os.chdir("/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/scripts")
from rule2 import bets, line, r173, collections, np
S0 = pickle.load(open("../dl/series_g.pkl", "rb")); d = lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%d"))
def W(q, p, f): return (q >= .95) & (q - p - f * p * (1 - p) >= 0) & (p >= .90) & (p <= .985)
for a, b in (("2026-10-01", "2026-11-16"), ("2026-11-16", "2026-12-25")):
    S = [s for s in S0 if d(a) <= s["t0"] < d(b)]; print("==", a, b, len(S), "series")
    for nm, r in (("F", r173), ("W", W)):
        for gap in (0, 20): line(f"{nm} 60 s old, +{gap} s, all kinds", bets(S, 60, r, gap=gap))
        for ty in ("game", "moneyline", "map_handicap", "totals"): line(f"   {ty}", bets(S, 60, r, [ty]))
        line(f"{nm} 120 s old", bets(S, 120, r)); line(f"{nm} 180 s old", bets(S, 180, r))
