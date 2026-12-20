"""Ступени 15m live, read-only: real entries since SINCE by p at entry, each window weighted equally (P&L a share of that window).
Usage: python3 -I st15f.py <journal_root> <since_unix>"""
import collections, json, math, os, sys
ROOT, SINCE = sys.argv[1], float(sys.argv[2])
ent, st = {}, {}
for d in sorted(os.listdir(ROOT)):
    f = os.path.join(ROOT, d, "events.jsonl")
    if not os.path.exists(f):
        continue
    with open(f, errors="replace") as fh:
        for line in fh:
            if '"lock_entry"' not in line and '"settle"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            k = r.get("key")
            if not k:
                continue
            if r["type"] == "lock_entry" and r.get("t", 0) >= SINCE:
                ent.setdefault(k, r)
            elif r["type"] == "settle":
                st[k] = r
g = collections.defaultdict(list)
for k, e in ent.items():
    s = st.get(k)
    if not s:
        continue
    sh = (s.get("up") or 0) + (s.get("down") or 0)
    if sh <= 0:
        continue
    p = e.get("p", 0)
    t = "p .93-.95 (<=.91)" if p < 0.95 else "p .95-.97 (<=.93)" if p < 0.97 else "p .97-.99 (<=.95)" if p < 0.99 else "p >=.99 (<=.98)"
    g[t].append((s["pnl"] / sh, s["cost"] / sh, s["pnl"] < 0, sh))
for t in sorted(g):
    xs = [x[0] for x in g[t]]
    n = len(xs)
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0
    lost = sum(x[2] for x in g[t])
    avgc = sum(x[1] for x in g[t]) / n
    lsh = [x[3] for x in g[t] if x[2]]
    print(f"{t}: {n} windows, {lost} lost ({100 * lost / n:.1f} %), avg cost {avgc:.3f} a share -> equal stake {100 * m:+.2f} c a share "
          f"(t {m / (sd / math.sqrt(n)) if sd else 0:.1f}); shares in the lost windows {[round(x) for x in lsh]}, avg shares a window {sum(x[3] for x in g[t]) / n:.1f}")
