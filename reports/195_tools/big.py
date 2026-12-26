import pickle, collections, numpy as np, time, sys
W = pickle.load(open("who2/W.pkl", "rb"))
S = {}
for tg, v in W.items():
    c = sum(x[0] * x[1] for z in v.values() for x in z); g = sum(x[1] * (x[3] - x[0]) for z in v.values() for x in z)
    if len(v) >= 5 and c / len(v) >= 100: S[tg] = (g, len(v), c, v)
print(len(S), "wallets with 5 and more such purchases of $100 and more on average: gain", round(sum(s[0] for s in S.values())), "paid", round(sum(s[2] for s in S.values())), "in 35 days")
for tg, (g, n, c, v) in sorted(S.items(), key=lambda z: -z[1][0])[:26]:
    P = [x[0] for z in v.values() for x in z]; D = [x[2] - x[0] for z in v.values() for x in z]; F = [x[2] for z in v.values() for x in z]; Q = [sum(x[0] * x[1] for x in z) for z in v.values()]; w = collections.Counter(z[0][6] for z in v.values())
    print(f"{tg} {n:4d} ${c:7.0f} -> {g:+7.0f} {g / c:+5.0%} | price {np.median(P):.2f} ({np.quantile(P, .1):.2f}-{np.quantile(P, .9):.2f}) | first price {np.median(F):.2f} | under it {100 * np.median(D):3.0f} c | $ each {np.median(Q):5.0f} max {max(Q):5.0f} | won {np.mean([sum(x[1] * (x[3] - x[0]) for x in z) > 0 for z in v.values()]):3.0%} | {dict(w)} {collections.Counter(z[0][4] for z in v.values()).most_common(4)}")
