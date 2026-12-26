#!/usr/bin/env bash
# Pull new commits from GitHub, test them, restart what changed.  Runs as root from pmbot-autoupdate.timer
# (every 2 min) or on demand: /update in Telegram, or  sudo systemctl start pmbot-autoupdate
#
#   branch: PMBOT_BRANCH in /etc/pmbot/pmbot.env (default: main)
#   fast-forward only; if the tests fail the update is rolled back, the commit is remembered as bad and skipped
#   until a newer commit arrives. Never touches data/, the env file or untracked files.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OWNER="$(stat -c %U "$REPO")"
BRANCH="${PMBOT_BRANCH:-main}"
STATE="$REPO/data/state"
BAD="$STATE/autoupdate_bad_commit"
PY="$REPO/.venv/bin/python"
cd "$REPO"

as_owner() { sudo -u "$OWNER" -H "$@"; }
notify() { as_owner "$PY" scripts/tg_send.py "$1" || true; echo "$1"; }
g() { as_owner git "$@"; }   # git as the repo owner (root would hit "dubious ownership")

as_owner mkdir -p "$STATE"
g fetch -q origin "$BRANCH" || { echo "git fetch failed"; exit 1; }
OLD="$(g rev-parse HEAD)"
NEW="$(g rev-parse "origin/$BRANCH")"
[ "$OLD" = "$NEW" ] && exit 0
[ -f "$BAD" ] && [ "$(cat "$BAD")" = "$NEW" ] && exit 0

if [ "$(g rev-parse --abbrev-ref HEAD)" != "$BRANCH" ]; then
  g checkout -q "$BRANCH" 2>/dev/null || g checkout -q -b "$BRANCH" "origin/$BRANCH" || {
    notify "⚠️ автообновление: не могу переключиться на ветку $BRANCH"; exit 1; }
  OLD="$(g rev-parse HEAD)"
fi
if [ -n "$(g status --porcelain --untracked-files=no)" ]; then
  notify "⚠️ автообновление пропущено: на сервере есть незакоммиченные правки в коде (git status)"
  exit 1
fi
if ! g merge -q --ff-only "origin/$BRANCH"; then
  notify "⚠️ автообновление: история $BRANCH разошлась с сервером (не fast-forward). Нужна ручная проверка."
  exit 1
fi

CHANGED="$(g diff --name-only "$OLD" "$NEW")"
LOG="$(g log --format='• %h %s' "$OLD..$NEW" | head -15)"

if grep -q '^requirements.txt$' <<< "$CHANGED"; then
  as_owner "$REPO/.venv/bin/pip" install -q -r requirements.txt || {
    g reset -q --hard "$OLD"; echo "$NEW" > "$BAD"
    notify "🔴 обновление ${NEW:0:7} откатено: pip install упал"; exit 1; }
fi

TESTLOG="$STATE/autoupdate_tests.log"
if ! as_owner "$PY" -m pytest -q -x >"$TESTLOG" 2>&1; then
  g reset -q --hard "$OLD"
  echo "$NEW" > "$BAD"
  notify "🔴 обновление ${NEW:0:7} откатено: тесты не прошли
$(tail -n 15 "$TESTLOG")"
  exit 1
fi
rm -f "$BAD"

# here-string, not `echo | grep -q`: with pipefail grep -q leaves at the first match, echo dies of SIGPIPE on a long list and
# the test reads false, so the units were silently NOT installed (15 Nov, pmbot-lock-15-alt: "echo: write error: Broken pipe")
if grep -qE '^deploy/.*\.(service|timer)$|^deploy/install_units.sh$' <<< "$CHANGED"; then
  bash deploy/install_units.sh "$OWNER"
fi

