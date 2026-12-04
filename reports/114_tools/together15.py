"""reports/114 section 7: more early-15m windows at once, and "close the others after the first loss", on public data.

  python together15.py ROWS.parquet [ROWS.parquet ...] -- TAPE_DIR [TAPE_DIR ...]

ROWS = reports/107_tools/early_rows.py output (public purchases with the Binance z; the 15m rows of btc / eth / sol / xrp are
used). TAPE_DIR = reports/107_tools/fetch_tape.py output of the same windows (windows.json + trades.json): the price path of an
entry until the end. Public data only; no wallet is read or printed.

Entries = the live early rule on Binance (report 107: Binance z 3.25 ~ the live Chainlink z 4): the first purchase of a window
115-300 s before the end (the tape is chain time, 2-3 s after the match) at 0.985-0.99 with z >= ZB; one entry a window.
All entries of a 15-minute slot end at the same second, and the next slot's zone opens 10 min after that end, so the open
entries of the bot are always entries of ONE slot (at most one per coin). Per slot, entries in time order, at most M of them.

The value of the bought side after the entry: a trade of that side at p is worth p, a trade of the other side at q is worth
1 - q (mirror books). An exit SELLS at the first "bid" trade (a taker sale of our side at p, or a taker purchase of the other
side at q = our bid 1 - q) at or after the trigger + DELAY s, paying the taker fee; no such trade before the end = held.
Rules, per share (fee rate 0.07 as in pmbot.fees, both ways):
  hold       every entry held to the end;
  stop X     a coin is sold when its own side trades at <= X after its entry;
  cross X    when ANY entry of the slot trades at <= X, EVERY entry of the slot is sold and no further entry is made in it;
  block X    when ANY entry of the slot trades at <= X, no further entry is made in that slot (the open ones are held).
"""
import collections
import json
import os
import sys

import pandas as pd

COINS = ("btc", "eth", "sol", "xrp")
LO, HI, X0, X1 = 0.985, 0.99, 115, 300
RATE = 0.07
DELAY = 2


def fee(p):
    return RATE * p * (1 - p)


def entries(rows, zb):
    d = rows[(rows.x >= X0) & (rows.x <= X1) & (rows.price >= LO - 1e-9) & (rows.price <= HI + 1e-9) & (rows.z >= zb)]
    return d.sort_values("tb").groupby("slug").head(1)


def paths(tapes, slugs):
    out = {}
    for tape in tapes:
        TR = json.load(open(os.path.join(tape, "trades.json")))
        for s in slugs:
            if s in TR and s not in out:
                out[s] = sorted((r[0], r[1], r[2], r[4]) for r in TR[s])
    return out


def value_path(tr, side, t0, end):
    """(ts, value, bid) of the bought side after the entry second; bid is None when the trade is ask evidence."""
    out = []
    for ts, sd, oc, p in tr:
        if ts <= t0 or ts > end:
            continue
        v = p if oc == side else 1 - p
        bid = (p if sd == "S" else None) if oc == side else (1 - p if sd == "B" else None)
        out.append((ts, v, bid))
    return out


def exit_price(path, t_trig, end):
    for ts, v, bid in path:
        if ts >= t_trig + DELAY and bid is not None:
            return bid
    return None


def first_at_or_below(path, X):
    return next((ts for ts, v, _ in path if v <= X), None)


def simulate(E, P, M, rule, X):
    """Per entry made: (slot, coin, won, pnl per share, sold)."""
    res = []
    for slot, g in E.groupby("start"):
        made, trig = [], None                    # trig = first second an entry made in this slot traded at <= X
        for _, e in g.sort_values("tb").iterrows():
            if len(made) >= M:
                continue                         # the open-window limit
            if rule in ("block", "cross") and trig is not None and e.tb >= trig:
                continue                         # no new entry after the trigger
            pa = value_path(P.get(e.slug, []), e.side, e.tb, e.end)
            made.append((e, pa))
            if rule in ("block", "cross"):
                t = first_at_or_below(pa, X)
                if t is not None:
                    trig = t if trig is None else min(trig, t)
        for e, pa in made:
            buy = e.price + fee(e.price)
            win = bool(e.won)
            pnl, sold = (1.0 if win else 0.0) - buy, False
            t_exit = first_at_or_below(pa, X) if rule == "stop" else (trig if rule == "cross" else None)
            if t_exit is not None:
                b = exit_price(pa, t_exit, e.end)
                if b is not None:
                    pnl, sold = b - fee(b) - buy, True
            res.append((slot, e.asset, win, pnl, sold))
    return res


