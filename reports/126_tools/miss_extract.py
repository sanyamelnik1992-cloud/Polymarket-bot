"""Run on the server in data/ (read-only): the lock_entry / lock_miss / settle / order events of the two 15m live units as one JSON list
(reports/126 section 2). Then: python gamma_win.py miss_keys.json gamma_win.json (outcomes of the missed windows) and miss.py."""
import glob
import json

out = []
for unit in ("journal-lock-15-live", "journal-lock-15-early-live"):
    for f in sorted(glob.glob(unit + "/202*/events.jsonl")):
        for line in open(f):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("type") in ("lock_miss", "lock_entry", "order_rejected", "settle", "order_filled"):
                r["unit"] = unit
                out.append(r)
print(json.dumps(out))
