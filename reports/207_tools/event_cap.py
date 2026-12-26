"""How many bids of the upper ladder one soccer game may have. When a goal falls nearly all of them have to go at once and the exchange takes 120 cancels at once from the wallet, 80 a second after that.
Income that stays when a game may have CAP bids (the first by the live order: first-half markets, then by volume). python event_cap.py"""
import collections, json, pickle, sys, numpy as np
for nm, f, evs in (("August", "places/aug_soccer.pkl", ["soc/ev.json", "soc/ev_big.json", "soc/ev_small.json"]), ("June - July", "places/jun_soccer.pkl", ["jun/ev_soccer.json"])):
    E = {}
    for p in evs:
        for e in json.load(open(p)):
            for m in e[5]: E[m[0]] = e[0].replace("-more-markets", "").replace("-exact-score", "").replace("-halftime-result", "").replace("-player-props", "")
    PL, B = pickle.load(open(f, "rb")); ALL = [x for x in PL if "exact" not in x[4]]; PL = [x for x in ALL if x[7]]; B = [x for x in B if x[7] == "top" and "exact" not in x[4]]
    key = lambda x: (x[5] and x[6] >= 100, x[6]); G = collections.defaultdict(list); miss = 0
    import re
    game = lambda c: (re.match(r"(.*?\d{4}-\d\d-\d\d)", E.get(c, "?")) or [0, E.get(c, "?")])[1]
    for x in PL: G[game(x[1])].append((x[0], x[1], key(x), x[7]))
    CAP = (16, 24, 32, 48, 64, 96, 128, 200, 400); keep = {c: [0., 0., 0] for c in CAP}; tot = [0., 0.]; wants = []
    for g, L in G.items():
        by = collections.defaultdict(int)
        for t, c, k, n in L: by[t // 600] += n
        wants.append(max(by.values()))
    for x in B:
        L = [y for y in G[game(x[1])] if x[0] - 600 < y[0] <= x[0] and y[1] != x[1] and y[2] > key(x)]; rank = sum(y[3] for y in L); tot[0] += x[10]; tot[1] += x[10] if x[12] else 0
        for c in CAP:
            if rank + 4 <= c: keep[c][0] += x[10]; keep[c][1] += x[10] if x[12] else 0; keep[c][2] += 1
    print(f"{nm}: {len(G)} games, places wanted at once in one game: median {np.median(wants):.0f}, 90 % {np.quantile(wants, .9):.0f}, 99 % {np.quantile(wants, .99):.0f}, max {max(wants)}; {len(B)} purchases {tot[0]:+.0f} (first orders {tot[1]:+.0f})")
    print("   bids a game: income kept every / first:", "  ".join(f"{c}: {keep[c][0] / tot[0]:.0%}/{keep[c][1] / tot[1]:.0%}" for c in CAP))

    H = collections.defaultdict(list)
    for x in ALL: H[game(x[1])].append((x[0], x[1], key(x), x[7]))
    CM = (8, 12, 16, 25, 35, 50, 75, 100); kept = {c: [0., 0.] for c in CM}
    for x in B:
        n = len({y[1] for y in H[game(x[1])] if x[0] - 600 < y[0] <= x[0] and y[1] != x[1] and y[2] > key(x)})
        for c in CM:
            if n < c: kept[c][0] += x[10]; kept[c][1] += x[10] if x[12] else 0
    print("   markets a game (max_event = twice as many sides): income kept every / first:", "  ".join(f"{c}: {kept[c][0] / tot[0]:.0%}/{kept[c][1] / tot[1]:.0%}" for c in CM))
    pk = {c: [] for c in CM}                       # bids of the upper ladder standing at once in a game under the cap
    for g, L in H.items():
        by = collections.defaultdict(list)
        for t, c, k, n in L: by[t // 600].append((k, n))
        for c in CM: pk[c].append(max(sum(n for k, n in sorted(v, reverse=True)[:c]) for v in by.values()))
    print("   most bids at once in a game, 90 % / 99 % / max:", "  ".join(f"{c}: {np.quantile(v, .9):.0f}/{np.quantile(v, .99):.0f}/{max(v)}" for c, v in pk.items()))
