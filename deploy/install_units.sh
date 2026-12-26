#!/usr/bin/env bash
# Render deploy/*.service and deploy/*.timer into /etc/systemd/system (replacing __REPO__ / __USER__) and reload.
# Run as root from anywhere:  bash deploy/install_units.sh [user]
# Called by deploy/setup.sh and by deploy/autoupdate.sh when files in deploy/ change.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="${1:-$(stat -c %U "$REPO")}"

for f in "$REPO"/deploy/*.service "$REPO"/deploy/*.timer; do
  [ -e "$f" ] || continue
  dest="/etc/systemd/system/$(basename "$f")"
  sed -e "s#__REPO__#$REPO#g" -e "s#__USER__#$USER_NAME#g" "$f" > "$dest"
  # A Telegram /off survives a reboot even between two installs of the units.
  if [[ "$f" == *.service ]] && grep -q 'scripts/run_lock.py' "$f"; then
    name="$(basename "$f" .service)"
    printf '\n[Unit]\nConditionPathExists=!%s/data/state/off-%s\n' "$REPO" "$name" >> "$dest"
  fi
done

# the Telegram bot may start/stop/restart exactly these units and trigger an update -- nothing else
CMDS=""
for u in pmbot-5m pmbot-5m-b pmbot-5m-c pmbot-5m-d pmbot-5m-e pmbot-5m-f pmbot-5m-g pmbot-5m-g2 pmbot-5m-h pmbot-5m-live pmbot-lock pmbot-lock-wide pmbot-lock-15 pmbot-lock-maker pmbot-lock-maker2 pmbot-lock-tier pmbot-lock-tier-wide pmbot-lock-15-tier pmbot-lock-15-alt pmbot-lock-maker3 pmbot-lock-99 pmbot-lock-99-live pmbot-lock-tier-pb pmbot-lock-tier-late pmbot-lock-live pmbot-lock-15-live pmbot-lock-early pmbot-lock-15-early pmbot-lock-15-early-live pmbot-lock-15-early-alt pmbot-lock-15-early-stop pmbot-lock-1h-early pmbot-lock-1h-early-live pmbot-lock-1h-tier pmbot-lock-4h-early pmbot-lock-4h-early-live pmbot-lock-1d-early pmbot-lock-1d-early-live pmbot-above pmbot-range pmbot-daily pmbot-daily-live pmbot-restbids-live pmbot-traps pmbot-traps-games pmbot-traps-live pmbot-traps-games-live pmbot-traps-ingame pmbot-traps-ingame-live pmbot-traps-updown-live pmbot-traps-wide-live pmbot-traps-mid-live pmbot-traps-top-live pmbot-traps-weather-live pmbot-pairs-live pmbot-daily-wide pmbot-daily-long pmbot-hour-above pmbot-lock-touch pmbot-lock-fair pmbot-lock-fair-live pmbot-lock-fair-fut pmbot-lock-15-fair pmbot-lock-99-sigma pmbot-maker pmbot-maker-safe pmbot-maker-v2 pmbot-maker-v2f pmbot-maker-v2h pmbot-maker-v3 pmbot-maker-v3h pmbot-maker-v4 pmbot-maker-v5 pmbot-maker-v6 pmbot-maker-v7 pmbot-maker-v7e pmbot-maker-v7f pmbot-maker-v8 pmbot-maker-live pmbot-rewards pmbot-rewards-live pmbot-weather-rec pmbot-feedrec pmbot-release-rec pmbot-findaily pmbot-gpu-index pmbot-hoops pmbot-dates pmbot-stocks pmbot-dips pmbot-soccer pmbot-latprobe pmbot-arb pmbot-hourly pmbot-hourly-last pmbot-recorder pmbot-tg pmbot-hour-above-live pmbot-dips-live pmbot-autoupdate.service; do
  for a in start restart stop; do CMDS="$CMDS, /usr/bin/systemctl $a --no-block $u"; done
done
echo "$USER_NAME ALL=(root) NOPASSWD: ${CMDS#, }" > /etc/sudoers.d/pmbot
chmod 440 /etc/sudoers.d/pmbot
visudo -cf /etc/sudoers.d/pmbot >/dev/null
usermod -aG systemd-journal "$USER_NAME" 2>/dev/null || true

systemctl daemon-reload

# Retired bots (reports/83 section 15): never started at boot or by /resume. On 22 Nov a /resume after the live interceptor's
# day stop started the old makers A and C, L2 and the 5m early bot, still enabled at boot, next to the live bots. A paper unit
# of this list is also stopped; a live one only disabled, unless it is in STOP_LIVE. Bring one back by hand: /restart <unit>
# (it stays off at boot).
RETIRED="pmbot-5m pmbot-5m-b pmbot-5m-c pmbot-5m-d pmbot-5m-e pmbot-5m-f pmbot-5m-g pmbot-5m-g2 pmbot-5m-h pmbot-5m-live pmbot-lock pmbot-lock-wide pmbot-lock-15 pmbot-lock-maker pmbot-lock-maker2 pmbot-lock-tier pmbot-lock-tier-wide pmbot-lock-15-alt pmbot-lock-maker3 pmbot-lock-99 pmbot-lock-tier-pb pmbot-lock-tier-late pmbot-lock-live pmbot-lock-early pmbot-lock-fair-fut pmbot-hourly pmbot-hourly-last pmbot-arb pmbot-weather-rec pmbot-rewards pmbot-rewards-live pmbot-lock-fair pmbot-lock-fair-live pmbot-lock-15-fair pmbot-maker pmbot-maker-safe pmbot-maker-v2 pmbot-maker-v2f pmbot-maker-v2h pmbot-maker-v3 pmbot-maker-v3h pmbot-maker-v4 pmbot-maker-v5 pmbot-maker-v6 pmbot-maker-v7 pmbot-maker-v7e pmbot-maker-v7f pmbot-maker-v8 pmbot-maker-live pmbot-maker-v2n pmbot-maker-v8n pmbot-maker-v2nx pmbot-above pmbot-range pmbot-findaily pmbot-lock-touch pmbot-lock-15-early-alt"
# 8 Dec (reports/124, owner: "забери пожалуйста отчеты постоянные по мейкеру так как эта тема получается уже закрыта"): the maker
# direction is closed. Every paper maker (v2, v2h, v7, v8 were running; the paused ones too) and the live maker test are retired, and
# so is the exchange latency probe (pmbot-latprobe, reports/119: it measured how fast a MAKER can pull its bids; its sessions of 9 and
# 10 Dec are not needed any more). Their journals stay on the server. To bring one back: take it out of RETIRED (and STOP_LIVE).
# 18 Dec (reports/153, owner: "ну давай замеряй мейкер"): pmbot-latprobe is back for ONE more run on the new engine NEX (sessions in
# config/latprobe.toml, 19 and 21 Dec), started once by START_ONCE "pmbot-latprobe@nex-1219"; it exits after its last session.
# 19 Dec (reports/155): the probe passed the rule of reports/153 section 7 -> the maker back on the honest paper with the NEX answer
# times: pmbot-maker-v2n (v2h) and pmbot-maker-v8n (v8), PAPER ONLY, started once by START_ONCE.
# 19 Dec evening (reports/156): pmbot-maker-v2nx = v2n + Binance futures + the stale guard (maker.stale_c), the paired A/B, PAPER ONLY.
# 23 Dec (reports/155 section 5, owner: "Да, выключай бумажных мейкеров"): the three NEX makers lost 1 068 $ on paper in five days, every one
# of them every day, so the rule written before the data closes the maker for good. All three are retired; their journals stay.
# Live units of RETIRED that are stopped too (a graceful stop: open windows settle first). reports/86 (23 Nov): the live
# interceptor lost on the fills it can actually get (33 fills, 6 won where the prices paid implied 8.3). 24 Nov (owner: "выключай
# перехватчика"): its paper twin pmbot-lock-fair is retired too (reports/87 section 7: no price source beats Binance).
# 26 Nov (reports/94): the paper maker pmbot-maker ("fair" reference) makes room on the 2 vCPU for the live maker; the
# live test runs the rule of reports/95, whose paper twin is pmbot-maker-v2 (the old symmetric "min" rule, pmbot-maker-safe, is retired
# too: two paper makers + the live one do not fit the 2 vCPU; its paper result and the tape simulation stay in reports/94 and 95).
# 2 Dec (reports/104): the live maker test was stopped by a3c9832 and is back the same morning on the owner's word ("Живой мейкер на
# реальных деньгах пусть работает"): not retired, started once more by START_ONCE "pmbot-maker-live@test3" (same rule and limits).
STOP_LIVE="pmbot-lock-fair-live pmbot-maker-live"
# PAUSED (26 Nov, owner: "Если сервер перегружен то давай его разгрузим для нормальной работы, можем остановить пока что бумагу на время
# что бы мейкер нормально работал, а если все ок то просто куплю более мощный сервер"): PAPER units stopped and disabled like the retired
# ones, for as long as the 2 vCPU are too small for them. Live bots come first: in the live maker's first hour place / cancel took
# 152 / 187 ms (p95 668 / 786), the server was 60 % busy and the host stole 22 %. Not retired for good: to bring a unit back take it out
# of PAUSED and list it in RESUME_ONCE for ONE deploy (START_ONCE would not start it again: its marker is already there), then empty
# RESUME_ONCE. Paper units only (tests/test_ops.py checks it): a live unit here is skipped.
# 26 Nov evening (owner: "Давай бумажного мейкера, по деньгам не поднимай пока что"): pmbot-maker-v2 is back, next to its improved variant
# pmbot-maker-v3 (reports/96); the live maker stays stopped after its day stop.
# 1 Dec (reports/100, owner: "... запустим на мейкера тест до -20$ только перед этим оптимизируй сервер что бы задержка была
# минимальная"): the paper maker v3 is paused too (~11 % of a core): the live maker test comes first, its paper twin v2 stays.
# 3 Dec (owner: "Заливай в мейн ... Тогда сосредотачиваемся пока что на рабочих стратегиях и развиваем их"; the server has 4 vCPU since
# 3 Dec and was already at load ~4.6): the plain-broker paper makers v2f, v5 and v6 are paused (reports/110: the plain broker is too kind,
# no real money is proposed from them; v2 stays as the pair of the honest v2h), and their CPU goes back to the paper twins of the
# working rules: pmbot-lock-15-early (the twin of the live early 15m sniper) and pmbot-lock-99-sigma (the Sniper with the volatility
# pause, reports/88), both paused since 26 Nov for lack of CPU.
# 5 Dec (reports/116-117, owner: "Делай все эти пункты и заливай в мейн"): the honest paper makers v3h (the wide rule v3: reports/96
# and 116 rejected the idea) and the challengers v7e / v7f (rungs pulled earlier: reports/116 showed no fewer stale fills, less
# volume, $ a window 0.13 / 0.09 vs v7 0.33) are paused; the host stole ~30-37 % of the CPU. v2, v2h, v7 and the new v8 run on.
# 8 Dec (reports/124): every paused unit was a paper maker; they are all in RETIRED now, so the list is empty.
PAUSED=""
RESUME_ONCE="pmbot-lock-15-early pmbot-lock-99-sigma"
for u in $PAUSED; do
  f="$REPO/deploy/$u.service"
  [ -e "$f" ] || continue
  grep -q -- '--live' "$f" && continue
  systemctl --no-block disable -q --now "$u" 2>/dev/null || true
  rm -f "$REPO/data/state/.resumed-$u"                           # a later RESUME_ONCE starts it again
done
for u in $RETIRED; do
  f="$REPO/deploy/$u.service"
  [ -e "$f" ] || continue
  if grep -q -- '--live' "$f" && ! grep -qw -- "$u" <<< "$STOP_LIVE"; then
    systemctl disable -q "$u" 2>/dev/null || true
  else
    systemctl --no-block disable -q --now "$u" 2>/dev/null || true     # no wait: a bot's graceful stop can take minutes
  fi
done

# New research / paper units are started here ONCE, on the first deploy that brings them (the owner cannot run /restart; only
# his brother can): a marker in data/state remembers it, so a unit stopped later with /off stays stopped. reports/87: the
# price-source race recorder (stops by itself at its config's `until`); reports/88: the Sniper with the volatility pause (paper);
# reports/89: the paper maker (bids on both sides of the BTC 5m windows). reports/92 (24 Nov, the owner's "Давай"): the LIVE
# 15m early sniper at 5 shares is started here once too; after its day stop it stays stopped until a human restarts it.
# reports/94 (26 Nov, the owner's "запускай"): the LIVE maker test (5 shares, $10 resting, -$5 day stop) is started once too.
# reports/96 (26 Nov, the owner's "Давай бумажного мейкера"): the paper maker v3 (v2 with bids at least 1.5 x the fair value's 1 s move
# under it) is started once too.
# An entry "unit@tag" starts a unit that already ran once ONCE MORE (its own marker .started-unit@tag): reports/100 (1 Dec, the owner:
# "запустим на мейкера тест до -20$ только перед этим оптимизируй сервер") = the second live maker test, -$20 day stop.
# 3 Dec (reports/112, owner: "почему мы не успеваем? ... как успевать?" - "брат делай"): the paper maker v7 (the resting ladder on the
# honest broker, Binance perpetuals as the signal) is started once, ~13 % of a core; the owner is buying a bigger server for the fleet.
# 3 Dec (reports/110, owner: "на бумаге мы тоже зарабатываем, но ... когда выходим в лайф только теряем ... сделай все что в твоих
# силах", then "заливай все на сервер"): the HONEST paper makers v2h (the live rule: the check of the honest broker) and v3h (the wide
# rule: the candidate) are started once, ~13 % of a core each; no unit is paused for them (the live bots keep their CPU weight).
# 2 Dec (reports/105 section 8, owner: "Давай"): the paper maker v2f (the rule of v2 with a 40 / 40 ms order path in the paper broker: what
# speed is worth) is started once, ~11 % of a core.
# 2 Dec (reports/105): the paper maker v4 is paused (it lost to v2 on the same hours, its gate of reports/103 failed) and the favourite-only
# paper maker v6 takes its CPU (~13 % of a core).
# 1 Dec evening (reports/103, owner: "посмотри еще раз на нашего мейкера и подумай как его можно улучшить"): the paper maker v4 (v2 from
# second 30, underdog 5 c, up to 50 shares a side with the same 5 unpaired) next to v2 and the live test (~10 % of a core).
# 4 Dec (reports/114 section 8, owner: "Делай"): the paper early 15m sniper WITH A SALE ON A REVERSAL (pmbot-lock-15-early-stop: the
# twin's rule + lock.stop_price 0.80) is started once, ~11 % of a core; compared with the twin pmbot-lock-15-early, which holds.
# 4 Dec (reports/115, owner: "нужно что бы ты сделал так что бы в7 стал плюсовым"): the paper challengers v7e / v7f (the same ladder, rungs
# pulled EARLIER: the whole loss of the live and honest makers sits in fills whose fair value was already below the price) start once, ~13 % of a core each.
# 5 Dec (reports/120, owner: "будем тестить все на бумаге"): "Касание", the touch ladders (paper, one process, ~5-10 % of a core) start once.
# 5 Dec (reports/119, owner: "Делай все эти пункты и заливай в мейн"): the release recorder (books + trades around the FOMC decision of
# 9 Dec and the CPI of 10 Dec, no orders; it exits after the last release), the finance daily paper logger (no orders) and the LIVE
# latency probe (REAL 5-share bids 20+ c under the price on BTC 5m inside three sessions, <= $1 resting, stops for good after 3 fills;
# the owner's «замер разрешаю» was one of the points) start once; the probe sleeps until its first session and exits after the last.
# 13 Dec (owner: "Включи ступени"): the LIVE 15m Ступени (pmbot-lock-15-live, REAL MONEY, its rule and limits unchanged) stopped itself on
# its -$36 day stop on 12 Dec 14:33 UTC and waits for a human start; the entry @restart-1213 starts it once more (a new UTC day, so
# killed_for_good() lets it run). A later day stop or /off sticks: this entry has its marker and never fires again.
# 14 Dec (reports/139, owner: "запускай все их тогда на реальные деньги и будем смотреть и пробовать"): the LIVE early snipers on the 1h / 4h /
# 1d markets (REAL MONEY, a measurement: 5 shares, two windows, the first loss ends the day, the shared day fuse) start once.
# 23 Dec (reports/160, owner: "нам врятли одобрят чейлинк поэтому нужно подключить pyth"): the PAPER twin of the live 15m Ступени is back
# (retired since 17 Nov): it runs on the Pyth prices of reports/159 next to the live unit and starts once here.
# 24 Dec (reports/162): the paper twin of "Дневные рынки" (both 12:00 ET families priced by Binance history) starts once here. The LIVE unit
# pmbot-daily-live is only installed: it starts on the owner's word (then as an entry pmbot-daily-live@... of this list). reports/163: the paper
# experiment "Дневные рынки · шире" (cheaper favourites) starts once too; reports/164: so does "Часовой порог" (pmbot-hour-above, paper).
# reports/165: "Видеокарты · индекс" (pmbot-gpu-index), an hourly paper log of the GPU rental perpetuals, no orders, no keys: starts once.
# reports/166: "Дневные рынки · заранее" (pmbot-daily-long), the daily rule 8-2 h before the end, paper: starts once.
# 24 Dec (owner: "Да, запускай"): the LIVE unit "Дневные рынки" (pmbot-daily-live, REAL MONEY: 10 shares, <= $40 in the market, the whole test stops at -$40)
# starts once; a later stop or /off sticks. Its rule came out of the paper bots pmbot-above and pmbot-range: both are retired, and so are three paper
# bots that failed: pmbot-findaily (62 of 135 lost), pmbot-lock-touch (one purchase in 20 days), pmbot-lock-15-early-alt (5 lost of 261: twice the
# break-even). Their journals stay on the server.
# 25 Dec (reports/168, owner, the night of 24-25 Dec: "Как найдешь ты должен это сделать, сервер и все у тебя есть, запускай все что нужно и сделай"):
# the LIVE unit "Заявки заранее" (pmbot-restbids-live, REAL MONEY: 5 shares a bid, <= $40 of bids and positions together, the test stops at -$15,
# inside the $40 test budget approved for the daily markets on 24 Dec) starts once; a later stop or /off sticks.
# reports/164 section 7: the LIVE unit "Часовой порог" (pmbot-hour-above-live, REAL MONEY: 5 shares, one order a market, <= $12 in the market, the whole
# test ends $40 below its start) is only installed. It starts on the owner's word after the exam of its paper bot (then as an entry
# pmbot-hour-above-live@... of this list and of AUTOSTART, with risk.capital_since = the day of the start).
# reports/190: the LIVE unit "Резкий провал" (pmbot-dips-live, REAL MONEY: about 5 shares a purchase, <= $40 in the market, the whole test loses $20 at most)
# is only installed. It repeats the purchases of the paper bot pmbot-dips and starts on the owner's word after that bot's exam (then as an entry
# pmbot-dips-live@... of this list and of AUTOSTART, with mirror.test_since = the day of the start).
# reports/174: "Ловушки" (far bids in quiet markets): the paper twin pmbot-traps (every quiet market, no orders, no keys) and the LIVE unit pmbot-traps-live
# (REAL MONEY: 10 shares a bid (5 at the start), up to 1 000 bids, open positions <= $40, the test stops at -$15; owner, 25 Dec: "если нашел запусти на реальные деньги и проверим", "запускай больше акций") start once; a later stop or /off sticks.
# reports/175: "Ловушки: спорт", the same far bids before sports and esports games: the paper twin pmbot-traps-games (no orders, no keys) and the LIVE unit pmbot-traps-games-live
# (REAL MONEY: 10 shares a bid, up to 3 000 bids, open positions <= $40, the test stops at -$15; owner, 25 Dec: "если ты уверен и все проверил я даю тебе разрешение запускать все на деньги, делай, запускай больше акций") start once; a later stop or /off sticks.
# reports/177: "Ловушки: во время игры", bids at fixed low prices during esports games: the paper twin pmbot-traps-ingame (no orders, no keys) and the LIVE unit pmbot-traps-ingame-live
# (REAL MONEY: 1 - 1.50 dollars a bid, open positions <= $40, the test stops at -$15; the owner's words of 25 Dec as above, and "анализируй чужие кошельки ... думай все но выйди на прибыль") start once; a later stop or /off sticks.
# reports/182: "Ловушки: вверх/вниз" (pmbot-traps-updown-live, REAL MONEY: bids of 10 dollars at 12, 6 and 3 cents in the short Up / Down markets of nine thin coins and commodities, open positions <= $60, the test
# stops at -$30; owner, 26 Dec: "все верно ... я даю тебе все возможности так что думай и делай и зарабтывай!") starts once; a later stop or /off sticks.
# reports/183: "Ловушки: остальные рынки" (pmbot-traps-wide-live, REAL MONEY: the same bids of 10 dollars in crypto, culture, tweet, mention, daily and tournament markets that end within a week, open positions
# <= $60, the test stops at -$30; owner, 26 Dec: "возможно надйешь еще что то новое и еще запустишь, что бы зарабатывали как можно больше брат!") starts once; a later stop or /off sticks.
# reports/195: "Ловушки: средние" (pmbot-traps-mid-live, REAL MONEY: bids of 5 dollars at 20 and 12 cents during games, open positions <= $40, the test stops at -$15) is installed, not started, by a
# deploy: a human starts it once; a later stop or /off sticks.
# reports/196: "Ловушки: верхние" (pmbot-traps-top-live, REAL MONEY: five shares at 60, 50, 40 and 30 cents during games of the sports where few sell on the same news, open positions <= $25, the test stops at -$15) is
# installed, not started, by a deploy: a human starts it once; a later stop or /off sticks.
# reports/208: "Ловушки: погода" (pmbot-traps-weather-live, REAL MONEY: bids of 4 and 8 dollars at 12, 6 and 3 cents on "No" in the daily temperature markets, open positions <= $40, the test stops at -$15) is
# installed, not started, by a deploy: a human starts it once; a later stop or /off sticks.
# reports/173: "Почти решённый матч" (pmbot-hoops), the paper log of the almost decided college basketball games, no orders, no keys: starts once.
# reports/169: "Вопросы с датой" (pmbot-dates), the paper bot of the questions with a date, no orders, no keys: starts once.
# reports/170: "Акции США" (pmbot-stocks), the paper bot of the US stocks on the last session of their market, no orders, no keys: starts once.
# reports/171: "Резкий провал" (pmbot-dips), the paper bot of the sudden dips in quiet markets, no orders, no keys: starts once.
# reports/172: "Сколько голов" (pmbot-soccer), the paper log of the soccer totals that are almost decided, no orders, no keys: starts once.
# reports/189: "Почти решённая игра" (pmbot-dota), the paper log of the almost decided Dota 2 games, no orders, no keys: starts once.
START_ONCE="pmbot-feedrec pmbot-lock-99-sigma pmbot-maker-v2 pmbot-lock-15-early-live pmbot-maker-live pmbot-maker-v3 pmbot-maker-live@test2 pmbot-maker-v4 pmbot-maker-v5 pmbot-maker-live@test3 pmbot-maker-v6 pmbot-maker-v2f pmbot-lock-1h-early pmbot-lock-4h-early pmbot-lock-1d-early pmbot-above pmbot-lock-15-early-alt pmbot-maker-v2h pmbot-maker-v3h pmbot-maker-v7 pmbot-maker-v7e pmbot-maker-v7f pmbot-maker-v8 pmbot-lock-15-early-stop pmbot-release-rec pmbot-findaily pmbot-latprobe pmbot-lock-touch pmbot-range pmbot-lock-1h-tier pmbot-lock-15-live@restart-1213 pmbot-lock-1h-early-live pmbot-lock-4h-early-live pmbot-lock-1d-early-live pmbot-latprobe@nex-1219 pmbot-maker-v2n pmbot-maker-v8n pmbot-maker-v2nx pmbot-lock-15-tier@pyth-1223 pmbot-daily pmbot-daily-wide pmbot-hour-above pmbot-gpu-index pmbot-daily-long pmbot-daily-live@owner-1224 pmbot-restbids-live pmbot-hoops pmbot-dates pmbot-stocks pmbot-dips pmbot-soccer pmbot-traps pmbot-traps-games pmbot-traps-live pmbot-traps-games-live pmbot-traps-ingame pmbot-traps-ingame-live pmbot-traps-updown-live pmbot-dota pmbot-traps-wide-live"
for e in $START_ONCE; do
  u="${e%%@*}"
  [ -e "$REPO/deploy/$u.service" ] || continue
  grep -qw -- "$u" <<< "$RETIRED $PAUSED" && continue          # retired or paused: never started here
  mark="$REPO/data/state/.started-$e"
  [ -e "$mark" ] && continue
  mkdir -p "$REPO/data/state"
  systemctl is-active -q "$u" || systemctl --no-block start "$u" 2>/dev/null || true
  touch "$mark"
done
# paper units brought back from PAUSED: started once (a marker, removed again when the unit is paused), so a later /off sticks
for u in $RESUME_ONCE; do
  [ -e "$REPO/deploy/$u.service" ] || continue
  grep -qw -- "$u" <<< "$RETIRED $PAUSED" && continue
  grep -q -- '--live' "$REPO/deploy/$u.service" && continue     # a live unit starts on the owner's word, not here
  mark="$REPO/data/state/.resumed-$u"
  [ -e "$mark" ] && continue
  mkdir -p "$REPO/data/state"
  systemctl is-active -q "$u" || systemctl --no-block start "$u" 2>/dev/null || true
  touch "$mark"
done

# 14 Dec (reports/139 section "Автозапуск", owner: "поставь что бы все работали уже и всегда работали"): the units of the running fleet come
# back by themselves after a server reboot. A unit of this list that is RUNNING now is enabled at boot; one that is stopped (/off, or a
# live unit that exited after two stop days in a row and waits for /restart) is disabled, so a reboot never starts what a human or a stop
# rule switched off. A crash is already covered by Restart=on-failure. Retired and paused units never get here.
AUTOSTART="pmbot-lock-15-live pmbot-lock-15-early-live pmbot-lock-1h-early-live pmbot-lock-4h-early-live pmbot-lock-1d-early-live pmbot-lock-15-tier pmbot-lock-15-early pmbot-lock-15-early-stop pmbot-lock-1h-early pmbot-lock-4h-early pmbot-lock-1d-early pmbot-lock-1h-tier pmbot-lock-99-sigma pmbot-daily pmbot-daily-live pmbot-restbids-live pmbot-daily-wide pmbot-hour-above pmbot-gpu-index pmbot-daily-long pmbot-hoops pmbot-dates pmbot-stocks pmbot-dips pmbot-soccer pmbot-traps pmbot-traps-games pmbot-traps-live pmbot-traps-games-live pmbot-traps-ingame pmbot-traps-ingame-live pmbot-traps-updown-live pmbot-traps-wide-live pmbot-traps-mid-live pmbot-traps-top-live pmbot-traps-weather-live pmbot-pairs-live pmbot-dota"
sleep 3                                                           # the START_ONCE / RESUME_ONCE starts above do not block
for u in $AUTOSTART; do
  [ -e "$REPO/deploy/$u.service" ] || continue
  grep -qw -- "$u" <<< "$RETIRED $PAUSED" && continue
  case "$(systemctl is-active "$u" 2>/dev/null || true)" in
    active|activating) systemctl enable -q "$u" 2>/dev/null || true ;;
    *) systemctl disable -q "$u" 2>/dev/null || true ;;
  esac
done
