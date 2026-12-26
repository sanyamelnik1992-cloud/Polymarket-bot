import pickle, collections, numpy as np
from kside import line; import l177 as L
R = pickle.load(open("kside.pkl", "rb")); d = sum(L.D.values())
KILL = lambda k, s: s == 1 and ("total" in k or "over_under" in k or k in ("points", "rebounds", "assists", "threes", "steals", "blocks", "both_teams_to_score", "total_corners", "anytime_touchdowns", "receiving_yards", "rushing_yards", "passing_yards") or k.startswith("both_teams"))
for W in (0, 1, 2):
    P = [q for w in L.WK for q in R[w][W]]; print(f"--- pull in {W} s")
    for nm, f in (("held 1 s (all but the NBA)", lambda p: p[6] != "nba"), ("NBA (no hold)", lambda p: p[6] == "nba")):
        A = [p for p in P if f(p)]; line(nm, A, d); line("   can be finished by one event (Under, No of a player)", [p for p in A if KILL(p[4], p[5])], d); line("   the same kinds, the other side", [p for p in A if KILL(p[4], 1) and p[5] == 0], d); line("   other kinds", [p for p in A if not KILL(p[4], 1)], d)
P = [q for w in L.WK for q in R[w][0]]; print("--- by family, pull at once")
for f, n in collections.Counter(p[6] for p in P).most_common():
    A = [p for p in P if p[6] == f]; line(f, A, d); line("   finished by one event", [p for p in A if KILL(p[4], p[5])], d); line("   not", [p for p in A if not KILL(p[4], p[5])], d)
