"""reports/103: how the makers of a window sample are filled, wallet by wallet, against the Binance model (and ours among them).

  python makers_how.py MAKER_TAPE.json BN1S.npz [SETTLES.csv] [min_fills=200]

Every MAKER row of maker_tape.py is "the maker acquired side X at price q" (BUY Up at p = Up at p; SELL Up at p = Down at 1 - p, the
same for Down). For each one: the model's fair value of X at the fill second (Binance 1 s close of the second before, strike = mean of
[T-62, T-3], closing TWAP [end-62, end-3], sigma = RMS of 10 s returns over 1 h per 1 s), edge = fair - q, the Binance move of the 2 s
before toward X (bp; "against" < -0.5), the fair value 5 / 30 s later, the outcome (Gamma). Per wallet: shares, windows, result by outcome
(cents a share), edge, the share of its shares filled right after a move against it divided by the market's (TOXIC RATIO: < 1 = it pulls
its quotes in time, > 1 = it is picked off more than the average maker), markouts, both sides in a window, SELL share, clip, seconds of
the window, price bands, and in sweeps over several price levels how often its fill was at the best level (the touch).
With SETTLES.csv (server-reports) our live maker's wallet is found by its Up / Down shares per window (kept in memory, printed as "US")."""
import csv
import json
import sys
from collections import defaultdict

import numpy as np
from scipy.special import ndtr

DUR = {"5m": 300, "15m": 900}


def load_bn(path):
    B = np.load(path)
    px = B["BTCUSDT"].astype(float)
    t0 = int(B["t0"])
    lp = np.log(px)
    sq = np.full(len(px), np.nan)
    sq[10:] = (lp[10:] - lp[:-10]) ** 2
    sig = np.full(len(px), np.nan)
    for c in range(10):
        idx = np.arange(c, len(px), 10)
        v = np.where(np.isnan(sq[idx]), 0.0, sq[idx])
        cs = np.cumsum(v)
        roll = cs.copy()
        roll[360:] = cs[360:] - cs[:-360]
        sig[idx[360:]] = np.sqrt(roll[360:] / 3600.0)
    return px, lp, sig, t0


def find_us(T, settles):
    """Our live maker's wallet: BUY shares per outcome equal the unit's Up / Down shares in every sampled window it settled."""
    held = {}
    for r in csv.DictReader(open(settles)):
        if r["unit"] == "pmbot-maker-live":
            held[int(r["key"].rsplit("-", 1)[1])] = (float(r["up"]), float(r["down"]))
    cand = None
    n = 0
    for st, w in T["windows"].items():
        st = int(st)
        if st not in held:
            continue
        agg = defaultdict(lambda: [0.0, 0.0])
        for ts, wi, sd, ou, sz, px, tk, tx in w["rows"]:
            if sd == "B":
                agg[wi][0 if ou == "U" else 1] += sz
        hit = {wi for wi, (u, d) in agg.items() if abs(u - held[st][0]) < 0.02 and abs(d - held[st][1]) < 0.02}
        cand = hit if cand is None else cand & hit
        n += 1
    return (next(iter(cand)) if cand and len(cand) == 1 else None), n


