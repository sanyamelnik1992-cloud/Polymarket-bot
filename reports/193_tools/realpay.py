"""REAL cheap maker purchases of ten strangers' bots, result by the outcome of the market itself (positions list of the exchange is cut at 5 000). python realpay.py [TAG6]"""
import collections, glob, gzip, json, re, sys, time
import numpy as np
from common import t_by
from realside import sport, dies, soc
PAY = json.load(open("wp_pay.json"))
def load():
    rows, miss = [], collections.Counter()
    for f in sorted(glob.glob("wp/*.json.gz")):
        d = json.load(gzip.open(f)); tk = {(x[1], int(x[2]), x[6]) for x in d["taker"]}; P = collections.defaultdict(list); w = f[3:9]
        for x in sorted(d["all"]): P[x[1], int(x[2])].append(x)
        for k, v in P.items():
            b, s = [x for x in v if x[3] == "BUY"], [x for x in v if x[3] == "SELL"]
            mk = [x for x in b if (x[1], int(x[2]), x[6]) not in tk]
            if not mk: continue
            n, q = sum(x[5] for x in b), sum(x[5] * x[4] for x in b)
            if q / n > .21 or len(mk) < len(b) * .8: continue
            m = PAY.get(k[0]); miss[w, m is not None] += 1
            if m is None or not m[0] or len(m[0]) != 2: continue
            sold = min(n, sum(x[5] for x in s)); got = sum(x[5] * x[4] for x in s) * (sold / max(1e-9, sum(x[5] for x in s))) if s else 0.; val = m[0][k[1]]
            rows.append(dict(w=w, t=b[0][0], q=q, n=n, p=q / n, pnl=got + (n - sold) * val - q, sold=sold, val=val, done=bool(m[1]), ev=b[0][8] or "", title=b[0][7] or "", s=k[1], sp=sport(b[0][8]), smt=m[4], hold=m[5], end=m[3], vol=m[6], cid=k[0], ts=s[0][0] if s else None))
    return rows, miss
def line(nm, L):
    if len(L) < 5: return
    q, g = np.array([r["q"] for r in L]), np.array([r["pnl"] for r in L]); z = np.sort(g); print(f"{nm:46s}{len(L):5d} ${q.sum():7.0f} {g.sum():+8.0f} ({g.sum() / q.sum():+5.0%}, t by event {t_by(g, [r['ev'] for r in L]):4.1f}) plus {np.mean(g > 0):4.0%} | without 5 best {z[:-5].sum():+7.0f} | a purchase ${np.median(q):.1f}, sold {np.mean([r['sold'] > 0 for r in L]):.0%}")
def split(nm, L):
    line(nm, L); A = [r for r in L if dies(r["title"]) is not None]; line("   side one event ends", [r for r in A if dies(r["title"]) == r["s"]]); line("   the other side of those markets", [r for r in A if dies(r["title"]) != r["s"]]); line("   markets without such a side", [r for r in L if dies(r["title"]) is None])
def issoc(r): return r["sp"] is None and (soc.match(r["ev"]) or re.search(r"^\w{2,5}-\w{2,4}-\w{2,4}-20\d\d-", r["ev"]))
if __name__ == "__main__":
    rows, miss = load(); print({k: v for k, v in sorted(miss.items())}); print(len(rows), "purchases;", sum(not r["done"] for r in rows), "not decided yet (marked at the price)")
    split("all", rows); sc = [r for r in rows if issoc(r)]; split("soccer", sc)
    for s in ("nba", "nfl", "hockey", "tennis", "esports", "basketball", "baseball"): split(s, [r for r in rows if r["sp"] == s])
    w = [r for r in rows if "temperature" in r["title"]]; split("temperature", w); ids = {id(x) for x in sc + w}; rest = [r for r in rows if r["sp"] is None and id(r) not in ids]; line("the rest", rest); line("   Yes", [r for r in rest if r["s"] == 0]); line("   No", [r for r in rest if r["s"] == 1])
    print("--- by wallet")
    for k in sorted({r["w"] for r in rows}):
        L = [r for r in rows if r["w"] == k]; line(k + " " + time.strftime("%d %b", time.gmtime(min(r["t"] for r in L))), L)
        for nm, g in (("soccer", sc), ("esports", [r for r in rows if r["sp"] == "esports"]), ("nba", [r for r in rows if r["sp"] == "nba"]), ("other sports", [r for r in rows if r["sp"] not in (None, "esports", "nba")]), ("temperature", w), ("rest", rest)):
            z = {id(x) for x in g}; line("      " + nm, [r for r in L if id(r) in z])
    print("--- by month")
    for m in sorted({time.strftime("%m", time.gmtime(r["t"])) for r in rows}): line(m, [r for r in rows if time.strftime("%m", time.gmtime(r["t"])) == m])
