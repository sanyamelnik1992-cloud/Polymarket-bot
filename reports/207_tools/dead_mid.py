"""Soccer sides that one goal ends for good ("Under", "No" of both teams to score) against the others, for the middle and the cheap ladder, every later order of the second counted. python dead_mid.py EVENTS.json... -- JOINT.pkl..."""
import sys, json, math, pickle, collections, numpy as np
a = sys.argv[1:]; i = a.index("--"); EV, JO = a[:i], a[i + 1:]; TY = {}
for f in EV:
    for e in json.load(open(f)):
        for m in e[5]: TY[m[0]] = (m[8] or "?", m[1])
PR = (.60, .55, .50, .45, .40, .35, .30, .25, .20, .17, .15, .12, .10, .08, .06, .03, .02); LAD = {"mid": ((.20, 5., .50), (.12, 5., .42)), "cheap": ((.06, 10., .40), (.03, 8., .40), (.02, 6., .40))}
Z = sorted((x for f in JO for x in pickle.load(open(f, "rb")) if x[3].startswith("soccer")), key=lambda x: x[0]); days = len({int(x[0] // 86400) for x in Z}) or 1
def dead(ty, s): return s == 1 and ("total" in ty or "both_teams" in ty)
def kind(ty): return "totals" if "total" in ty and "team" not in ty else "team totals" if "team_total" in ty else "both score" if "both" in ty else "winner / draw" if ty in ("moneyline", "?") or "result" in ty else "spread" if "spread" in ty else "other"
for lad, RU in LAD.items():
    B = []; busy = set(); cap = 1e5 if lad == "mid" else 1e6
    for x in Z:
        if x[1] not in TY or x[9] >= cap: continue
        for p, usd, lo in RU:
            if x[6] < lo or (x[1], x[2], p) in busy: continue
            g = x[12][PR.index(p)]; k = min(max(5, math.floor(usd / p + 1e-9)), g)
            if k < 1: continue
            busy.add((x[1], x[2], p)); B.append((TY[x[1]][0], x[2], k * p, k * (x[10] - p), x[11], x[7] >= lo, x[5], x[4], x[0]))
    def show(nm, z):
        if not z: return
        E = collections.defaultdict(float)
        for r in z: E[r[4]] += r[3]
        e = np.array(list(E.values())); c = sum(r[2] for r in z); f = [r for r in z if r[5]]; cf = sum(r[2] for r in f) or 1
        print(f"   {nm:26s} {len(z):5d} ${c / days:6.2f} -> {sum(r[3] for r in z) / days:+7.2f} a day ({sum(r[3] for r in z) / c:+5.0%}, t {e.sum() / math.sqrt((e ** 2).sum()):+.1f}, won {np.mean([r[3] > 0 for r in z]):3.0%}) | first {len(f):5d} ({sum(r[3] for r in f) / cf:+5.0%}) later {len(z) - len(f):5d} ({(sum(r[3] for r in z) - sum(r[3] for r in f)) / ((c - cf) or 1):+5.0%})")
    print(f"{lad}: {len(B)} purchases on {days} days"); show("all", B)
    D, O = [r for r in B if dead(r[0], r[1])], [r for r in B if not dead(r[0], r[1])]; show("ended by one goal", D); show("open sides", O)
    for k in ("totals", "team totals", "both score", "winner / draw", "spread", "other"):
        show(k + ", dead", [r for r in D if kind(r[0]) == k]); show(k + ", open", [r for r in O if kind(r[0]) == k])
    show("dead, first half", [r for r in D if r[6]]); show("dead, minute 0-45", [r for r in D if r[7] < 45]); show("dead, minute 45-90", [r for r in D if 45 <= r[7] < 90]); show("dead, minute 90+", [r for r in D if r[7] >= 90])
