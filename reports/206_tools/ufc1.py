"""Fights: how much rests on a few wins, by evening, by kind, before and during the fight. python ufc1.py"""
from nba1 import *
import nba1
def show2(P):
    if len(P) < 6: return f"{len(P)}"
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); D = collections.defaultdict(float)
    for x in P: D[int((x[0] - 43200) // 86400)] += x[2]
    e = np.array(list(D.values())); top5 = sum(sorted((x[2] for x in P), reverse=True)[:5]); return f"{len(P):4d} ${c:5.0f} {g:+6.0f} {g / c:+5.0%} t by evening {e.sum() / math.sqrt((e ** 2).sum()):+4.1f}, evenings in plus {np.mean(e > 0):.0%} of {len(e)}, worst {e.min():+.0f}, no best five {g - top5:+5.0f}, won {np.mean([x[2] > 0 for x in P]):.0%}"
F = ("ufc", "boxing", "zuffa")
for n, r in (("cheap", CH), ("mid", MI), ("top", TO)):
    for m in ("once", "same", "+1 s"): print(f"  {n:6s} {m:5s} {show2(play(m, r, F, None, 1e6 if n == 'cheap' else 1e5))}")
P = play("same", {**CH, **MI}, F, None, 1e6)
print("minutes to the close of the market:"); [print(f"  {a:5d} - {b:<6d} {show2([x for x in P if a <= x[8] < b])}") for a, b in ((0, 15), (15, 45), (45, 120), (120, 600), (600, 99999))]
T = {m[0]: (e[7], m[9], m[3]) for f in glob.glob("games/w*.json") for e in json.load(open(f)) if e[0].split("-")[0] in F for m in e[5]}
print(list(T.items())[:3])
