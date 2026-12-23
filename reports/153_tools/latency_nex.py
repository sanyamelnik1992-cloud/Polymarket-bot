"""reports/153: the live order time (decision -> the exchange's answer, journal `ms` of lock_entry / lock_miss) before and after
the NEX engine switch (14 Dec 2026 ~12:00 UTC; scripts/nex_signals.py saw NEX at 12:49 UTC), split by the Binance move at the
decision (max |mv1|, |mv3|). The 15m / 5m / 1h markets hold a taker order 150 ms (`itode`), the 4h / 1d ones answered in 51-292 ms.

Run from the repo root on the server: python3 -I reports/153_tools/latency_nex.py
Reads journals only: no network, no orders.
"""
import datetime
import glob
import json

NEX = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp()
START = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc).timestamp()
UNITS = ["lock-15-live", "lock-15-early-live", "lock-1h-early-live", "lock-4h-early-live", "lock-1d-early-live", "lock-99-live"]
HELD = {"lock-15-live", "lock-15-early-live", "lock-1h-early-live", "lock-99-live"}


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else float("nan")


def main():
    rows = []
    for u in UNITS:
        for f in glob.glob(f"data/journal-{u}/*/events.jsonl"):
            with open(f) as fh:
                for line in fh:
                    if '"lock_entry"' not in line and '"lock_miss"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("type") not in ("lock_entry", "lock_miss") or e["t"] < START or e.get("error"):
                        continue
                    if isinstance(e.get("ms"), (int, float)):
                        mv = max(abs(e.get("mv1") or 0), abs(e.get("mv3") or 0))
                        rows.append((u, e["t"] >= NEX, e["ms"], mv))
    print("held markets only (15m / 5m / 1h: the 150 ms taker hold):")
    for label, test in [("all", lambda mv: True), ("calm < 1 bp", lambda mv: mv < 1), ("move >= 1 bp", lambda mv: mv >= 1),
                        ("move >= 2.5 bp", lambda mv: mv >= 2.5)]:
        for nex in (False, True):
            xs = [r[2] for r in rows if r[0] in HELD and r[1] == nex and test(r[3])]
            if xs:
                print(f"  {label:15s} {'NEX' if nex else 'old'} n {len(xs):4d} p50 {q(xs, .5):5.0f} p90 {q(xs, .9):5.0f} "
                      f"p99 {q(xs, .99):5.0f} ms")
    print("by unit:")
    for u in UNITS:
        for nex in (False, True):
            xs = [r[2] for r in rows if r[0] == u and r[1] == nex]
            if xs:
                print(f"  {u:20s} {'NEX' if nex else 'old'} n {len(xs):4d} p50 {q(xs, .5):5.0f} p90 {q(xs, .9):5.0f} ms")


if __name__ == "__main__":
    main()
