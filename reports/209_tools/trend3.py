"""The middle and the upper ladder of today by fortnight, all falls, held to the result; S = first orders, all = every later order too. python trend3.py"""
import pickle, collections, time, numpy as np
from trend2 import SKIP, ES
from again import LAD
DS = {.12: .42, .20: .50, .30: .50, .40: .60, .50: .70, .60: .80}; USD = {.12: 5., .20: 5., .30: 1.5, .40: 2., .50: 2.5, .60: 3.}
Z = pickle.load(open("slack_top.pkl", "rb")); OK = ES | {"itf", "atp", "wta", "utr", "cbb", "cwbb", "cfb", "cricket"}
def ours(lad, mode):
    done, out = set(), []
    for r in sorted(Z, key=lambda r: r[1]):
        p, t, got, pay, eid, sp, c, s, before, lowest, m, closed, ty, minute, cum = r
        if (lad == "mid") != (p <= .2) or lowest < DS[p] - .02 - 1e-9 or cum >= 1e5 or (c, s, p) in done: continue
        if lad == "mid" and ty in SKIP or lad == "top" and sp not in OK or mode == "S" and m != "S": continue
        q = min(max(5., USD[p] // p), got)
        if q < 1: continue
        done.add((c, s, p)); out.append((t, q * p, q * (pay - p), eid, sp))
    return out
for lad in ("mid", "top"):
    for mode in ("S", "all"):
        O = ours(lad, mode); W = collections.defaultdict(lambda: [set(), 0, 0., 0.])
        for x in O: w = W[int((x[0] - 1787443200) // (14 * 86400))]; w[0].add(int(x[0] // 86400)); w[1] += 1; w[2] += x[1]; w[3] += x[2]
        print(lad, mode, " | ".join(f"{time.strftime('%d %b', time.gmtime(1787443200 + k * 14 * 86400))}: {w[1] / len(w[0]):.0f}/d ${w[2] / len(w[0]):.0f} {w[3] / len(w[0]):+.0f}" for k, w in sorted(W.items())))
        L = [x for x in O if x[0] >= 1787443200 + 112 * 86400]; big = sorted((x[2] for x in L), reverse=True); print("     since 13 Dec:", len(L), "rungs, in plus", f"{np.mean([x[2] > 0 for x in L]):.0%}", f"${sum(x[1] for x in L):.0f} -> {sum(big):+.0f}, without the 3 best {sum(big[3:]):+.0f}")
