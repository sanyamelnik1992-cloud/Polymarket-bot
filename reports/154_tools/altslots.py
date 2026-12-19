"""Read-only: the paper slow units' entries replayed through the live cap (two open windows a unit): majors only at 10 shares vs majors
at 10 + BNB / DOGE / HYPE at 5. Does an alt take a slot a major would have used? Result in shares x cents (paper outcomes)."""
import collections, datetime, glob, json, sys

since = datetime.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=datetime.timezone.utc).timestamp()
MAJ, ALT = {"btc", "eth", "sol", "xrp"}, {"bnb", "doge", "hype"}
for unit in ("lock-1h-early", "lock-4h-early", "lock-1d-early"):
    ent, free, st = {}, {}, {}
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"lock_entry"' not in line and '"provisional"' not in line and '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) < since:
                    continue
                if e["type"] == "lock_entry":
                    ent.setdefault(e["key"], e)
                else:
                    free.setdefault(e["key"], e["t"])
                    if e["type"] == "settle":
                        st[e["key"]] = e
    rows = []
    for k, e in ent.items():
        s = st.get(k)
        sh = ((s or {}).get("up") or 0) + ((s or {}).get("down") or 0)
        if not s or not sh:
            continue
        rows.append((e["t"], free.get(k, e["t"] + 7200), k.split("-")[0], 100 * s["pnl"] / sh, s["pnl"] < 0))
    rows.sort()
    for label, coins in (("majors only", MAJ), ("majors + alts", MAJ | ALT)):
        open_, taken, money, lost, alts, displaced = [], 0, 0.0, 0, 0, 0
        for t0, t1, c, cps, l in rows:
            open_ = [x for x in open_ if x > t0]
            if c not in coins:
                continue
            if len(open_) >= 2:
                displaced += c in MAJ
                continue
            open_.append(t1)
            n = 10 if c in MAJ else 5
            taken += 1; money += n * cps / 100; lost += l; alts += c in ALT
        print(f"{unit:14s} {label:14s} entries {taken:4d} (alts {alts:3d}) lost {lost}  majors refused by the cap {displaced:3d}  paper result ${money:+.2f}")
