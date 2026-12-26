"""Fit of the live bot's chance: minute, gold lead, strength before the game. Checks it on games after 20 Jan 2026 with a fit on the games before, writes model.json with a fit on all games before 1 Oct 2026."""
import sys, json, numpy as np, calendar, time
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/scripts")
from model import feats, fit, prob, KN, KC
z = np.load("/tmp/claude-0/s/591621585521/scratchpad/night/agents/esports/dl/hist.npz"); R = z["R"]; R = R[(R[:, 1] >= 1)]; d = lambda s: calendar.timegm(time.strptime(s, "%Y-%m-%d")); print(R.shape, time.strftime("%Y-%m-%d", time.gmtime(R[:, 16].min())), time.strftime("%Y-%m-%d", time.gmtime(R[:, 16].max())))
F = feats(R[:, 1], R[:, 2], R[:, 3], R[:, 4:14], np.nan_to_num(R[:, 14]), False, False); y = R[:, 15]; a = R[:, 16] < d("2026-01-20"); b = fit(F[a], y[a]); T = ~a; p = prob(F[T], b); lead = np.maximum(p, 1 - p); won = np.where(p >= .5, y[T], 1 - y[T]); g = R[T, 0]
for lo, hi in ((.5, .6), (.6, .8), (.8, .9), (.9, .95), (.95, .97), (.97, .98), (.98, .99), (.99, .995), (.995, 1.01)):
    k = (lead >= lo) & (lead < hi); print(f"said {lo:.3f}-{min(hi, 1):.3f}: {k.sum():7d} minutes of {len(np.unique(g[k])):5d} games, said {lead[k].mean():.4f}, won {won[k].mean():.4f}")
for q in (.95, .98, .99):                                   # the first minute of each game at >= q
    k = np.flatnonzero(lead >= q); _, i = np.unique(g[k], return_index=True); k = k[i]; print(f"first minute at >= {q}: {len(k)} of {len(np.unique(g))} games, lost {1 - won[k].mean():.4f} (said {1 - lead[k].mean():.4f}), minute {np.median(R[T][k, 1]):.0f}, minutes to the end {np.median(R[T][k, 17] / 60 - R[T][k, 1]):.0f}")
b = fit(F, y); e = feats(np.zeros(1), np.zeros(1), np.zeros(1), np.zeros((1, 10)), np.ones(1), False, False) - feats(np.zeros(1), np.zeros(1), np.zeros(1), np.zeros((1, 10)), np.zeros(1), False, False); c0 = float((e @ b)[0])
json.dump({"what": "Dota 2: chance of the radiant side from minute, gold lead and the price before the game (reports/187); 45 611 league games Jan 2025 - Sep 2026", "KN": KN.tolist(), "KC": KC.tolist(), "c0": round(c0, 6), "b": [round(float(x), 6) for x in b]}, open("model.json", "w")); print("c0", c0, len(b), "weights")
