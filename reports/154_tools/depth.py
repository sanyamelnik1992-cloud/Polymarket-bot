"""Read-only: the shares on offer at our price when the bot bought (lock_entry ask_sz), by unit and coin: median and the share of
entries with at least 10 / 15 / 20 / 30 shares there. Plus results by coin (equal stake)."""
import collections, glob, json, statistics, sys

for unit in sys.argv[1:]:
    ent, st = {}, {}
    for f in sorted(glob.glob(f"data/journal-{unit}/*/events.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"lock_entry"' not in line and '"settle"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e["type"] == "lock_entry":
                    ent.setdefault(e["key"], e)
                else:
                    st[e["key"]] = e
    by = collections.defaultdict(list)
    res = collections.defaultdict(lambda: [0, 0, 0.0])
    for k, e in ent.items():
        coin = k.split("-")[0]
        if unit == "lock-15-live" and (e.get("p") or 0) < 0.95:
            continue
        if e.get("ask_sz") is not None:
            by[coin].append(float(e["ask_sz"]))
        s = st.get(k)
        sh = ((s or {}).get("up") or 0) + ((s or {}).get("down") or 0)
        if s and sh:
            r = res[coin]
            r[0] += 1; r[1] += s["pnl"] < 0; r[2] += 100 * s["pnl"] / sh
    print("==", unit)
    for coin in sorted(by):
        v = by[coin]
        share = lambda x: 100 * sum(a >= x for a in v) / len(v)
        n, lost, c = res[coin]
        print(f"  {coin:5s} entries {len(v):4d} median on offer {statistics.median(v):7.1f}  >=10 {share(10):5.1f}%  >=15 {share(15):5.1f}%"
              f"  >=20 {share(20):5.1f}%  >=30 {share(30):5.1f}%   settled {n} lost {lost} mean {c / n if n else 0:+.2f} c")
