import json, os, time, math, collections, subprocess, datetime as dt, sys
import numpy as np
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
t0 = time.time()
while time.time() - t0 < 240 and "done files" not in open(D + "cache/fetch2.log").read(): time.sleep(10)
print("fetch log:", open(D + "cache/fetch2.log").read().strip().replace("\n", " | "), "| files", len(os.listdir(D + "cache/hp")), flush=True)
# ---- 1) weekly / monthly hit calibration (reuse hit_analyze)
out = subprocess.run([sys.executable, D + "hit_analyze.py"], capture_output=True, text=True).stdout
i = out.find("== hit_w")
print(out[:out.find("== hit_d")][:300]); print(out[i:])
# ---- 2) underdog (late-window longshot) test on daily 'above' ladders, walk-forward, by direction
obs = json.load(open(D + "cache/hist_obs.json"))
def cl_se(v, cl):
    v = np.asarray(v, float); n = len(v)
    if n < 3: return float("nan")
    m = v.mean(); d = collections.defaultdict(float)
    for a, c in zip(v, cl): d[c] += a - m
    g = len(d); return math.sqrt(sum(x * x for x in d.values())) / n * math.sqrt(g / max(g - 1, 1))
days = sorted({o["day"] for o in obs}); split = days[len(days) // 2]
def U(sel, cost):
    pu = np.array([1 - o["pf"] for o in sel]); yu = np.array([1 - o["yf"] for o in sel]); cl = [o["day"] for o in sel]
    pnl = yu - pu - cost - 0.01 * pu * (1 - pu)
    return len(sel), len(set(cl)), pu.mean(), yu.mean(), pnl.mean(), cl_se(pnl, cl)
print("\nUNDERDOG test (buy the side priced pu in [lo,hi] at H hours before expiry, cost +1 c): pnl per share, clustered by expiry day; split", split)
print("   H   band         ALL n days  price  win   pnl/sh (SE) t  | EARLY n pnl (SE) | LATE n pnl (SE) | up-bets n pnl | down-bets n pnl")
for H in (1, 2, 3, 6, 12):
    for lo, hi in ((0.02, 0.08), (0.04, 0.15)):
        sel = [o for o in obs if o["H"] == H and lo <= 1 - o["pf"] < hi]
        if len(sel) < 25: continue
        a = U(sel, 0.01); e = U([o for o in sel if o["day"] <= split], 0.01); l = U([o for o in sel if o["day"] > split], 0.01)
        up = [o for o in sel if not o["fav_yes"]]; dn = [o for o in sel if o["fav_yes"]]
        fu = U(up, 0.01) if len(up) > 5 else (0, 0, 0, 0, float("nan"), 0); fd = U(dn, 0.01) if len(dn) > 5 else (0, 0, 0, 0, float("nan"), 0)
        print(f"{H:4d}  {lo:.2f}-{hi:.2f}  {a[0]:5d} {a[1]:4d} {a[2]:.3f} {a[3]:.3f} {a[4]:+.4f} ({a[5]:.4f}) t={a[4] / a[5] if a[5] > 0 else float('nan'):4.1f} | {e[0]:4d} {e[4]:+.4f} ({e[5]:.4f}) | {l[0]:4d} {l[4]:+.4f} ({l[5]:.4f}) | {fu[0]:4d} {fu[4]:+.4f} | {fd[0]:4d} {fd[4]:+.4f}")
# pooled over H in 1..6 (non-independent, clustered by day)
sel = [o for o in obs if o["H"] in (1, 2, 3, 6) and 0.03 <= 1 - o["pf"] < 0.15]
a = U(sel, 0.01); print(f"POOLED H=1,2,3,6 pu 0.03-0.15: n={a[0]} days={a[1]} price={a[2]:.3f} win={a[3]:.3f} pnl/sh={a[4]:+.4f} (SE {a[5]:.4f}) t={a[4] / a[5]:.1f}")
# ---- 3) live book depth on near-certain side of today's far strikes (capacity)
evs = json.load(open(D + "cache/live_events.json"))
cands = []
for e in evs:
    s = e["slug"]
    if s in ("bitcoin-above-on-december-5-2026", "bitcoin-above-on-december-6-2026", "what-price-will-bitcoin-hit-on-december-5-2026", "ethereum-above-on-december-6-2026"):
        for m in e["markets"]:
            if m.get("closed"): continue
            try: toks = json.loads(m["clobTokenIds"]); op = json.loads(m["outcomePrices"])
            except Exception: continue
            y = float(op[0]); 
            if 0.004 <= y <= 0.06: cands.append((s, m.get("groupItemTitle"), toks[1], y))
print("\nCAPACITY: depth of the No side (buy at asks) for far strikes now; shares and $ within 1 c of best ask")
for s, git, tok, y in cands[:12]:
    r = subprocess.run(["curl", "-sS", "--compressed", "-m", "40", "-A", "research-client", f"https://clob.polymarket.com/book?token_id={tok}"], capture_output=True, text=True).stdout
    try: b = json.loads(r)
    except Exception: continue
    asks = sorted([(float(x["price"]), float(x["size"])) for x in b.get("asks", [])])
    if not asks: continue
    best = asks[0][0]; near = [(p, q) for p, q in asks if p <= best + 0.01]
    print(f"  {s[:34]:34s} {git:>10s} yes~{y:.3f} best No ask {best:.3f}  shares<=+1c {sum(q for p, q in near):8.0f}  $ {sum(p * q for p, q in near):8.0f}")
    time.sleep(0.3)
