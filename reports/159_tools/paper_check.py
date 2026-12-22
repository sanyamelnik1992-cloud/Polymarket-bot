"""reports/159 section 4, point 4: did the paper twin on Pyth have a price and a strike whenever it had to decide?
Usage: python -I reports/159_tools/paper_check.py JOURNAL_DIR   (the folder with the runs' */events.jsonl). Read only."""
import collections
import glob
import json
import sys

rows = []
for f in sorted(glob.glob(sys.argv[1] + "/*/events.jsonl")):
    for line in open(f, errors="ignore"):
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
rows.sort(key=lambda r: r["t"])
t0, t1 = rows[0]["t"], rows[-1]["t"]
status = [r for r in rows if r["type"] == "status" and "pyth" in r["stats"]]
first = next((r["t"] for r in status if all(v[0] is not None for v in r["stats"]["pyth"].values())), None)
print(f"journal {(t1 - t0) / 3600:.1f} h; runs {sum(r['type'] == 'start' for r in rows)}; first full offset after {(first - t0) / 60 if first else float('nan'):.1f} min")
warm = [r for r in status if first and r["t"] >= first]
coins = sorted(status[-1]["stats"]["pyth"]) if status else []
for a in coins:
    off = [r["stats"]["pyth"][a] for r in warm]
    print(f"  {a}: offset known {sum(o[0] is not None for o in off) / max(len(off), 1):.1%} of {len(off)} status lines, claimed error "
          f"now {off[-1][1] if off else None} bp, frozen {sum(a in r['stats'].get('pyth_frozen', []) for r in warm)} lines")
ages = [x for r in warm for x in (r["stats"].get("cl_ages_ms") or {}).values() if x is not None]
print(f"  age of the newest price: median {sorted(ages)[len(ages) // 2] if ages else None} ms, older than 2.6 s in {sum(x > 2600 for x in ages) / max(len(ages), 1):.1%}")
got = {r["key"]: r["t"] for r in reversed(rows) if r["type"] in ("strike", "strike_published")}
want = [f"{a}-{T}" for T in range(int(t0 // 900 + 1) * 900, int(t1), 900) for a in coins if T + 840 < t1]
late = [k for k in want if got.get(k, 9e18) > int(k.split("-")[1]) + 838]
print(f"strikes: {len(want)} windows closed since the first full one, known before the closing minute in {len(want) - len(late)}; missing: {late[:8]}")
why = collections.Counter(r.get("why") for r in rows if r["type"] == "lock_state")
print("closing-minute states by reason:", dict(why.most_common(12)))
settle = [r for r in rows if r["type"] == "settle"]
print(f"orders {sum(r['type'] in ('lock_entry', 'lock_miss') for r in rows)}, bought {sum(r['type'] == 'lock_entry' for r in rows)}, settled {len(settle)}, "
      f"lost {sum(r.get('pnl', 0) < 0 for r in settle)}, result {sum(r.get('pnl', 0) for r in settle):+.2f} $")
err = [abs(r["err_bp"]) / max(b["noise_bp"], 1e-9) for a in coins for b, r in zip([x for x in rows if x["type"] == "pyth_gap" and x["asset"] == a],
       [x for x in rows if x["type"] == "pyth_gap" and x["asset"] == a][1:]) if "err_bp" in r and "noise_bp" in b]
if err:
    print(f"errors of the offset: {len(err)}, above 1 / 2 / 3 claimed errors: {sum(e > 1 for e in err) / len(err):.0%} / {sum(e > 2 for e in err) / len(err):.1%} / {sum(e > 3 for e in err) / len(err):.1%}")
