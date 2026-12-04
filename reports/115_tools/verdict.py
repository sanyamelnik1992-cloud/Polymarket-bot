"""SUPERSEDED by reports/116_tools/verdict.py (reports/116): the broker-bias term below mixes regime and broker and value30 drops late fills.

The pre-registered verdict of the honest paper makers (reports/115).

    python reports/115_tools/verdict.py [data_dir]          (default: data)

Reads <data_dir>/journal-maker-{v2h,v3h,v7,live}/*/events.jsonl and prints, for each paper unit: windows with fills, shares, the result by
outcome, and the low-noise estimate "fair value 30 s after the fill minus the price paid" (value30) with a t-statistic CLUSTERED BY WINDOW,
also per coin and per UTC day, then the verdict by the rules written BEFORE the data came (reports/115, section 6):

  a unit passes when ALL hold
    * >= 300 windows with fills over >= 2 UTC days;
    * value30 minus the broker's bias >= +1.0 c a share with t >= 2.5;   bias = max(0, v2h value30 - the live maker's value30)
      (v2h is the live rule on the honest broker: it must reproduce the live minus; if it lands above it, the broker is too kind
      and every honest result is cut by the difference);
    * the result by outcome is positive;
    * in the calm regime (sigma < 1.3 bp per sqrt(s), where the live test lived) value30 minus the bias is not below zero, once there
      are >= 300 calm shares;
    * no single UTC day carries more than 60 % of a positive sum.
  below zero after >= 300 windows (bias-corrected) = the rule is closed. In between = keep counting.
"""
import bisect
import collections
import datetime
import glob
import json
import math
import os
import sys

DATA = sys.argv[1] if len(sys.argv) > 1 else "data"
UNITS = ("v2h", "v3h", "v7", "v7e", "v7f")      # v2h = the broker check; v3h, v7 = candidates; v7e, v7f = v7 with the rungs pulled earlier (challengers)


CALM = 1.3          # bp per sqrt(s): the live maker test ran almost entirely below it, the honest units' first day far above it


def load(name):
    fills, settles, sig = [], {}, []
    for fn in sorted(glob.glob(f"{DATA}/journal-maker-{name}/*/events.jsonl")):
        pend = []
        for line in open(fn):
            if '"mm_fill"' not in line and '"mm_markout"' not in line and '"settle"' not in line and '"type":"status"' not in line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("type")
            if t == "status":
                if r.get("sigma_bp"):
                    sig.append((r["t"], r["sigma_bp"]))
            elif t == "mm_fill":
                f = dict(key=r["key"], side=r["side"], price=r["price"], size=r["size"], edge=r.get("edge"), t=r["t"])
                fills.append(f)
                pend.append(f)
            elif t == "mm_markout":
                for f in reversed(pend):
                    if (f["key"] == r["key"] and f["side"] == r["side"] and abs(f["price"] - r["price"]) < 1e-9
                            and abs(f["size"] - r["size"]) < 1e-6 and f"mo{r['h']}" not in f and r["t"] - f["t"] < r["h"] + 3):
                        f[f"mo{r['h']}"] = r["d"]
                        break
            elif t == "settle":
                settles[r["key"]] = r
    sig.sort(key=lambda x: x[0])
    ts = [x[0] for x in sig]
    for f in fills:                                    # the coin's sigma at the last status line before the fill (30 s grid)
        i = bisect.bisect_right(ts, f["t"]) - 1
        f["sig"] = sig[i][1].get(f["key"].split("-")[0]) if i >= 0 and f["t"] - ts[i] < 120 else None
    return [f for f in fills if f["key"] in settles], settles


def value30(rows):
    """(c a share, se, shares, windows): sum(size * (edge + mo30)) / sum(size), error clustered by window."""
    xs = [f for f in rows if f.get("edge") is not None and f.get("mo30") is not None]
    sh = sum(f["size"] for f in xs)
    if not sh:
        return None
    m = sum((f["edge"] + f["mo30"]) * f["size"] for f in xs) / sh
    byw = collections.defaultdict(float)
    for f in xs:
        byw[f["key"]] += f["size"] * (f["edge"] + f["mo30"] - m)
    se = math.sqrt(sum(v * v for v in byw.values())) / sh
    return 100 * m, 100 * se, sh, len(byw)


def outcome(rows, settles):
    sh = sum(f["size"] for f in rows)
    if not sh:
        return None
    pnl = sum(((1.0 if (settles[f["key"]]["winner"] == "Up") == (f["side"] == "U") else 0.0) - f["price"]) * f["size"] for f in rows)
    return pnl, 100 * pnl / sh, sh


def line(rows, settles, label):
    v, o = value30(rows), outcome(rows, settles)
    if not v or not o:
        print(f"  {label:14s} no fills")
        return None
    print(f"  {label:14s} windows {len({f['key'] for f in rows}):4d} shares {o[2]:7.0f} | outcome ${o[0]:8.2f} = {o[1]:6.2f} c/sh | "
          f"value30 {v[0]:6.2f} c/sh (se {v[1]:5.2f}, t {v[0] / v[1] if v[1] else float('nan'):5.1f})")
    return v, o


