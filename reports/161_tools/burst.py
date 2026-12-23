"""Does a burst of the last 10 minutes (or a move against the side) make the honest odds worse than the plain table says? Crossing odds of a level z away, by minutes left."""
import sys, os, datetime
import numpy as np
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hist
hist.dl = sys.argv[1]
def run(sym):
    t0, c = hist.load(sym); lc = np.log(c); r = np.diff(lc, prepend=np.nan); r2 = np.where(np.isfinite(r), r * r, 0.0); ok = np.isfinite(r).astype(float); cs, cn = np.cumsum(r2), np.cumsum(ok)
    sig = lambda i, w: np.sqrt((cs[i] - cs[i - w]) / np.maximum(cn[i] - cn[i - w], 1) / 60)
    o = []; d = datetime.date(2023, 1, 3)
    while d <= datetime.date(2026, 10, 31):
        E = int(datetime.datetime(d.year, d.month, d.day, 12, tzinfo=hist.NY).timestamp()); ie = (E - 60 - t0) // 60; idx = ie - np.arange(120, 0, -1)
        if idx[0] - 400 > 0 and np.isfinite(lc[idx]).all() and np.isfinite(lc[ie]):
            s = np.maximum(sig(idx, 360), 0.87 * sig(idx, 60)); tau = np.arange(7200, 0, -60.0)
            o.append(np.column_stack([(lc[ie] - lc[idx]) / (s * np.sqrt(tau)), sig(idx, 10) / s, (lc[idx] - lc[idx - 10]) / (s * np.sqrt(600.0)), tau, np.full(120, d.weekday())]))
        d += datetime.timedelta(days=1)
    return np.vstack(o)
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: M = np.vstack(list(ex.map(run, ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"])))
    mv, rat, mom, tau, wd = M.T
    for z in (2.5, 3.0):
        print(f"\nz = {z}: шанс, что уровень будет перейдён, %")
        for a, b, n in ((3600, 7201, "120-60 мин"), (600, 3600, "60-10 мин"), (60, 600, "10-1 мин")):
            k = (tau >= a) & (tau < b); two = lambda q: 100 * ((mv[q] > z).mean() + (mv[q] < -z).mean()) / 2
            print(f"  {n}: все {two(k):.2f} | всплеск последних 10 мин к сигме: " + ", ".join(f"{lo}-{hi}: {two(k & (rat >= lo) & (rat < hi)):.2f} ({100*(k & (rat >= lo) & (rat < hi)).sum()/k.sum():.0f}%)" for lo, hi in ((0, .5), (.5, .8), (.8, 1.1), (1.1, 1.5), (1.5, 9))))
            # the level is below (loses on a fall): momentum of the last 10 min toward it or away
            f = lambda q: 100 * (mv[q] < -z).mean(); g = lambda q: 100 * (mv[q] > z).mean()
            print("      последние 10 мин цена шла к уровню / от уровня: " + ", ".join(f"{lo}..{hi}σ: {(f(k & (mom >= lo) & (mom < hi)) + g(k & (-mom >= lo) & (-mom < hi)))/2:.2f}" for lo, hi in ((-9, -1.5), (-1.5, -.5), (-.5, .5), (.5, 1.5), (1.5, 9))))
            print(f"      будни {two(k & (wd < 5)):.2f}, выходные {two(k & (wd >= 5)):.2f}")
