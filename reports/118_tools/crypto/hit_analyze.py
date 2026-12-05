"""Calibration of daily / weekly / monthly 'hit' (touch) ladders from CLOB prices-history; clustered by event."""
import json, os, math, collections, datetime as dt, sys
import numpy as np
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
evh = json.load(open(D + "cache/hist_events_hit.json"))
rows = []
for slug, mk in evh.items():
    coin = "bitcoin" if "bitcoin" in slug else "ethereum"
    kind = "hit_d" if "-hit-on-" in slug else ("hit_m" if "-hit-in-" in slug else "hit_w")
    for m in mk:
        if not m["tok"] or not m["end"] or len(m["op"]) != 2 or not m["start"]: continue
        if m["op"][0] in ("1", "1.0") and m["op"][1] in ("0", "0.0"): y = 1
        elif m["op"][0] in ("0", "0.0") and m["op"][1] in ("1", "1.0"): y = 0
        else: continue
        fn = D + f"cache/hp/{m['tok'][:24]}.json"
        if not os.path.exists(fn): continue
        h = json.load(open(fn))
        if not h: continue
        end = dt.datetime.fromisoformat(m["end"].replace("Z", "+00:00")).timestamp()
        st = dt.datetime.fromisoformat(m["start"].replace("Z", "+00:00")).timestamp()
        dirn = "dn" if "↓" in (m["git"] or "") else "up"
        rows.append(dict(ev=slug, coin=coin, kind=kind, K=m["K"], dir=dirn, y=y, start=st, end=end, ts=np.array([x["t"] for x in h], float), ps=np.array([x["p"] for x in h], float)))
print("hit markets with history", len(rows), collections.Counter(r["kind"] for r in rows), "events", len({r["ev"] for r in rows}))
HS = {"hit_d": [20, 12, 6, 3, 1], "hit_w": [120, 72, 48, 24, 12, 6], "hit_m": [336, 168, 72, 24]}
obs = []
for r in rows:
    for H in HS[r["kind"]]:
        te = r["end"] - H * 3600
        if te < r["start"] + 3600: continue
        i = np.searchsorted(r["ts"], te, side="right") - 1
        if i < 0 or te - r["ts"][i] > 5400: continue
        obs.append(dict(ev=r["ev"], kind=r["kind"], coin=r["coin"], dir=r["dir"], H=H, p=float(r["ps"][i]), y=r["y"], K=r["K"]))
print("observations", len(obs))
def cl_se(vals, cl):
    vals = np.asarray(vals, float); n = len(vals)
    if n < 3: return float("nan")
    m = vals.mean(); d = collections.defaultdict(float)
    for v, c in zip(vals, cl): d[c] += v - m
    g = len(d); return math.sqrt(sum(x * x for x in d.values())) / n * math.sqrt(g / max(g - 1, 1))
FEE = lambda q: 0.01 * q * (1 - q)
B = [(0.005, 0.03), (0.03, 0.07), (0.07, 0.15), (0.15, 0.30), (0.30, 0.50), (0.50, 0.70), (0.70, 0.85), (0.85, 0.95), (0.95, 0.995)]
for kind in ("hit_d", "hit_w", "hit_m"):
    print(f"\n== {kind}: Yes price bucket vs realised touch rate (edge = rate - price; negative = longshot overpriced). cost for shorting Yes (buying No) = 0.5 c")
    print("  H   bucket       n  events  price   rate   edge  (SE)   | short-Yes pnl/sh (SE) t | up: n edge | dn: n edge")
    for H in HS[kind]:
        for lo, hi in B:
            sel = [o for o in obs if o["kind"] == kind and o["H"] == H and lo <= o["p"] < hi]
            if len(sel) < 12: continue
            p = np.array([o["p"] for o in sel]); y = np.array([o["y"] for o in sel]); cl = [o["ev"] for o in sel]
            se = cl_se(y - p, cl)
            pnl_s = p - y - 0.005 - np.array([FEE(1 - x) for x in p])        # buy No at (1-p)+0.005
            se2 = cl_se(pnl_s, cl)
            up = [o for o in sel if o["dir"] == "up"]; dn = [o for o in sel if o["dir"] == "dn"]
            e_up = np.mean([o["y"] - o["p"] for o in up]) if up else float("nan"); e_dn = np.mean([o["y"] - o["p"] for o in dn]) if dn else float("nan")
            print(f"{H:4d}  {lo:.3f}-{hi:.3f} {len(sel):4d} {len({o['ev'] for o in sel}):4d}   {p.mean():.3f} {y.mean():.3f} {y.mean() - p.mean():+.3f} ({se:.3f}) | {pnl_s.mean():+.4f} ({se2:.4f}) t={pnl_s.mean() / se2 if se2 > 0 else float('nan'):5.1f} | {len(up):3d} {e_up:+.3f} | {len(dn):3d} {e_dn:+.3f}")