def main():
    live_f, live_s = load("live")
    lv = value30(live_f)
    live_v = lv[0] if lv else None
    print(f"live maker (the real-money test, 26 Nov - 2 Dec): value30 = {live_v if live_v is None else round(live_v, 2)} c/sh")
    res = {}
    for u in UNITS:
        fills, settles = load(u)
        print(f"\n=== maker-{u}")
        if not fills:
            continue
        res[u] = (fills, settles, line(fills, settles, "all coins"))
        for coin in ("btc", "eth", "sol", "xrp"):
            if any(f["key"].startswith(coin + "-") for f in fills):
                line([f for f in fills if f["key"].startswith(coin + "-")], settles, coin)
        line([f for f in fills if f.get("sig") is not None and f["sig"] < CALM], settles, f"calm <{CALM}")
        line([f for f in fills if f.get("sig") is not None and f["sig"] >= CALM], settles, f"hot  >={CALM}")
        byday = collections.defaultdict(list)
        for f in fills:
            byday[datetime.datetime.fromtimestamp(f["t"], datetime.timezone.utc).strftime("%Y-%m-%d")].append(f)
        for d in sorted(byday):
            line(byday[d], settles, d)
    bias = 0.0
    if "v2h" in res and res["v2h"][2] and live_v is not None:
        b_all = max(0.0, res["v2h"][2][0][0] - live_v)
        # the same comparison inside the calm regime, where the live test lived (needs >= 300 calm shares of v2h)
        calm_h = value30([f for f in res["v2h"][0] if f.get("sig") is not None and f["sig"] < CALM])
        calm_l = value30([f for f in live_f if f.get("sig") is not None and f["sig"] < CALM])
        b_calm = max(0.0, calm_h[0] - calm_l[0]) if calm_h and calm_l and calm_h[2] >= 300 else None
        bias = max(b_all, b_calm or 0.0)
        band = "inside" if -4 <= res["v2h"][2][0][0] <= -1 else "OUTSIDE"
        print(f"\nbroker check: v2h value30 = {res['v2h'][2][0][0]:.2f} c/sh, must land in [-4, -1] ({band}); bias, all fills = {b_all:.2f} c, "
              f"calm regime only = {'n/a (< 300 calm shares of v2h)' if b_calm is None else f'{b_calm:.2f} c'}; the LARGER one corrects the candidates: {bias:.2f} c")
    if "v7" in res and res["v7"][2]:
        b = res["v7"][2][0]
        for u in ("v7e", "v7f"):
            if u in res and res[u][2]:
                a = res[u][2][0]
                d, se = a[0] - b[0], math.sqrt(a[1] ** 2 + b[1] ** 2)
                print(f"\n{u} minus v7 (value30, c/sh, same hours, unpaired, window-clustered): {d:+.2f} (se {se:.2f}, t {d / se if se else float('nan'):.1f}); "
                      f"shares {a[2]:.0f} vs {b[2]:.0f}")
    print("\n=== verdicts (reports/115, section 6)")
    for u in ("v3h", "v7", "v7e", "v7f"):
        if u not in res or not res[u][2]:
            print(f"  {u}: no data")
            continue
        fills, settles, (v, o) = res[u]
        w = len({f["key"] for f in fills})
        days = {datetime.datetime.fromtimestamp(f["t"], datetime.timezone.utc).strftime("%Y-%m-%d") for f in fills}
        corr = v[0] - bias
        t = corr / v[1] if v[1] else float("nan")
        calm_v = value30([f for f in fills if f.get("sig") is not None and f["sig"] < CALM])
        calm_ok = True if (calm_v is None or calm_v[2] < 300) else calm_v[0] - bias >= 0
        bad_day = False
        tot = sum((f["edge"] + f["mo30"]) * f["size"] for f in fills if f.get("edge") is not None and f.get("mo30") is not None)
        if tot > 0:
            for d in days:
                part = sum((f["edge"] + f["mo30"]) * f["size"] for f in fills if f.get("edge") is not None and f.get("mo30") is not None
                           and datetime.datetime.fromtimestamp(f["t"], datetime.timezone.utc).strftime("%Y-%m-%d") == d)
                bad_day |= part > 0.6 * tot
        checks = [("windows >= 300", w >= 300), ("days >= 2", len(days) >= 2), (f"value30 - bias = {corr:.2f} >= +1.0", corr >= 1.0),
                  (f"t = {t:.1f} >= 2.5", t >= 2.5), ("outcome > 0", o[0] > 0), ("calm regime not negative (needs >= 300 calm shares)", calm_ok),
                  ("no day > 60 % of the sum", not bad_day)]
        ok = all(c for _, c in checks)
        closed = w >= 300 and corr < 0
        print(f"  {u}: " + ("PASS -> a real-money probe ONLY on the owner's word ($20 total loss cap, honest twin in parallel)" if ok else
                           ("CLOSED (below zero after >= 300 windows)" if closed else "keep counting")))
        for name, c in checks:
            print(f"      [{'x' if c else ' '}] {name}")


if __name__ == "__main__":
    main()
