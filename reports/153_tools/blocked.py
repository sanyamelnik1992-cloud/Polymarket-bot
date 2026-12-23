"""reports/153: signals of the live units that the shared budget refused (lock_state why = risk:*) since a UTC date, with the
outcome of the same window from any unit's settle (paper twins included). The question of the end of reports/152: how often one
strategy took the shared reserve before another one.

Run from the repo root on the server: python3 -I reports/153_tools/blocked.py 2026-12-18
Reads journals only: no network, no orders.
"""
import collections
import datetime
import glob
import json
import sys

LIVE = ["lock-15-live", "lock-15-early-live", "lock-1h-early-live", "lock-4h-early-live", "lock-1d-early-live"]


def main(day):
    since = datetime.datetime.fromisoformat(day).replace(tzinfo=datetime.timezone.utc).timestamp()
    winners = {}
    for f in glob.glob("data/journal-*/*/events.jsonl"):
        with open(f) as fh:
            for line in fh:
                if '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "settle" and e.get("winner") and e["t"] >= since - 86400:
                    winners[e["key"]] = e["winner"]
    for u in LIVE:
        blocked, whys, entered = {}, collections.Counter(), set()
        for f in sorted(glob.glob(f"data/journal-{u}/*/events.jsonl")):
            with open(f) as fh:
                for line in fh:
                    if '"lock_state"' not in line and '"lock_entry"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e["t"] < since:
                        continue
                    if e["type"] == "lock_entry":
                        entered.add(e["key"])
                        continue
                    why = e.get("why") or ""
                    if why.startswith("risk:") and e.get("ask"):
                        whys[why] += 1
                        blocked.setdefault((e["key"], e.get("side")), (why, e["t"], e.get("ask"), e.get("z")))
        print(f"== {u}: blocked rows {dict(whys)}; windows entered {len(entered)}")
        for (key, side), (why, t, ask, z) in sorted(blocked.items(), key=lambda x: x[1][1]):
            win = winners.get(key, "?")
            res = "?" if win == "?" else ("WIN" if win[0] == side else "LOSS")
            later = " (entered later)" if key in entered else ""
            ts = datetime.datetime.utcfromtimestamp(t).strftime("%H:%M:%S")
            print(f"   {ts} {key} {side} {why} ask {ask} z {z} -> {win} {res}{later}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else datetime.datetime.utcnow().strftime("%Y-%m-%d"))