def summary(name, res, shares):
    n = len(res)
    lost = sum(1 for r in res if not r[2] and not r[4])
    ex = [r for r in res if r[4]]
    ex_win = sum(1 for r in ex if r[2])
    tot = sum(r[3] for r in res)
    slot = collections.defaultdict(float)
    nlost = collections.Counter()
    for r in res:
        slot[r[0]] += r[3]
        nlost[r[0]] += (not r[2] and not r[4])
    worst = min(slot.values()) if slot else 0.0
    multi = sum(1 for v in nlost.values() if v >= 2)
    print(f"  {name:<12} entries {n:4d}  held+lost {lost:2d}  sold {len(ex):3d} (of them winners {ex_win:3d})  "
          f"c/share {100 * tot / max(1, n):+6.2f}  total ${tot * shares:+8.2f}  worst slot ${worst * shares:+7.2f}  "
          f"slots with 2+ held losses {multi}")


def main(rows_files, tapes):
    R = pd.concat([pd.read_parquet(f) for f in rows_files])
    R = R[(R.kind == "15m") & R.asset.isin(COINS)].drop_duplicates(["slug", "tb", "side", "price", "size"])
    days = (R.start.max() - R.start.min()) / 86400 + 1 / 96
    for zb in (3.25, 2.5):
        E = entries(R, zb)
        P = paths(tapes, set(E.slug))
        print(f"\n=== Binance z >= {zb}: {len(E)} entries in {days:.1f} days ({len(E) / days:.1f} a day), "
              f"{int((~E.won).sum())} lost; paths for {len(P)} windows")
        per = E.groupby("start").agg(n=("slug", "size"), lost=("won", lambda w: int((~w).sum())),
                                    dirs=("side", lambda s: "".join(sorted(x[0] for x in s))))
        print("  coins with an entry in the same slot:", dict(per.n.value_counts().sort_index()))
        for k in range(1, 5):
            sub = per[per.n == k]
            if len(sub):
                one_dir = int(sub.dirs.apply(lambda s: len(set(s)) == 1).sum())
                print(f"   {k} coins: {len(sub)} slots (all one direction {one_dir}), lost entries {sub.lost.sum()}, "
                      f"slots with 1 lost {(sub.lost == 1).sum()}, with 2+ lost {(sub.lost >= 2).sum()}")
        lost = E[~E.won]
        for _, e in lost.iterrows():
            same = E[(E.start == e.start) & (E.slug != e.slug)]
            pa = value_path(P.get(e.slug, []), e.side, e.tb, e.end)
            lowx = [(e.end - ts, round(v, 2)) for ts, v, _ in pa if v <= 0.9][:1]
            print(f"   LOST {e.slug} {e.side} at {e.price:.3f}, {int(e.x)} s before the end, z {e.z:.2f}; first trade <= 0.90: "
                  f"{lowx}; same slot: {[(s.asset, s.side, bool(s.won)) for _, s in same.iterrows()]}")
        fourth = [x.iloc[3:] for _, x in E.sort_values("tb").groupby("start") if len(x) > 3]
        fourth = pd.concat(fourth) if fourth else E.iloc[:0]
        print(f"  a limit of 4 instead of 3 adds {len(fourth)} entries ({len(fourth) / days:.2f} a day), lost "
              f"{int((~fourth.won).sum())}, sides {fourth.side.value_counts().to_dict()}")
        shares = 24                                  # report 114: ~24 of 30 shares fill on average
        print(f"  rules (per share, totals at {shares} shares an entry, no day stop):")
        for M in (3, 4):
            summary(f"hold M={M}", simulate(E, P, M, "hold", 0), shares)
        for X in (0.9, 0.8, 0.7, 0.5):
            summary(f"stop {X}", simulate(E, P, 3, "stop", X), shares)
            summary(f"cross {X}", simulate(E, P, 3, "cross", X), shares)
            summary(f"block {X}", simulate(E, P, 3, "block", X), shares)
        global DELAY
        for d in (5, 10):
            DELAY, keep = d, DELAY
            summary(f"stop 0.8 +{d}s", simulate(E, P, 3, "stop", 0.8), shares)
            DELAY = keep
        print("  sales of 'stop 0.8' (seconds before the end at the trigger, sale price, did the side win):")
        for _, e in E.sort_values("tb").iterrows():
            pa = value_path(P.get(e.slug, []), e.side, e.tb, e.end)
            t = first_at_or_below(pa, 0.8)
            if t is not None:
                print(f"    {e.slug} {e.side}: {e.end - t} s, sold at {exit_price(pa, t, e.end)}, won {bool(e.won)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    i = a.index("--")
    main(a[:i], a[i + 1:])
