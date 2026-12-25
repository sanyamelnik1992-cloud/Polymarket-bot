"""The basketball rule on cricket chases.  python -I eval.py LAG [LAG ...]   (first purchase per match at which our side's chance, LAG s old, passes the rule)"""
import glob, json, os, pickle, sys, collections, datetime
import numpy as np
P = {p["slug"]: p for p in json.load(open("dl_pairs.json"))}; T20 = np.load("own20.npz")["P"]; T50 = np.load("own50.npz")["P"]
TR = {}
for f in sorted(glob.glob("tr/*.pkl")): TR.update(pickle.load(open(f, "rb")))
ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
MK = {m[0]: m for m in pickle.load(open("mk.pkl", "rb"))}
RULES = [(.98, .01, .90, .985), (.99, .005, .95, .995)]
def chase_first(p, a):
    """which outcome (0 / 1) bats second"""
    # the side whose score line shows a target or that batted second: ESPN's score of the chasing side has 'target' in it
    s = [str(t[5] or "") for t in p["teams"]]; k = [i for i in (0, 1) if "target" in s[i]]
    if len(k) != 1:
        k = [i for i in (0, 1) if "/" in s[i] and p["sum"] and "wkt" in p["sum"] and str(p["teams"][i][4]).lower() == "true"]          # won by wickets = the winner chased
        if len(k) != 1 and p["sum"] and " run" in p["sum"]: k = [i for i in (0, 1) if str(p["teams"][i][4]).lower() == "false"]       # won by runs = the loser chased
    if len(k) != 1: return None
    return k[0] if p["first0"] else 1 - k[0]
R, why = [], collections.Counter()
for s, p in P.items():
    f = os.path.join("pbp", p["espn"] + ".npy"); mk = MK.get(s)
    if mk is None or mk[13] not in TR: why["no trades"] += 1; continue
    if not os.path.exists(f): why["no pbp file"] += 1; continue
    a = np.load(f)
    if not len(a) or (a[:, 0] > 0).mean() < .9: why["no ball times"] += 1; continue
    ch = chase_first(p, a)
    if ch is None: why["who chased?"] += 1; continue
    a = a[(a[:, 0] > 0) & (a[:, 1] >= 0) & (a[:, 2] >= 0)]
    if len(a) < 20: why["few balls"] += 1; continue
    a = a[np.argsort(a[:, 6], kind="stable")]; t = np.maximum.accumulate(a[:, 0]); lim = a[:, 4].max(); T = T20 if lim <= 130 else T50 if lim <= 310 else None
    if T is None: why["format"] += 1; continue
    fe = 1 if p["w"] else 0; r = np.clip(a[:, 1], 0, T.shape[1] - 1).astype(int); b = np.clip(a[:, 2], 0, T.shape[2] - 1).astype(int); w = np.clip(10 - a[:, 3], 0, 10).astype(int); pc = T[fe, r, b, w].astype(float)
    tr = TR[mk[13]]
    if tr is None or not len(tr): why["no late trades"] += 1; continue
    tr = tr[np.argsort(tr[:, 0], kind="stable")]; side = np.where(tr[:, 1] > 0, tr[:, 2], 1 - tr[:, 2]).astype(int); px = np.where(tr[:, 1] > 0, tr[:, 4], 1 - tr[:, 4])
    win = 0 if p["px"][0] == "1" else 1; why["ok"] += 1
    R.append(dict(slug=s, day=p["date"][:10], vol=p["vol"], ch=ch, win=win, t=t, pc=pc, tt=tr[:, 0], side=side, px=px, sz=tr[:, 3], buy=tr[:, 1] > 0, who=tr[:, 5], cls=(p["cls"] or {}).get("generalClassCard"), lim=lim, w=p["w"], end=t[-1], r=r, b=b, wk=w))
if __name__ == "__main__":
    print(len(P), dict(why)); pickle.dump(R, open("rows.pkl", "wb"), protocol=5)
    ag = [((x["pc"][-1] > .5) == (x["ch"] == x["win"])) for x in R]; print("last ball's chance agrees with the winner:", np.mean(ag), "of", len(ag))
    def run(R, lag, rules=RULES, shares=100, per=None, tail=0):
        out = []
        for x in R:
            j = np.searchsorted(x["t"], x["tt"] - lag, side="right") - 1; ok = (j >= 0) & (x["tt"] <= x["end"] + tail); q = np.where(j >= 0, x["pc"][np.maximum(j, 0)], .5); p_ = np.where(x["side"] == x["ch"], q, 1 - q); fee = .05 * x["px"] * (1 - x["px"]); g = np.zeros(len(q), bool)
            for need, edge, lo, hi in rules: g |= (p_ >= need) & (x["px"] >= lo - 1e-9) & (x["px"] <= hi + 1e-9) & (p_ - x["px"] - fee >= edge - 1e-9)
            k = np.nonzero(ok & g)[0]
            if len(k):
                i = k[0]; won = x["side"][i] == x["win"]; m = k[x["side"][k] == x["side"][i]]; take = np.minimum(np.cumsum(x["sz"][m]), shares); d = np.diff(np.r_[0, take]); c = (d * (x["px"][m] + fee[m])).sum(); n = d.sum()
                out.append((x["slug"], x["day"], won - x["px"][i] - fee[i], won, x["px"][i], p_[i], n, n * won - c, x["vol"], x["cls"], x["lim"], x["w"], x["side"][i] == x["ch"], x["sz"][m].sum()))
        return out
    def show(name, o):
        if not o: print(f"{name:34s} 0"); return
        e = np.array([z[2] for z in o]); lost = sum(1 - z[3] for z in o); usd = sum(z[7] for z in o); days = len({z[1] for z in o})
        print(f"{name:34s} {len(o):5d} bets {lost:3.0f} lost ({100*lost/len(o):.1f}%) price {np.mean([z[4] for z in o]):.3f} | {100*e.mean():+.2f} c t {e.mean()/(e.std()/len(e)**.5+1e-12):+.1f} | $ {usd:+8.1f} at <= 100 shares ({np.mean([z[6] for z in o]):.0f} on average), worst {min(z[7] for z in o):+.0f}")
    A = [x for x in R if x["day"] < "2026-06-01"]; B = [x for x in R if x["day"] >= "2026-06-01"]
    for lag in [float(z) for z in sys.argv[1:]] or [60.]:
        print(f"--- LAG {lag:.0f} s")
        for nm, S in (("A: Oct 2025 - May 2026", A), ("B: Jun - Dec 2026", B)):
            o = run(S, lag); show(nm + " all", o); show("     20 overs men", [z for z in o if z[10] <= 130 and not z[11]]); show("     20 overs women", [z for z in o if z[10] <= 130 and z[11]]); show("     50 overs", [z for z in o if z[10] > 130])
            show("     buying the chasing side", [z for z in o if z[12]]); show("     buying the defending side", [z for z in o if not z[12]])
