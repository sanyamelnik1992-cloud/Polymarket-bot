"""The added dollars themselves (twice the live stake minus the live stake), event by event: t, without the best five, weeks. python marg2.py"""
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    from marg import *
def ev(P):
    E = collections.defaultdict(lambda: [0., 0., 0])
    for x in P: E[x[3]][0] += x[1]; E[x[3]][1] += x[2]; E[x[3]][2] = int(x[0] // 604800)
    return E
SELL = {"soccer+rest": None}
for g in ("soccer+rest", "esports", "nba", "ufc", "nfl"):
    for name, r, cap in (("cheap", CH, 1e6), ("middle", MI, 1e5)):
        A, B = ev(play(G0[g], r, cap)), ev(play(G0[g], {p: 2 * u for p, u in r.items()}, cap)); D = {k: (B[k][0] - A[k][0] if k in A else B[k][0], B[k][1] - (A[k][1] if k in A else 0.), B[k][2]) for k in B}
        c, y = sum(v[0] for v in D.values()), np.array([v[1] for v in D.values()]); W = collections.defaultdict(float)
        for v in D.values(): W[v[2]] += v[1]
        top = np.sort(y)[::-1]; nz = np.abs(y) > 1e-6; h1 = sum(v[1] for v in D.values() if v[2] < 2948 + 0); ks = sorted(W); half = ks[len(ks) // 2]
        print(f"{g:12s}{name:7s} events {nz.sum():4d}, added ${c:5.0f} -> {y.sum():+6.0f} (t {y.sum() / math.sqrt((y ** 2).sum()):+.1f}), no best five {y.sum() - top[:5].sum():+6.0f}, no best ten {y.sum() - top[:10].sum():+6.0f}, weeks in plus {sum(v > 0 for v in W.values())}/{len(W)}, halves {sum(v for k, v in W.items() if k < half):+.0f} / {sum(v for k, v in W.items() if k >= half):+.0f}, losing events {np.mean(y[nz] < 0):.0%}")
