"""Sum the "entries by the Binance jump before them" lines of one unit's run reports over the server-reports history.

    python shock_runs.py DIR
DIR holds every committed version of runs/<unit>.txt, e.g.
    for c in $(git log origin/server-reports --format=%h -- runs/pmbot-lock-15-live.txt); do
        git show $c:runs/pmbot-lock-15-live.txt > DIR/$c.txt; done
A run (journal directory) is counted once, from its longest version. Entries whose settle falls after the run's last report
(at a restart or a day stop) are missing, so the totals are a lower bound."""
import os
import re
import sys

d = sys.argv[1]
runs = {}
for f in os.listdir(d):
    t = open(os.path.join(d, f)).read()
    m = re.search(r"^run: (\S+)", t, re.M)
    if not m:
        continue
    dur = re.search(r"duration: ([\d.]+) min", t)
    dur = float(dur.group(1)) if dur else 0.0
    if m.group(1) not in runs or dur > runs[m.group(1)][0]:
        runs[m.group(1)] = (dur, t)
tot = {}
for run, (dur, t) in sorted(runs.items()):
    for line in t.splitlines():
        m = re.match(r"\s+(<= 2.5 bp|> 2.5 bp)[^:]*:\s+(\d+) /\s+(\d+) /\s+(\d+) /\s+([+-][\d.]+)", line)
        if m:
            a = tot.setdefault(m.group(1), [0, 0, 0, 0.0])
            for i in range(3):
                a[i] += int(m.group(i + 2))
            a[3] += float(m.group(5))
            print(f"{os.path.basename(run)} {dur:7.1f} min  {m.group(1):9s} {m.group(2):>3s} / {m.group(3):>3s} / {m.group(4):>2s} / {m.group(5)}")
print(f"{len(runs)} runs")
for k, (n, s, lost, pnl) in tot.items():
    print(f"TOTAL {k:9s}: entries {n}, settled {s}, lost {lost}, pnl {pnl:+.2f}$")
