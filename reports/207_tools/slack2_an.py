import pickle, collections, math, sys, random, numpy as np
from top2 import grp
from slack_an import play, line, USD, Z, DAYS
def life(P, share, keep, stop=30., cap=60., days=14, n=400, seed=5):
    """a fortnight from a random day: part of the purchases caught, part of every gain kept; the end at -$30"""
    rnd = random.Random(seed); D = collections.defaultdict(list)
    for x in P: D[int(x[0] // 86400)].append(x)
    d0, d1 = min(D), max(D); out = []
    for _ in range(n):
        a = rnd.randint(d0, d1 - days); v = 0.; hit = False
        for d in range(a, a + days):
            for x in D.get(d, ()):
                if rnd.random() > share: continue
                v += x[2] * keep if x[2] > 0 else x[2]
                if v <= -stop: hit = True; break
            if hit: break
        out.append((v, hit))
    return np.mean([x[0] for x in out]) / days, np.mean([x[1] for x in out])
if __name__ == "__main__":
    for name, L in (("28 / 28 / 28 (live)", (.28, .28, .28)), ("24 / 24 / 24", (.24,) * 3), ("28 / 20 / 20", (.28, .20, .20)), ("20 / 20 / 20", (.20, .20, .20)), ("16 / 16 / 16", (.16,) * 3), ("20 / 10 / 10", (.20, .10, .10))):
        Lm = dict(zip((.06, .03, .02), L)); P, Q = play(Z, tuple(USD), Lm, modes="S"), play(Z, tuple(USD), Lm)
        print(f"{name:22s} first {line(P)}\n{'':22s} every {line(Q)}"); print(f"{'':22s} a fortnight, 30 % caught, half of a gain: first ${life(P, .3, .5)[0]:+.1f} a day, ends at -$30 in {life(P, .3, .5)[1]:.0%}; every ${life(Q, .3, .5)[0]:+.1f}, {life(Q, .3, .5)[1]:.0%}; 50 % / 0.7: {life(P, .5, .7)[1]:.0%} / {life(Q, .5, .7)[1]:.0%}")
    print("the band 20 - 28 c by sport, every order"); Y = [x for x in Z if .20 <= x[9] < .28 and x[8] <= .985]
    for g, _ in collections.Counter(grp(x[5]) for x in Y).most_common(9): print(f"   {g:14s} {line(play([x for x in Y if grp(x[5]) == g], tuple(USD), {p: 0. for p in USD}))}")
