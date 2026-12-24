import sys; sys.argv = ["x", "f"]; sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/deadline/")
import money as M, pandas as pd, numpy as np, datetime as dt
D = M.e.D; ts = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()
def walk(d, W, kt=6):
    d = d.sort_values("te"); keep, op, cash = [], [], W
    for r in d.itertuples():
        for o in [o for o in op if o[0] <= r.te]: cash += o[3]; op.remove(o)
        if any(o[1] == r.theme for o in op) or sum(o[2] == r.topic for o in op) >= kt or r.cost > cash: continue
        cash -= r.cost; op.append((r.tout, r.theme, r.topic, r.cost + r.pnl)); keep.append(r.Index)
    return d.loc[keep]
P = {"A": (ts(2024, 10, 1), ts(2026, 4, 30)), "B": (ts(2026, 5, 1), ts(2026, 9, 30)), "CF": (ts(2026, 10, 1), M.NOW)}
for W, N in ((300., 19), (1000., 63)):
    for k in ("A", "B", "CF"):
        d = pd.concat([pd.read_pickle(D + f"money_{a}_{N}.pkl") for a in k], ignore_index=True)
        w = walk(d, W); M.rep(f"wallet ${W:.0f} {'C + C2' if k == 'CF' else k}", w, *P[k], N)
        c = np.cumsum(w.sort_values("tout").pnl.to_numpy()); print("      deepest drawdown $", round((c - np.maximum.accumulate(np.r_[0, c])[1:]).min(), 1), "skipped for lack of cash / theme / topic:", len(d) - len(w))
