"""reports/105: every wallet that RESTED orders in a sample of BTC 5m windows (maker_tape.py), ranked by what its fills earned by outcome,
with its profile: price bands, the share of fills right after a Binance move against its side, sells, clip, both sides, windows.

  python makers_ranked.py MAKER_TAPE.json BN1S.npz [SETTLES.csv] [min_shares=15000]

A maker row = "the maker acquired side X at price q" (BUY X at q = X at q; SELL X at q = the other side at 1 - q: a resting ask is the same
position as a bid on the other side). Result by outcome per share = outcome - q, no fees (makers pay none), no rebates. Our live maker's
wallet is found by settles.csv (Up / Down shares per window) and printed as US. Wallets are printed as 10-character prefixes only.
Archetypes by the price profile: CHEAP (>= 45 % of shares bought below 0.35), FAV (>= 45 % at 0.65 and above), MIX (the rest)."""
import json
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import makers_how as mh  # noqa: E402

BANDS = ((0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 0.9), (0.9, 1.01))


def main():
    T = json.load(open(sys.argv[1]))
    px, lp, sig, t0 = mh.load_bn(sys.argv[2])
    settles = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3].endswith(".csv") else None
    min_sh = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 15000
    us, n_us = mh.find_us(T, settles) if settles else (None, 0)
    names = T["wallets"]
    W = defaultdict(lambda: defaultdict(float))
    sides = defaultdict(lambda: defaultdict(set))
    for sts, w in T["windows"].items():
        st, win = int(sts), w["win"]
        if win is None:
            continue
        for ts, wi, sd, ou, sz, q, tk, tx in w["rows"]:
            if tk:
                continue
            x_up = (ou == "U") == (sd == "B")
            qq = q if sd == "B" else 1 - q
            won = (win == "U") == x_up
            a = W[wi]
            a["sh"] += sz
            a["n"] += 1
            a["pnl"] += sz * ((1.0 if won else 0.0) - qq)
            a["usd"] += sz * qq
            for k, (lo, hi) in enumerate(BANDS):
                if lo <= qq < hi:
                    a[f"b{k}"] += sz
                    a[f"p{k}"] += sz * ((1.0 if won else 0.0) - qq)
            i = ts - t0 - 1
            if 3 <= i < len(lp):
                mv = (1 if x_up else -1) * 1e4 * (lp[i] - lp[i - 2])
                a["tox"] += sz * (mv < -0.5)
            a["sell"] += sz * (sd == "S")
            a["rel"] += sz * (ts - st)
            sides[wi][st].add("U" if x_up else "D")
    rows = []
    for wi, a in W.items():
        if a["sh"] < min_sh and wi != us:
            continue
        sd = sides[wi]
        both = sum(len(v) == 2 for v in sd.values()) / max(len(sd), 1)
        cheap = (a["b0"] + a["b1"]) / a["sh"]
        fav = (a["b3"] + a["b4"] + a["b5"]) / a["sh"]
        arch = "CHEAP" if cheap >= 0.45 else "FAV" if fav >= 0.45 else "MIX"
        rows.append((wi, a, len(sd), both, arch))
    rows.sort(key=lambda r: -r[1]["pnl"])
    total_sh = sum(a["sh"] for a in W.values())
    print(f"{len(T['windows'])} windows, {total_sh:.0f} maker shares, {len(W)} wallets rested orders, {len(rows)} with >= {min_sh} shares"
          + (f"; our wallet found in {n_us} windows" if us is not None else ""))
    print(f"{'wallet':10s} {'arch':5s} {'shares':>8s} {'win':>4s} {'$ pnl':>8s} {'c/sh':>6s} {'<.4%':>5s} {'.4-.6':>5s} {'.6-.8':>5s} {'.8+%':>5s} {'tox%':>5s} {'sell%':>5s} {'both%':>5s} {'clip':>5s} {'sec':>4s}")
    for wi, a, nw, both, arch in rows[:30] + [r for r in rows[30:] if r[0] == us]:
        s = a["sh"]
        name = "US" if wi == us else names[wi][:10]
        print(f"{name:10s} {arch:5s} {s:8.0f} {nw:4d} {a['pnl']:+8.0f} {100 * a['pnl'] / s:+6.2f} {100 * (a['b0'] + a['b1']) / s:5.0f} "
              f"{100 * a['b2'] / s:5.0f} {100 * a['b3'] / s:5.0f} {100 * (a['b4'] + a['b5']) / s:5.0f} {100 * a['tox'] / s:5.0f} "
              f"{100 * a['sell'] / s:5.0f} {100 * both:5.0f} {s / a['n']:5.1f} {a['rel'] / s:4.0f}")
    print("\nby archetype (wallets with enough shares): wallets, shares, $, c/sh, share of wallets in plus")
    for arch in ("CHEAP", "FAV", "MIX"):
        g = [r for r in rows if r[4] == arch and r[0] != us]
        if not g:
            continue
        sh = sum(r[1]["sh"] for r in g)
        pn = sum(r[1]["pnl"] for r in g)
        print(f"  {arch:5s} {len(g):3d} wallets {sh:10.0f} shares {pn:+9.0f} $ {100 * pn / sh:+6.2f} c/sh  plus {sum(1 for r in g if r[1]['pnl'] > 0)}/{len(g)}")
    print("\nresult by price band, wallets with >= min shares (c/sh, share of shares): ALL | top-10 by $ | bottom-10 by $")
    def band(rs):
        out = []
        for k in range(len(BANDS)):
            s = sum(r[1][f"b{k}"] for r in rs)
            p = sum(r[1][f"p{k}"] for r in rs)
            tot = sum(r[1]["sh"] for r in rs)
            out.append(f"{100 * s / tot:3.0f}% {100 * p / max(s, 1e-9):+6.2f}")
        return out
    A = [r for r in rows if r[0] != us]
    for lab, rs in (("ALL", A), ("top10", A[:10]), ("bottom10", A[-10:])):
        print(f"  {lab:9s} " + " | ".join(f"{BANDS[k][0]:.1f}-{min(BANDS[k][1], 1):.1f} {b}" for k, b in enumerate(band(rs))))


if __name__ == "__main__":
    main()
