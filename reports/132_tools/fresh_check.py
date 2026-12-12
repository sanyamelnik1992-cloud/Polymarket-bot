"""reports/132: fresh out-of-sample check of the early 15m rule by coin and of the brother's BTC band (reports/127) on a new tape.

  python fresh_check.py ROWS.parquet DAYS        ROWS from fresh_rows.py (LAG 4 or 2), DAYS = length of the tape in days
Entry = the first lead-side purchase of a window with x in [120, 300], Binance z >= Z, price in the band.
Fee 0.07 p (1 - p) (the bot's own, matches the wallet). Results per share and at the live sizes (BTC 30, others 50)."""
import sys
import numpy as np
import pandas as pd


def fee(p):
    return 0.07 * p * (1 - p)


def pick(df, zmin, plo, phi, assets, xlo=120, xhi=300):
    m = (df.z >= zmin) & (df.x >= xlo) & (df.x <= xhi) & (df.price >= plo - 1e-9) & (df.price <= phi + 1e-9) & df.asset.isin(assets)
    d = df[m].sort_values("tb").groupby("slug", sort=False).head(1).copy()
    d["pnl"] = d.won.astype(float) - d.price - fee(d.price)
    return d


def line(name, d, days, shares):
    n = len(d)
    if not n:
        return f"{name:40s}  no entries"
    lost = int((~d.won).sum())
    be = ((1 - d.price - fee(d.price)) / (1 - fee(d.price))).mean()
    return (f"{name:40s} {n:4d} ({n / days:5.1f}/d) lost {lost:2d} ({100 * lost / n:4.2f}% vs b/e {100 * be:4.2f}%) "
            f"px {d.price.mean():.4f} {100 * d.pnl.mean():+5.2f} c/sh  ${shares * d.pnl.sum() / days:+6.2f}/d at {shares} sh")


def by_day(d, shares):
    d = d.copy()
    d["day"] = pd.to_datetime(d.tb, unit="s").dt.strftime("%m-%d")
    g = d.groupby("day").agg(n=("pnl", "size"), lost=("won", lambda s: int((~s).sum())), pnl=("pnl", "sum"))
    return " ".join(f"{k}:{r.n}/{r.lost}/{shares * r.pnl:+.1f}" for k, r in g.iterrows())


if __name__ == "__main__":
    df = pd.read_parquet(sys.argv[1])
    days = float(sys.argv[2])
    df = df[df.kind == "15m"]
    print("windows with rows:", df.slug.nunique(), "rows:", len(df))
    for z in (3.25, 3.5, 4.0):
        print(f"--- Binance z >= {z}, x 120-300 s")
        for a in ("eth", "sol", "xrp"):
            d = pick(df, z, 0.98, 0.99, [a])
            print(line(f"{a} 0.98-0.99", d, days, 50))
        old = pick(df, z, 0.985, 0.990, ["btc"])
        new = pick(df, z, 0.991, 0.995, ["btc"])
        print(line("btc 0.985-0.990 (now)", old, days, 30))
        print(line("btc 0.991-0.995 (brother)", new, days, 30))
        both = set(old.slug) & set(new.slug)
        print(f"   btc windows: now {len(old)}, band {len(new)}, both {len(both)}, only now {len(set(old.slug) - set(new.slug))}, only band {len(set(new.slug) - set(old.slug))}")
        lo = old[~old.won]
        for _, r in lo.iterrows():
            inb = r.slug in set(new.slug)
            print(f"   LOST now: {r.slug} x {r.x} px {r.price} z {r.z:.2f} lead {r.lead_bp:.1f} bp; band entry in that window: {inb}")
        ln = new[~new.won]
        for _, r in ln.iterrows():
            print(f"   LOST band: {r.slug} x {r.x} px {r.price} z {r.z:.2f} lead {r.lead_bp:.1f} bp")
        print("   by day now :", by_day(old, 30))
        print("   by day band:", by_day(new, 30))
