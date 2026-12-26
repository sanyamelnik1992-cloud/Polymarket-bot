import pickle, sys, numpy as np
Q = pickle.load(open("who2/pnl.pkl", "rb"))["pnl"]
k0 = [k for k in (Q[0][1]["1m"].get("data") or {}).get("points", [{}])[0]]; print(k0)
def ser(d, k="total_pnl"):
    P = (d.get("data") or {}).get("points") or []; return [p["timestamp"] for p in P], np.array([float(p.get(k) or 0) for p in P])
rows = []
for r, o in Q:
    t, v = ser(o["1m"], "position_pnl"); _, inc = ser(o["1m"], "wallet_income"); ta, va = ser(o["all"], "position_pnl")
    if len(v) < 3: rows.append((r, None)); continue
    d = np.diff(v); rows.append((r, (v[-1] - v[0], inc[-1] - inc[0], (d > 0).mean(), len(d), d.min(), d.max(), va[-1] if len(va) else np.nan, len(va))))
print("wallet | deep orders in 5 weeks, paid, gain there | last month: positions, rebates, days in plus, worst, best | all time, days")
for r, x in sorted(rows, key=lambda z: -(z[1][0] if z[1] else -1e9)):
    if x: print(f"{r[0]} | {r[1]:4d} ${r[2]:8.0f} {r[3]:+9.0f} | {x[0]:+10.0f} {x[1]:+8.0f} {x[2]:4.0%} of {x[3]} {x[4]:+8.0f} {x[5]:+8.0f} | {x[6]:+10.0f} {x[7]}")
    else: print(r[0], "no figures")
