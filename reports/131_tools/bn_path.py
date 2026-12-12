"""Binance 1 s closes around the end of a window, in bp against the Binance mean of [T-62, T-3] (a stand-in for the
Chainlink strike: Binance and Chainlink differ by a few bp), and the closing average so far ([end-62, end-3]).

    python bn_path.py KLINES.json[,KLINES2.json] WINDOW_START DURATION_S PUBLISHED_STRIKE FROM_S TO_S

KLINES.json = data-api.binance.vision /api/v3/klines?interval=1s (public)."""
import json, sys, math
files, T, dur, K, lo, hi = sys.argv[1].split(","), int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
cl = {}
for f in files:
    for k in json.load(open(f)):
        cl[k[0] // 1000] = float(k[4])
kb = sum(cl[s] for s in range(T - 62, T - 2) if s in cl) / len([s for s in range(T - 62, T - 2) if s in cl])
end = T + dur
cls = [s for s in range(end - 62, end - 2)]
print(f"Binance strike stand-in {kb:.4f}  published K {K}  (Binance - Chainlink at the start: {math.log(kb / K) * 1e4:+.2f} bp)")
run = [cl[s] for s in cls if s < T + lo and s in cl]     # closing seconds before FROM_S count too
for s in range(T + lo, T + hi + 1):
    if s not in cl:
        continue
    v = cl[s]
    if s in cls:
        run.append(v)
    avg = sum(run) / len(run) if run else float('nan')
    print(f"rel {s - T:4d}  bn {v:.4f}  vs bn-strike {math.log(v / kb) * 1e4:+6.2f} bp   closing avg so far {('%+6.2f' % (math.log(avg / kb) * 1e4)) if run else '   -  '} bp")
fin = sum(cl[s] for s in cls if s in cl) / len([s for s in cls if s in cl])
print(f"Binance closing mean [end-62, end-3] vs Binance strike: {math.log(fin / kb) * 1e4:+.2f} bp")
