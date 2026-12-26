"""First orders by week: how many, how much. python trend.py"""
import collections, time
from concurrent.futures import ProcessPoolExecutor
from again import job, WS, LAD
if __name__ == "__main__":
    with ProcessPoolExecutor(3) as ex: Z = list(ex.map(job, [(w, nm) for nm in LAD for w in WS]))
    for nm in LAD:
        D = collections.defaultdict(lambda: [0, 0., 0.])
        for n, o in Z:
            if n != nm: continue
            for x in o:
                if x[0] == 1: k = time.strftime("%Y-%m-%d", time.gmtime(x[1])); d = D[k]; d[0] += 1; d[1] += x[2]; d[2] += x[3]
        W = collections.defaultdict(lambda: [0, 0, 0., 0.])
        for k, v in D.items(): w = W[int((time.mktime(time.strptime(k, "%Y-%m-%d")) - 1787443200) // (14 * 86400))]; w[0] += 1; w[1] += v[0]; w[2] += v[1]; w[3] += v[2]
        print(nm, " | ".join(f"{time.strftime('%d %b', time.gmtime(1787443200 + k * 14 * 86400))}: {w[1] / w[0]:.0f} a day ${w[2] / w[0]:.0f} {w[3] / w[0]:+.0f}" for k, w in sorted(W.items())))
