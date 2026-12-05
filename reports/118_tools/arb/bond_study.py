import sys, json, time, re, random, math, calendar, os, urllib.error
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/arb")
from lib import *
import numpy as np, pandas as pd
random.seed(7)
GAP = 0.45
PATH_MK = f"{OUT}/closed_markets.json"
def ts_of(s):
    return calendar.timegm(time.strptime(s[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))
def list_closed():
    if os.path.exists(PATH_MK): return json.load(open(PATH_MK))
    out = []
    t0 = calendar.timegm((2026, 10, 10, 0, 0, 0)); T1 = calendar.timegm((2026, 12, 4, 12, 0, 0)); step = 5 * 86400
    while t0 < T1:
        a_ = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)); b_ = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(min(t0 + step, T1)))
        off = 0
        while off < 1500:
            try:
                d = http(f"{GAMMA}/markets?closed=true&order=volumeNum&ascending=false&end_date_min={a_}&end_date_max={b_}&volume_num_min=30000&limit=100&offset={off}", gap=GAP)
            except urllib.error.HTTPError as e:
                print("list stop", a_, off, e.code); break
            if not d: break
            for m in d:
                ev = (m.get("events") or [{}])[0]
                out.append({"cid": m.get("conditionId"), "q": m.get("question"), "slug": m.get("slug"), "ev": ev.get("slug") or m.get("slug"),
                            "tokens": m.get("clobTokenIds"), "outs": m.get("outcomes"), "op": m.get("outcomePrices"), "closed": m.get("closedTime"),
                            "end": m.get("endDate"), "vol": m.get("volumeNum"), "rate": (m.get("feeSchedule") or {}).get("rate"), "uma": m.get("umaResolutionStatus")})
            off += 100
            if len(d) < 100: break
        print("window", a_, "markets so far", len(out), flush=True)
        t0 += step
    json.dump(out, open(PATH_MK, "w")); return out
allm = list_closed()
print("closed markets listed:", len(allm))
EXC = re.compile(r"up-or-down|updown")
ms = []
for m in allm:
    if not m["closed"] or not m["tokens"] or EXC.search(m["slug"] or "") or EXC.search(m["ev"] or ""): continue
    try:
        op = [float(x) for x in json.loads(m["op"])]; toks = json.loads(m["tokens"])
    except Exception: continue
    if len(op) != 2 or len(toks) != 2: continue
    w = [i for i, x in enumerate(op) if x >= 0.99]
    if len(w) != 1: continue
    m["win"] = w[0]; m["cts"] = ts_of(m["closed"]); ms.append(m)
print("usable (binary, clear winner, not short-crypto):", len(ms))
byev = {}
for m in ms: byev.setdefault(m["ev"], []).append(m)
evs = sorted(byev, key=lambda e: -max(x["vol"] or 0 for x in byev[e]))
step = max(1, len(evs) // 700)
pick = []
for e in evs[::step]:
    pick += sorted(byev[e], key=lambda x: -(x["vol"] or 0))[:3]
print("events", len(evs), "sampled events", len(evs[::step]), "markets", len(pick))
TAUS = [0.5, 1, 2, 4, 8, 16, 24, 48, 96]
rows = []; nfail = 0; t0 = time.time()
for k, m in enumerate(pick):
    tok0 = json.loads(m["tokens"])[0]
    try:
        d = http(f"{CLOB}/prices-history?market={tok0}&startTs={m['cts'] - 8 * 86400}&endTs={m['cts'] + 1800}&fidelity=10", gap=GAP)
        h = d.get("history", [])
    except Exception:
        h = []
    if len(h) < 5:
        nfail += 1; continue
    tt = np.array([x["t"] for x in h]); pp = np.array([x["p"] for x in h], dtype=float)
    for tau in TAUS:
        ts = m["cts"] - tau * 3600
        i = np.searchsorted(tt, ts, side="right") - 1
        if i < 0 or ts - tt[i] > 4 * 3600: continue
        p0 = pp[i]
        for side in (0, 1):
            ps = p0 if side == 0 else 1 - p0
            if ps >= 0.90:
                rows.append(dict(cid=m["cid"], ev=m["ev"], slug=m["slug"], tau=tau, side=side, p=ps, win=int(m["win"] == side), rate=m["rate"] or 0.05, vol=m["vol"], cts=m["cts"]))
    if k % 100 == 0: print("progress", k, len(pick), "rows", len(rows), "fail", nfail, "%.0fs" % (time.time() - t0), flush=True)
df = pd.DataFrame(rows); df.to_pickle(f"{OUT}/bond_rows.pkl")
print("history ok for", len(pick) - nfail, "of", len(pick), "rows", len(df))
# ---------- analysis
def cl_se(x, g):
    x = np.asarray(x, float); m = x.mean(); r = x - m
    s = pd.Series(r).groupby(np.asarray(g)).sum()
    return math.sqrt((s ** 2).sum()) / len(x)
df["ask"] = np.minimum(df.p + 0.01, 0.999)
df["fee"] = df.rate * df.ask * (1 - df.ask)
df["pnl"] = np.where(df.win == 1, 1 - df.ask, -df.ask) - df.fee
df["pnl_mid"] = np.where(df.win == 1, 1 - df.p, -df.p)
df["ret"] = df.pnl / df.ask
bins = [0.90, 0.95, 0.97, 0.98, 0.99, 0.995, 1.001]
df["b"] = pd.cut(df.p, bins, right=False)
for tau in (1, 4, 24, 96):
    d = df[df.tau == tau]
    print(f"\n=== entry tau={tau}h before resolution; ask = p+1c (cap .999) + fee; one entry per market-side")
    out = []
    for b, g in d.groupby("b", observed=True):
        if len(g) < 5: continue
        loss = (1 - g.win).sum()
        out.append((str(b), len(g), g.ev.nunique(), round(g.p.mean(), 4), round(g.win.mean(), 4), int(loss), round(g.pnl_mid.mean() * 100, 3), round(g.pnl.mean() * 100, 3), round(cl_se(g.pnl, g.ev) * 100, 3),
                    round(g.ret.mean() * 100, 3), round(g.ret.mean() * 365 * 24 / tau * 100, 0)))
    print(pd.DataFrame(out, columns=["bucket", "n", "events", "mean_p", "win", "losses", "ev_mid_c", "ev_net_c", "se_c", "ret_pct", "annual_pct"]).to_string(index=False))
# walk-forward on the main bucket
print("\n=== walk-forward (split by resolution time) bucket [0.97,0.995) , tau 4/24h")
for tau in (4, 24):
    d = df[(df.tau == tau) & (df.p >= 0.97) & (df.p < 0.995)].sort_values("cts")
    if len(d) < 20: continue
    half = d.cts.median()
    for nm, g in (("early", d[d.cts <= half]), ("late", d[d.cts > half])):
        print(tau, nm, "n", len(g), "events", g.ev.nunique(), "win", round(g.win.mean(), 4), "ev_net_c", round(g.pnl.mean() * 100, 3), "se_c", round(cl_se(g.pnl, g.ev) * 100, 3), "losses", int((1 - g.win).sum()))
print("\nLOSSES at p>=0.97, tau<=24h (unique market):")
L = df[(df.p >= 0.97) & (df.tau <= 24) & (df.win == 0)].drop_duplicates("cid")
print(len(L), "of", df[(df.p >= 0.97) & (df.tau <= 24)].cid.nunique(), "markets")
for _, r in L.sort_values("vol", ascending=False).head(14).iterrows(): print("  ", r.slug[:60], "tau", r.tau, "p %.3f" % r.p, "vol %.0f" % r.vol)
