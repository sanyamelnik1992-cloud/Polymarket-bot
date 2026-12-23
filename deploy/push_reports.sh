#!/usr/bin/env bash
# Hourly: write scripts/server_report.py output into a separate worktree on branch `server-reports` and push it.
# Code branches are never touched. Runs as the repo owner (pmbot-reports.service), needs the deploy key with write access.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WT="$REPO/data/server-reports"
BR=server-reports
cd "$REPO"

if [ ! -d "$WT/.git" ] && [ ! -f "$WT/.git" ]; then
  git worktree prune
  if git ls-remote --exit-code --heads origin "$BR" >/dev/null 2>&1; then
    git fetch -q origin "$BR"
    git worktree add -q -B "$BR" "$WT" "origin/$BR"
  else
    # orphan branch without `worktree add --orphan` (needs git >= 2.42; Ubuntu 22.04 has 2.34)
    root="$(git -c user.name="pmbot server" -c user.email="pmbot@server" commit-tree \
      "$(git hash-object -w -t tree /dev/null)" -m "server reports: empty root")"
    git branch -f "$BR" "$root"
    git worktree add -q "$WT" "$BR"
  fi
fi

"$REPO/.venv/bin/python" scripts/server_report.py "$WT"
# reports/84: a compact weather table (events x decision times x buckets: books, forecasts, METAR max, winner) every 3 hours,
# so the recorder's data can be analysed off the server. Never fails the report.
if [ $(( 10#$(date -u +%H) % 3 )) -eq 0 ] && [ -d data/weather ]; then
  nice -n 19 "$REPO/.venv/bin/python" scripts/weather_extract.py data/weather "$WT/weather" >/dev/null 2>&1 || true
fi
# reports/87: the price-source race (which venue shows a move first, when the Polymarket makers react) from data/feeds
if [ -d data/feeds ]; then
  timeout 600 nice -n 19 "$REPO/.venv/bin/python" scripts/feed_race.py data/feeds "$WT/feeds" >/dev/null 2>&1 || true
fi
# reports/119: the FOMC / CPI release recordings, the finance daily paper logger and the latency probe (summaries, rows, books;
# a file only when it changed, no wallet addresses, no order journal)
timeout 300 nice -n 19 "$REPO/.venv/bin/python" scripts/research_export.py data "$WT" >/dev/null 2>&1 || true
# reports/160 (23 Dec, owner: "нужно подключить pyth"): how exact the Pyth prices are, from the server's own recording and the paper twin's
# journal (finds the folders itself, read only, numbers only) -> pyth/check.txt; only to watch, stops by itself after 30 Dec
timeout 240 nice -n 19 "$REPO/.venv/bin/python" scripts/pyth_check.py "$WT" >/dev/null 2>&1 || true
cd "$WT"
git add -A
if git diff --cached --quiet; then exit 0; fi
git -c user.name="pmbot server" -c user.email="pmbot@server" commit -q -m "server report $(date -u '+%Y-%m-%d %H:%M') UTC"
git push -q origin "$BR"