def main():
    T = json.load(open(sys.argv[1]))
    px, lp, sig, t0 = load_bn(sys.argv[2])
    settles = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3].endswith(".csv") else None
    min_fills = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 200
    dur = DUR[T["kind"]]
    us, nus = find_us(T, settles) if settles else (None, 0)

    def fair_at(st, ts, side_up):
        i = ts - t0 - 1
        if i < 3700 or i + 31 >= len(px):
            return None
        K = px[st - 62 - t0: st - 2 - t0].mean()
        tau0 = (st + dur - 62) - ts
        s = sig[i]
        if not np.isfinite(s) or s <= 0:
            return None
        z = np.log(px[i] / K) / (s * np.sqrt(max(tau0, 0) + 19.5))
        return ndtr(z) if side_up else 1 - ndtr(z)

    W = defaultdict(lambda: defaultdict(float))
    W_win = defaultdict(lambda: defaultdict(set))
    mkt = defaultdict(float)
    for sts, w in T["windows"].items():
        st, win = int(sts), w["win"]
        if win is None:
            continue
        bytx = defaultdict(list)
        for r in w["rows"]:
            bytx[r[7]].append(r)
        for tx, rs in bytx.items():
            makers = [r for r in rs if r[6] == 0]
            if not makers:
                continue
            # the Up-equivalent price of each maker fill; the best level for the taker = the one nearest the mid of the sweep
            lv = []
            for ts, wi, sd, ou, sz, q, tk, _ in makers:
                x_up = (ou == "U") == (sd == "B")             # the side the maker acquires
                qq = q if sd == "B" else 1 - q               # its price for that side
                lv.append(qq if x_up else 1 - qq)            # in Up terms
            levels = sorted(set(round(v, 4) for v in lv))
            multi = len(levels) > 1
            for (ts, wi, sd, ou, sz, q, tk, _), up_px in zip(makers, lv):
                x_up = (ou == "U") == (sd == "B")
                qq = q if sd == "B" else 1 - q
                f0 = fair_at(st, ts, x_up)
                if f0 is None:
                    continue
                i = ts - t0 - 1
                mv = (1 if x_up else -1) * 1e4 * (lp[i] - lp[i - 2])
                f5, f30 = fair_at(st, ts + 5, x_up), fair_at(st, ts + 30, x_up)
                won = (win == "U") == x_up
                rel = ts - st
                a = W[wi]
                a["sh"] += sz
                a["n"] += 1
                a["pnl"] += sz * ((1.0 if won else 0.0) - qq)
                a["edge"] += sz * (f0 - qq)
                a["usd"] += sz * qq
                if f5 is not None:
                    a["mk5"] += sz * (f5 - f0)
                    a["mk5n"] += sz
                if f30 is not None:
                    a["mk30"] += sz * (f30 - f0)
                    a["mk30n"] += sz
                tox = mv < -0.5
                a["tox"] += sz * tox
                a["sell"] += sz * (sd == "S")
                a["late"] += sz * (rel >= dur - 60)
                a["early"] += sz * (rel < 60)
                a["fav"] += sz * (qq >= 0.5)
                a["cheap"] += sz * (qq < 0.3)
                a["rel"] += sz * rel
                if multi:
                    a["multi"] += sz
                    best = levels[0] if (x_up and False) else None    # placeholder, replaced below
                    # the taker's best level: for a taker who bought Up (makers acquired Down) the lowest Up price, else the highest
                    taker_up = not x_up
                    best = levels[0] if taker_up else levels[-1]
                    a["touch"] += sz * (abs(up_px - best) < 1e-6)
                W_win[wi][st].add("U" if x_up else "D")
                mkt["sh"] += sz
                mkt["tox"] += sz * tox
    base_tox = mkt["tox"] / mkt["sh"]
    rows = []
    for wi, a in W.items():
        if a["n"] < min_fills and wi != us:
            continue
        wins = W_win[wi]
        both = sum(len(v) == 2 for v in wins.values()) / max(len(wins), 1)
        sh = a["sh"]
        rows.append((wi, a, len(wins), both))
    rows.sort(key=lambda r: -r[1]["sh"])
    names = T["wallets"]
    print(f"{T['kind']} windows {len(T['windows'])}; maker shares {mkt['sh']:.0f}; market share of maker shares filled right after a Binance "
          f"move against the maker: {100 * base_tox:.1f} %" + (f"; our wallet found in {nus} sampled windows" if us is not None else ""))
    print(f"{'wallet':10s} {'shares':>8s} {'fills':>6s} {'win':>4s} {'c/sh':>6s} {'edge':>6s} {'mk5':>6s} {'mk30':>6s} {'toxR':>5s} {'both':>5s} "
          f"{'sell%':>5s} {'clip':>5s} {'fav%':>5s} {'<.3%':>5s} {'1st%':>5s} {'last%':>5s} {'sec':>5s} {'touch%':>6s}")
    tot = defaultdict(float)
    for wi, a, nw, both in rows[:40] + ([r for r in rows[40:] if r[0] == us] if us is not None else []):
        sh = a["sh"]
        name = "US" if wi == us else names[wi][:10]
        print(f"{name:10s} {sh:8.0f} {a['n']:6.0f} {nw:4d} {100 * a['pnl'] / sh:+6.2f} {100 * a['edge'] / sh:+6.2f} "
              f"{100 * a['mk5'] / max(a['mk5n'], 1e-9):+6.2f} {100 * a['mk30'] / max(a['mk30n'], 1e-9):+6.2f} "
              f"{(a['tox'] / sh) / base_tox:5.2f} {100 * both:5.0f} {100 * a['sell'] / sh:5.0f} {sh / a['n']:5.1f} {100 * a['fav'] / sh:5.0f} "
              f"{100 * a['cheap'] / sh:5.0f} {100 * a['early'] / sh:5.0f} {100 * a['late'] / sh:5.0f} {a['rel'] / sh:5.0f} "
              f"{(100 * a['touch'] / a['multi']) if a['multi'] else float('nan'):6.0f}")
    # the pooled picture: the 10 biggest makers vs the rest
    big = {r[0] for r in rows[:10]}
    for label, sel in (("10 biggest makers", lambda wi: wi in big), ("all other makers", lambda wi: wi not in big and wi != us)):
        s = defaultdict(float)
        for wi, a in W.items():
            if sel(wi):
                for k, v in a.items():
                    s[k] += v
        if s["sh"]:
            print(f"{label}: shares {s['sh']:.0f} result {100 * s['pnl'] / s['sh']:+.2f} c/sh, edge {100 * s['edge'] / s['sh']:+.2f}, "
                  f"toxic ratio {(s['tox'] / s['sh']) / base_tox:.2f}, mk30 {100 * s['mk30'] / max(s['mk30n'], 1e-9):+.2f}")


if __name__ == "__main__":
    main()
