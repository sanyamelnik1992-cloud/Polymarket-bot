"""REAL purchases of ten strangers' bots of cheap bids (their whole public history), by the side that one event can end. python realside.py"""
import collections, glob, gzip, json, re, sys, time
import numpy as np
from common import t_by
N = ("cid", "s", "avg", "n", "real", "tot", "fees", "t0", "t1", "status", "title", "ev", "end", "cur", "cost")
def sport(ev):
    p = re.match(r"^[a-z0-9]+", ev or ""); p = p.group(0) if p else "?"
    return {"nba": "nba", "wnba": "basketball", "ncaab": "basketball", "cbb": "basketball", "cwbb": "basketball", "euroleague": "basketball", "nfl": "nfl", "cfb": "nfl", "nhl": "hockey", "khl": "hockey", "shl": "hockey", "ahl": "hockey", "mlb": "baseball", "atp": "tennis", "wta": "tennis",
            "cs2": "esports", "lol": "esports", "dota2": "esports", "val": "esports", "codmw": "esports", "mlbb": "esports", "sc2": "esports", "ow": "esports", "r6": "esports"}.get(p)
def dies(t):
    """0 / 1 = the side that one event ends, None = neither"""
    if re.search(r"O/U|Over/Under|over/under", t): return 1
    if re.search(r"Both Teams to Score|both teams to score|BTTS", t): return 1
    if re.search(r"xact [Ss]core", t): return 0
    if re.search(r"highest temperature|lowest temperature", t): return 1 if re.search(r"or higher|or below|or lower", t) else 0
    return None
rows = []
for f in sorted(glob.glob("wp/*.json.gz")):
    d = json.load(gzip.open(f)); tk = {(x[1], int(x[2]), x[6]) for x in d["taker"]}; C = {(x[0], int(x[1])): dict(zip(N, x)) for x in d["closed"] + d["open"]}; P = collections.defaultdict(list)
    for x in d["all"]:
        if x[3] == "BUY": P[x[1], int(x[2])].append(x)
    for k, v in P.items():
        r = C.get(k)
        if not r or r["tot"] is None: continue
        mk = [x for x in v if (x[1], int(x[2]), x[6]) not in tk]; n, q = sum(x[5] for x in v), sum(x[5] * x[4] for x in v)
        if not mk or q / n > .21 or len(mk) < len(v) * .8: continue
        cur = float(r["cur"] or 0); st = r["status"]; rows.append(dict(w=f[3:9], t=min(x[0] for x in v), q=q, pnl=float(r["tot"]), ev=v[0][8] or "", title=v[0][7] or "", s=k[1], sp=sport(v[0][8]), open=st == "OPEN", p=q / n))
print(len(rows), "positions of cheap maker purchases,", sum(r["open"] for r in rows), "listed as open;", round(sum(r["q"] for r in rows)), "$ in,", round(sum(r["pnl"] for r in rows)), "$ result;", time.strftime("%d %b", time.gmtime(min(r["t"] for r in rows))), "-", time.strftime("%d %b", time.gmtime(max(r["t"] for r in rows))))
soc = re.compile(r"^(epl|lal|bun|fl1|sea|ucl|uel|mls|bra|arg|mex|por|ned|tur|sco|bel|den|swe|nor|jap|kor|chi|aus|saud|spl|elc|es2|it2|ger|fr2|col|ecu|per|uru|rus|ukr|cze|gre|pol|rom|cro|sui|aut|isr|ind|cyp|egy|mar|fif|wcq|afc|caf|con|cop|cdr|dfb|efl|fac|uef|j1|k1|csl|ere|sud|lib|itc|ssc)")
def line(nm, L):
    if len(L) < 5: return
    q, g = np.array([r["q"] for r in L]), np.array([r["pnl"] for r in L]); z = np.sort(g); print(f"{nm:46s}{len(L):5d} ${q.sum():7.0f} {g.sum():+8.0f} ({g.sum() / q.sum():+5.0%}, t by event {t_by(g, [r['ev'] for r in L]):4.1f}) plus {np.mean(g > 0):4.0%} | without 5 best {z[:-5].sum():+7.0f} | a purchase ${np.median(q):.1f}")
def split(nm, L):
    line(nm, L); A = [r for r in L if dies(r["title"]) is not None]; line("   side one event ends", [r for r in A if dies(r["title"]) == r["s"]]); line("   the other side of those markets", [r for r in A if dies(r["title"]) != r["s"]]); line("   markets without such a side", [r for r in L if dies(r["title"]) is None])
if __name__ == "__main__":
    split("all", rows); sc = [r for r in rows if r["sp"] is None and (soc.match(r["ev"]) or re.search(r"^\w{2,5}-\w{2,4}-\w{2,4}-20\d\d-", r["ev"]))]; split("soccer (by the name of the event)", sc)
    for s in ("nba", "nfl", "hockey", "tennis", "esports", "basketball", "baseball"): split(s, [r for r in rows if r["sp"] == s])
    w = [r for r in rows if "temperature" in r["title"]]; split("temperature", w); rest = [r for r in rows if r["sp"] is None and r not in sc and "temperature" not in r["title"]]; line("the rest", rest); line("   Yes", [r for r in rest if r["s"] == 0]); line("   No", [r for r in rest if r["s"] == 1])
    print("by wallet, temperature:", {k: (sum(1 for r in w if r["w"] == k), round(sum(r["q"] for r in w if r["w"] == k)), round(sum(r["pnl"] for r in w if r["w"] == k))) for k in sorted({r["w"] for r in w})})
    print("--- by wallet")
    for k in sorted({r["w"] for r in rows}):
        L = [r for r in rows if r["w"] == k]; line(k + " " + time.strftime("%d %b", time.gmtime(min(r["t"] for r in L))), L)
        for nm, g in (("soccer", sc), ("esports", [r for r in rows if r["sp"] == "esports"]), ("nba", [r for r in rows if r["sp"] == "nba"]), ("other sports", [r for r in rows if r["sp"] not in (None, "esports", "nba")]), ("temperature", w), ("rest", rest)):
            ids = {id(x) for x in g}; line("      " + nm, [r for r in L if id(r) in ids])
    print("--- by month")
    for m in sorted({time.strftime("%m", time.gmtime(r["t"])) for r in rows}): line(m, [r for r in rows if time.strftime("%m", time.gmtime(r["t"])) == m])
