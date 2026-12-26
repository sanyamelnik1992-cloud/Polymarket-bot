#!/usr/bin/env bash
cd /tmp/claude-0/s/591621585521/scratchpad/night/cheap
T=/home/user/Polymarket-bot/reports/193_tools; export PYTHONPATH=$T:/home/user/Polymarket-bot/reports/191_tools:/tmp/claude-0/s/591621585521/scratchpad/hourlive_wt/reports/176_tools
for k in esports soccer; do
  [ -s jun/ev_$k.json ] || python jun/ev.py 2026-06-01 2026-08-03 jun/ev_$k.json $k > jun/ev_$k.log 2>&1
  python - $k <<'P'
import json, sys
k = sys.argv[1]; E = json.load(open(f"jun/ev_{k}.json")); n = m = 0
for e in E: a = len(e[5]); e[5] = [x for x in e[5] if 1000 <= x[5] < 1e6]; n += a; m += len(e[5])
E = [e for e in E if e[5]]; json.dump(E, open(f"jun/evs_{k}.json", "w")); print(k, len(E), "events", m, "of", n, "markets", round(sum(x[5] for e in E for x in e[5]) / 1e6), "M shares")
P
  mkdir -p jun/$k; python $T/orders2.py jun/evs_$k.json jun/$k 2026-05-29 2026-08-04 1000 game > jun/orders_$k.log 2>&1
done
echo finished
