"""The registered test of RULE_SLACK.md. python soc/test_slack.py"""
import sys; sys.path[:0] = [".", "/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import glob, collections, math, pickle, numpy as np
from concurrent.futures import ProcessPoolExecutor
import slack
from slack_an import play, USD
from top2 import grp
from common import ts
A0, A1 = ts("2026-08-03T00:00:00Z"), ts("2026-08-31T00:00:00Z")
def line(P):
    c, g = sum(x[1] for x in P), sum(x[2] for x in P); E, W = collections.defaultdict(float), collections.defaultdict(float)
    for x in P: E[x[3]] += x[2]; W[int((x[0] - A0) // 604800)] += x[2]
    e = np.array(list(E.values())); return f"{len(P):4d} purchases ${c:6.0f} -> {g:+7.0f} ({g / max(c, 1e-9):+5.0%}) t {e.sum() / math.sqrt((e ** 2).sum()) if len(e) else 0:+5.2f}, won {sum(x[2] > 0 for x in P)}, without the best {g - max([x[2] for x in P] or [0]):+7.0f}, weeks {[round(v) for _, v in sorted(W.items())]}"
if __name__ == "__main__":
    J = [(ev, sorted(glob.glob(d + "/*.pkl"))[k::4]) for ev, d in (("soc/ev_small.json", "soc/orders"), ("soc/ev_big.json", "soc/big/orders"), ("esp/ev_small.json", "esp/orders")) for k in range(4)]
    with ProcessPoolExecutor(4) as ex: Z = [x for z in ex.map(slack.job, J) for x in z]
    Z = [x for x in Z if A0 <= x[1] < A1 and x[8] <= .985]; print(len(Z), "rows")
    for g in ("soccer+rest", "esports", "both"):
        X = [x for x in Z if g == "both" or grp(x[5]) == g]; B = [x for x in X if .20 <= x[9] < .28]; no = {p: 0. for p in USD}
        print(g); print("   ADDED: 3 + 2 c, 20 - 28 c, every order ", line(play(B, (.03, .02), no))); print("          first orders only                ", line(play(B, (.03, .02), no, modes="S"))); print("          6 c in the same band              ", line(play(B, (.06,), no)))
        print("   the live ladder (28 / 28 / 28), every   ", line(play(X, tuple(USD), {p: .28 for p in USD}))); print("   with 28 / 20 / 20, every                ", line(play(X, tuple(USD), {.06: .28, .03: .20, .02: .20})))
