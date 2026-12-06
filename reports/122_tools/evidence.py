"""How strong is the evidence for each bot?  Reads the bots' own journals (all time), not settles.csv (that starts 22 Nov).

  python reports/122_tools/evidence.py [DATA_DIR=data] [--since YYYY-MM-DD] [--units lock-15-live,lock-15-early-live]

For every journal-<unit> directory: settled windows (one per key), lost windows, average price, the result per share of a window
(pnl / shares, so a 30-share window and a 5-share window weigh the same: the quality of the RULE) with its t (by window and by
UTC day; printed only when the unit has lost at least once: without a loss t means nothing), the money per share (size-weighted:
what the wallet got), and for the
near-certain lanes (average price >= 0.90) the loss rate, its one-sided 95 % upper bound and the break-even loss rate.
Verdicts (reports/122 section 7):
  PROVEN      t by window >= 2.5 on >= 150 windows, OR (near-certain lane) the loss-rate upper bound < break-even;
  NOT PROVEN  positive but short of that; `need` = windows without a loss that would prove it (near-certain lanes);
  NEGATIVE    the result per share is below zero.
Reads only `settle` events (key, amounts, time). No wallet, order id or price feed is read or printed.
"""
import collections
import glob
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scoreboard import fee, need_more, upper95  # noqa: E402


def load(jdir, since_ts):
    rows, seen = [], set()
    for path in sorted(glob.glob(os.path.join(jdir, "*", "*.jsonl"))):
        with open(path, errors="replace") as f:
            for line in f:
                if '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") != "settle" or e.get("pnl") is None or e.get("key") in seen:
                    continue
                sh = float(e.get("up") or 0) + float(e.get("down") or 0)
                if sh <= 0 or e.get("t", 0) < since_ts:
                    continue
                seen.add(e["key"])
                rows.append((e["t"], e["key"], sh, float(e["cost"]), float(e["pnl"])))
    return rows


def tstat(xs):
    n = len(xs)
    if n < 2:
        return float("nan")
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m / (sd / math.sqrt(n)) if sd > 0 else float("inf")


def main(argv):
    data, since, units = "data", None, None
    rest = argv[1:]
    if rest and not rest[0].startswith("--"):
        data, rest = rest[0], rest[1:]
    for i, a in enumerate(rest):
        if a == "--since":
            since = rest[i + 1]
        if a == "--units":
            units = set(rest[i + 1].split(","))
    since_ts = time.mktime(time.strptime(since, "%Y-%m-%d")) - time.timezone if since else 0
    print(f"journals in {data}/journal-*, since {since or 'start'}; per-share result of a window = pnl / shares")
    hdr = (f"{'unit':24s} {'win':>5s} {'lost':>4s} {'avg px':>6s} {'c/sh':>6s} {'t win':>6s} {'t day':>6s} {'days':>4s} "
           f"{'$':>8s} {'$ c/sh':>6s} {'loss%':>6s} {'up95%':>6s} {'b/e%':>5s}  verdict")
    print(hdr)
    print("-" * len(hdr))
    for jdir in sorted(glob.glob(os.path.join(data, "journal-*"))):
        unit = os.path.basename(jdir)[len("journal-"):]
        if units and unit not in units:
            continue
        rows = load(jdir, since_ts)
        if not rows:
            continue
        n = len(rows)
        per = [p / sh for _, _, sh, _, p in rows]
        lost = sum(1 for x in per if x < 0)
        px = sum(c for _, _, _, c, _ in rows) / sum(sh for _, _, sh, _, _ in rows)
        byday = collections.defaultdict(list)
        for (t, _, sh, _, p) in rows:
            byday[time.strftime("%Y-%m-%d", time.gmtime(t))].append(p / sh)
        dm = [sum(v) / len(v) for v in byday.values()]
        m, tw, td = sum(per) / n, tstat(per), tstat(dm)
        usd = sum(p for *_, p in rows)
        wsh = 100 * usd / sum(sh for _, _, sh, _, _ in rows)      # the money: size-weighted cents per share
        loss = up = be = None
        if px >= 0.90:
            be = (1 - px - fee(px)) / (1 - fee(px))
            loss, up = lost / n, upper95(lost, n)
        if m < 0:
            verdict = "NEGATIVE"
        elif (n >= 150 and tw >= 2.5) or (up is not None and up < be):
            verdict = "PROVEN"
        elif be is not None:
            k = need_more(lost, n, be)
            verdict = f"NOT PROVEN, need {k if k is not None else '>20000'} windows without a loss"
        else:
            verdict = "NOT PROVEN"
        lp = f"{100 * loss:6.2f} {100 * up:6.2f} {100 * be:5.2f}" if be is not None else f"{'':>6s} {'':>6s} {'':>5s}"
        if wsh < 0 <= m:
            verdict += " (money negative: the losses came at bigger sizes)"
        tws, tds = (f"{tw:+6.2f}", f"{td:+6.2f}") if lost else (f"{'-':>6s}", f"{'-':>6s}")   # without a loss t means nothing
        print(f"{unit:24s} {n:5d} {lost:4d} {px:6.3f} {100 * m:+6.2f} {tws} {tds} {len(dm):4d} {usd:+8.2f} {wsh:+6.2f} {lp}  {verdict}")


if __name__ == "__main__":
    main(sys.argv)
