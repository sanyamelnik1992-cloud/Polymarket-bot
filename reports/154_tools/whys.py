"""Read-only: per live unit since a date, counts of lock_state why, rejects and misses (journals only)."""
import collections, datetime, glob, json, sys

since = datetime.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=datetime.timezone.utc).timestamp()
for unit in sys.argv[2:]:
    why = collections.Counter(); rej = collections.Counter(); miss = collections.Counter(); kinds = collections.Counter()
    wins_keys = set()
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) < since:
                    continue
                t = e.get("type")
                kinds[t] += 1
                if t == "lock_state":
                    w = str(e.get("why"))
                    why[w.split(":")[0] + (":" + w.split(":")[1] if w.startswith("risk:") and ":" in w else "")] += 1
                elif t == "order_rejected":
                    rej[(e.get("code"), str(e.get("message"))[:70])] += 1
                elif t == "lock_miss":
                    miss[str(e.get("error"))[:70]] += 1
    print("==", unit)
    print("  events:", dict(kinds.most_common(14)))
    print("  why:", why.most_common(25))
    print("  rejected:", rej.most_common(8))
    print("  miss:", miss.most_common(8))