# restart only what is running. Bots stop gracefully (cancel all orders, wait for settlements: up to ~15 min
# without quotes), so --no-block -- and not at all when only docs/reports/tests changed (frequent phone commits).
RESTARTED=()
RUNTIME="$(echo "$CHANGED" | grep -vE '\.md$|^reports/|^tests/' || true)"
# reports/197: new numbers in settings files alone restart only the bots that read these files: a restart costs a ladder of thousands of bids half an hour
ONLY=""
if [ -n "$RUNTIME" ] && ! grep -qvE '^config/[a-z0-9_]+\.toml$' <<< "$RUNTIME"; then ONLY="$RUNTIME"; fi
touched() {   # touched <unit>: does this update change something for it? A unit that names no settings file may read any
  [ -z "$ONLY" ] && return 0
  local run; run="$(grep -h '^ExecStart=' "$REPO/deploy/$1.service" 2>/dev/null)"
  grep -qE 'config/[a-z0-9_]+\.toml' <<< "$run" || return 0
  local f; while read -r f; do grep -qF -- "$f" <<< "$run" && return 0; done <<< "$ONLY"
  return 1
}
if [ -n "$RUNTIME" ]; then
  for u in pmbot-5m pmbot-5m-b pmbot-5m-c pmbot-5m-d pmbot-5m-e pmbot-5m-f pmbot-5m-g pmbot-5m-g2 pmbot-5m-h pmbot-5m-live pmbot-lock pmbot-lock-wide pmbot-lock-15 pmbot-lock-maker pmbot-lock-maker2 pmbot-lock-tier pmbot-lock-tier-wide pmbot-lock-15-tier pmbot-lock-15-alt pmbot-lock-maker3 pmbot-lock-99 pmbot-lock-99-live pmbot-lock-tier-pb pmbot-lock-tier-late pmbot-lock-live pmbot-lock-15-live pmbot-lock-early pmbot-lock-15-early pmbot-lock-15-early-live pmbot-lock-15-early-alt pmbot-lock-15-early-stop pmbot-lock-1h-early pmbot-lock-1h-early-live pmbot-lock-1h-tier pmbot-lock-4h-early pmbot-lock-4h-early-live pmbot-lock-1d-early pmbot-lock-1d-early-live pmbot-above pmbot-range pmbot-daily pmbot-daily-live pmbot-restbids-live pmbot-traps pmbot-traps-games pmbot-traps-live pmbot-traps-games-live pmbot-traps-ingame pmbot-traps-ingame-live pmbot-traps-updown-live pmbot-traps-wide-live pmbot-traps-mid-live pmbot-traps-top-live pmbot-traps-weather-live pmbot-pairs-live pmbot-daily-wide pmbot-daily-long pmbot-hour-above pmbot-lock-touch pmbot-lock-fair pmbot-lock-fair-live pmbot-lock-fair-fut pmbot-lock-15-fair pmbot-lock-99-sigma pmbot-maker pmbot-maker-safe pmbot-maker-v2 pmbot-maker-v2f pmbot-maker-v2h pmbot-maker-v3 pmbot-maker-v3h pmbot-maker-v4 pmbot-maker-v5 pmbot-maker-v6 pmbot-maker-v7 pmbot-maker-v7e pmbot-maker-v7f pmbot-maker-v8 pmbot-maker-v2n pmbot-maker-v8n pmbot-maker-v2nx pmbot-maker-live pmbot-rewards pmbot-weather-rec pmbot-feedrec pmbot-findaily pmbot-gpu-index pmbot-arb pmbot-hourly pmbot-hourly-last pmbot-hour-above-live pmbot-dips-live pmbot-tg; do
    # 3 s apart: ten Python processes starting at once (imports, tables, feeds) saturate the 2 vCPU for a minute
    if systemctl is-active -q "$u" && touched "$u"; then systemctl restart --no-block "$u"; RESTARTED+=("$u"); sleep 3; fi
  done
fi
# reports/119: the release recorder and the latency probe restart only when their own code changes (a restart inside a recording
# window or a probe session costs seconds of the measurement; both resume from their files)
if grep -qE '^(pmbot/release.py|scripts/record_release.py|config/release_rec.toml|deploy/pmbot-release-rec.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-release-rec; then
  systemctl restart --no-block pmbot-release-rec; RESTARTED+=("pmbot-release-rec")
fi
# reports/173: so does the basketball paper log (after a restart a running game needs ten new score updates before it may be bought)
if grep -qE '^(pmbot/hoops.py|scripts/run_hoops.py|config/hoops.toml|config/hoops_model.npz|config/hoops_lines.npz|deploy/pmbot-hoops.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-hoops; then
  systemctl restart --no-block pmbot-hoops; RESTARTED+=("pmbot-hoops")
fi
# reports/172: built on the runner of pmbot-hoops
if grep -qE '^(pmbot/soccer.py|pmbot/hoops.py|scripts/run_soccer.py|scripts/run_hoops.py|config/soccer.toml|config/soccer_model.npz|deploy/pmbot-soccer.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-soccer; then
  systemctl restart --no-block pmbot-soccer; RESTARTED+=("pmbot-soccer")
fi
# reports/189: the same runner once more (after a restart the running game is known again within a minute)
if grep -qE '^(pmbot/dota.py|pmbot/hoops.py|scripts/run_dota.py|scripts/run_hoops.py|config/dota.toml|config/dota_model.json|deploy/pmbot-dota.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-dota; then
  systemctl restart --no-block pmbot-dota; RESTARTED+=("pmbot-dota")
fi
if grep -qE '^(pmbot/dates.py|scripts/run_dates.py|config/dates.toml|deploy/pmbot-dates.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-dates; then
  systemctl restart --no-block pmbot-dates; RESTARTED+=("pmbot-dates")
fi
# reports/170: its missed minutes come back from Hyperliquid's candles
if grep -qE '^(pmbot/stocks.py|scripts/run_stocks.py|config/stocks.toml|config/stocks_model.npz|deploy/pmbot-stocks.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-stocks; then
  systemctl restart --no-block pmbot-stocks; RESTARTED+=("pmbot-stocks")
fi
# reports/171: built on the runner of pmbot-dates
if grep -qE '^(pmbot/dips.py|pmbot/dates.py|scripts/run_dips.py|scripts/run_dates.py|config/dips.toml|deploy/pmbot-dips.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-dips; then
  systemctl restart --no-block pmbot-dips; RESTARTED+=("pmbot-dips")
fi
if grep -qE '^(pmbot/latprobe.py|scripts/run_latprobe.py|config/latprobe.toml|pmbot/bot/maker_live.py|deploy/pmbot-latprobe.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-latprobe; then
  systemctl restart --no-block pmbot-latprobe; RESTARTED+=("pmbot-latprobe")
fi
if grep -qE '^(pmbot/recorder.py|scripts/record_live.py|deploy/pmbot-recorder.service)$' <<< "$CHANGED" \
   && systemctl is-active -q pmbot-recorder; then
  systemctl restart --no-block pmbot-recorder; RESTARTED+=("pmbot-recorder")
fi

notify "✅ код обновлён ${OLD:0:7} → ${NEW:0:7} ($BRANCH), тесты ок
$LOG
перезапуск: ${RESTARTED[*]:-не нужен (менялись только документы/отчёты/тесты) или ничего не запущено}"
