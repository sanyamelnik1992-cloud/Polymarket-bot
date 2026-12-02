"""reports/105: market-wide results of the makers by price band and UTC day: do the favourites keep beating the cheap side?

  python band_days.py TAPE.json [TAPE2.json ...]

Tapes come from ../103_tools/maker_tape.py (every `step`-th window of a range, with the maker side of each fill). A maker row is "the maker
acquired side X at price q" (BUY X at q = X at q; SELL X at q = the other side at 1 - q); result per share = outcome - q, no fees, no
rebates. All wallets together, so the numbers say what resting orders earn at a price, not what one wallet earns. A day that is in an
earlier file is not taken from a later one (tapes of overlapping ranges). Prints c a share by band and day, the favourite zone 0.6-0.9
and the cheap zone below 0.4 by day, and the totals with the number of positive / negative days."""
import datetime as dt
import json
import math
import statistics as st
import sys
from collections import defaultdict

BANDS = [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, .9), (.9, 1.01)]


def load(path):
    T = json.load(open(path))
    out = defaultdict(lambda: [[0.0, 0.0] for _ in BANDS])
    nwin = defaultdict(int)
    for sts, w in T["windows"].items():
        start, win = int(sts), w["win"]
        if win is None:
            continue
        day = start - start % 86400
        nwin[day] += 1
        for _ts, _w, side, out_, size, price, taker, _tx in w["rows"]:
            if taker:
                continue
            x_up = (out_ == "U") == (side == "B")           # the maker holds Up
            q = price if side == "B" else 1 - price         # what it paid for the side it holds
            pnl = size * (((win == "U") == x_up) - q)
            for k, (lo, hi) in enumerate(BANDS):
                if lo <= q < hi:
                    out[day][k][0] += size
                    out[day][k][1] += pnl
    return out, nwin


def main():
    res, nw = {}, {}
    for path in sys.argv[1:]:
        o, n = load(path)
        for d in o:
            if d not in res:
                res[d], nw[d] = o[d], n[d]
    head = " ".join(f"{b[0]:.1f}-{min(b[1], 1):.1f}".rjust(9) for b in BANDS)
    print(f"{'day':7s} {'win':>4s} {head}   fav(0.6-0.9) cheap(<0.4)")
    tot = [[0.0, 0.0] for _ in BANDS]
    fav, cheap = [], []
    f_sh = f_p = c_sh = c_p = 0.0
    for d in sorted(res):
        cells = []
        for k in range(len(BANDS)):
            s, p = res[d][k]
            tot[k][0] += s
            tot[k][1] += p
            cells.append((f"{100 * p / s:+6.2f}" if s else "").rjust(9))
        fs, fp = sum(res[d][k][0] for k in (3, 4)), sum(res[d][k][1] for k in (3, 4))
        cs, cp = sum(res[d][k][0] for k in (0, 1)), sum(res[d][k][1] for k in (0, 1))
        f_sh, f_p, c_sh, c_p = f_sh + fs, f_p + fp, c_sh + cs, c_p + cp
        fav.append(100 * fp / fs)
        cheap.append(100 * cp / cs)
        day = dt.datetime.fromtimestamp(d, dt.timezone.utc).strftime("%d %b")
        print(f"{day:7s} {nw[d]:4d} " + " ".join(cells) + f"   {fav[-1]:+6.2f}        {cheap[-1]:+6.2f}")
    print(f"{'ALL':7s} {sum(nw.values()):4d} " + " ".join(f"{100 * p / s:+6.2f}".rjust(9) for s, p in tot))
    n = len(fav)
    if n > 2:
        diff = [f - c for f, c in zip(fav, cheap)]
        print(f"\nfavourite 0.6-0.9: {100 * f_p / f_sh:+.2f} c a share on {f_sh:,.0f} shares, {sum(x > 0 for x in fav)} of {n} days positive "
              f"(day range {min(fav):+.1f} .. {max(fav):+.1f})")
        print(f"cheap < 0.4:       {100 * c_p / c_sh:+.2f} c a share on {c_sh:,.0f} shares, {sum(x < -0.005 for x in cheap)} of {n} days negative "
              f"(day range {min(cheap):+.1f} .. {max(cheap):+.1f})")
        print(f"favourite minus cheap: {st.mean(diff):+.2f} c a share by day, positive on {sum(x > 0 for x in diff)} of {n} days, "
              f"t = {st.mean(diff) / (st.stdev(diff) / math.sqrt(n)):.2f}")


main()
