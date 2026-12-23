"""Read-only: per unit, settled windows by model p band / entry price band / coin, c a share at equal stake (pnl / shares)."""
import collections, glob, json, sys

def per_unit(unit):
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
                if e.get("type") == "lock_entry":
                    ent.setdefault(e["key"], e)
                elif e.get("type") == "settle":
                    st[e["key"]] = e
    rows = []
    for k, s in st.items():
        e = ent.get(k)
        sh = (s.get("up") or 0) + (s.get("down") or 0)
        if not e or sh <= 0:
            continue
        rows.append(dict(key=k, coin=k.split("-")[0], p=e.get("p") or 0, price=s["cost"] / sh, ask=e.get("ask") or 0,
                         cps=100 * s["pnl"] / sh, lost=s["pnl"] < 0, t=s["t"]))
    return rows

def show(title, rows, keyf):
    g = collections.defaultdict(list)
    for r in rows:
        g[keyf(r)].append(r)
    print(" ", title)
    for k in sorted(g):
        v = g[k]
        n = len(v); m = sum(r["cps"] for r in v) / n
        sd = (sum((r["cps"] - m) ** 2 for r in v) / (n - 1)) ** 0.5 if n > 1 else 0
        t = m / (sd / n ** 0.5) if sd else 0
        print(f"    {str(k):14s} n {n:4d} lost {sum(r['lost'] for r in v):3d} mean {m:+6.2f} c/share t {t:+5.2f}")

for unit in sys.argv[1:]:
    rows = per_unit(unit)
    print("==", unit, len(rows))
    if "lock-15-live" in unit:
        rows = [r for r in rows if r["p"] >= 0.95]
        print("  (only p >= 0.95: today's rule)")
        show("by p", rows, lambda r: ">=.99" if r["p"] >= .99 else ".97-.99" if r["p"] >= .97 else ".95-.97")
        show("by price paid", rows, lambda r: "<.90" if r["price"] < .90 else ".90-.93" if r["price"] < .93 else ".93-.96" if r["price"] < .96 else ">=.96")
        show("by edge p-price", rows, lambda r: "edge>=.06" if r["p"] - r["price"] >= .06 else "edge.03-.06" if r["p"] - r["price"] >= .03 else "edge<.03")
    else:
        show("by price paid", rows, lambda r: "<.985" if r["price"] < .985 else ".985-.989" if r["price"] < .9895 else ">=.9895")
        show("by coin", rows, lambda r: r["coin"])
