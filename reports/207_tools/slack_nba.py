"""The same question in the NBA (this season's games in games/, last season's in nba/): what do bids earn that stay 2 - 6 / 6 - 10 cents under the line? python slack_nba.py"""
import sys; sys.path[:0] = [".", "/tmp/claude-0/s/591621585521/scratchpad/play_rec"]
import glob, json, collections, numpy as np
from concurrent.futures import ProcessPoolExecutor
import slack_top as S, test_slack_top as TT
S.OUT = S.OUT - {"nba"}
WS = [f"w{k}" for k in range(41, 53)]
def job(a): S.OUT = S.OUT - {"nba"}; return [x for x in S.job(a) if x[5] == "nba"]
if __name__ == "__main__":
    for w in WS:
        json.dump([e for e in json.load(open(f"games/{w}.json")) if e[0].startswith("nba-")], open(f".nba_{w}.json", "w"))
    SETS = (("this season", [(f".nba_{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl"))[k::2]) for w in WS for k in (0, 1)]), ("last season (nba/)", [("nba/ev_small.json", sorted(glob.glob("nba/orders/*.pkl"))[k::4]) for k in range(4)]))
    for nm, J in SETS:
        with ProcessPoolExecutor(3) as ex: X = sorted((x for z in ex.map(job, J) for x in z), key=lambda x: x[1])
        if not X: print(nm, "nothing"); continue
        D = (X[-1][1] - X[0][1]) / 86400; print(nm, len(X), "rows", round(D), "days")
        for lad, ps in (("top", (.30, .40, .50, .60)), ("mid", (.12, .20))):
            Z = [x for x in X if x[0] in ps and x[14] < 1e5]
            for w, a, b in (("now", -1, .021), ("2 - 6", .021, .06), ("6 - 10", .06, .10)): print(f"  {lad} {w:7s} S {TT.line(TT.play(Z, a, b, 'S'), X[0][1], D)} | every {TT.line(TT.play(Z, a, b, 'SW'), X[0][1], D)}")
