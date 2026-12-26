# Polymarket bot — rules for Claude Code

Research + trading bots for Polymarket 5-minute crypto Up/Down markets. Docs: `PLAYBOOK.md` (what and why),
`RUNBOOK.md` (server), `STRATEGIES.md`, `reports/`. Docs and chat with the owner are in Russian.

## How code reaches the server
- The server (Dublin) follows branch **`main`**: `deploy/autoupdate.sh` runs every 2 minutes, fast-forwards to
  `origin/main`, runs `pytest -q -x`, restarts running bots. Failing tests → rollback + Telegram alert.
- So: **everything pushed to `main` goes live within ~2 minutes.** Work on a `claude/...` branch, run
  `python -m pytest -q`, and merge/push to `main` only when the owner asked for it and tests pass.
- Never rewrite `main` history (force push) — the server only fast-forwards.
- The owner works from the phone: when they say "залей в main" / "в main", merge your branch into `main` and push.
  Within ~2 min the server pulls, tests and restarts; Telegram reports "✅ код обновлён" or "🔴 откатено".
  Commits touching only `*.md`, `reports/` or `tests/` are tested but do not restart the bots.
- The server pushes an hourly report to branch **`server-reports`** (status, PnL by day, `settles.csv`,
  `runs/<unit>.txt`). Read it to see how the bots are doing: `git fetch origin server-reports` then
  `git show origin/server-reports:README.md`. Never commit code to that branch.

## Safety (real money)
- Secrets live only in `/etc/pmbot/pmbot.env` on the server. Never commit keys, tokens or that file.
- Live trading needs `execution.mode = "live"` in the config AND `--live` in the unit's `ExecStart`
  (`deploy/pmbot-5m.service`), plus `PMBOT_LIVE_CONFIRM`. Changing a unit from paper to live, or raising any
  `[risk]` limit, is a real-money decision: only when the owner explicitly asks, and say so in the commit message.
- Keep the risk layers (`pmbot/bot/risk.py`, `filters.py`, kill file `STOP`, heartbeat in `live.py`) intact.

## Layout
- `pmbot/bot/` — engine, strategy, filters, risk, paper/live brokers, replay; `scripts/run_bot.py` runs it.
- `config/*.toml` — bot configs (`colo_v2.toml` = main 5m bot A, `colo.toml` = experiment B; `*_strict.toml` = C/D,
  the same with `max_disagree` 0.04 for a paired test, see `reports/39`).
- **Live (real money)**: unit `pmbot-5m-live` = `config/live_v3.toml` (v3 since 8 Nov: bids at the best bid, opening
  legs only at 0.40–0.60, closing bids through opening filters; BTC only, 5 shares, $6 open risk, −$2 daily stop that
  stays stopped). Its paper twin `pmbot-5m-f` = `config/v3.toml` (must stay identical except execution; a test checks
  it). `pmbot-5m-e` = `config/live_d_twin.toml` is the twin of the old live config `config/live_d.toml`. Compare: `scripts/live_vs_paper.py`. Telegram: `/restart pmbot-5m-live` starts it,
  `/off pmbot-5m-live` stops it, `/stop` stops everything. Paper bots resume by themselves after a daily stop
  (`risk.resume_next_day`). Since 13 Dec the live lock units (`lock15_live`, `lock15_early_live`, `lock_99_live`) do too
  (`reports/134_live_auto_resume.md`, owner: "Сделай так что бы они сами включались"; REAL MONEY): the process idles after its
  day stop and trades again from 00:00 UTC, except after the SECOND stop day in a row (`risk.hold_streak = 2`, state
  `kill_streak` / `kill_hold`): then it exits and waits for /restart. The loader refuses live `resume_next_day` without a
  `hold_streak` >= 1. An update restart of a stopped-but-idling live unit idles again (`killed_for_good` only for a held stop).
- **TWAP-lock bots** (`reports/44_twap_lock.md`, `pmbot/lockmodel.py`, `pmbot/bot/lock.py`, `scripts/run_lock.py`): in the
  last minute of each window buy the side whose closing Chainlink TWAP (prints `[T+238, T+297]`, strike `[T-62, T-3]`)
  is already decided, FAK, one entry per window, held to resolution. `pmbot-lock` = `config/lock.toml` (L, p >= 0.99,
  asks 0.90–0.98, paper; was the live rule until `reports/50`), `pmbot-lock-wide` = `config/lock_wide.toml` (L2, 0.50–0.98, paper),
  `pmbot-lock-live` = `config/lock_live.toml` (REAL MONEY since 9 Nov 07:29 UTC on the owner's word "запусти на реальные
  деньги"; not enabled at boot; the rule is L3 = price tiers since 9 Nov 16:27 UTC, `reports/50` + `reports/51`, on the owner's
  "выбери ... и запусти ... зарабатывали а не теряли" (L made 0 live entries; theta 0.98 lost money in replay), same rule as its
  paper twin `pmbot-lock-tier` — a test checks it; limits: 5 shares, $5 open = one entry at a time (`reports/51`), −$5/day). `pmbot-lock-15` =
  `config/lock15.toml` (L15: the L rule on the 15-minute markets, `lock.duration = 900`, paper; same resolution rule,
  30/30 windows checked). `pmbot-lock-maker` = `config/lock_maker.toml` (LM: the L rule with a resting bid <= 0.98
  for the decided side instead of a taker buy, `lock.entry = "maker"`, paper-only, PaperBroker queue model) and
  `pmbot-lock-maker2` = `config/lock_maker2.toml` (LM2, the brother's variant from `reports/46`: bid <= 0.96 and the
  Binance guard 1 bp / 3 s; a test checks that only these differ). Empirical tails: `config/lock_tables.npz` (rebuild:
  `scripts/build_lock_tables.py`); replay on a recorder extraction: `scripts/replay_lock.py`. Go-live rule: report 44
  section 8; L15/LM criteria: report 45 section 6.
  Price tiers (`reports/47_lock_price_tiers.md`, `lock.tiers` + `tier_limit` in `pmbot/bot/lock.py`): `pmbot-lock-tier` = `config/lock_tier.toml`
  (L3, a lower model probability is allowed only at a cheaper ask; paper twin of live) and `pmbot-lock-tier-wide` = `config/lock_tier_wide.toml` (L4, L3 with
  the price floor 0.50; paper since 9 Nov 16:24, riskier: 7.6 % losses in replay). Go-live rule for L3/L4: report 47 section 6; why live moved
  to L3 early and when to stop it: report 50 section 5. Analysis tools: `reports/46_tools`, `reports/47_tools`, `reports/50_tools` (replay of a
  fresh day vs the paper bots' settles), `reports/51_tools` (recorder replay of rule variants with the live limits).
  **Since 10 Nov (`reports/52_live_gap_and_sigma_floor.md`)**: live L3 and its twins (`lock_live.toml`, `lock_tier.toml`, `lock15_tier.toml`)
  run with `lock.sigma_floor_bp = 0.5` (the model never uses a 1 s sigma below 0.5 bp: no entries on a 1-2 bp lead in a calm
  market; only stricter than plain L3; back to plain L3 = 0). L4 (`lock_tier_wide.toml`) stays without the floor as the reference.
  The brother's `claude/keen-tesla-ns5ptk` is merged: a live FAK that matched nothing is a miss and the window stays open (it used
  to block the window: 30 of 65 live orders that night, 11 paper winners missed), prewarm, in-flight orders count in `max_open_usd`,
  `lock_entry` / `lock_miss` are journalled at last; paper units `pmbot-lock-15-tier` (L3 on 15m) and `pmbot-lock-maker3` (LM3) exist,
  not started. Facts to remember: the exchange averages [T-62, T-3] / [T+238, T+297] in 2/3 of the windows and ONE SECOND LATER in
  1/3 (806 windows; flips ~0.2 % of outcomes when the price moves fast), so recorder extractions labelled by our own rule
  (`prep_day.py`) must take close windows from Gamma (`reports/52_tools/gamma_outcomes.py`); Gamma published `priceToBeat` only after
  the window ended, so `strike_check_loop` never fired (it does since 1 Dec, in part of the windows: report 108 section 1). Rule research on recordings: `reports/52_tools` (`grid.py`, `sim.py`,
  `floor_scan.py`); review rule after 50 live entries: report 52 section 6.
  **Full review (`reports/53_full_review.md`, tapes of 1-9 Nov in `reports/53_tools`; the LM3 / L3-15 config comments call it reports/52)**:
  the L3 edge is thin and lives in fresh signals (a signal of the same second +4.5c a share and 2.2 % lost, one already 1 s old
  +2.1c and 5.4 %; 1-5 Nov about zero), so order latency is money; more edge sits at asks 0.80-0.90 (L4's zone, 8 % lost, +5c)
  and on the maker side of the decided side (2.2 % lost vs 4.2 % for takers, no fee; the queue is the open question, BTC's
  spread is one tick with ~850 shares ahead, SOL / XRP leave room). One entry is ~31 % of a $15 wallet: grow the wallet, not
  the size, and only after 50-100 live entries match the paper twin. Live FAK orders ask for whole shares (`fak_budget` in
  `pmbot/bot/lock.py`: the fee goes on top of the notional; with the budget equal to the notional the SDK made 4.97-share
  orders with 5 decimals on a 0.001-tick market, the likely cause of "invalid amounts"). The Chainlink feed of every lock bot
  is the legacy RTDS socket, announced for removal: run `scripts/polybolt_probe.py` on the server and move to PolyBolt.
  **`reports/58`**: `lock.shock_sigmas` (3.0 in the L3 family, 0 = off in L99): the shock pause threshold is
  max(shock_bp, shock_sigmas x sigma x sqrt(3)). The fixed 2.5 bp was on 50-95 % of the time once sigma reached ~2 bp
  (10 Nov from 13:00 UTC: live and its twin made 1 entry in 2.8 h); on the tapes the entries at sigma >= 1 bp are the best ones.
  **`reports/59_loss_18utc_bottom_tier.md` (10 Nov 19:00)**: live L3 and its twins (`lock_live.toml`, `lock_tier.toml`,
  `lock_tier_pb.toml`) run THREE tiers, `theta = 0.95`: the p 0.90-0.95 tier (ask <= 0.91) is removed. With the floor and the
  pause every loss sat there (live 13 entries / 2 lost / -$3.58 vs 10 / 0 / +$3.25 above; replay 7-10 Nov 102 / 4 vs 91 / 0);
  a win is ~+$0.45, a loss ~-$4.58. L4, L3-15 and LM3 keep four tiers on paper (`FOUR_TIERS` in `tests/test_lock.py`). Not
  proven and not live: "bottom tier from p >= 0.93" (fitted on 3 losses) and a "price moved against the side in the last
  20 s" filter (no effect on the unfiltered rule's 21 losses). Tools: `reports/59_tools` (`feat.py`, `base.py`, `tiers.py`).
  **`reports/60_late_bottom_tier.md` + `reports/61_rare_losses_and_capital.md` (brother, 10 Nov 19:30; analysis, nothing of it is
  live)**: `lock.late_tier_rel` / `late_tier_p` exist in the code and are OFF in every config but the paper experiment below (tiers below `late_tier_p` 0.95 would
  count only from window second `late_tier_rel`; `why = tier_early`). Evidence: 4 of the 5 live L3 losses of 9-10 Nov were entries
  at <= 0.91 before second 260 (34 entries, -$4.25; the other 22: 1 lost, +$2.82); tapes 1-9 Nov, bottom tier before second 260:
  189 entries, 14 lost, +1.5c; from 260 on: 75, 2 lost, +6c. It is the candidate for bringing the bottom tier back: paper unit
  `pmbot-lock-tier-late` = `config/lock_tier_late.toml` (the twin's rule + the fourth tier from second 260, daily limit $50 so a
  loss does not end the day; not enabled at boot; exam: 100 entries with p < 0.95, <= 4 lost, then the owner decides). Report 61: one loss costs 10 wins at 0.90, 20 at 0.95, 106 at 0.99, so "no losses"
  is the wrong target (the target is a loss rate 2-3x below the one priced in); selling an entry when the model falls to 0.70 cut
  7 of 11 losers to about -$2 and sold 6 winners (same total, smaller drawdowns; no sell code in the lock bot yet); capacity is
  50-100 shares an entry (BTC; ETH <= 50, SOL / XRP 5-10), i.e. a $1000-2000 wallet; grow by stages, each after ~200 live entries.
  **`reports/62_night_loss_11nov.md` (11 Nov)**: live loss BTC 01:10 (p 0.952 at 0.93, market-wide spike-and-fade, lost by
  0.17 bp); the night was +$0.59 real money. NO rule change: a sigma floor of 0.6 shows 0 losses on 7-11 Nov only because it
  removes that night's two losers (costs ~$1.7/day in the other 7 periods); on all ~1000 windows the floored model is not
  overconfident in a calm market (p 0.95-0.97: 1.8 % lost vs 4.4 % promised). Floor 0.6 = first candidate, re-check by replay
  on new recordings (`reports/62_tools/floor_calib.py`). The hourly report now shows real money and paper totals apart.
  **`reports/63_two_losses_market_doubt.md` (11 Nov)**: two live losses in the p 0.95-0.97 tier. Key fact: judge a tier by the windows
  where the bot BUYS (market-conditioned calibration, `reports/63_tools/market_calib.py`): p 0.95-0.97 with the market selling at
  0.90-0.93 lost 5.9 % (8 % on 10-11 Nov, +1.4 c a share), while the same p with the ask >= 0.97 lost 1.6 %. Removing the tier was
  proposed and REJECTED by the owner ("мы не должны их убирать, мы должны как-то по-другому страховаться"): the tiers stay.
  **`reports/64_reversal_insurance.md` (11 Nov)**: insurance on a reversal, `lock.hedge_p` / `hedge_margin` / `hedge_slip` +
  `LockBot._hedge_once` (on in `lock_live.toml` and the twins `lock_tier`, `lock_tier_pb`, `lock_tier_late`; off in the 15m bots,
  L4, L, L2, L99, makers). After an entry, when the model (no entry filters) favours the other side with p >= 0.65 and it sells at
  <= p - 0.20, buy as many whole shares of it once (cap: seen ask + 2 c, the live FAK is a dollar budget): both sides pay `shares`,
  the window ends at a known -$1..-3 instead of -$4.7. Not held back by max_open / the day stop (it only shrinks the worst case),
  journal `lock_hedge` (worst / best) and `lock_hedge_miss`, Telegram "🛡 страховка" in live. Evidence: real entries 10-11 Nov live
  -$1.55 -> +$0.67, three paper bots +$22.5; live-rule replay 7-11 Nov +$16.81 -> +$18.22 (no trigger at all on 7-9 Nov); the
  unfiltered rules lose ~$10 on it in the calm 7-9 Nov. Right after a reversal the model is over-sure (0.80 vs 63 % won), hence
  the 20 c margin. Full-path grids: `reports/64_tools/grid_pmin.py` with `GRID_P_MIN=0.5`. Review after 10 live insurances.
  **`reports/65_15m_live_more_trades.md` (11 Nov)**: a THIRD real-money unit `pmbot-lock-15-live` = `config/lock15_live.toml` (the rule
  of its paper twin `pmbot-lock-15-tier`, four tiers, 15m windows, no insurance; 5 shares, one entry at a time, -$5/day stop, no
  auto-resume, not enabled at boot: the owner starts it). Evidence: paper 15 entries / 15 won / +$6.00 in 28 h; replay 7-11 Nov on
  the recorder's Chainlink + Binance with fills from the exchange's own 15m trades (`reports/65_tools/dl_15m.py`, `cands15.py`):
  54 entries, 1 lost, +$10.76 one at a time; with live 5m (+ insurance) every UTC day of 7-11 Nov positive, +$28.98 vs +$16.81.
  The 15m bottom tier (p 0.90-0.95 at <= 0.91) did NOT lose there (22 / 0) unlike on 5m. The recorder does not write 15m books yet.
  **`reports/66_5m_faster_prices.md` (11 Nov 21:00)**: live 5m (`lock_live.toml`) runs `execution.cl_feed = "both"` (PolyBolt first,
  RTDS fallback) after the paper A/B since 10 Nov 16:10: PolyBolt twin 33 windows / -$0.49 / 0.09 FAK misses per entry vs RTDS twin
  27 / -$4.98 / 0.26. Its rule twin is still `pmbot-lock-tier` (RTDS), its feed twin `pmbot-lock-tier-pb`. 15m live and L99 stay on
  RTDS. Not taken: min of the two windows' p (fewer trades, less money).
  **`reports/67_ten_shares_upper_tiers.md` (11 Nov 21:30, owner: "давай 10")**: live 5m and its twins buy `lock.big_shares = 10` when
  the model p >= `big_shares_p` 0.97, 5 below; risk: `max_usd_per_entry` 10, `max_open_usd` 10, `max_open_entries` 1 (still one
  window at a time), `daily_loss_limit` 10 (a second loss stops it, not the first). Replay 7-11 Nov with the insurance and these
  limits: +$28.12 vs +$18.22 at 5 shares, every UTC day positive, worst trade -$4.44; without the insurance the 10 shares would have
  had a -$9.53 loss. 15m live and L99 keep 5 shares. Back to 5 (`big_shares = 0`) if the upper tiers lose > 3 % over 30 entries.
  **`reports/69_insurance_min_order_two_feeds.md` (12 Nov)**: the exchange refuses a marketable BUY under $1 ("invalid amount ...
  min size: 1"): on 12 Nov 07:24 the insurance of a SOL loss (Up at 0.09, 5 shares = $0.55) was refused and the window lost -$4.68
  instead of ~+$4. `MIN_BUY_USD = 1.05`: a cheap insurance buys ceil(1.05 / price) whole shares. All live bots and their twins now
  read Chainlink from PolyBolt + RTDS (`cl_feed = "both"`; RTDS alone timed out ~10 times that night); `pmbot-lock-tier` stays on
  RTDS as the A/B reference. Binance had no outage. Live since 11 Nov 20:50: 5m 24 / 2 lost / +$0.27 (10-share 10 / 0 / +$4.71,
  bottom tier 14 / 2 / -$4.00), 15m 9 / 0 / +$17.28.
  **`reports/71_early_entries_calm_size.md` (14 Nov, owner: "можем как-то исправить ... на сервер заливай")**: 13 Nov 5m live
  26 / 3 lost / -$7.71. Every lost window of live + twins since 10 Nov 18:52 (9 of 120) was bought before second 254. Live 5m
  and its twins (`lock_live`, `lock_tier`, `lock_tier_pb`, `lock_tier_late`) now run `late_tier_rel = 260` with `late_tier_p = 0.97`
  (the p 0.95-0.97 tier only from second 260: 47 windows / 7 lost before, 32 / 0 after) and `lock.big_calm_s = 3` (10 shares only
  if no Binance guard, `GUARD_WHYS`, blocked the window in the last 3 s, else 2; `lock_entry` gets `calm: false`: both 10-share
  losses came 1.2-1.3 s after a `binance_against` block; evidence thin, 2 of 12 vs 0 of 29, hence smaller size, not a ban).
  Tapes 7-11 Nov: +$24.60 -> +$25.67, worst trade -$9.53 -> -$1.91, 130 -> 108 entries; costs ~$2 a day in a loss-free period.
  The insurance has never filled live (FAK 250-330 ms behind the reversal). 15m unchanged (32 entries / 1 lost / +$22.86 since 12 Nov). Tools:
  `reports/71_tools` (`paths.py` state paths of the live rule, `variants.py`, `journal_feat.py` for the bots' journals).
  **`reports/73_15m_strong_entries_10_shares.md` (15 Nov, owner: "выберем 15 минутки ... может увеличить деньги")**: 15m is the only
  live bot in profit (42 entries / 1 lost / +$27.49 in 3.6 days, ~$14 of it lucky fills far below the seen ask; twin 54 / 3 / +$8.44).
  Live + twin, 64 unique windows: entries from second 260 or with p >= 0.97 lost 0 of 23, the early weak ones 3 of 41 (+1.7 c a
  share). `lock15_live.toml` + twin `lock15_tier.toml`: `big_shares = 10` when p >= `big_shares_p` 0.97 OR the window second >=
  new `lock.big_late_rel` 260, `big_calm_s = 3`, 5 shares otherwise; risk `max_usd_per_entry` 10, `max_open_usd` 10,
  `max_open_entries` 1, `daily_loss_limit` 10 (REAL MONEY, raised on the owner's word). The entry rule is unchanged (four tiers from
  second 240). Next: 20 shares on the strong ones after 30 strong live entries with <= 1 lost; back to 5 at >= 3. Entries are
  limited by sellers leaving the book (1300 of ~1400 windows) and FAK misses (21 windows); 15m markets also exist for DOGE, BNB,
  HYPE (Chainlink already recorded, Binance lists them): paper unit `pmbot-lock-15-alt` = `config/lock15_alt.toml` (the twin's
  [lock] on `assets = ["doge", "bnb", "hype"]`; `lock.PAPER_ASSETS` are refused in a live config; no tails of their own, BTC's
  are used); to live after 50 paper entries with <= 5 % lost, on the owner's word. Tool: `reports/73_tools/feat15.py`.
  **`reports/74_insurance_small_entries_and_dead_ends.md` (15 Nov 17:30)**: `lock.hedge_min_shares = 5` in `lock_live.toml` + twins:
  no insurance for a position under 5 shares (the $1 exchange minimum made the insurance of a 2-share entry a 4-6 share counter-bet;
  both live insurance fills, 14 Nov 14:29 and 15 Nov 14:09, were on entries that WON: -$1.27, -$1.41; 0 of 7 losses were ever insured;
  fills are adversely selected: a true reversal runs away in 0.3 s, a false alarm fills). 5m since 14 Nov: 15 entries, 1 real loss.
  Checked and rejected: paying up after a FAK miss (15m: 21 missed windows, 2 lost = 9.5 %, next asks 0.94-0.99), maker LM3 (145 /
  18 lost / -$35 on paper), L4 (344 / 35 / +$13.98, uneven). Capacity: books hold 5-50 shares at our price, so the 15m rule is
  worth roughly $5-20 a day at 10-20 shares, not a strategy that scales with capital. Next candidates: size stages (report 73),
  alt coins after a paper day (DOGE / HYPE Binance ticks are 1.5-1.7 bp: the guards fire too often), last-minute entries on the
  hourly Up/Down markets. Hourly study (report 74 section 5, `reports/74_tools/hourly_lastmin.py`, public trades of 14 days, 672 BTC + ETH
  windows): the winner is Binance 1 h close >= open in 672 of 672; in the closing minute, with Binance >= 3 sigma of the time
  left from the open, the favoured side lost 0 of ~275 windows and still traded below 0.98 in ~4 windows a day (7300 shares,
  ~$40 a day taken by other bots): a speed question. Paper unit `pmbot-hourly-last` = `config/hourly_last.toml` (the old
  hourly engine, closing minute only, $10 an entry, ask <= 0.97, edge >= 2 c, paper fills on the live book 0.3 s later);
  verdict after 30 paper fills (<= 1 lost, > +2 c a share) or < 5 fills in 3 days = close it.
  **`reports/75_15m_bottom_tier_093.md` (16 Nov 06:50)**: 15m live lost 3 entries in 9 h (-$4.59, -$4.58, -$9.16 at 10 shares) and
  stopped itself on the -$10 day stop (16 Nov 03:15 UTC; it stays stopped until the owner restarts it). Every 15m live loss (4 of 56
  entries) was in the bottom tier, model p 0.90-0.93: by the journal states of 2503 windows (`reports/75_tools/state_calib.py`) that
  zone loses 8.0 % against a ~0.906 cost = no edge (p 0.93-0.95: 2.5 %, 0.95-0.97: 2.6 %, 0.97-0.99: 1.4 %, >= 0.99: 1 of 5622); late
  entries of that zone lose 8-10 % like early ones, so the "second >= 260 = strong" half of report 73 (23 / 0) was a small sample.
  Now in `lock15_live.toml` + twin + alt: bottom tier `[0.93, 0.91]` (theta stays 0.90: the journals keep the zone),
  `big_late_rel = 0` (10 shares only at p >= 0.97), `daily_loss_limit = 5`. States with a seller <= 0.95 lose more than all states
  at the same p (adverse selection; 5m p 0.95-0.97: 1.8 % -> 6.3 %). Real money to date: 15m +$15.66 (56 / 4 lost), 5m -$7.17
  (183 / 16), L99 +$0.72 (8 / 0): about zero on 247 entries, not a proven profit - say so to the owner. Review: p 0.93-0.95 tier
  <= 2 lost of 30 live entries, else drop it. Tools: `reports/75_tools/` (entries_by_tier, state_calib, tier_replay).
  **`reports/76_ten_shares_only_at_099.md` (16 Nov 12:45, owner: "нужно что-то менять или мы весь баланс просрём")**: 16 Nov real
  money -$19.95 (15m -$11.98, 5m -$8.06 incl. SOL 12:24 -$9.54 at 10 shares, p 0.974 on a flickering Binance nowcast); all real
  money to date +$0.69 on 252 entries = zero. On real fills (live + twins, `reports/76_tools/by_size.py`) only the p >= 0.99 tier
  earns (33 / 0 lost / +$9.91; L99 20 / 0); 10-share entries at p 0.97-0.99 were 43 / 5 / -$24.07, negative in every bot (a
  seller at <= 0.95 against a 0.97 model is adverse selection: 0.7 % lost on all states, 6-7 % where we can buy). Now
  `big_shares_p = 0.99` in the 5m live family and the 15m family, and 15m `shares = 2` (was 5): 10 shares only at p >= 0.99, 2
  below; the entry rules are unchanged. Do not raise a size anywhere without >= 100 real entries beating the price. Paper ideas
  next: book depth at <= 0.98 for the 0.99 tier. Section 6 (12:55): 5m live + twins `daily_loss_limit = 5` (was 10; owner: "не
  хочу чтобы мы теряли так много"); CHECKED AND REJECTED: "enter only on a fresh signal" - in the journals of 10-16 Nov entries on
  the first tick at a tier were 96 / 3 lost vs 96 / 11 for older ones (`reports/76_tools/fresh.py`), but dense 100 ms paths of the
  tapes 7-11 Nov (`fresh_paths.py build|sim`, tapes in /root/research on the server) show no difference by signal age (81 / 2 vs
  49 / 1). On those tapes the p >= 0.99 tier is 54 / 0 (+3.4..4.3 c a share); the whole rule was 72 / 0 on 7-9 Nov and 58 / 3 on
  10-11 Nov: the edge below 0.99 faded after 9 Nov. Never promise the owner "no losses".
  Section 8 (owner: "нужно больше сделок ... много и плюсовых"; `reports/76_tools/opp99.py`): windows with p >= 0.99 and a seller
  exist 8.6 a day at <= 0.98 on 5m (0 of 62 lost; live takes 2.2: 26 of the 46 others were FAK misses = a faster bot, 9 Binance
  guards, 5 max_open) and 35.5 a day at <= 0.99 (0 of 256; ~1 c a share). L99 skips 75 of 228 such windows on its fixed 2.5 bp
  shock pause (`shock_sigmas = 0`); not loosened on real money yet (75 / 0 cannot tell 0 % from 2 %, break-even at 0.99 is 1 in
  107): paper first. More plus trades = more markets with the 0.99 rule (15m alts, hourly, 4 h / daily not studied), not lower tiers.
  **`reports/79_cross_venue_arbitrage.md` (16 Nov 23:10, owner: "одно и то же событие на разных площадках ... анализ сделаешь?")**:
  analysis only. Kalshi (~76 % of prediction-market volume) is closed to Ukraine (restricted list; its API answers 403 "blocked
  from your country"): do not route around it. Limitless (Base; ToS does not name Ukraine) mirrors Polymarket's 5m / 15m / hourly
  Up/Down markets with the same Chainlink 60 s TWAP (`metadata.externalSlug`, `isPolyArbitrage`, its own maker, taker delay 250 /
  500 ms, none on hourly; taker fee 5 % x (1 - p) of the USDC value): 25 min of paired books (649 samples, 18 windows,
  `reports/79_tools/sample_books.py` + `cross_cost.py`) = Limitless spread 8.3 c vs 1 c, mids 0.5 c apart, both sides under $1
  after fees in 2 samples (+4.3 / +4.9 c, 100-200 shares, one snapshot each: the mirror lagging a Polymarket jump), market
  volume $1-10. Opinion (BNB chain): ~$16k a day on all 120 markets, four locked gaps worth $0.1-18 with money tied until
  January. The one lead (the Limitless maker lagging Polymarket) is CLOSED (17 Nov 07:30, section 6): `record_gap.py` on the server,
  8.2 h, 68 978 paired samples with ~25 ms between the two requests (`reports/79_tools/gap_episodes.py`): on 20 shares the pair
  was under $1 after fees once (+0.4 c), never on hourly markets; any size = 24 one-sample cases of 1-12 shares, $0.41 in
  total; the two +4 c cases of the first sample never came back (most likely request skew of that slower sampler). No money
  test, no Base wallet; cross-venue stays closed until Kalshi opens to us or Limitless / Opinion get volume.
  **`reports/81_early_099_check_and_cleanup.md` (17 Nov 12:40, owner: "снова минус ... конкурент зарабатывает, почему мы не можем
  ... хеджирование ... реши эту проблему ... удали с сервера всё ненужное")**: the brother's report 80 (branch
  `claude/keen-tesla-ns5ptk`, merged 19 Nov as docs and tools only) found the competitor's wallet (+$89 after fees on
  $23.4k in 8 days, 5m -$108) and an EARLY 0.99 rule: z = lead / (sigma_1h * sqrt(tau0 + 19.5)) >= 3, 120-62 s (5m) / 300-120 s
  (15m) before the end, asks 0.985-0.99 only. Out of sample on public trades 1-8 Nov (`reports/81_tools/sim_all.py`, same logic,
  his 9-16 Nov reproduced exactly): 5m 0.59 % lost / +0.35 c a share, 15m 0.54 % / +0.41 c (break-even 0.93 %); 16 days 6175
  entries, 0.57 %. On recorder BOOKS + Chainlink 7-9 Nov (`early_steps.py` + `eval_steps.py`; the worst days by trades too)
  Chainlink z >= 3 lost 1.5 %, >= 3.5 0.85 % (Chainlink's 1 s sigma is ~14 % below Binance's); fresh books 16 Nov 11:00 - 17 Nov
  08:00 (twice the volatility): Chainlink z >= 3.5 192 entries / 4 lost (2.1 %, all four right at the threshold, Binance z
  2.3-3.1). Only Chainlink z >= 4 (~ Binance 3.5) is positive in all four samples (trades 0.51 % / 0.20 %, books 411 / 2 and
  74 / 0; ~150 entries a day, +0.56 c a share): the paper bots use z_min 4, z_agree 3.5. ETH loses on 5m in all three
  samples (dropped there). Exits on a reversal (`stops.py`) lose MORE at every threshold
  (-$54 -> -$62..-$73 on 988 entries): hedging is not an edge. Done: `lock.zone = "early"` in `pmbot/bot/lock.py`
  (`decide_early`, `lockmodel.HourSigma` / `early_z`, books subscribed 20 s before the zone), PAPER units `pmbot-lock-early`
  (`config/lock_early.toml`: 5m BTC/SOL/XRP, window s 120-238) and `pmbot-lock-15-early` (`config/lock15_early.toml`: 15m, anchor
  s 0-180), z >= 4, z_agree 3.5, 10 shares, 4 windows. Live 5m `config/lock_live.toml` keeps ONLY the top tier [[0.99, 0.98]]
  (real fills: p >= 0.99 16 / 0 / +$4.76, below 153 / 15 / -$18.28); its paper twin `lock_tier.toml` keeps three tiers for the
  tests. Server: 8 paper bots + the recorder stopped and disabled (`pmbot-lock-maker3`, `-tier-wide`, `-tier`, `-tier-pb`,
  `-99`, `-15-tier`, `-15-alt`, `pmbot-hourly-last` = closed, 2 lost of 12), journals of 27 stopped bots in
  `/root/archive/journals-stopped-20261117.tar.gz`, load 4.2 -> 1.3. `pmbot/fills.py` reads the hourly fill format (the nightly
  review crashed 16-17 Nov). Real money on the early rule ONLY on the owner's word (proposal: 5 shares, 2 windows, -$10 day stop).
  **`reports/54_speed_server_feeds.md` (10 Nov)**: the server is 25-30 ms from the exchange on a warm connection and signs an order
  in 7-12 ms, the rest of an order's ~240 ms is the exchange: do not move or upsize the server for speed. The SDK pool drops a
  connection idle for 30 s, so the live lock bot keeps it warm in the closing minute (`TakerLiveBroker.ping`, `LockBot.warm_loop`,
  `stats.ping_ms`). `polymarket.com/api/crypto/crypto-price` `openPrice` is NOT the resolution strike (0.01-8 bp off). PolyBolt
  (`scripts/polybolt_probe.py`) works with our credentials: prints 0.25 s earlier than RTDS, no dropped seconds, its 60 s TWAP =
  mean of [t-62, t-3]: moving the bots to it is the next speed step. `deploy/cleanup.sh` rolls the recorder at 4 GB and gzips
  finished `clob.jsonl` files (the disk hit 91 % on 10 Nov).
  **`reports/55_loss_10nov_competitor.md` (10 Nov 13:00)**: live L3 + twins also run `floor_free_p = 0.99` (a side the UNFLOORED
  model gives >= 0.99 is judged by it = the original L rule; the floor alone had removed those entries) and `shock_bp = 2.5`,
  `shock_s = 10` (no entry within 10 s of a 3 s Binance move > 2.5 bp either way: the live loss of 10 Nov 10:25 came 3 s after a
  2.9 bp jump). Replay 7-10 Nov, Gamma outcomes, no limits: 157 entries, 2 lost, +$46.7 (floor only: 155 / 6 / +$37.9; plain L3:
  371 / 22 / +$50.8). `pmbot-lock-99` = `config/lock_99.toml` (L99, paper): p >= 0.99 at asks 0.96-0.99, the competitor's
  zone (his "100 % wins" table leaves out a lost $73.72 stake); 91 entries / 0 lost in replay, break-even is 1 loss in 107: paper
  until ~1000 entries. Tools: `reports/55_tools/union.py`, shock columns in `reports/52_tools/grid.py`.
  **`reports/56` + `reports/57` (10 Nov 13:00-13:40)**: a SECOND REAL-MONEY unit `pmbot-lock-99-live` = `config/lock_99_live.toml`
  (L99 "Снайпер": twin of `pmbot-lock-99`, 5 shares, one entry at a time, daily limit $4.50 so a loss stops it; owner's word
  "запусти его еще на реальную тоже"; do not raise the stake before ~300 live entries; the owner wants both live rules merged
  into one bot later). Telegram names: Ступени = L3, Снайпер = L99, Ступени без фильтров = L4, Мейкер = LM3; `/status` and the
  digest show real money / paper twins / paper experiments with separate totals (`notify.GROUPS`, `TWINS`). `execution.cl_feed` =
  `rtds` | `polybolt` | `both` (`feeds.polybolt_feed`, first arrival of a print wins); `pmbot-lock-tier-pb` =
  `config/lock_tier_pb.toml` is the paper A/B of PolyBolt against `pmbot-lock-tier` (`stats.cl_lag_ms` in `status`); live stays
  on RTDS until that A/B has 2-3 days. LM and LM2 units are stopped and disabled.
- **Liquidity-rewards farmer R, "Награды"** (`reports/68_liquidity_rewards.md`, `pmbot/rewards/`, `scripts/run_rewards.py`,
  `scripts/report_rewards.py`; unit `pmbot-rewards` = `config/rewards.toml`): PAPER ONLY (the config loader refuses anything else),
  not enabled at boot (`/restart pmbot-rewards`), listed in `ops.REWARD_UNITS` (its own journal: `rquote`, `rfill`, `rhedge`,
  `rsample`, `rstatus`, `rmarkets`), shown in `/status` and in the hourly report apart from the bots' totals. Polymarket pays
  ~$115k a day in USDC to makers resting two-sided quotes near the price in ~11 000 markets. Facts (11 Nov):
  `market_competitiveness` x `rate_per_day` = the total qualifying score of all makers (our share = our score / (that + ours));
  an order scores only after resting `r.moas` = 30 s (GET `/clob-markets/{cid}`: also the fee rate `fd.r`, tick, neg-risk); what
  any wallet is paid is public (Data API `/v2/user-pnl`: `reward_income`, `maker_rebate`, `position_pnl`; `/v2/activity?type=REWARD`).
  1400 wallets get >= $1 a day; the 498 "pure farmers" lose 45 % of their rewards on positions, the median one keeps 28 %, a
  third lose money. The two largest (each ~$7k a day of rewards, ~$2.8k net) rest the minimum size on both outcomes in 1000+
  markets and exit 97 % of their fills within 5 s by buying the other outcome and merging (1.3 c a share + fee). The bot copies
  that: minimum size, `dist_cents` 2 when others score in the zone, `alone_frac` 0.85 of the max spread when nobody does, orders
  kept 30 s, hedge from the live book if the pair costs <= $1.06, 10 min cooldown, 2 fills per market per 24 h, budget = bids +
  positions; not quoted: deadline questions (`deadline_regex`: "... by November 30?", "before 2027": kept 1 % of their rewards
  in the replay), markets with > $500 of 24 h volume, expected reward < $2 a day; held markets rank `hold_bonus` 1.5x (the first
  paper run went through 163 markets in 1.9 h). Paper fills: trade-through, the queue at our price, and A REAL ORDER AT OR
  THROUGH OUR PRICE IS A FILL (without it an empty market looks free: the informed trader moves the book, there is no print).
  Replay on 1440 markets x 7 days: contested markets (competitiveness > 1) pay nothing to a minimum-size quote; the money is in
  pools nobody scores in yet, and those are temporary (35 % get makers within 5 h, who bring 10-15x our score; Polymarket moves
  the pools within hours). First paper run on live data (1.9 h, before the filters): 35 fills, trading -$53 against $116 of
  estimated rewards of which $88 in empty pools. NOT known and not measurable on paper: whether a lone maker is paid the whole
  pool, whether a pool is split by the minute or over the day (the docs' formula says the day: then two minutes of presence
  take an empty pool, and 77 visits with a median of 100 s were seen in 29 of 200 empty pools in one hour), how often informed
  traders hit a lone quote. Read `cautious_pnl` (the lower reward estimate without the part earned alone, plus trading), not
  `total_pnl`. Next steps (report 68 section 8): paper on the server, then a live "10 minutes in one empty pool" test ($20 in
  orders) that answers the open questions; live needs the owner's word and a separately reviewed live broker (maker orders,
  FAK hedge, merge, the wallet is shared with the lock bots).
  First server day 12 Nov (report 68 section 9): rewards estimate +$359 ($280 alone), trading -$93; the trading-only
  stop fired at ~11:14 and was LOST by the 11:46 update restart (cause not found; the stop and the day base are now
  kept per date, a missing base counts every open mark, `start` journals what was loaded), so it fired again later.
  Fixes: a wide book is priced by its LAST TRADE (`mk.reference_price`, CLOB `/last-trades-prices`), never by its middle
  (Tennessee 2028: book 0.21/0.89 shown at 0.54, trades at 0.88: 5 such fills cost ~$31); questions whose dates are all
  past are skipped (`mk.date_passed`); the stop compares `cautious_today` (trading + rewards from markets with other
  makers; `stop_counts_rewards`).
  13 Nov (report 68 section 10, owner: "подумай как улучшить ... заливай, без реальных денег"): markets where others
  score paid $1.28 and cost $1.50 per quoted hour (alone ones +$2.33 / -$0.33) -> `max_competitiveness = 1`; unpaired
  inventory ($350, marked -25 %) is worked out by `reduce_only` (only the bid that pairs it rests, also in the cooldown,
  after deselection and after a restart: positions keep `RM_KEYS` of their market in the state), pairs are merged at
  once (`merge_pairs`, journal `rmerge`), the exit bid ignores the budget. Telegram: `/r` = R's money in detail (today, total, by day
  from `rday`, positions, stop), `/rhow` = plain explanation (`notify.REWARDS_HOW`), R line in the digest. Nearly all income is now from (almost) empty
  pools: the part only a live test can confirm.
  14 Nov (report 68 section 11, `reports/68_tools/server_hist.py` + `server_markout.py` rebuild the bot's history, fills and
  post-fill prices from the hourly reports): 49 h on the server = rewards estimate +$2030 ($1406 alone), trading -$334, cautious
  +$291, unpaired inventory $378 at cost ($280 at the mark). The rules of 13 Nov did NOT cut the fills (8.5/h vs 7.5/h) or the
  inventory; rewards per hour fell by a third (cause not visible in the old report). Facts: an opening fill is 3.5c a share
  against us at once and it stays (adverse selection, ~$0.70 a fill, the same alone or not); a taker hedge costs 3.8c (holding
  the same positions: 1.7c); the EXIT BID closed 33 positions at -11.2c while holding them was -3.6c (exits within 30 min: -12c
  vs +2c; after 3 h: -9c vs -8c; t = -3.3): right after a fill the reference price is the sweep that filled us. Hence
  `exit_patience_h = 3` (for 3 h after the fill the exit bid pays at most what makes the pair cost 1 + `max_hedge_cost`, then
  it follows the price; `Position.t`, `Farmer.exit_cap`). The journal now has `rmk` (a market's totals when it is dropped) and
  market features in `rmarkets` (comp, vol, days, price, pool), `exit` on `rquote`, `age_s` on `rmerge`; the hourly report
  prints "by kind of market" and "pairs closed by our own bids". Not changed for lack of data: the 0.80-0.90 price zone, market
  kinds, the competitiveness cap. In a selection of 14 Nov 41 of 45 markets had official competitiveness 0: the "cautious" part
  also rests on nearly empty pools, so the live $20 test (report 68 section 8, step 2) is the next real step; REWARD payouts in
  the public Data API are one sum per wallet per day, no per-market breakdown, so public data cannot answer it.
  **`reports/72_rewards_live_probe.md` (14 Nov, owner: "запускай тест")**: first REAL-MONEY probe of R, `reports/72_tools/rewards_probe.py`
  (`plan` / `run --real-money` / `payout --date`; one pair of post-only minimum-size bids, <= $25, <= 30 min, exchange-side
  expiration). Malacca-ships market, pool $40 a day, $17.60 in bids for 10 min: no fill, the exchange accrued $0.052
  (`list_user_earnings_for_day`: accrual is by time, not the whole pool for presence); our share (`get_reward_percentages`) was
  75 % for ~5 min, then 1.7 %: other makers posted tighter and larger within ~6 min, competitiveness 0 -> 1.0. The paper bot
  would have booked $0.24-0.28 there ("alone" for hours): its "alone" rewards are overstated, one sample. Next: payout check on
  15 Nov, 3-5 more 30-min probes to time the arrival of other makers, then fix the paper reward estimate.
  **LIVE TEST of the rewards rule, REAL MONEY (report 68 section 12; owner 14 Nov: "давай все делай под реальные деньги, будем
  тестировать")**: unit `pmbot-rewards-live` = `config/rewards_live.toml`, `scripts/run_rewards_live.py --live`,
  `pmbot/rewards/live.py` (`RewardsLiveBroker`, `LiveFarmer`, `choose_market`, `recent_markets`), listed in
  `ops.REWARD_LIVE_UNITS`. A TEST, not a bot, and the longer, Telegram-started form of the probe of report 72: ONE market (price
  0.30-0.70, pool >= $20, no question about a date in the next 7 days, not quoted by a test or probe in the last 48 h), the
  paper rule's two bids of 20 shares (~$18 resting), 60 minutes, the first fill ends it (no hedge, no merge, the shares stay
  in the wallet). Every minute it reads the exchange's own numbers (`get_reward_percentages`, `get_orders_scoring`) next to
  the paper estimate, every 5th reading also the exchange's daily accrual counter of the market
  (`list_user_earnings_for_day`, it moves during the day); journal `rlive`, `rlive_market`, `rlive_fill`, `rlive_done`
  (`exch_earned` vs `paper_reward`, `exch_pct_max` / `_mean` / `_last`, `squeezed_after_min`). `scripts/wallet_balance.py` also
  writes the exchange's reward numbers into `data/state/wallet.json` (`rewards`: numbers and public condition ids only).
  Telegram: `/restart pmbot-rewards-live` starts one test, `/rlive` shows it. Never enabled at boot, `Restart=no`, NOT in the
  auto-update restart list. Rules to keep: it never calls cancel-all (the wallet is shared with the lock bots; orders are
  cancelled by id, then by the market's two tokens), it starts only with >= $60 free ($20 of orders + $40 reserve), the broker
  itself refuses more than 20 shares / $20 resting / a third order / 300 orders a run, orders are post-only GTD (20 min) with
  the order heartbeat, an unanswered order call or a 401/403 ends the test, fills the stream missed are found by `account()` /
  `reconcile()`. The config loader caps the limits (<= $60, <= 60 shares, <= 24 h): growing it into a bot is a separate decision
  of the owner and needs a hedge and merge that do not exist yet. Journal field names must not be `kind`
  (`Journal.log(kind, **kw)`: the first version crashed in a test on that). The probe script of report 72 cancels EVERY open
  order of the wallet when it ends: do not run it while this unit is quoting. Next: 3-5 tests on different markets, then
  correct the paper bot's "alone" rewards by the measured share.
  **Report 68 section 13 (15 Nov)**: both live test fills (Hormuz 14 Nov 20:30, Panama 15 Nov 08:19, 20 NO each, $15.60 held,
  ~-$7 at the mark; rewards from all live runs $0.054) came from the reference price: in a wide book it was the YES token's
  last trade only, while the NO token's last trade was up to a day newer and 16-37c away (the CLOB gives one last trade per
  token and no time). On 15 Nov 124 of 178 wide books of the paper selection disagreed by > 3c. Fix: `mk.reference_price(...,
  last_other)` returns None in a wide book when YES-last and 1 - NO-last differ by more than `max_ref_disagree`; the selection
  fetches both tokens' last trades (`RMarket.last_trade_no`); a trade seen live on either token since subscribing is used
  alone. The paper selection still fills 45 markets (96 of 200 candidates pass). A taker wallet sweeps every cheap quote on
  those markets on both sides: the fix removes a wrong price, not that risk.
  Second live run, 14 Nov 20:30 UTC (`pmbot-rewards-live`, owner: "запусти на тесты стратегию"; report 72 section 5): Hormuz-ships
  market, book 0.35 / 0.93 priced by the last trade 0.57; the NO bid 0.37 x 20 was FILLED 0.1 s after it was placed, test over,
  20 NO shares ($7.40) stay in the wallet until 23 Nov, probably mostly lost. The paper bot had the same fill there at 18:42.
  Fixed in the test's market choice: `recent_markets(..., marks=FILL_MARKS)` skips markets where the rule was filled (paper or
  live) in `fresh_hours`, `markets.date_near` skips a date or a week START within `calm_days` (both samples were "week of
  November 16" markets). Two live samples: $0.05 accrued, $7.40 at risk. Next test: `kind = "shared"`, on the owner's word.
  Insurance (report 71 section 6): live 84 windows / 6 lost / 0 insured / 1 false alarm (-$1.27); unchanged, review after 10 tries.
  **Report 68 section 14 (15 Nov, owner: "сделай пересчёт и заливай в main")**: paper R over 81 h = +$2575 as booked, +$464
  without the "alone" rewards, about -$5 on the markets where others already scored at selection (since 14 Nov, 178
  market-hours); trading -$443 (~-$100 a day). 84 % of the "not alone" rewards came from markets with official
  competitiveness 0 (our share 75-100 %), where the live probe was credited ~1/5 of paper. No proven plus without empty
  pools. Added: `rewards.honest_max_share = 0.5`, `shared_by_day` / `MState.shared_total` (rewards of samples where our
  share <= 0.5 and others score), status `shared_today` / `shared_total` / `honest_today` / `honest_pnl` (= those rewards +
  ALL trading), `rsample.shared`, `rday.shared`; report lines `HONEST`, by-day "others >= half" / "honest net" and a
  `RECOUNT` of all market rows by mean share; Telegram "✅ честный итог" in /status, /r, the digest, /rhow. Selection,
  quoting and the stop are unchanged. Decide after 1-2 days of the honest figure: <= 0 -> no live R, the paper unit can be
  switched off.
  Third live run (owner, Telegram, 15 Nov 08:17 UTC; report 72 section 6): Panama-canal market, NO bid 0.41 x 20 filled after 70 s
  ($8.20), share 0 %. Three "alone" samples: $0.054 accrued, $15.60 of filled bids worth ~$8 by the last trades. A lone quote
  in an empty pool loses real money; `config/rewards_live.toml` is now `kind = "shared"` with `max_share = 0.5` (other makers must hold
  at least half of the pool; on 15 Nov no market of the paper rule fits, so the test ends "no market" and places nothing):
  "alone" returns only by an explicit decision after the paper bot shows fewer fills with the brother's price fix
  (report 68 section 13: wide books whose YES and NO last trades disagree are not quoted). The paper bot's "alone" rewards are not money; judge R by the markets with other makers only.
  15 Nov 07:54 5m loss (BTC, second 287, lead 0.63 bp, -$1.87; our own TWAP said win, the exchange's window said loss): no rule
  change, report 71 section 7 (lead 0.5-1 bp: 18 of 19 won on tapes + live; `reports/71_tools/dist_calib.py`).
- **`reports/77_real_money_and_successful_wallets.md` (16 Nov, owner: "проверь ещё раз ... где ещё есть вариант заработать")**:
  our real money from the exchange's own record of the wallet (`reports/77_tools/own_wallet.py`, wallet from `PMBOT_WALLET`,
  never in the repo): all-time -$15.6 (-$12.7 of it the old maker on 8 Nov); since 9 Nov 5m lock 191 entries / 16 lost / -$15.96
  (entries at 0.88-0.94: 144 / 16 / -$29.66; at >= 0.94: 38 / 0 / +$9.85), 15m 56 / 4 / +$15.66 (+$19.04 of it on 12 Nov).
  Market-wide (600 windows, 48 h, all takers): a favourite bought in the last 20 % at 0.85-0.94 lost 10.8 % (our 11 %: no edge over
  the market there), at 0.94-0.98 2.7 % (ours 0 of 38); 1 534 wallets buy late favourites. Proposal, NOT applied: no 5m entry
  below ~0.94. Successful wallets (leaderboard `data-api /v2/leaderboard?time_period=&category=`, 3 489 wallets, 116 "systematic"):
  5m/15m market makers with exchange maker rebates (not for us), sports (capital, data), "already decided" buys at >= 0.99, and
  WEATHER (temperature markets resolved by public METAR, ~90 a day): the next direction (report 78).
- **`reports/80_competitor_early_099.md` (17 Nov, owner's screenshot of another 5m/15m bot, "230 trades, 1 lost, +$161": "нужно
  понять как так же сделать"; analysis only, nothing changed)**: his wallet found in public trades (13 Nov UTC+3 matches to the
  cent; the address is not written to the repo). Exchange record 9-17 Nov: 292 entries, 2 lost (-$99 each, BTC 5m), +$89 after
  $21.5 of fees on $23.4k (~0.4 % of turnover); his table starts right after his first loss and leaves out fees. He buys the
  favourite at 0.98-0.99 (77 % at 0.99), ~$100 an entry, 1-5 min BEFORE the end (5m median 106 s, 15m 254 s, hourly 323 s), all
  four coins, up to 4 at once: 15m 136 / 0 / +$145, 5m 102 / 2 / -$108, hourly 51 / 0 / +$46; signal ~ a fixed bp lead. His rule
  on all 13 056 windows of 9-16 Nov (Binance 1 s from data.binance.vision, Gamma outcomes, fills = a public buy within 5 s):
  5m 1.84 % lost, -0.2 c a share; 15m 1.15 %, +0.5 c (his 0 of 135 there was luck). Better on the same data: z = lead / (1 h
  sigma x sqrt(s to the closing TWAP + 20)) >= 3, 5m at 120-62 s and 15m at 300-120 s before the end, asks 0.985-0.99 ONLY (at
  0.97: 5 of 77 lost): 302 entries a day, 0.50 % lost, +0.4-0.5 c, +$13 a day at 10 shares, 7 of 8 days positive (break-even
  0.93 % at 0.99). Sellers at 0.99 exist early, not in the last minute (decided 5m windows: 97 % vs 5 %), which is why L99 gets
  1-2 a day. Section 8: why his days look loss-free (a ~1-in-100 loss: at 36 entries a day ~78 % of the days have none) and
  why ours were not (5m bought at 0.88-0.94, every 9th lost); the early paper bots run the report-81 implementation
  (`lock.zone = "early"`); this branch's parallel one (`lock.early_x_*`, sigma from 10 s Binance returns) was NOT merged.
  Kept: 1 s returns understate the minute-scale sigma (Binance BTC 0.85 vs 0.96 bp from 10 s returns; cf. Chainlink 14 %
  below Binance in report 81). Tools: `reports/80_tools`.
- **`reports/82_all_paper_and_live_to_real_money.md` (19 Nov, owner: "проанализируй всю бумагу и тень, забери убыточные
  стратегии, а те что плюсовые переводи на реальные деньги и еще давай увеличим реальные деньги, можешь использовать все что
  на кошельке"; REAL MONEY)**: all settles (stopped bots from server-reports 17 Nov 11:02, the rest 19 Nov 09:00): only the 0.99
  zone earns steadily (L99 live 18 / 0 / +$2.27 + its twin 17 / 0; 15m early paper 51 / 0 / +$4.74); the 0.88-0.95 bots are about
  zero (L3 199 / 15 / +$1.82, L4 358 / 39 / +$0.01) or negative (LM3 -$31.49, 5m early paper 167 / 4 / -$24.51). Done: L99 live
  (`lock_99_live.toml` + its stopped twin) 20 shares, limits $20 / one window / day stop $19 (one loss); NEW live unit
  `pmbot-lock-15-early-live` = `config/lock15_early_live.toml` (the [lock] of its paper twin `lock15_early.toml`, a test checks it;
  15 shares, max_open_entries 3, $45 open, day stop $25 = two losses, no auto-resume, not enabled at boot: /restart), the twin
  mirrors its size and open limits (`notify.TWINS`). To switch off by the owner in Telegram: `pmbot-lock-live` (5m Ступени, -$13.40,
  since 17 Nov a copy of L99: 5 of 6 windows the same) and `pmbot-lock-early` (5m early paper). 15m Ступени live unchanged (+$17).
  At most $74 of $166 at once; every day stop together ~-$55. Review: 15m early live > 1 % lost over 100 entries -> paper; L99 a
  second loss in its first 100 entries at 20 -> back to 10.
- **`reports/83_players_and_fair_value_taker.md` (19 Nov, owner: "подумай как можно улучшить результат, проанализируй других
  игроков ... может для нас найдем что то")**: all 3.9 M public taker trades of 13 056 crypto Up/Down windows (9-16 Nov) valued at
  resolution: takers lose 1.5 % of $62.6 M; the best wallets buy MID-window at 0.2-0.8. KEY FACT: the book lags Binance. Fair value
  of a side = Phi(ln(S_bn / K_bn) / (sigma_bn * sqrt(tau0 + 19.5))) (K_bn = mean Binance mid of [T-62, T-3], sigma = 10 s Binance
  returns over 1 h per 1 s); with Binance taken 2 s BEFORE the trade, 5m buys >= 10 c below fair earned +12 % ($1.1 M), >= 20 c
  +32 %; every day / coin / price band positive; the edge fades by 5 s. 4 409 wallets took those asks (top 5 = 12 %), median 10
  shares, episodes 1 s (half) to 38 s+ (quarter). Replay "first such buy per window" (an upper bound: we would have to be first):
  5m TH 0.15 lag 2 s 308 a day, 49.6 % won at 0.354, +36 % of the money, 8 / 8 days; 15m +40 %; hourly small. Built, PAPER only
  (the loader refuses live): `lock.zone = "fair"` (`decide_fair`, `LockBot.bn_strike`, `lockmodel.BlockSigma`, `fair_edge`
  0.15, `fair_pmin/pmax` 0.05/0.95, FAK capped at fair - edge), units `pmbot-lock-fair` = `config/lock_fair.toml` (5m, 290-62 s
  before the end) and `pmbot-lock-15-fair` = `config/lock15_fair.toml` (15m, 840-62 s), 10 shares, one entry per window, not
  enabled at boot. Go-live proposal after 1-2 paper days with >= +10 % of the money: 5 shares, 4 windows, -$15 day stop.
  Section 7-8 (19 Nov 16:00): first 5.3 h of paper, 5m 39 entries / 14 won (12.7 expected at the paid prices) / +$12.56 (+10 %),
  41 of 59 orders filled; 15m 8 / -$5.03: too few. Owner "улучши его немного": `lock.fair_react_bp = 0.3` in every fair bot (a 0.3 bp
  Binance move wakes the decision loop via `State.on_tick`, journal `sig_age_ms`) and the paper A/B `pmbot-lock-fair-fut` =
  `config/lock_fair_fut.toml` (`lock.fair_feed = "futures"`: fair value, strike and sigma from Binance USD-M perpetual mids,
  `feeds.binance_futures_feed` -> `State.fut_prices`, status `fut_age_ms`; if the server cannot reach fstream it makes no entries).
  Section 9 (20 Nov 17:00, first day after the speedup): 5m spot 121 entries / 53 won vs 46.4 break-even / +$62 (+14 %), futures
  127 / 57 vs 48.2 / +$73 (+16 %), 15m 22 / +$25; t 1.3-1.4 and < 200 entries, one bad evening (futures -$40 on 19 Nov 18-24 h):
  nothing changed. Before live: the loader still refuses `zone = "fair"`, the $1 minimum (ceil(1.05 / p) shares below 0.21 at 5
  shares), a day stop ~$25 or fewer windows (paper drawdown -$47 at 10 shares), stop the other 5m variant (3 bots ~90 % of a core).
  Section 10 (21 Nov 12:00, 200+ entries): spot 275 entries / 123 won vs 100.7 / +$214.58 (+22.8 %, t 2.7, both days plus),
  futures 301 / +$173.25 (+16.6 %, t 2.0; on the 213 common windows spot +$197 vs +$104), 15m 69 / +$88.60 (t 1.9, paper).
  PREPARED, real money only on the owner's word: unit `pmbot-lock-fair-live` = `config/lock_fair_live.toml` (the [lock] of its
  twin `lock_fair.toml`, a test checks it; 5 shares, `max_open_entries` 4, $20 open, day stop $20, no auto-resume, not enabled
  at boot: /restart). The loader lets `zone = "fair"` go live only as tested (spot, 5m, one entry per window, edge >= 0.15,
  <= 10 shares, max_open_entries set). `min_order_shares`: an entry under $1.05 buys ceil(1.05 / limit) whole shares (paper and
  live; journal `min_order`). Both 5m paper fair bots now run 5 shares / 4 windows / $20. `notify.QUIET_SETTLES`: no Telegram
  message per closed window for the live interceptor (~140 a day). The live FAK is a dollar budget (shares x limit): it buys
  more shares than paper when the ask is below the cap, so compare live and twin by % of the money. Back to paper if < +5 %
  of the money after 200 live entries; the futures paper bot is to be switched off (/off pmbot-lock-fair-fut).
  Section 11 (21 Nov 20:00): spot 370 / 165 won vs 131.7 / +$329 (+26.7 %, t 3.6), futures +17.3 %, 15m 98 / +38 % (t 2.0);
  public-trades check (`reports/83_tools/fair_vs_trades.py`): 115 of 122 paper entries had other takers buying our side at our
  price or better in the same window (median 517 shares): the prices were real; the timing only live can show.
  Section 12 (22 Nov night, owner: "подумай как улучшить ... заливай сразу в мейн"): fresh replay 18-21 Nov (`reports/83_tools/fresh`,
  2.4 M taker trades): 5m +35.9 %, 15m +34.6 %, every coin / price / time zone and every day positive. The 2nd and 3rd entries of a
  window 15 s apart earn like the first (+34.5 % / +42.7 %): `lock.max_entries_per_window = 3` + new `lock.fair_gap_s = 15` in the
  live interceptor and both 5m paper bots (money limits unchanged: $20 open, -$20 day; the live loader allows 1-3 with a gap >= 5 s).
  Warm start: `BlockSigma.to_dict/load` + the last 130 s of Binance mids go to the state file (`bsigma`, every 30 s and at the stop),
  restored when < 5 min old (each restart used to cost 30 min without entries). Competitors: the stale asks are taken mostly by
  high-frequency BTC traders (42 buys a window, both sides, -0.9 % overall; top 10 first in 62 % of windows); only 6 selective
  wallets like ours, all small; none sells back as a taker.
  Section 13 (22 Nov 09:00): the LIVE interceptor (started 05:43 by the brother) hit its -$20 day stop: 84 orders, 17 filled (20 %
  vs 49 % on paper), signal -> answer 496 ms median, p90 2.5 s (Sniper 300 ms); on 7 of its 8 windows the paper twin did the same
  and lost too, the 24 windows it missed made the paper +$18.75: live is slower than paper assumed. Done: twin `paper_exec_ms = 500`,
  `report_journal.py` prints the exchange call alone (`latency_ms`) and the signal age (`sig_age_ms`), Telegram: one summary of
  the live interceptor's windows an hour (`alerts.QUIET_EVERY_S`, `notify.quiet_summary`). Live stays OFF until paper at 500 ms is
  positive for 1-2 days and the delay is found.
  Section 14 (22 Nov, owner: "подумай как можно улучшить время и работу бота"): the extra ~200 ms and the 2.5-3 s tails are in our
  process (the exchange holds a taker ~150-250 ms, the network is 25-30 ms; the SDK posts over one warm HTTP/2 connection, no retries).
  Order signing was pure Python (eth-keys without coincurve: 3 ms here, 7-12 ms on the server, blocking the loop; 0.3 ms with
  coincurve -> `coincurve` in requirements.txt). A full GC of the ~110 000 start-up objects (SDK, modules) stopped the loop (43 ms
  here): `freeze_gc()` in `LockBot.run()` after the SDK start and again 2 min later. The hourly report, autoupdate and wallet
  jobs now run Nice 19/10, CPUWeight 10/20. Diagnostics: `queue_ms` on entries/misses, `stats.gc_max_ms`, and report_journal.py
  prints the exchange call alone, the queue, GC pauses, signal age and fair entries by edge / ask size / signal age with outcomes.
  Section 15 (22 Nov): the live day-stop message said "(тогда /resume)"; a /resume at ~09:23 started every unit enabled at boot
  (old makers A and C, L2, 5m early) and not the interceptor. Fixed: the live day-stop message says /restart <unit> the next day,
  paper says it resumes at 00:00 UTC; /stop records the running units (`tg_bot.STOPPED_FILE`) and /resume starts exactly those;
  `deploy/install_units.sh` RETIRED list: disabled at boot, paper ones also stopped (`--no-block`); `tests/test_ops.py` KEEP_UNITS
  = the current lineup (L99 live, 15m live, fair live + paper, 15m fair, 15m early paper, tg); every other unit must be RETIRED.
  Section 16 (23 Nov 07:00): paper twin at 500 ms over ~21.5 h: 220 entries, 97 won vs 72.8, +$99.47 (+18.5 %, t 2.0), every coin
  and price band positive (< 0.3: +10.4 %, so NO price floor). By signal age: <= 0.1 s +$46.63 on 136, older +$10.17 on 76 ->
  new `lock.fair_max_sig_age_ms` (0 = off): 100 in `lock_fair_live.toml` + twin `lock_fair.toml` (+ `lock_fair_fut.toml`), 0 in 15m.
  Live restart proposed with it (5 shares, 3 entries a window, $20 open, -$20 day), only on the owner's word.
  Section 17 (23 Nov, owner: "этой скорости достаточно ... что нужно сделать что бы улучшить скорость"): we cannot be the fastest
  (the 150 ms taker delay is the same for every taker, so the race is who reaches the exchange first: London-colocated bots and
  US bots on a Coinbase signal are ~35-100 ms ahead; half of the stale asks go to them). The fair loop now wakes at the exact
  moment: after every pass `fair_wake_levels` gives per token the highest ask that is an entry (`State.on_book` from the book
  feed: a new, cheaper ask at or under it wakes the loop), per coin the Binance mids past which a resting ask becomes an entry (a
  changed tick past one wakes it, whatever its size) and the time at which a shrinking tau alone makes it one (`_due`: the loop
  sleeps no longer); none while the bot cannot enter; journal `wake` = timer / due / move / level / book on every decision. A pass
  costs ~0.07 ms (here). `lock_race` (fair bots, paper and live, nothing sent): ~1-3 s after every order, our view of that ask at
  `RACE_MS` 0-1000 ms, the answer, and the public trades at our price (`m` our token, `o` the other book); report_journal.py
  prints the survival curve and how many misses had a trade first (another taker) vs none (pulled by the maker). Next speed steps
  only if that shows the milliseconds are worth money: Coinbase as an earlier signal (record both feeds first), Polymarket's
  London colocation (KYC/KYB; a UK VPS is close-only). Not worth it: a bigger server, a Tokyo relay.
- **`reports/85_night_20nov_two_losses.md` (20 Nov, owner: "глянь что у него ... ночью у нас снова минус"; then "заливай в main")**:
  the 15m early live bot lost two 15-share BTC entries (windows ending 23:45 and 00:45 UTC, -$14.86 each, sharp last-minute
  reversals); its paper twin lost the same two: 15m early live 21 / 2 / -$27.13, paper since 17 Nov 74 / 2 / -$22.40 (2.7 % lost
  vs 0.93 % break-even). The competitor lost the 23:45 window too (101 shares at 0.98, -$98.98); his record 9-20 Nov: 376 entries,
  3 lost, +$67.54 after fees (~0.25 % of turnover). REAL MONEY risk cut on the owner's word: L99 live + twin back to 10 shares,
  $10 per entry / $10 open / day stop $9.5 (one loss). The owner is asked to /off `pmbot-lock-15-early-live` (paper twin keeps
  running; back to money only if positive over 200+ paper entries). Real money by UTC day 14-20 Nov: +6.22, -1.34, -19.86, +1.04,
  +1.75, -9.71, -12.83 (to 05:00); wallet $141.22.
- **`reports/86_interceptor_live_loss.md` (23 Nov, owner: "перехватчик все уходит в минус, глянь в чем причина и что сделать
  можно")**: the live interceptor made 25 windows / -$26.4 (22 Nov -$22.1, 23 Nov to 11:50 -$4.3) while its paper twin showed
  +$560 in 5 days. On the same windows live ~ paper (20 windows: live -$21.68, paper -$12.93); the paper's profit came from 33
  windows live never filled (+$23.24). Real fills from the exchange's public trades (`reports/86_tools`: `fetch.py`,
  `live_fills.py`; our wallet only from PMBOT_WALLET or one known fill, never in the repo): 33 fills, 6 won where the paid prices
  implied 8.3 (the model ~13), others bought our side cheaper within 20 s after 23 of 32; 23 of 33 fills after window second
  200; early orders mostly miss (22 Nov 67 of 84). Live gets only the asks faster bots leave, and those are priced right. The
  paper fill (the ask still in our book 0.5 s later) and the public-trade replay (we are first) cannot model that; the server is
  overloaded too (paper loop > 100 ms late ~7000 times a day). STOPPED on the owner's word (23 Nov ~12:00 UTC: "Заливай в мейн и
  стопай перехватчика"): `pmbot-lock-fair-live` and `pmbot-lock-15-fair` in RETIRED of `deploy/install_units.sh`, live units in
  its new `STOP_LIVE` are stopped as well (graceful: open windows settle first); `KEEP_UNITS` = L99 live, 15m live, 5m fair
  paper twin (one more day for the race log; retired 24 Nov, report 87 section 7), 15m early paper, tg. Do not put the interceptor back on money without a paper
  model that includes the competition; to bring a unit back, take it out of RETIRED / STOP_LIVE first.
  Section 7 (first 30 min of the race log, live + paper): decisions woken by a Binance move (`wake = move`) 0 of 13 filled, by a
  new cheap ask in the book 4 of 4, by the timer 4 of 9; 11 of 18 misses were pulled by the maker (no trade at our price), 7
  taken by another taker. The 150 ms taker delay lets makers (100-250 ms) cancel before any taker that sees the move via Binance
  in Europe: speed alone cannot win those races. Proposed plan (owner to decide): 1-2 days of paper (race log by wake cause) +
  a one-day record of Binance spot / futures, Coinbase and OKX top of book with ms receive times (which source leads, by how
  much); then a live interceptor without the race (book / timer entries only, 5 shares, -$5 day) if those earn on paper, or a
  faster source if one leads by 50-100 ms, else close it; colocation / a maker only after that.
- **`reports/87_price_source_race.md` (23 Nov, owner: "Начинай ... углубиться в альтернативу бинанса или проанализировать все
  источники, выбрать самые лучшие и ориентироваться на них")**: research recorder `pmbot-feedrec` (`scripts/record_feeds.py`,
  `pmbot/feedrec.py`, `config/feedrec.toml`; public sockets only, no keys, no orders; started by `deploy/install_units.sh`, not
  enabled at boot, stops itself at the config's `until` = 25 Nov 00:00 UTC; `ops.RESEARCH_UNITS`, /status shows its size):
  best bid / ask of BTC / ETH / SOL / XRP on Binance spot (`bn` = the bots' data-stream.binance.vision, `bnc` =
  stream.binance.com), Binance USD-M (`bnf`), Coinbase (`cb`), OKX spot / swap, Bybit spot / linear, Kraken, Deribit (public
  quotes are 100 ms aggregates), Hyperliquid, the Polymarket 5m Up book of the running window (`pm`) and Chainlink (`cl`), with
  our receive time (0.1 ms) and the venue time; a row when the mid moved >= 0.2 bp or 1 s passed (pm / cl: every change);
  hourly `data/feeds/YYYYmmdd-HH.csv`, gzipped when the hour is over; `lag` rows = recorder stalls, `sys` rows = (re)connects.
  CPU: Binance sends ~600 (spot) + ~2000 (futures) updates a second, mostly size-only: `PriceGate` skips them by two string
  finds, compression is off (Binance negotiates permessage-deflate by default: ~40 % more CPU to inflate; the bots' own Binance
  feed still uses it - a cheap later fix), no per-message `wait_for`: ~10 % of a core here. Analysis `scripts/feed_race.py`
  (`pmbot/feedrace.py`) hourly in `deploy/push_reports.sh` -> server-reports `feeds/summary.txt` + `feeds/events.csv.gz`: a move
  = the mid moved >= 2 / 2.5 / 4 / 4 bp (BTC / ETH / SOL / XRP) within 300 ms; an event = the same direction on >= 3 sources
  within 1.5 s; per source: first %, ms behind the first, ms ahead of `bn`; the Polymarket reaction = the Up mid settled half-way
  to a >= 1 c new level (held 300 ms: the top flickers); "beats makers" = pm - source > 185 ms (15 ms to the exchange + 150 ms
  taker delay + 20 ms book feed). Decision after ~a day: a source >= 50 ms ahead of Binance that beats the makers -> paper A/B of
  the interceptor on it; none -> the race is lost to colocated players, interceptor only on new cheap asks or closed.
  Section 6 (first hour on the server, 13:29-14:02 UTC, BTC +4 % in 2 h): all 13 sources connected from Dublin (OKX and
  stream.binance.com refuse only US addresses), but the recorder took ~40 % of a core (Binance futures bookTicker ~6000
  messages a second for BTC + ETH), the server was busy 76 % / steal 26 % / CPU pressure 50 %, the live bots' loops lagged up to
  ~1 s and the receive times ran seconds late (that hour is unusable). The LIGHT set (`config/feedrec.toml`): BTC + ETH, `bn`,
  `bnft` (Binance USD-M aggTrade, ~19x fewer messages; USD-M market streams moved to `wss://fstream.binance.com/market/stream`,
  the old `/stream` route connects and sends no aggTrade), `cb`, `okxf`, `bybitf`, `hl`, `pm`, `cl`; `min_bp` 0.5; `Overload`
  in `scripts/record_feeds.py` stops the recorder when it stalled > 25 % of the last minute.
  Section 7 (24 Nov, owner: "вариант ускорить бота перехватчика что бы был плюс?" - answer NO): the recorder stopped 24 Nov
  08:34 UTC (cause not visible in the report), 19.1 h, 203 BTC + 186 ETH moves: no source leads Binance spot (Binance futures
  trades +1 ms median, Bybit futures -2, OKX futures -14, Coinbase -25, Hyperliquid -0.8 s; the earliest of all only 13-22 ms
  ahead). Paper twin's race log (251 orders, 0.5 s): only Binance-driven entries earn on paper (`move` +$14.17, `level`
  +$14.39), `book` -$5.07 and `timer` -$3.62 (no race entries lose even on paper); 66 of 148 misses went to a taker ~100 ms
  ahead of our decision. By report 86 section 7: close the interceptor. DONE 24 Nov (owner: "Заливай в мейн, выключай
  перехватчика"): the paper twin `pmbot-lock-fair` is in RETIRED too (stopped, off at boot); the interceptor is closed. The bots' Binance feed costs 46 us a message (~2 % of a core here): no compression 35,
  lean loop 24; postponed.
- **`reports/88_telegram_sizes_competitor.md` (23 Nov evening, owner: Telegram cleanup, stake size, the competitor)**: /status and
  the 6-hourly digest (`notify.format_status` / `format_digest`) list only RUNNING units (`notify.RUNNING`): real money first
  (each live bot with today, total and the limits read from its config by `notify.limits`), a live bot stopped by its own day
  stop with `/restart <unit>`, a live bot stopped on purpose only in the day's real-money total ("⏹ остановленные сегодня");
  then the running paper tests, the data recorders and `notify.SHELF` (postponed / in-progress strategies, one line each: keep
  it current). Shorter names for the lineup. Stake size on real money (`settles.csv`): Sniper 5 shares 19 / 0 / +$2.36 in 9 days
  (+$0.12 a win), 10-20 shares 10 / 0 / +$2.79 in 3.5 days (+$0.28 a win, a loss ~-$9.8); 15m Ступени 2 shares 55 / 1 / +$7.22
  in 7 days vs 5 shares 56 / 4 / +$15.66 (of it +$19.04 lucky fills on 12 Nov); 15m early live 15 shares 22 / 2 / -$26.98 (one
  loss = 108 wins). Wins are cents, losses are dollars and come every 10-100 windows, so a week's result is "was there a loss",
  not the stake: grow by the number of entries, raise a stake only after >= 300 real entries and with one loss <= 5 % of the
  wallet (at $128: <= 6 shares at 0.99; the Sniper's 10 shares = 7.7 %). The competitor (wallet found again from his losing
  trade of 19 Nov 23:40:02 UTC, BUY Down 101 @ 0.98 in btc-updown-15m of 23:30; never in the repo): 9-23 Nov 457 buys, 3
  lost, +$173.96 after fees on $38.5k (+0.45 %): 15m 225 / 1 / +$168, hourly 57 / 0 / +$52 (none after 17 Nov), 4h 4 / 0, 5m
  171 / 2 / -$52; 70-300 shares at 0.98-0.99, ~20-30 buys a day. His rule = our "Ранний снайпер" (~+0.4 c a share on replays);
  copying his trades with a delay costs more than his edge; on our wallet it is ~$1 a day at 10 shares. Proposed (owner to
  decide): no stake increase; paper for the Sniper with a 3-sigma shock pause, the Sniper on 2-4 coins at 5 shares with $20
  open, and 15m DOGE / BNB / HYPE at the >= 99 % tier only; money after 300+ paper entries each. Hourly markets not worth it.
  Section 6 (owner: "ты думаешь какой самый перспективный?"): the volatility pause for the Sniper (75 of 228 0.99 windows skipped
  by the fixed 2.5 bp pause, none lost); "several coins at once" blocked only 5 of 46 missed windows; the whole 5m 0.99 zone is
  worth ~$2-4 a day at 10 shares, expected gain +$0.3-1 a day. PREPARED (paper, main on the owner's word): unit
  `pmbot-lock-99-sigma` = `config/lock_99_sigma.toml` (the live Sniper's rule + `shock_sigmas = 3`, a test keeps the rest equal);
  `deploy/install_units.sh` `START_ONCE` starts new research / paper units once on their first deploy (marker
  `data/state/.started-<unit>`: a later /off sticks); report_journal.py `shock_breakdown` splits entries at the fixed 2.5 bp.
- **`reports/89_who_makes_money_5m.md` (24 Nov, owner: "как закрыть если там кто то зарабатывает большие деньги, нужно разобраться
  как они это делают и тоже сделать")**: analysis only, nothing changed. Crypto leaderboard (day / week / month) + each wallet's
  exchange PnL (`/v2/user-pnl`) + its last ~2000 trades (`taker_only` true / false: maker rows = all minus taker rows).
  Of the week's top 60 crypto wallets 26 are BTC 5/15m MAKERS: +$409k in 7 days on $17.2M (+2.4 %, of it $51k = exchange
  maker rebates, 0.2-0.4 % of volume), median +$12k, 83 % of days positive; they bid BOTH sides (or SPLIT and sell both) all
  window, $3-7 a fill, fill 0.6-2.4 c better than our Binance fair, markouts 5 / 30 s ~0; fills right after a Binance move
  against them (20-28 %) are 0.7-9 c worse. The biggest pure TAKER (0x7d21..., +$54k in 13 days, ~$380 a buy, BTC 5m,
  mid-window, one side, ~7 buys a window) is a gamble: -$25k / +$43k days, t 0.97 by window, his 10 best windows > his
  total; his apparent rule (buy the side Binance moved toward in the last 60 s) does not hold on all 1.2M BTC 5m taker buys
  of 18-21 Nov (-3.0 % overall). Our Binance fair model is well calibrated (fair 0.6-0.7 -> 66.3 % won, 0.7-0.8 -> 79.5 %).
  Maker side of all 1.36M BTC 5m taker trades: a fill h c better than fair earns ~h c a share by outcome, except right
  after a >= 2 bp Binance move against the maker (+5.6 c promised, +0.4 c earned): cancelling on Binance moves is the rule.
  Conclusion: the interceptor hunts these makers' quotes and they escape inside the 150 ms taker delay; the winning side is
  the maker. Proposed (owner to decide): a PAPER fair-value maker for BTC 5m (bids on both sides at fair - h, 5 shares,
  requote on a >= 1 c fair move, cancel on a 1-2 bp Binance move, not in the first ~20 s / last ~60 s, unpaired-share limit
  and skew; paper fills only when public trades pass through our price and eat the queue ahead, our cancel with our
  latency); then a live test at 5 shares / <= $20-30 / -$5 a day only on the owner's word. The old makers (A-H, LM3) quoted
  off the book and did not cancel on Binance moves. Tools: `reports/89_tools` (`lb_pnl.py`, `prof7.py`, `who7.py`,
  `taker1.py`, `maker1.py`, `mkt_mom.py`, `mkt_maker.py`, `fairlib.py`).
  Section 8 (owner: "Давай, делай"): PAPER unit `pmbot-maker` = `config/maker_fair.toml` (`pmbot/bot/fairmaker.py`
  `FairMaker(LockBot)` + `load_maker_config` ([maker] section -> `MakerCfg`, the rest a zone-"fair" LockConfig; the loader refuses
  live), `scripts/run_maker.py`; started once by `install_units.sh` START_ONCE, in KEEP_UNITS). BTC 5m, window s 20-230: bids
  for Up and Down at fair - `half_spread` 0.01 (0.01 grid, post-only <= ask - 1 c), 5 shares; lowered at once, raised only
  `UP_HYST` 0.3 c past the next cent (`keep_bid`); both pulled for 2 s after a Binance move >= max(1.5 bp, `pull_sigmas` 2.5 x
  sigma x sqrt(2 s)) within 2 s (a fixed 1.5 bp pulled every 3-4 s at sigma 1.3 bp); <= 25 shares a side, no bid on the long
  side at |Up - Down| >= 10, skew 1 c per 5; no bid at fair < 0.10 or > 0.90; held to resolution, no rebate counted. Paper
  fills = PaperBroker queue model (60 ms to go live, 50 ms to cancel, matched on the exchange time); each public trade comes
  once, on the taker's token, and the Up / Down books are mirrors (checked live 24 Nov). Journal `mm_quote` / `mm_cancel` /
  `mm_pull` / `mm_fill` (fair, edge, `bn2`) / `mm_markout` (5, 30 s) / `fv` (book mid every 5 s -> the hourly markout-60);
  `report_journal.py` `maker_report`. BTC 5m books are 1 c wide with ~700 shares queued at the touch and a volatile fair moves
  a cent every 1-2 s: the queue is the open question. Exam 1-2 days (windows' result, outcome per share of fills with edge >= 1 c,
  markouts, one-sided windows); live only on the owner's word and with a reviewed live maker broker (none exists).
  A/B twin `pmbot-maker-safe` = `config/maker_safe.toml` (`maker.ref = "min"`: each bid under min(fair, the side's book mid);
  a test keeps all else equal). Inventory skew is two-way (`discount`): the long side lower, the short side as much higher but
  never above its reference. First local run (24 Nov 11:50-12:05, ref fair): 15 fills / 67 shares, +1.7 c vs fair at the fill,
  windows +$0.33 (22 / 25 paired), -$3.50 and -$4.25 (10 shares one side within 2 s, the model 3-4 c above the book, the book
  right): hence the "min" twin. A one-sided window is +-$4: judge on hundreds of windows. Both makers in main 24 Nov ~16:00
  UTC on the owner's "Заливай в мейн" (started once by install_units.sh; cold start: ~30 min of Binance history before quoting).
- **`reports/90_live_sizes_win_loss_balance.md` (24 Nov, owner: "заливай в мейн и подними лимит денег на рабочих стратегиях, только
  проверь чтобы был баланс потере к выигрышу"; REAL MONEY)**: 15m Ступени live (`lock15_live.toml` + twins `lock15_tier`,
  `lock15_alt`) `shares` 2 -> 5 on the tiers below 0.99 (10 at >= 0.99 unchanged; $10 / $10 / one window / day stop $5
  unchanged: one 5-share loss ~-$4.7 keeps it running, the second stops it). Balance: at ~0.91 a win is ~+8 c a share, a loss
  ~-92 c (one loss = ~11 wins); since 17 Nov 62 entries / 1 lost / +6.7 c a share at 2 shares; expected ~+$2.2 a day (was
  ~$0.9). The Sniper is NOT raised: at ~0.98 one loss = ~53 wins (a month of its profit), 20 shares = -$19.6 = 15 % of the
  $130 wallet. `report_journal.py` `missed_report`: windows the model liked (p >= theta) by entry / one window at a time
  (`risk:max_open`) / missed FAK / Binance guard / no seller at our price / day stop -> decide on 2 windows at a time for 15m.
  Back to 2 shares at two losses in 3 days or > 4 % lost over 50 entries; 10 shares below 0.99 only with a ~$200 wallet
  and 100 entries at 5 with <= 2.5 % lost.
- **`reports/91_plan_max_income.md` (24 Nov evening, owner: "напиши план ... увеличить доход до максимума и если нужно я еще
  закину денег")**: the roadmap. Now ~$2.5-3 a day expected (15m Ступени 5 shares + Sniper 10). Step 1 (to ~1 Dec): missed-signal
  counts -> 2 coins at a time on 15m; 15m 5-share review at 50 entries (<= 4 % lost, else back to 2); Sniper volatility pause to
  money after >= 100 paper entries without a loss. Step 2: the maker is the only path to $100+ a day: paper verdict 25-26 Nov,
  then a reviewed live maker broker (maker-only orders, cancel by id, position reconcile, heartbeat, STOP), live test 5 shares /
  <= $20-30 / -$5 a day on the owner's word, then grow by stages. Money: no deposit now (limits come from the 5 %-of-wallet
  rule and the number of trades); ~$70-100 for 15m at 10 shares after 100 entries at 5 (<= 2.5 % lost); $500-1000 only after
  a positive live maker test. Lock-family ceiling ~$20-40 a day at $1-2k.
- **`reports/92_early_sniper_15m_back_live.md` (24 Nov, owner: "стратегия конкурента ... по 50$ в день", then "Давай"; REAL
  MONEY)**: the competitor 9-24 Nov: 478 buys / 3 lost / +$200 after fees (+0.49 %, ~$12.5 a day; 15m 238 / 1 / +$186, 5m 179 / 2 /
  -$44); since his last loss (19 Nov) +$148 in 5 days (~$30 a day, no $50 day); a loss costs him $85-100; 100-130 shares at
  0.98-0.99. Our paper copy `pmbot-lock-15-early`: 200 / 2 lost / -$6.98 (both BTC, night of 19-20 Nov); since 20 Nov 06:00
  126 / 0 / +$15.41. `pmbot-lock-15-early-live` (`config/lock15_early_live.toml`) is back on money: 5 shares, $5 an entry, 2
  windows / $10 open, day stop $3 (the FIRST loss ~-$4.95 ends the day, a human restarts it); the twin mirrors size and open
  limits; out of RETIRED, started once by `install_units.sh` START_ONCE (the owner cannot run /restart); off the Telegram
  shelf. Review after ~200 real entries: <= 1 lost in 160 -> grow with the wallet (5 % rule: 10 shares at ~$200, 100 at ~$2k);
  > 1 in 100 -> back to paper.
- **`reports/93_15m_ten_shares_every_tier.md` (26 Nov, owner: "может начнем масштабирование", then "Деньги закину"; REAL
  MONEY)**: 15m Ступени live (`lock15_live.toml` + twins `lock15_tier`, `lock15_alt`) buy 10 shares on EVERY tier:
  `big_shares_p` 0.99 -> 0.93 (= the lowest tier's p), `shares` 5 only within 3 s of a Binance guard block (`big_calm_s`),
  `daily_loss_limit` 5 -> 9 (a 10-share loss on a day without wins stops it, a 5-share one does not); $10 / $10 / one window
  unchanged. Evidence: since 17 Nov 82 live entries on this rule, 1 lost (1.2 % vs 7.5 % priced in), +6.6 c a share, t 5.4.
  A 10-share loss (-$9.1..-9.6) needs a ~$190 wallet for the 5 % rule: the owner deposits ~$70; the change goes to main only
  once the hourly report shows the wallet >= $175 (it was $138.91). Back to 5 (`big_shares_p = 0.99`) at 2 losses in 30
  entries; 20 shares or two windows only after 100 entries at 10 with <= 2.5 % lost. Unchanged: the Sniper (10 shares = 7.5 %
  of the wallet already), the early sniper (46 of its 200 real entries), two windows at once (0 signals blocked in 16.7 h; the
  `missed_report` "guard" line counts any guard moment at p >= theta, also without a seller at the tier price). Paper makers
  over 40.6 h: `maker` +$39.17 (389 windows, t 0.8), `maker-safe` +$55.11 (469, t 1.1), days -$35..+$105, drawdowns ~-$60,
  not proven, a few more days (NO maker rebate for us: 0 % below 200 000 $ of 30-day maker weighted volume, reports/95; the "~0.3 % of
  turnover" of this note was wrong); the live maker broker is built only on the owner's word.
  Deployed 26 Nov 13:18 UTC (c093d4f) after the owner's $226.49 deposit (wallet ~$365).
- **`reports/94_live_maker_test.md` (26 Nov, owner: "Давай начинай делать", then "Проверь все еще раз ... и запускай"; REAL
  MONEY, STARTED 26 Nov ~14:30 UTC once by install_units.sh START_ONCE)**: the live maker test. `pmbot/bot/maker_live.py` `MakerLiveBroker` (built on the rewards live broker of report 72): post-only GTD BUYs, <= 5
  shares, <= 1 resting order per token and 2 in all, <= $10 resting, <= 4000 orders an hour (then fatal; a runaway guard: the
  paper twin placed 1330 an hour on average, the first 1500 would have stopped it every busy hour), the order heartbeat
  (4 s) as the dead-man switch, GTD expiry max(now + 185, window end + 60) (the SDK wants >= now + 180), NEVER cancel-all (the
  wallet is shared; cancels by id, sweeps by the tokens it quoted: the lock bots' FAK orders never rest), an unanswered order call
  = `suspect` token (no new order until it is swept and the exchange shows none of ours there), fills from the user stream once
  per (trade, order) + `get_order` reconcile every 20 s and for every late cancel, an unknown order of ours (maker_address =
  our wallet, on a token we quoted) is adopted, a FAILED trade is taken back (`on_unfill`) and its token swept, the day's
  maker rebate (`get_current_rebates`, journal `mm_rebate`; it reads 0: the program pays from 200 000 $ of 30-day weighted volume).
  The broker journals `mm_exec` (the maker journals `fill` +
  `mm_fill`: never two fill records). `fairmaker.py` live mode: `load_maker_live_config(path, live_flag)` (mode live + the
  --live flag of `scripts/run_maker.py`, caps `LIVE_CAPS`: 5 shares, <= 15 a side, <= 10 unpaired, <= $10 resting, day stop
  <= $15, <= $40 open, reserve >= $40, BTC only; the lock loader's taker rules are skipped: it checks the maker as paper),
  both sides pulled in ONE cancel call, a refused bid (place -> None) is not stored, no re-bid in the pass a cancel found a
  fill or failed, a bid the exchange removed (`is_resting`) is placed again, broker unhealthy -> pull, `broker_fatal` -> kill,
  ref "min" reads the book mid without our own live bids (`_mid_wo_own`: the G ratchet), `LockBot._on_stopping` hook pulls
  every bid BEFORE the up-to-15-min settle wait (it used to run after it). Unit `pmbot-maker-live` = `config/maker_live.toml`
  (the rule of its paper twin `maker_safe.toml`, a test keeps it; 5 shares, 10 a side, 5 unpaired, $10 resting, $30 open,
  day stop $5, reserve $60, not enabled at boot, in START_ONCE on the owner's "запускай": after its day stop / an /off it stays
  stopped until /restart); `prewarm` signs a never-posted limit order when a window appears (the SDK's two market lookups
  before the first bid); an adopted order counts later fills up to 5 shares; `gc` forgets orders an hour after their window.
  The paper `pmbot-maker` ("fair") is RETIRED to make room on the 2 vCPU (each maker ~17 % of a core); `pmbot-maker-safe`
  stays as the live test's twin. `notify.TWINS` safe -> live,
  `QUIET_SETTLES` (one summary an hour), alerts `mm_live_error` / `fill_failed` (rate-limited), report_journal.py
  `maker_live_report` (share of orders filled, place / cancel ms, refusals, fill sources, rebate). Verdict after 2-3 days
  (~300 windows) against the paper twin: fill share, markouts 5 / 30 / 60 s, per share by outcome, rebate. Not built: merge of
  pairs (the exchange redeemed the lock bots' wins by itself ~20-40 min after the window), a start-up reconcile of fills lost
  in a crash between the match and its stream event.
- **`reports/95_maker_check_competitors_v2.md` (26 Nov, owner: "Перепроверь все в мейкере и посмотри на конкурентов ... что бы улучшить наш";
  REAL MONEY rule change of the live maker test, limits unchanged)**: re-check of the maker and a study of how the others work. FIXED
  in `maker_live.py`: a fill whose stream event comes BEFORE the place answer is adopted by our address and the answer keeps what it
  counted (it used to make a fresh 5-share order: the reconcile counted the same shares again, a phantom position); a stream
  reconnect reconciles at once; a restart answer (`RequestRejectedError`, `restriction`) is a rejection with a pause, not an unknown
  order. `fairmaker.py`: an URGENT GUARD (`_on_tick` -> `_guard`, live only) cancels from the Binance feed's callback instead of
  waiting for the pass to end its place / cancel calls (40-100+ ms each); `_cancel_sides` CLAIMS the bids before awaiting the cancel
  (the guard and the pass never cancel the same bid twice). MY ERRORS: the maker rebate is 0 for us (tiers by 30-day weighted volume
  `C p (1 - p)`: < 200 000 $ 0 %, then 3 / 7 / 10 / 15 %; the "0.3 % of turnover" of reports 93 / 94 was wrong); the exchange's taker
  fee for BTC 5 / 15 m is `fd.r = 0.05` (`/clob-markets/<cid>`), our `CRYPTO_FEE_RATE` is 0.07 (conservative, left as it is: it feeds
  the live FAK budgets); the first tape simulation priced a bid at the TRADE's price (our bid is the better price and fills at OUR
  price: the symmetric fair - 1 c maker is -1.5 c a share, not +2.6). THE STUDY (`reports/95_tools`: `fetch_tape.py`, `bn_fetch.py`,
  `tape_table.py`, `tape_rules.py`, `tape_regimes.py`, `maker_profile.py`; 3.4 M public taker trades of BTC 5m, 18-21 and 22-25 Nov,
  honest accounting, validated by one point: the old rule's tape +0.32 c vs its paper twin +0.30 c): the model's fair value is too
  close to 0.5 (underdogs win 2-3 c less than fair, favourites 1-3 c more; the trade price is calibrated within 1 c), the market
  is worth as much as the model when Binance is flat (weights 0.54 / 0.53, after a +-1.5 bp move 0.22 / 0.81), a symmetric bid
  loses on the underdog side and in the first 100 s of a window and after a Binance move against the side; the top makers' own fills
  (8 wallets, 12 190 fills, +0.81 c a share) earn after Binance moved toward them (+4..+10 c) and lose after it moved against them.
  RULE V2 (live `config/maker_live.toml` and its paper twin `config/maker_v2.toml`, `pmbot-maker-v2`; a test keeps `[lock]` and
  `[maker]` equal): window second 100-230, bid under min(fair, book mid without our own bids) by `half_spread` 0.015 for the favourite
  (model fair >= `fav_p` 0.5) and `dog_spread` 0.10 for the underdog, no bid on a side while Binance moved against it by more than
  `gate_bp` 0.5 bp over `gate_s` 3 s, no bid at a reference above `p_hi` 0.80; caps as before (5 shares, 10 a side, 5 unpaired, $10
  resting, $30 open, day stop $5). Tape: +4.48 c (18-21 Nov) / +7.68 c (22-25 Nov) a share, every one of 8 days positive, ~23-26 k
  shares a day for the whole market (an upper bound); the old symmetric "min" rule +1.22 / +0.32 c. The paper `pmbot-maker-safe` (the old rule) and `pmbot-maker` are
  RETIRED (3 makers do not fit 2 vCPU), `pmbot-maker-v2` is started once. `report_journal.maker_report` splits fills by favourite /
  underdog and by second. Other markets on the same tape (22-25 Nov, V2 c a share): ETH 5m +4.84 (3 of 4 days), SOL 5m +4.89 (4 of 4), XRP 5m
  +2.31 (4 of 4), BTC 15m from second 300 +4.06 (3 of 4); the symmetric rules lose everywhere (-0.3..-3.6); their volume is small (3-5 k
  shares a day each). Verdict after 2-3 days (>= 100 live fills): live c a share by outcome >= +1.5 and no day stop -> next stage
  (more shares, SOL / XRP 5m first, then ETH, 15m: `LIVE_CAPS` allows BTC only today); live < 0 with a positive paper twin -> look for delay and queue.
  First 44 live minutes (26 Nov 14:17-15:02, still the old symmetric rule; report 95 section 8): 141 orders, 16 fills (80 shares at 0.483),
  2 windows paired +$2.35, place 152 ms (p95 668) and cancel 187 ms (p95 786) against the paper's 60 / 50 (6 of the 16 fills happened
  while the cancel was in flight; `pmbot-maker-v2` now simulates 150 / 190), markout 5 s -2.8 c. The "error" the owner got in Telegram was ONE failed
  `get_order` (the SDK reads OPEN orders only): it is now retried up to 3 times a second apart and journalled (`mm_get_order_error`,
  `mm_get_order_giveup`), never an alert. The maker had NOT stopped.
  Telegram report of the maker (report 95 section 10, owner: "добавь какой то отчет по мейкеру в тг, например каждые 30 мин или час"):
  `pmbot/bot/makerreport.py` (`Interval`, `next_boundary`) + `FairMaker.report_loop` / `report_record` write the journal record `mm_report` every
  `[maker] report_every_s` = 1800 s at wall-clock :00 / :30 UTC (0 = off; a report covering < 1/3 of the period after a restart is skipped, its counters
  go on); `notify.maker_report` renders it (result of the closed windows, fills by favourite / underdog, markout 5 / 30 s, position, cancels by reason,
  place / cancel latency median + p95 from `MakerLiveBroker.latency_report`, wallet); Telegram only in live (`alerts.LIVE_ONLY`), the paper twin journals
  it silently. It REPLACES the per-window and hourly settle messages of the maker (`notify.REPORTED_UNITS`, was `QUIET_SETTLES`; `PMBOT_TG_SETTLES=1`
  brings the per-window ones back). `/maker` = the newest `mm_report` and its age (`ops.last_event`). The counters are fed through
  `FairMaker._note`, which swallows a fault: the report must never disturb orders, fills or settlement. `LockBot.extra_loops()` is the hook for it.
  **`reports/96_maker_fast_loss_v3.md` (26 Nov evening, owner: "Давай бумажного мейкера, по деньгам не поднимай пока что ... проанализируй
  почему так быстро в минус ушли ... и как можно уменьшить убыточные сделки")**: the live maker hit its -$5 day stop at ~16:20 UTC (old rule
  14:17-15:16 5 windows +$1.20, v2 15:16-16:20 5 windows -$6.45). Our real fills come from public data (`reports/96_tools/live_fills.py`: our
  wallet = the one whose BUY rows match settles.csv's Up / Down shares in EVERY window; never written anywhere). Causes: 15-16 UTC was the
  day's second most volatile hour (sigma 1.30 vs 0.6-0.8 bp/sqrt s; the window-level tape sim gives v2 -$2.5..-4.4 on the same windows and
  -$13.4 for 15-18 UTC after +$54 before); v2 bids 1.5 c under fair while the fair value moves phi(z) / sqrt(tau0 + 19.5) = 3 c a second at
  window second 100 and 5-6 c at 190-213, and our cancel takes 150-450 ms (edge at the fill ~+1 c, 4 of 16 filled orders paid above the
  model's value, 9 of 16 fills at seconds 190-213, takers of 134-198 shares on the other side); one window = +-$2.5-3 (5 unpaired shares),
  so the -$5 stop is two bad windows. `reports/96_tools/window_sim.py` (per-window sim with the live caps, fills "at" or "thru" our price,
  18-26 Nov, ~2 300 filled windows): `maker.k_time = 1.5` + `maker.vol_ratio` (bid >= 1.5 x the fair value's 1 s move under its reference,
  x max(1, 10-min / 1-h sigma); `FairMaker.spread_floor`, `BlockSigma.sigma_recent`, journal `mm_quote.fl`) beats v2 every day: +10.0 /
  +11.7 / +9.4 c a share vs +6.3 / +5.3 / +2.6 (18-21, 22-25, 26 Nov), $ a filled window +12..+93 %, 30-47 % fewer filled windows, stop
  within 50 windows on 26 Nov 16 % vs 31 %; ending quotes earlier, a pair stop, one fill a side, calm / cooldown pauses do not help. About a
  third of the windows lose under every rule: never promise "no losing trades". Paper: `pmbot-maker-v2` back from PAUSED (`RESUME_ONCE`, now
  with a `data/state/.resumed-<unit>` marker removed when a unit is paused again) and NEW `pmbot-maker-v3` = `config/maker_v3.toml` (v2 +
  k_time 1.5 + vol_ratio; a test keeps every other number equal; START_ONCE). Both write `mm_report` hourly (`report_every_s = 3600`; the
  twin test ignores that field) and the control bot sends ONE message for them a couple of minutes past each hour
  (`notify.format_maker_paper`, `notify.PAPER_MAKERS`, `tg_bot.Watcher.paper_makers`); `/maker` shows live + paper. The live maker stays
  stopped on v2 with its limits (owner: no money changes); back to money only on the owner's word, with v3 if paper confirms it.
  First paper night (report 96 section 7, 26 Nov 19:06 - 27 Nov 06:00): v2 73 windows / 763 shares / +$2.93 (+0.4 c a share), v3 17 / 93
  / -$22.49 (13 of 17 windows lost; edge at the fill +9.6 c but the side's fair value -15.6 c 30 s later, 73 of 93 shares unpaired):
  a wide bid is hit only by a crash that goes on. The window sim on the same windows: v2 +$11..+29, v3 -$3..-8 (the v3 advantage of 18-26
  Nov is not stable) and paper is stricter than the sim (v3 filled 17 windows vs 50). Proposed: switch v3 off, one more day of v2, then
  close the maker direction if v2 stays about zero.
  After 21 h (report 96 section 8, 27 Nov 16:00): v2 143 windows / +$20.99 (+$0.15 a window, sd $2.06, t 0.85, +1.5 c a share),
  v3 29 / -$4.97; v2's day path went -$15.57 .. +$15.90, so with the live limits (-$5 day stop) it would have stopped at 00:50
  (v3 both days): a maker with +-$2 windows needs ~700-800 windows to prove +$0.15 and a ~$20 day stop to live through a day.
  27 Nov ~15:05-15:15 UTC the exchange halted trading (no BTC 5m trades; a 15m order got "trading is disabled": order_failed +
  window_blocked, the bots went on).
  After 38 h (report 96 section 9, 28 Nov 09:00): v2 262 windows / +$51.16 (t 1.57, +1.9 c a share, 6 of 7 six-hour blocks plus),
  v3 85 / +$21.77 (t 1.05; v3 fills only in windows where v2 fills too: there v3 +$21.77 vs v2 +$2.81). Day stop on the same paper
  path: -$5 -> +$22.14, -$15 (the LIVE_CAPS maximum) -> +$12.52, -$20 -> never fired. Proposed: paper to ~420 v2 windows (t ~2),
  then a live v2 retest at 5 shares with a -$15 day stop, judged window by window against the paper twin; owner's word.
  **`reports/98_maker_3days_15m_size_back.md` (30 Nov)**: v2 after 3.5 days 554 windows / +$63.67 (t 1.33, +1.1 c a share; the 292
  windows after 28 Nov 09:00 only +$12.51), v3 210 / +$14.24 (t 0.44): the section-9 criterion failed, NO live maker; v2 paper to
  ~3-4 Dec then close if t < 2, v3 can go (/off). Day stop on that path: -$5 -> -$8.17 (3 of 5 days). v2 lost -$59.22 on the 210
  windows where v3 also filled (sharp sweeps), +$122.89 on the rest; by Binance sigma before second 100 v2 earned in the volatile
  third (+$55.5, t 2.1) and lost in the calm one (in sample; `reports/98_tools/maker_vol.py`). 15m Ступени: report 93's rule fired
  (26 entries at 10 shares, 2 lost: XRP -$9.35, BTC -$4.93 at 5) -> PREPARED in the branch, main on the owner's word:
  `big_shares_p` 0.93 -> 0.99 in `lock15_live.toml` + twins (10 only on the top tier, 5 below; day stop 9 kept); back to 10 on
  every tier after 30 new entries with <= 1 lost. Real money 24-30 Nov +$15.83; early sniper 139 / 0 (review at 200 ~2 Dec).
  **`reports/99_decisions_1dec.md` (1 Dec)**: 15m Ступени third 10-share-rule loss (ETH 1 Dec -$9.25, a FAK filled at 0.78 = far below
  the seen ask, 11.8 shares): 37 entries / 3 lost / -$3.64 -> the 0.99 change of report 98 is still the proposal. Maker paper after 6
  days: v2 750 windows / +$104.74 (t 1.86 by window, 2.02 by 6-h block, every UTC day plus; its money comes from fills after a Binance
  move TOWARD the side, +7.6 c on 1830 shares, while fills after a move against it lose 13.8 c), v3 279 / +$46.74. PREPARED (branch,
  owner's word): a second live test of v2 with `daily_loss_limit` 15 (the LIVE_CAPS maximum; -$5 fired on 3 of 6 paper days), started
  by /restart pmbot-maker-live; stop it if live < 0 c a share by outcome over ~300 windows with a positive twin, or 2 day stops in a
  row. Early sniper 166 / 0 since 24 Nov but 188 / 2 with 19-20 Nov (about zero at 5 shares): size unchanged until after the maker
  test. FIXED a test time bomb: test_rewards::test_candidates_filters failed in main from 1 Dec ("by November 30?" had passed),
  so any deploy would have rolled back; its dates are now relative to today. Test dates must never be fixed calendar days.
  **`reports/100_more_money_maker_test2_latency.md` (1 Dec, owner: "ты точно думаешь что ступени бесперспективны? ... давай увеличим
  деньги в обороте для плюсовых позиций и запустим на мейкера тест до -20$ только перед этим оптимизируй сервер"; REAL MONEY)**:
  15m Ступени KEEP 10 shares on every tier (the prepared cut of report 98 was undone, never in main; new review: >= 4 lost in the next
  40 entries -> propose 0.99). Sniper 5m (`lock_99_live` + twins) 15 shares, $15 / $15 / day stop 14 (one loss); early sniper 15m
  (`lock15_early_live` + twin) 10 shares, $10 / $20 open (two windows) / day stop 3 (first loss ends the day). Live maker test 2:
  `daily_loss_limit` 20 (`LIVE_CAPS` 15 -> 20), the rest as test 1, started ONCE by `install_units.sh` `START_ONCE` entry
  `pmbot-maker-live@test2` (an "unit@tag" entry starts a unit once more with its own marker `.started-unit@tag`). Latency: the
  order's ~150 ms is mostly the exchange (ping 25-30 ms); done: every bot socket `compression=None`, `feeds.BookTickerGate` skips
  Binance bookTicker updates with unchanged best prices without json.loads (93 % of ~424 a second; one parsed every 100 ms per
  symbol, so history and sigma are unchanged; a skipped one still marks the feed alive), paper maker v3 PAUSED, the live maker pings
  its order connection every `live.ping_every_s` 15 s ("связь" in the Telegram report). Worst day if every stop hits ~-$65.
  **`reports/101_competitors_nex_plan.md` (1 Dec, owner: "подумай как работают конкуренты и как нам их обогнать, сделаю всё для этого";
  main = 928b9a7 was deployed on the owner's "Заливай в мейн" after a full check)**: fresh record of 608 wallets (`reports/101_tools`):
  bid-side makers (class A, 19 wallets) +$218k / $16.1M volume = +1.36 % in 7 days (top ones 2.4 %; rebates 2.8 % of profit; the top 8 make
  ~$100k a week, 86 % of days plus), takers B +1.41 % after $97k of fees; our paper v2 +2.4 % of notional = at their level but ~140x
  less volume and ~10x fewer fills per window, 14x per day (they quote the WHOLE window, both sides in 75 % of windows vs our 52 %, 93 % BTC, median clip $3.8).
  Realized per share of their maker fills (outcomes): BTC 5m +1.2 c, BTC 15m +5.0 c (9 of 9 wallets plus), centre prices 0.4-0.6 lose,
  0.2-0.4 and >= 0.9 earn; first-minute edge NOT robust (9 plus, 8 minus). Window sim (ranking only; absolute 3-4x paper): v2 with
  seconds 30-260 + underdog bid 5 c under (instead of 10) = +43..57 % windows' profit, stop chance 13 % -> 2 %; BTC 15m v2 300-870 +2.9 c.
  NEXT paper candidates (not built; the server has no CPU for them): v4 = v2 with those two changes, v2 on BTC 15m (relax the
  `duration == 300` check of `_check_maker`), batch order posting (docs: up to 15 orders a request). **NEX** (docs, 1 Dec): Polymarket's new
  exchange in Rust, drop-in CLOB API, "200x faster place-order", release aimed BEFORE THE END OF 2026, sandbox on Polygon Amoy by request
  (form), best latency via AWS PrivateLink in eu-west-2 az euw2-az1; our order today ~150 ms, cancel ~190 ms, ping 25-30 ms, i.e. ~120 ms
  is the old engine: after NEX network + our own loop (lags up to 0.5-2.9 s on the shared 2 vCPU) decide. Owner's to-dos: NEX form +
  ask whether a London client is allowed for a Ukraine account (UK is close-only; `live.API_OK_COUNTRIES` stays {IE} until the exchange
  says yes in writing; never route around a restriction), a dedicated-core server in Ireland + curl timing from both, capital by gates.
  15m Ступени, 26 Nov 18:59 UTC: the first 10-share loss (-$9.33): XRP 18:45-19:00, Up 10 @ 0.93 at the 3rd second of the closing
  minute (model p >= 0.95) after a ~17 bp rally in ~70 s (the market Up 0.07 -> 0.95), faded 7 bp in the next 15 s: a spike-and-fade the
  10 s shock pause cannot see. XRP is the rule's weak coin (live, all time with it): 22 entries / 3 lost / -$9.86 vs BTC 66 / 2 / +$11.89,
  ETH 30 / 1 / -$0.11, SOL 13 / 0 / +$2.69 (equal rates would give >= 3 XRP losses ~8 % of the time). Owner: keep XRP for now ("Пока
  оставь хрп, может случайность, посмотрим еще"). Proposed check: another XRP loss within its next ~15 entries -> propose removing XRP
  (`lock15_live.toml` + twins `assets`); else review at 40 XRP entries. **`reports/97_15m_spike_fade_filter.md`**: "spike and fade" filters
  REJECTED. Replay of the production `decide_state` on 15m tapes + Binance 1 s (`reports/97_tools/swing15.py`, Chainlink not available, Gamma
  outcomes, fills = tape asks within 1-2 s): "our side was losing 120 s before" removed 6 of 7 losses on 17-26 Nov (170 entries) but on
  1-16 Nov (289 entries, out of sample) those entries made +$20.84 at 10 shares and 10 of 16 losses stayed; every lookback 30-240 s and
  the swing / crossing variants flip sign between the periods. XRP 59 / 3 / +$11.32 in the replay, SOL worst (35 / 3 / -$8.24): the weak
  coin moves around. The rule over 19 days: 459 entries, 5.0 % lost vs 7.2 % break-even, +1.8 c a share.
  Server load (report 95 section 9, 26 Nov, owner: "Если сервер перегружен то давай его разгрузим ... остановить пока что бумагу ... а если все
  ок то просто куплю более мощный сервер"): `install_units.sh` `PAUSED` = the paper units `pmbot-lock-15-early`, `pmbot-lock-99-sigma`,
  `pmbot-maker-v2` (stopped and disabled on deploy; paper only, a test checks it; to bring one back take it out of PAUSED and list it in
  `RESUME_ONCE` for ONE deploy, START_ONCE will not start it again), the hourly report and the nightly review run in the scheduler's idle
  class, the hourly load report lists 12 processes. The 15:02 report: load 2.08 on 2 cores, busy 60 %, steal 22 %; the maker's loop lagged
  > 100 ms 8 times in 44 min (max 470 ms), so the median place / cancel 152 / 187 ms is the exchange and the network, the p95 668 / 786 ms
  partly ours. Decide on a bigger server from the next reports (maker place / cancel median and p95, loop lag, steal): the median stays ->
  the exchange is the limit, a bigger server only helps the tails; the tails stay -> dedicated cores. A new server must stay in IRELAND
  (`live.API_OK_COUNTRIES = {"IE"}`; docs "Geographic Restrictions": the exchange's primary servers are in eu-west-2 (London), the closest
  non-restricted region is eu-west-1 (Ireland), the UK and Germany are close-only on the frontend AND the API; direct co-location in
  eu-west-2 exists for traders on their own account and makers by a KYC/KYB form), e.g. AWS eu-west-1.
  **`reports/102_maker_since_launch.md` (1 Dec evening, owner: "Что там мейкер на реальных деньгах? Сделай отчет чисто от начала запуска
  реальных денег в тг а то не сильно понятно по цифрам"; PREPARED in the branch, main only on the owner's word)**: live maker by launch at 19:00 UTC:
  test 1 (26 Nov, old rule then v2) 10 windows 5 / 5 / -$5.25 (-2.9 c a share), test 2 (1 Dec 17:38, v2) 6 windows 3 / 3 / +$2.27 (+3.3 c), all 16
  windows -$2.98; paper twin v2 over test 2: 7 windows +$2.55; 6 of ~300 windows: too early, a window is -$3..+$2.5. Latency regression
  (place 335 / p95 1522 ms, cancel 401 / 2061 vs 152 / 668 and 187 / 786 on 26 Nov, which was US Thanksgiving: exchange load is a candidate; loop lag
  746 ms; 10 of 15 fills while a cancel was in flight): cause open. Built: `pmbot/makerstats.py` (reads the live maker's journals in the control
  bot, never in the live process: launches by the `.started-<unit>[@tag]` markers, money by launch and by UTC day, orders / fills / pairs, exact
  place / cancel percentiles, the paper twin on the same windows, windows left to the ~300 of the verdict; a big journal is entered by a binary
  search on the line time), `notify.format_maker_since`, `/makerall` (viewers too) and the same message after every digest (06 / 12 / 18 UTC) while the
  maker runs or traded in the last day (`Watcher.maker_total`); the 30-minute report ends with "/makerall". Timing: the live broker hands the
  SDK a record-only logger (`maker_live.HttpTimes`, `sdk_logger`, no propagation, nothing written) and keeps the HTTP time of `POST /order`,
  `DELETE /orders`, `GET /midpoint` as `http_place` / `http_cancel` / `http_ping` next to place / cancel / ping (`latency_report`, `mm_report.lat`,
  Telegram "из них сам запрос к бирже", `report_journal.py` "ping ms" / "HTTP of the SDK"): place minus http_place = our code, http_place minus
  ping = the exchange. The hourly server report README has the same text as a section (`server_report.maker_since`). Limits, rules and orders are untouched.
  **`reports/103_maker_scale_v4.md` (1 Dec night, owner: "давай зальем со следующими правками. Посмотри еще раз на нашего мейкера ...
  посмотри еще раз те кошельки которые зарабатывают на этом и как они это делают"; main on that word, PAPER only, live rule and money
  unchanged)**: live test 2 to 21:00 = 20 windows -$2.70 vs paper twin -$2.99 (22); on 17 common windows live -$5.45 / paper -$9.28 with
  MORE live shares (225 vs 129): live execution is not worse than paper. Maker tape with maker rows (`reports/103_tools/maker_tape.py`,
  `makers_how.py`; 180 BTC 5m windows 30 Nov - 1 Dec, 8.7 M maker shares): the 10 biggest makers +0.61 c a share, edge +0.97 c vs our
  model, toxic ratio 0.86 (fills right after a Binance move against them vs the market's 27 %), quote 120-180 of 180 windows, both
  sides 96-100 %, 40-90 fills a window, clips 10-55 shares, 22-47 % of fills in the first minute; some sell split pairs, some only bid;
  the most profitable (+2..3 c) buy ~55 shares below the touch. Ours: toxic ratio 0.57, edge +2.4 c, but 1-2 fills a window. The
  limit is `max_side_shares` 10 (2 bids a side, then the side is silent). Tape sim 10 days (18 Nov - 1 Dec, `sim_variants.py`, grid in
  the report): v4 = second 30-230, underdog 5 c, 50 a side, 5 unpaired = $2 816 / $2 119 vs v2 $912 / $811 (at / thru), every day
  plus, worst intraday drawdown -$33 / -$47 vs -$21 / -$26; sim / paper ~4-5x -> v4 paper expected ~$50-70 a day at 5 shares.
  BTC 15m on fresh days is weak (+0.4..+1.2 c sim, big makers +0.6 c): report 101's "15m strongest" did not hold, not built.
  Built: PAPER unit `pmbot-maker-v4` = `config/maker_v4.toml` (v2 + rel_lo 30, dog_spread 0.05, max_side_shares 50; tests/test_maker_v4.py
  keeps the rest equal to v2; START_ONCE; `notify.PAPER_MAKERS`), `report_journal.maker_report` splits live fills "while our cancel was on
  its way" (`order_cancelled.not_canceled`) from the others. Gates: live on v4 (`LIVE_CAPS.max_side_shares` 15 -> 50, owner's word) after
  ~1 day with v4 >= 2x v2's money and intraday drawdown <= 2x; server move (AWS eu-west-1, dedicated cores) if late-cancel fills cost
  > ~$5 a day, our code + network >= 100 ms of an order (HTTP time vs place) or loop pauses > 0.5 s more than hourly; size 5 -> 10 -> 20
  after 200+ live v4 windows (pairs tie ~$110 of capital at 5 shares, ~$220 at 10, ~$450 at 20 until redemption).
  **`reports/104_makers_bad_night_v5.md` (2 Dec, owner: "как дела за этот период у тех кто на этом зарабатывает", then "Давай так и сделаем
  и глянем что будет на бумаге, копируй ихнюю стратегию"; main on that word)**: over our bad stretch (1 Dec 17:00 - 2 Dec 07:00 UTC) the 27
  profitable makers earned +$28.9k = +1.95 % of $1.48M volume, 23 of 27 plus (exchange `user-pnl`, interval 1w, fidelity 1h; the day
  before +2.22 %), while live lost -$16.48 (84 windows), paper v2 -$21.65 (81), v4 -$7.68 (71): the RULE lost, not the market. Same 228
  BTC 5m windows (maker rows): ours -1.6 c a share vs theirs +1.0 c at the SAME edge vs our model (+0.5 c); 33 % of our shares right
  after a Binance move against the side vs 22 %; their calm fills +2.0 c, ours -0.9 c; 44 % of ours bought at 0.40-0.60 (-6.5 c) vs
  20 % (~0); 0 % at 0.80-0.90 vs 8 % (+5 c); favourite 73 % vs 48 %. Live maker stopped by a3c9832 (RETIRED + STOP_LIVE; live tests
  -$20.98 by closed windows at 07:00) and BACK the same morning on the owner's word ("Живой мейкер на реальных деньгах пусть работает"):
  not retired, START_ONCE `pmbot-maker-live@test3`, same v2 rule and limits (day stop -$20). PAPER `pmbot-maker-v5` = `config/maker_v5.toml` = v4 + `maker.skip_lo/skip_hi` 0.40 / 0.60
  (no bid while the side's reference is in the centre; `bid_target` -> "centre", a "limits" cancel) + `p_hi` 0.90 + `maker.gate_hold_s` 3
  (`FairMaker.gate_blocks` keeps a gated side silent, `_gate_until`); tests/test_maker_v5.py. Tape sim (window_sim got skip_lo / skip_hi /
  gate_hold) said v2 +$23-34 on the bad stretch while paper lost: its absolute numbers are not trusted there, v5 follows the real fills.
  Also: one failed heartbeat is not an alert (`alerts.quiet_glitch`: heartbeat_error from n = 2, its api_error twin never, `heartbeat_ok`
  all-clear after an alarm; alert headers use the short bot name); the run report splits maker fills by price band. Money on a maker again
  only on the owner's word, after a paper rule is >= 2 days plus, beats v2 on the same hours and shows no centre losses.
  **`reports/105_competitor_makers_vs_our_paper.md` (2 Dec, owner: "глянь что там конкуренты на мейкере, как у них дела и сравни их с нашей
  бумагой, может выйдет что то улучшить"; analysis + a PAPER unit, live unchanged)**: the 27 profitable makers (exchange `user-pnl`): 7 of 7
  days plus (+0.56 .. +2.33 % of volume; 1 Dec +2.33 %, 2 Dec to 11:00 +0.73 %), 1 Dec 12:00 - 2 Dec 11:00 +$41.3k / $2.78M = +1.48 %, 18 of
  23 hours plus. Ours over 1 Dec 17:00 - 2 Dec 11:01 (they +1.37 %): live -$19.06 (109 windows), paper v2 -$11.99, v4 -$12.59, v5 -$3.00 (16
  windows); hourly correlation with them -0.34 (v2, 23 h, noise); the hour's Binance sigma explains neither (+0.28 / +0.11). Their buys
  (24 h tape, 170 wallets >= 15 000 shares): 0.6-0.8 +3.6 c, 0.8-0.9 +5.4 c, cheap < 0.4 -0.3 .. -0.8 c, centre -1.1 c (+2.9 for the best
  ten); the best ten trade ~160 000 shares a day, our live wallet 1 304 (125x less). 14 days all wallets (`105_tools/band_days.py`): favourite
  0.6-0.9 +2.05 c (10 of 14 days plus), cheap -1.03 c, difference +2.9 c, t 1.7; by 6-hour block the two are mirror images (+10.7 / -4.7 vs
  -4.5 / +3.8): a favourite-only rule is a bet on trend continuation. Ours 08:05-11:00: cheap fills (v2 + v4 + v5, one overlapping
  sample) -10.9 c on 192 shares; live centre -9.3 c, paper centre +1..+4 c; 43 of 67 live fills came while our cancel was in flight (23
  fills bought above the model's value); no case for a server move. PAPER `pmbot-maker-v6` = `config/maker_v6.toml` (v5 + no underdog bid
  [`dog_spread` 0.5], favourite 1 c under, `max_unpaired` 15, `max_open_usd` 45; tests/test_maker_v6.py keeps the rest equal to v5; START_ONCE);
  `pmbot-maker-v4` PAUSED (failed its gate: -$12.59 vs v2 -$8.59, no better drawdown). Sim 11 days: v6 +5.0 c a share, $1 515 / $1 204 vs v5
  +3.5 c, $1 304 / $974, worst day drawdown -$64 / -$75 vs -$26 / -$38 (the sim runs 4-5x above paper). Not built: a pair lock on the held
  favourite. Gate for money on v6 (owner's word only): >= 150 windows over >= 2 UTC days, >= +1.5 c a share by outcome, more money than v2
  and v5 on the same hours, no paper day stop. Tools: `reports/105_tools` (`band_days.py`, `makers_vs_us.py`, `ab_speed.py`), `103_tools/makers_ranked.py`.
  Section 8 (owner: "а мы можем просто повторить рабочую стратегию конкурентов и запариться с сервером что бы уменьшить время по максимуму, разве это
  не сработает?" - "Давай"): the clearest measured gap to the big makers is toxicity, not price alone: fills right after a Binance move against
  the side 35 % of ours (1.46 x the market's 23.8 %) vs 20 % for the 10 biggest (0.85); 30 s markout -1.91 c vs -0.16 c; live 43 of 67 fills came
  while a cancel was in flight (30 s markout -3.95 c vs +0.42 c for the rest). Speed budget (distance estimates, not measured): order ~175 ms of
  which ~145 ms is the exchange, same for everyone; a London server would win ~35 ms, AWS Ireland ~10 ms; London needs the exchange's written
  word. PAPER `pmbot-maker-v2f` = `config/maker_v2f.toml` = v2 to the last number with `paper_place_ms` 40 / `paper_cancel_ms` 40 (v2 and live
  150 / 190): the CEILING of what the order path's speed is worth for the live rule; it does not change the Binance feed delay, and the paper
  broker re-bids after the cancel is confirmed (340 ms vs 80 ms), so it also sits in the book longer: read it in c a share, markout 30 s and
  paired by window (`105_tools/ab_speed.py SETTLES.csv pmbot-maker-v2f pmbot-maker-v2`). tests/test_maker_v2f.py keeps everything else equal to
  v2; START_ONCE; not in `notify.TWINS` (the live twin stays v2). Verdict after ~3 days / >= 150 windows: >= +1 c a share and t >= 2 and a 30 s
  markout >= 1 c better = speed pays (AWS eu-west-1 dedicated cores measured with curl, NEX sandbox form, London only on the exchange's written
  word, all on the owner's word); < 0.5 c or t < 1 = the rule is the problem, no server spending.
  Section 9 (2 Dec 13:10, owner: "там в2 достиг дневного убытка и выключился"): that was the LIVE maker: today -$22.09 / 86 windows, kill switch
  at -$20 (all-time -$37.11), it stays off until the owner's /restart pmbot-maker-live (a deploy does not wake it). Two of its 128 windows had 15
  shares on a side under a 10-share cap (1 Dec 23:30 Down 5+5+5 -$5.05; 2 Dec 12:20 Down 5+5+5 -$7.15, paper v2 +$1.30 there; paper 1 of 874): a
  cancel that finds its order already matched leaves the position stale for 1-3 s (get_order cannot read a matched order, the user stream is
  late) and the next pass bids again on it; the extra orders cost -$2.75 and -$2.45, without the first one the day would have been -$19.34 (no
  stop). PREPARED in the branch (live code: main only on the owner's word): `fairmaker.LATE_HOLD_MS` = 6000 (a side stays silent after a late
  cancel until its shares grow or 6 s; journal `mm_late_hold`, cancel reason `late_fill`, live only), run report line "fill known after" (lag of
  `mm_fill.lag_ms`), `reports/96_tools/live_fills.py` takes the best-matching wallet (the lock bots share it). Unverified: the real stream lag.
  **`reports/106_paper_vs_live_gap.md` (2 Dec 13:40, owner: "постоянно выходит что на бумаге нормальная стратегия а когда переводим на реальные
  деньги то сразу минуса")**: analysis + a PROPOSED go-live checklist (not adopted until the owner says so). Pairs on the same windows: maker v2 live
  -$37.11 / 128 windows (-2.3 c) vs paper +$99.72 / 873 (+1.1 c) vs tape sim +4.5..+7.7 c; on 101 common windows live -$45.03 vs paper -$26.43
  (test 2 about equal, test 3 -$19.88 vs +$1.42 on 25); interceptor live -$26.4 vs paper +$560 (fills 20 % vs 49 %); L3 5m replay +$46.7 -> twin
  +$1.82 -> live -$15.96; early sniper 15m paper = live on common windows (-$25.26 vs -$25.04: variance, not a paper lie). Causes: fills by
  better-informed / faster traders (adverse selection), latency tails and stream lag, exchange-only bugs (the cap leak), rare big losses on small
  samples, picking the best of several paper variants. Only rules that buy an already decided outcome (Sniper +$13.09 / 59 of 59 since 18 Nov, 15m
  Ступени +$13.93 / 108 of 111) held up live. Proposal: frozen rule + >= 300 windows (>= 100 entries) at t >= 2.5 after the freeze, a "honest paper"
  (latency tails, delayed fill accounting, fills only through our price, live fill ratio) also positive, a first live stage that is a MEASUREMENT
  (minimum size, a loss budget fixed in advance, live >= 60 % of paper per share after 40 windows or stop), size only after >= 100 live entries.
  **Owner 2 Dec 19:00: "Мейкера на живые деньги не запускай и завтра тоже"**: do NOT start or propose /restart for `pmbot-maker-live` on 2-3 Dec.
  Report 105 section 10: paper makers 12:30-19:00 UTC v2 +$28.88 / v2f +$23.09 / v5 +$33.63 / v6 +$40.43 (+6..+7 c a share, v6 drawdown -$14.50; v2f - v2
  on 39 common windows +$0.62, t 0.11) while the maker field earned -1.1..+1.7 c in those hours (paper too kind, see report 106). FOUND: the live maker
  process stayed alive after its day stop (the 12:28 deploy restarted it while it was stopping: killed_day = today, `can_enter` says "killed", `_stop` is
  not set) and would have un-killed itself at 00:00 UTC. PREPARED in the branch (live code, main only on the owner's word): `LockBot.killed_for_good()` +
  a stop at the start of `run()` for any bot with `resume_next_day = false` started on the day of its kill (journal `kill_restart`); until it is in
  main the owner stops the unit by hand (/off pmbot-maker-live) or by RETIRED + STOP_LIVE in `deploy/install_units.sh`. Rule for deploys: an update restarts
  every ACTIVE unit, also one that is stopping after a day stop - check the live units' state before a push.
- **`reports/107_more_windows.md` (2 Dec evening, owner: "как можно увеличить количество окон за день на всех стратегиях ... конкурент зарабатывает больше
  нас на одной стратегии"; analysis + `reports/107_tools`, no code, no config, nothing changed)**: our three live "decided outcome" units already take ~37
  windows a day (early 15m ~24, Ступени 15m ~8, Sniper 5m ~4.4) = the competitor's ~30; he earns more on SIZE (100-130 shares at ~+0.4 c a share, one loss ~$99),
  not on windows. Real money at 20:00 UTC: Sniper +$15.15 (20 d), Ступени +$29.82 (22 d), early 15m -$16.67 (11 d; 189 entries / 0 lost since 24 Nov) = ~$1.3 a day;
  size is capped by the 5 % rule at the $346 wallet (~17 shares at 0.99). Markets with the same Chainlink 60 s TWAP rule exist beyond 5m / 15m: 1h, 4h (start
  01 / 05 / ... UTC), 1d (start 17:00 UTC), on 7 coins (btc eth sol xrp bnb doge hype; zec too on 5m / 15m / 4h), fee `fd.r` 0.01 on 1h. Replay on public
  trades (9 Nov - 1 Dec; Binance z >= 3.5 on 1h / 4h / 1d; a Binance z 3.25 matched the live early 15m rate, Chainlink z 4): NEW windows with a clean sample:
  1h 7 coins 150 entries (10 a day) 0 lost +0.96 c at ask .985-.99 (9-16 Nov, 4 coins: 110 / 1 lost / +0.05 c), 4h 98 (6.5 a day) 0 lost but 65 % of them
  further than 900 s from the end, 1d 48 (3.2 a day) 0 lost (79 % beyond 900 s; the early-zone validation caps x at 900 s, `-600 <= rel_lo`), 15m alts BNB / HYPE /
  DOGE 71 (4.7 a day) 0 lost: ~24 a day, ~+$3 a day at 10 shares if every window were taken (half realistic). A wider 15m zone (x 600, ask from .90) has NO
  edge on its new windows (68 entries at >= .985: 1 lost, -0.52 c). 5m replay 9-16 Nov z >= 4.5: 204 / 1 lost, but the paper 5m early units lost 4 of 167 -> not
  proposed. Caveats: the tape shows what others bought, Binance stands in for Chainlink, 0-1 losses per sample (break-even ~1 %), the old paper
  `pmbot-hourly-last` (other rule) lost 2 of 12. Next, on the owner's word only: paper units for 1h (then 4h / 1d after the zone fix; 15m alts as a config
  on `lock15_early.toml`, NOT the old `lock15_alt.toml`); CPU is needed (the idle live maker burns ~11 %). Tools: `reports/107_tools` (`fetch_tape.py` windows +
  trades for 5m / 15m / 1h / 4h / 1d, atomic saves; `bn_fetch.py`, `early_rows.py`, `early_grid.py`, `summary.py`).
- **`reports/108_hourly_early_paper.md` (2 Dec night, owner: "Давай, делай бумажный юнит на часовые"; PAPER, built in the branch, main only on the
  owner's word)**: unit `pmbot-lock-1h-early` = `config/lock_1h_early.toml` (the rule of the 15m early sniper on the hourly Up/Down markets
  `<coin>-updown-1h-<UTC hour>`, 7 coins BTC ETH SOL XRP BNB DOGE HYPE, `lock.duration = 3600`, decisions 900-62 s before the end = `rel_lo -600` .. `rel_hi 238`,
  z 4 / 3.5, asks 0.985-0.99 only, 10 shares, one entry per window, up to 7 windows / $70 open, day stop $100 on paper, `strike_tol_bp` 5). `lock.DURATIONS[3600]`,
  `lock.LIVE_DURATIONS = (300, 900)`: the loader REFUSES live mode for hourly windows (go-live only on the owner's word, after the report-106 gates: rule frozen, >= 100 paper
  entries at <= ~1.1 % lost, an "honest" paper, a first live stage that is a measurement). Replay (report 107, public trades 17 Nov - 1 Dec): ~150 entries (10 a day) / 0 lost /
  +1 c a share, 0 of 150 = [0, 2.4 %]; books are thin (median 27 shares in 5 s). FIXED for this unit only: `strike_check_loop` set a mismatching strike to None and `strike()`
  recomputed it from the same prints, so the window was traded anyway -> `lock.strike_block` (off by default, on only in `lock_1h_early.toml`, a test keeps it out of every other
  config) + `LockBot.strike_bad`. The live 5m / 15m units run the same check since 1 Dec (Gamma shows `priceToBeat` in part of their windows while they run, on hourly
  markets in all: 1076 live checks, 0 mismatches at 0.3 bp) but only journal it, as before; blocking there is the owner's decision (report 108 section 1, correction).
  Journal `strike_check` (our strike vs the published one, bp) is the by-product measurement. `START_ONCE` starts the unit once on its first deploy
  (~10-15 % of a core, ~100 MB: the server has 2 vCPU, 747 MB free, swap 256 MB used; unload `pmbot-maker-v5` / `pmbot-maker-v2f` first if load > ~1.9); a restart in the middle of an
  hour skips that hour (the strike comes from the bot's own Chainlink prints; idea: the published `priceToBeat` as a fallback). The legacy RTDS socket answers 400 "moved to PolyBolt":
  the whole fleet reads Chainlink through PolyBolt only (CLOB credentials). Not built: 4h / 1d (need `-600 <= rel_lo` lifted and the 01 / 05 UTC and 17:00 UTC window offsets in
  `window_start`), 15m alts as a config on `lock15_early.toml`.
- **`reports/109_more_entries_coins_limits_plan.md` (3 Dec, owner: "Мейкер пока что не трогаем ... увеличиваем количество входов и монет ... тестируем и
  добавляем новые модели заработка ... поднимаем лимиты для стратегий ... напиши план действий что бы увеличить прибыль в день до максимума ... если нужен
  мощнее сервер тоже перейдем"; built in the branch, main only on the owner's word; the maker is NOT touched)**.
  - Status: the three live decided-outcome bots made +$32.73 since 24 Nov (~$3.5 a day, wallet $351.92):
    - Sniper 48 / 0;
    - 15m Ступени 74 / 3;
    - early 15m 212 / 0.
  - REAL MONEY (separate commit, "поднимаем лимиты"), `lock15_early_live.toml` + twin `lock15_early.toml`:
    - shares 15, $15 an entry, `max_open_entries` 3, $45 open;
    - day stop 3 kept: the FIRST loss (~-$14.9 = 4.2 % of the wallet) ends the day; three losses at once ~-$44.6;
    - evidence: the reports/92 rule "<= 1 lost in 160 -> grow with the wallet"; 2 windows had blocked 4 signals in 14.6 h;
    - back to 10 / 2 at the first loss in the next 100 entries.
    - The hourly paper unit stays at 10 shares; its test no longer ties its size to the 15m one.
    - The Sniper (15 shares, mostly FAK misses: 5 of 131 orders filled in 24 h) and Ступени (in the report-100 review) are NOT raised.
  - PAPER unit `pmbot-above` = `config/above.toml` ("Дневной порог", `pmbot/bot/above.py` `AboveBot(LockBot)`, `lock.zone = "above"`, `lock.duration = 86400`):
    - Markets: daily "<coin> above K on <date>" (slug `{bitcoin|ethereum|solana|xrp}-above-on-{month}-{day}-{year}`, ~11 strikes, fee rate 0.01, tick 0.001, min 5 shares).
    - Resolution: Yes iff the close of the Binance 1 m candle that closes at `endDate` (12:00 ET = 17:00 UTC in winter) is STRICTLY above K.
      616 of 616 BTC / ETH markets of 5 Nov - 2 Dec matched.
    - Rule: z = ln(S / K) / (sigma sqrt(tau)) >= 3 in the last 2 h (rel -6900 .. 290 from end - 300), ask 0.95-0.99 (FAK at 0.99), up to 5 entries per strike
      60 s apart (`fair_gap_s`).
    - Sigma = max(60 s returns over `slow_sigma_h` 6 h from 1 m klines, the 1 s HourSigma).
    - Settles by the Binance candle, then Gamma. The paper taker takes our own earlier fills out of an unchanged ask level.
    - The loader allows zone "above" only on paper with duration 86400, and no other zone may use 86400.
    - Replay (`reports/109_tools`, public buys over 28 days, "we are first" = an upper bound):
      - 161 entries / 77 strike-days / 0 lost / +1.49 c a share;
      - 2-3 h before the end the same rule lost 3 of 69 strike-days (-1.85 c a share), hence the 2 h zone.
    - Risks: 0 of 77 cannot tell 0 % from ~4 %; all of a day's entries are open until 17:00 UTC and lose together;
      US 10:00 ET data falls at the zone start.
    - To money: after >= 30 paper strike-days with 0-1 lost, a DAILY open limit of ~$30-40.
  - PAPER unit `pmbot-lock-15-early-alt` = `config/lock15_early_alt.toml`:
    - the twin's `[lock]` on BNB / DOGE / HYPE (a test keeps all else equal);
    - replay 71 / 0 (report 107);
    - to money after >= 100 entries with <= 1 lost (needs a `lock.PAPER_ASSETS` change).
  - Both new units: `START_ONCE`, `CPUWeight` 20.
  - Plan by stages (estimates at today's loss rates; never promise no losses):
    - now ~$3.5 a day, ~$4-5 with the new limits;
    - ~$6-8 with hourly / alts / above on money after paper;
    - ~$12-20 at a ~$1000 wallet (sizes by the 5 % rule, each step after >= 300 entries);
    - the family's ceiling ~$20-30 at $2-3k (the competitor: ~$12.5 a day at 100-130 shares).
  - Server: overloaded (load 3.87 on 2 vCPU, steal 19 %, live loops late up to 1-2.3 s).
    - Advice: upgrade the is*hosting VPS IN PLACE to 4 vCPU / 8 GB (Dublin, same IP), then bring back the paused paper.
    - AWS eu-west-1 c7i.xlarge is ~$140 a month on demand, more than today's profit.
  - No deposit now: ~$250-300 in ~2 weeks for 25-30 shares on the early 15m.
- **`reports/110_why_makers_earn_and_we_lose.md` (3 Dec, owner: "на бумаге мы тоже зарабатываем, но ... когда выходим в лайф только теряем ... чего нам не
  хватает? ... сделай все что в твоих силах"; analysis + the HONEST paper broker + two PAPER units; no real-money rule or limit changed, the live maker
  stays off)**. What the live maker's 7 667 orders show (`reports/110_tools`): half of them rested < 0.4 s (86 % of the cancels are requotes), 90 % stood
  >= 4 c under the best bid; 45-47 % of the shares were bought within 1 s of an order's answer and those are the whole loss (-4.1 c a share by the fair
  value 30 s later; orders that rested >= 1 s: -0.3 c). The exchange answers slowest when a quote must be pulled: cancel 195 ms (median) after a calm
  2 s, 435 ms after a Binance move of 0.6-1.2 bp, 743 ms after >= 2.5 bp (p75 about double), while a taker order is held **250 ms** (docs
  `/concepts/order-lifecycle` "taker delay", `clob-markets/<condition>` `itode: true` on BTC 5m / 15m; the 150 ms in older reports and docstrings is
  out of date). Not our server: the bot's loop lag is 14 ms (median of the 30 s maxima) also around the slow requests, ping 28 ms; the box IS full
  (8 processes on 2 vCPU, load 3, steal 13-16 %) but that hurts paper, not live. Binance futures lead spot by ~0.3 s around those fills; a futures gate
  (0.3 bp / 1 s) would stop 46 % of the instant fills, not the loss. Paper vs live on the same 101 windows: live -2.6 c a share, paper v2 -0.2 c; the
  fills only live has -2.3 c, the fills only paper has +1.6 c (paper's whole profit). Public tape (141 windows, makers in MATCH order: the first row
  of a transaction is the taker, the rest are the makers in reverse match order, no second `taker_only=true` pass needed; **the tape's timestamp is
  the on-chain time, 2-3 s after the match (0-7 s)**: "Binance in the 2 s before the fill" numbers of reports 103-105 measured the seconds AFTER it):
  the average maker fill is worth +0.23 c a share, the 10 biggest makers +0.47 c, ranks 11-50 +0.50 c, the other ~1 600 wallets -0.10 c, ours -4.70 c;
  fills at the touch from taker orders <= 100 shares lose (-0.2..-0.6 c), fills 2 / 3-4 / 5+ c deep earn +2.3 / +4.3 / +6.6 c (~2 200 shares a window
  for ~1 000 wallets). The winners earn by volume and by staying in the book, not by a bigger edge a share.
  **`HonestPaperBroker`** (`pmbot/bot/paper.py`, `execution.paper_honest = true`, FairMaker only; the plain `PaperBroker` and every live path are
  unchanged; `FairMaker.timed` = live or honest: the urgent guard and the late-cancel hold run for both): answer times drawn from the live tables by
  the Binance move of the last 2 s, `place` / `cancel` really take that long, the queue ahead never exceeds the size displayed at our price and a
  print at our price that empties the level fills us, a fill reaches the bot 0.5-1.9 s late (at once with the answer of a cancel that came too late),
  a post-only bid that meets the ask is refused (300 ms pause). PAPER units `pmbot-maker-v2h` = `config/maker_v2h.toml` (v2 to the last number: the
  CHECK of the honest broker, expected -1.5..-2.5 c a share like the live tests) and `pmbot-maker-v3h` = `config/maker_v3h.toml` (v3 to the last number:
  the candidate), `START_ONCE`, in `notify.PAPER_MAKERS`, ~13 % of a core each, nothing paused for them; `tests/test_paper_honest.py`.
  Verdicts (pre-registered, report section 7): v2h after ~300 windows with fills must lie between -1 and -4 c a share by the 30 s value with about half
  of its shares bought within a second of an order's answer (above zero = the honest broker is still too kind, below -4 c = too harsh: fix the broker and
  trust no paper maker until then); v3h >= 300 windows with fills, >= +1 c a share with t >= 2.5 and positive by
  outcome -> a real-money probe at the exchange minimum with a total loss budget, ONLY on the owner's word; below zero = closed. **Every new maker
  rule goes on the honest broker first; do not propose real money from v5 / v6 / v2f on the plain broker.** Read them with
  `reports/110_tools/paper_mo.py` (30 s value minus price, per bot). Next rule if v3h is near zero or better: a resting ladder of several deep bids a
  side placed early and moved rarely, with a futures trigger (needs more than one bid a side in FairMaker). No server move for speed before NEX and
  the answer whether the taker delay stays.
  **`reports/111_maker_chances_and_plan.md` (3 Dec, owner: "заливай все на сервер ... распиши все есть ли у нас шансы ... детально напиши все что делать")**:
  the owner's word for the deploy of report 110's paper units; the chances as estimates (a small steady maker plus about 1 in 3-4, "like the big makers"
  about 1 in 10-20 and only with capital and sub-second cancels) and the step plan: wait ~300 windows of v2h / v3h; the NEX form and the question
  whether the 250 ms taker delay stays (owner); unload the server (pause plain-paper v2f / v5 / v6 after 5 Dec, keep v2 as the pair of v2h: the brother
  decides) or a 4-core plan; next builds on the honest broker only: v7 resting ladder (several bids a side), Binance futures trigger, the wide rule on
  15m, batch place / cancel-by-market; a zero-risk latency probe with far-away bids and the gates to real money ($20 total loss budget, live >= 60 % of
  the honest twin a share, size steps 5 -> 10 -> 20 -> 50 after >= 200 live windows each) ONLY on the owner's word; when to close the maker for good.
- **`reports/112_ladder_v7_and_server.md` (3 Dec, owner: "почему мы не успеваем? ты можешь сказать как успевать?" - "брат делай, только прежде
  ответь ... мне купить сервер мощнее? и какой страны и где"; PAPER, no real-money change)**: why the live maker was late (a taker order waits
  250 ms; our pull took 0.8-1.2 s = +0.3 s spot instead of perpetuals, +0.2-0.6 s a bid in flight cannot be cancelled, the rest the exchange's own
  answer when the price moves) and PAPER `pmbot-maker-v7` = `config/maker_v7.toml` = **`pmbot/bot/laddermaker.py` `LadderMaker(FairMaker)`**:
  `maker.ladder_k` / `ladder_min` (3 rungs a side, depth = max(ladder_min[i], ladder_k[i] x the fair value's one-second move) under
  min(fair, book mid)), placed once from second 20 and RESTING (pulled when the reference came within `ladder_in` x depth, brought nearer only
  after `ladder_up_s` beyond (1 + `ladder_out`) x depth, `ladder_refill_s` after a fill or a near pull), ONE cancel call per pull,
  `lock.fair_feed = "futures"` (Binance perpetuals reach the server: 117 ms, like spot); no fixed gate (0.3 bp / 1 s pulled resting rungs every few
  seconds in the smoke run): the side's reference is lowered by the signal's move against it over `ladder_look_s` (in fair-value terms), so a fast move
  pulls early and a drift does not; a side's missing rungs go out in one `HonestPaperBroker.place_many` call. `mm_bids` is keyed (key, side, rung)
  there; the loader allows the ladder only with `execution.paper_honest` (so never live: the live broker holds one order a token);
  `scripts/run_maker.py` picks the class; `tests/test_maker_ladder.py`. The honest broker draws answer times from the live tables whatever the
  signal, so it cannot show whether an earlier pull is answered faster: v7's paper result is the cautious estimate; the zero-risk latency probe
  (far-away 5-share bids pulled on the futures signal) needs the owner's "замер разрешаю" and was NOT run. Verdict: >= 300 windows with fills,
  >= +1 c a share by the 30 s value with t >= 2.5 and a plus by outcome -> a $20-budget real-money probe only on the owner's word. Server answer
  given to the owner: buy capacity, not speed: the same hoster in Dublin (is*hosting), plan Elite 6 vCPU / 16 GB (or Premium 4 / 8), as an
  UPGRADE of the present VPS that keeps the IP; **after the reboot no bot starts by itself** (only pmbot-tg and the timers are enabled): start each
  with /restart, the live ones only on the owner's word.
  **State 3 Dec 20:18 UTC: the owner upgraded the server (same IP, 4 vCPU / 8 GB); main = 9313ce2 (v7 merged); every paper unit incl.
  `pmbot-maker-v2h` / `-v3h` / `-v7` runs since 19:54 UTC; the three live units (`pmbot-lock-15-live`, `-99-live`, `-15-early-live`) were started again at
  20:17 UTC on the owner's word ("запусти все что нужно"); the live maker stays off.** The 300-window count of v2h / v3h / v7 starts 3 Dec 19:54 UTC (verdict
  ~6-7 Dec: `PMBOT_DATA=data python reports/110_tools/paper_mo.py`, gates of reports/110 section 7 and 112 section 4; the plan for the brothers: report 112
  section 6). After any reboot no bot starts by itself: start the paper units with `systemctl start`, the live ones only on the owner's word.
  **3 Dec 22:00 UTC (owner: "Заливай в мейн ... Тогда сосредотачиваемся пока что на рабочих стратегиях и развиваем их")**: the maker gets no
  more work for now (the honest v2h / v3h / v7 run on to their verdict, nothing else); the plain-broker paper makers `pmbot-maker-v2f`, `-v5`,
  `-v6` are PAUSED (load was ~4.6 on the 4 vCPU), and the paper twins of the working rules are back (`RESUME_ONCE`): `pmbot-lock-15-early` (twin of
  the live early 15m sniper) and `pmbot-lock-99-sigma` (the Sniper with the volatility pause). Work goes to the decided-outcome family.
- **`reports/113_4h_1d_early_published_strike.md` (3 Dec night, owner: "сосредотачиваемся пока что на рабочих стратегиях и развиваем их";
  PAPER; in main 4 Dec on the owner's "Заливай в мейн")**: the hourly unit's early rule on the 4h and daily Up/Down markets, 7 coins, decisions
  in the LAST 2 h (`rel_lo -6900`), asks 0.985-0.99, 10 shares, one entry a window: `pmbot-lock-4h-early` = `config/lock_4h_early.toml` and
  `pmbot-lock-1d-early` = `config/lock_1d_early.toml` (a test keeps their `[lock]` equal to `lock_1h_early.toml` but duration and rel_lo; START_ONCE).
  Replay (reports/107 tape, 17 Nov - 1 Dec, Binance z >= 3.5, x 62-7200 s, 0.985-0.99): 4h 90 entries (6 a day) / 0 lost / +0.98 c, 1d 41 (2.7 a day)
  / 0 / +0.96 c. Code: `lock.updown_start` / `next_updown_start` (4h windows start at 00 / 04 / ... / 20 New York time, daily ones at 12:00 New
  York time = 17:00 UTC in winter; a daylight-saving day's 3 / 5 h or 23 / 25 h window is skipped, `window_skip`, because every time counts from
  start + duration); the early zone may start at the window start (`300 - duration`, 5m / 15m keep -600); `LIVE_DURATIONS` stays (300, 900): the
  loader refuses live 1h / 4h / 1d. `State` keeps ~1 h of Chainlink prints, so units with windows >= 1 h take the strike right after the window starts
  (discover_loop). NEW `lock.strike_published`: a window whose [T-62, T-3] prints the process did not see (an update restart) takes Gamma's
  `priceToBeat` (published during 15m / 1h / 4h / 1d windows; 1076 live checks, 0 above 0.3 bp) instead of being skipped (`fetch_published`, journal
  `strike_published`, `strike` with `src: "published"`). On in the 1h / 4h / 1d paper units and, since 4 Dec (REAL MONEY, owner: "для 15 минуток так
  же делай", report 113 section 7), in the live 15m units `lock15_live.toml` and `lock15_early_live.toml` with every paper twin of their rule
  (`lock15_tier`, `lock15_alt`, `lock15_early`, `lock15_early_alt`; never 5m: Gamma publishes the 5m priceToBeat after the end); a test lists the
  configs. Asked only until the closing TWAP starts (end - 62): a process started in the closing minute has missed closing prints too, which the
  last-minute model (`lock_state`) would count as random future prints, so that window stays skipped; a value whose |ln| distance from the
  last Chainlink print is above 0.2 (`PUBLISHED_MAX_DEV`: another coin, a unit change) is not used (`strike_published_bad`).
  `LockBot._settle_wait`: a stop of a 1h / 4h / 1d unit does not wait 15 min for windows ending later (the state file keeps them). Review at
  ~30 / ~100 entries each; report-106 gates for money.
- **`reports/114_money_or_markets.md` (4 Dec, owner: "Добавлять деньги или еще есть какие-то варианты увеличить доход"; analysis,
  then section 6 = a REAL MONEY stake change)**: real money since 24 Nov +$34.3 (~$3.4 a day; early 15m 220 / 0 / +$13.25, Sniper 48 / 0 / +$10.72, 15m Ступени
  76 / 3 / +$10.34), wallet $353. Public 15m tape 24 Nov - 3 Dec (`reports/114_tools/zone15.py`, zone [end-300, end-120], asks 0.985-0.99):
  - Depth, median winner shares bought per window, all takers / the biggest single buy: BTC 597 / 274, ETH 80 / 38, SOL 20 / 14,
    XRP 27 / 18.
  - Shares a live entry would get at a stake of 15 / 30 / 50 / 100: 13 / 24 / 36 / 60.
  - The market's own result there: +0.37 % of the money. In the 235 windows our early units entered: +1.06 %, 0 lost. In the
    1335 skipped windows: +0.18 % with all 14 losing windows, so random picking gives P(0) ~10 %.
  - Elsewhere the market is about zero: last 2 min at 0.985-0.99 +0.05 %, zone at 0.95-0.985 -0.02 %. Do not lower the 0.99 / z 4 bar.
  A deposit pays only through the early 15m stake (5 % rule: shares ~ wallet / 20), at ~+0.5 c a share (break-even ~0.93 % lost):
  - +$250 / 30 shares ~+$1.2 a day, a loss -$30;
  - +$650 / 50 shares ~+$2.5 a day, -$50;
  - +$1650 / 100 shares ~+$5.2 a day, -$99.
  Two of the market's 14 losing windows lost on two coins at once (ETH + SOL 25 Nov 11:45, SOL + XRP 29 Nov 18:00): think of
  `max_open_entries = 2` from 50 shares. Proposed steps, each on the owner's word:
  - 30 shares after ~100 entries at 15 with <= 1 lost (~8-9 Dec, wallet >= ~$600);
  - 50 after ~200 more (wallet ~$1000);
  - the new early markets (15m alts, 1h, 4h, 1d, above) to money as they pass paper;
  - maker verdict 6-7 Dec.
  Section 6 (4 Dec ~11:50 UTC, REAL MONEY, owner: "Так подними лимит уже на этой сумме, если уйдем в минус то я просто докину
  деньги"): the early 15m live `lock15_early_live.toml` + twins `lock15_early`, `lock15_early_alt` buy 30 shares:
  - $30 an entry, $90 open, still 3 windows, the first loss ends the day;
  - on the $353 wallet without the deposit: a loss ~-$29.7 = 8.4 %, three windows at once ~-$89 = 25 %; the owner tops up after losses;
  - review: 1 loss stays at 30, 2 losses in the next 100 entries -> back to 15 and a review, 0-1 in 100 and a ~$1000 wallet -> 50.
  Section 7 (owner: more windows at once, "close the others after the first loss"; analysis only, nothing changed):
  - all open early entries are of ONE 15-min slot (they settle together, the next zone opens 10 min later): at most 4 open, no
    "first" loss before the others; a limit of 4 adds ~0.5-1 entry a day (+$0.1-0.2), worst moment -$89 -> -$119: not now;
  - on the rule (replay 9 Nov - 1 Dec, Binance z >= 3.25, `reports/114_tools/together15.py`) 4 of 703 lost, never two coins in
    one slot; selling a coin at 0.80 on the tape: +$64 -> +$83, worst window -$24 -> -$9.5, 16 sales of which 12 winners;
    on 5m books (report 81) the same exit was worse than holding: about zero money, less tail; needs sell code + paper first.
  Section 8 (owner: "Делай"; PAPER, real money untouched): unit `pmbot-lock-15-early-stop` = `config/lock15_early_stop.toml` =
  the twin `lock15_early.toml` + `lock.stop_price = 0.80`, `stop_slip = 0.15` (a test keeps the rest equal; START_ONCE):
  - a held entry is sold when the best ASK of its side is <= 0.80 (bids flicker when makers pull), one FAK into the bids down
    to that ask - 0.15, retried every `retry_ms` while it holds, until `STOP_LAST_S` (2 s) before the end; kill file blocks it;
  - `PaperTaker.sell` (0.3 s later, bids a paper sale took are not taken again); a sale is a NEGATIVE entry (shares < 0,
    cost = -proceeds), so settle / provisional / open risk are unchanged and the window keeps its max_open slot (same
    entries as the twin); journal `lock_stop`, `lock_stop_miss`, `lock_stop_result` (`saved` = window - held to the end);
    `report_journal.stop_report`; the loader refuses `stop_price` live or outside zone "early" (no live sale code);
  - exam after >= 15 sales or 3 weeks (~0.7 a day): net vs holding >= 0 and a smaller worst window -> propose live (needs
    the live sale + a day stop that survives a ~-$6 sale), clearly negative (< -$10 on 15) -> close.
- **`reports/115_v7_review.md` (4 Dec, owner: "он сжёг 100$ ... я хочу зарабатывать на мейкере ... улучши"): the owner went back to the maker.**
  Facts first: the REAL wallet did not move ($353.04 -> $353.33 in a day, live maker off since 2 Dec, its real total -$37.11 on 128 windows); the "-$43 /
  kill switch" he saw was PAPER `pmbot-maker-v7` (68 windows, value30 +0.27 c/sh = zero, by outcome -3.84 c; both-sides windows +$54, one-side windows -$91 in
  the 4 Dec night downtrend), stopped by its own paper `daily_loss_limit = 40` from 03:20 UTC (~20 h of the test lost). Change (config only, paper):
  `maker_v7` / `maker_v2h` / `maker_v3h` have NO daily stop; after a restart clear `killed_day` in `data/state/maker_v7.json` (stop the unit, edit, start: it
  reloads "killed today" from that file). BTC only on purpose: 5m window volume (Gamma) BTC $26-50k, ETH $2-3.5k, SOL / XRP $0.5-1.5k (15m BTC $18-50k).
  New findings: the live test ran in a CALM market (96 % of shares at sigma < 1.3 bp/sqrt(s)), the honest units' first day in a HOT one (all >= 1.3), so
  v2h-vs-live is not yet like for like; v2h value30 +1.55 vs live -1.63 (bias ~3 c, interval +-2.5); fair-vs-mid carries real but small information
  (outcome - mid = 0.24 x (fair - mid), t = 2.4 on 2165 windows with ALL outcomes from Gamma, the first 0.59 was selection); the loss lives in fills after a
  >= 3 bp adverse Binance move in the last 2 s (11 % of shares, value30 -4 c, outcome -15.7 c), the rest is ~0. The server upgrade cured capacity, not the
  exchange's answer time. Verdict (rules written before the data, report 115 section 6): `python reports/115_tools/verdict.py data` (count from the redeploy
  time; passes only with >= 300 windows over >= 2 days, value30 minus the broker bias >= +1 c, t >= 2.5, plus by outcome, calm regime not negative, no day
  > 60 %); then a real-money probe ONLY on the owner's word ($20 loss cap, 5 shares, the honest twin on the same hours). Do not tune v7 on 68 windows.
  **Challengers (same report, section 4b / 6):** in all four sets (live maker, v7, v2h, v3h; 3 362 shares) the whole loss sits in fills whose fair value was already
  below the price (edge < 0: 26-51 % of the shares, -3.4..-7.1 c); leaving out fills under 0 / 1 / 2 c of edge lifts value30 from -0.51 to +2.0 / +2.7 / +3.7 c (an
  UPPER bound, it looks at the fill). `ladder_in` (0.5 in v7) is the pull distance. Paper units `pmbot-maker-v7e` (`ladder_in` 0.7, minimum depths 4/6/8 c) and
  `pmbot-maker-v7f` (0.85, `ladder_k` 1.5/2.25/3.0, minimums 5/7/9 c) = `config/maker_v7e|f.toml`, BTC, no daily stop, START_ONCE; a test keeps them equal to v7 but
  these numbers. Expect v7f > v7e > v7 on the same hours if the idea is right.
- **`reports/116_maker_debate_4dec.md` (4 Dec evening, owner: "запусти несколько агентов, которые будут друг с другом спорить ... мы должны выйти на прибыль, я верю"): four
  debating agents (Toxicity, Markets, Execution, Skeptic; ~1.1 M tokens) on the maker. PAPER ONLY, nothing live changed. It REPLACES parts of report 115:** the
  "broker bias" rule (v2h - live = 2.8 c) mixed regime and broker, and value30 dropped late fills (live is -3.28 c on a full-fill count, not -1.63): use
  `python reports/116_tools/verdict.py data` (hot / calm by sigma at the window start, full-fill value, mid-marked value, outcome; pre-registered rules in report
  116 section 5; fresh sample = windows after 4 Dec 22:00 UTC) and NOT `115_tools/verdict.py`. Dead: v7e / v7f (stale share 31.7 / 30.6 / 31.9 % - pulling earlier
  only removes volume), "+5 c on 15m" (wallet selection, out of sample +0.2 c), deep-only, late bids, 1h / 4h, time-in-window / inventory / price / queue gates,
  fair-vs-mid beta 0.24 (not reproduced). Real: all honest plus is ONE hot episode (no honest calm window yet; live lost in calm); fair-marked value is optimistic
  (v7 mid-marked -0.7 c); ~20 % of v7 shares were quoted on a Binance price 0.5-35 bp off the real one (feed lag); honest-broker latency in hot markets is an
  extrapolation (zero-risk probe needs the owner's "замер разрешаю"). One candidate (found by two agents, re-checked): quote only when |fair - book mid| >= 4 c at
  placement (mid-marked +4.35 c t 3.4 vs -1.30 on honest paper, also in live data the loss sits in |gap| < 4 c); the threshold was found in-sample, so it is judged only on
  fresh windows by the tool. Honest odds: real hot-market plus >= +1 c ~20 %, steady >= $5 a day ~10 %; ceiling $5-10 a day at 5 shares. Proposed (owner decides): stop v3h,
  v7e, v7f; run the tool; "замер разрешаю"; NEX form; v7g (feed-lag guard) only if the gate holds.
- **`reports/117_maker_debate_round2_v8.md` (5 Dec night, owner: "запусти спор ещё, второй раунд"): round 2 of the maker debate; PAPER ONLY.** Retracted: 15m (all-maker plus +0.61 c, top wallets +11 -> -1),
  pull at >= 1 sigma (only ~6 % of those fills avoidable), the taker version of the gap (the Interceptor again, reports 83/86), gap-aware depth (no data support). The gap gate |fair - book mid| >= 4 c is the only idea with a
  consistent sign but on real ticks only t 1.6-1.9 (v7 family), live G1 ~0, money not shown (outcome t <= 2.3, Bonferroni |t| 3.3); the four agents' odds of a real-money plus >= +1 c: 10 / 12 / 12 / 20 %. The
  ladder (futures feed, ~20 % of shares on a lagging bot price) ranks BELOW v2h on the market mark. Built (paper, flag-gated, default OFF, 582 tests, A/B journals byte-identical; merged into main 5 Dec with report 119 on the owner's "Делай все эти пункты и заливай в мейн", unit started once): `config/maker_v8.toml` +
  `deploy/pmbot-maker-v8.service` = v7 + gap gate (`gap_min_c` 4, `gap_mode` G2/G1) + feed guard (`feed_guard_ms`, `feed_silent_ms`) + `cancel_task` + `log_feed`; the hook `LockBot.fut_lag_sink` (None by default) is the
  only change in shared code. Rules before data (section 4): `python reports/116_tools/verdict.py data` v3 = primary v2h / v7 at 500 / 1000 hot windows; gate on ungated journals (G1, drift); v8 vs v7 paired at 300 / 850
  hot windows; feed health; real-money probe only after a PASS and only on the owner's word. v3h, v7e, v7f are PAUSED since 5 Dec (report 119).
- **ERRATUM, taker delay (5 Dec, found while checking an agent's claim):** the exchange docs today (`/concepts/order-lifecycle`: "Taker delay ... held for 150 ms", `itode: true` on selected crypto and
  finance up/down markets; sports markets have their own per-market delay) and `pmbot/config.py` (`TAKER_DELAY_MS = 150`, "crypto markets, since 2026-09-04") say **150 ms**. The "250 ms (docs ...; the 150 ms is out of date)"
  of the 3 Dec notes / reports 110, 111, 115 is WRONG or was a misreading; everything else in them (cancel answers 195 ms calm, 435-743 ms after a Binance move; the HonestPaperBroker latency tables, which are
  measured, not taken from the docs) is unaffected. Effect on the maker: with 150 ms a cancel loses the race even more often (the median cancel answer is 195 ms), so the verdict only gets firmer. The NEX
  question for the owner is now: "does the 150 ms taker delay stay?". **26 Dec 2026:** it did not: about 50 ms on coin markets since 21 - 23 Dec (docs changelog and our own fills); the constants in the code
  describe the autumn.
- **`reports/118_new_income_search_5dec.md` (5 Dec, owner: "пусть ищут на чём можно заработать на полимаркете ... нужны деньги и срочно", then "заработок только на ступенях, где мы и сидим?"): five research agents, PAPER / research only.**
  No fast money: nothing reaches $50 a day at $354. Dead: copying wallets (-1 c / share, 80 % of leaders are makers), generic biases, negRisk / complete-set arbitrage, rewards, near-certain "bonds" >= 0.97 within 24 h
  (33 394 prints: second half EV <= 0, losses mostly in-play sports), crypto daily / touch ladders (within 1-3 c of Deribit). Answer to the owner: yes, the money is in the sniper family ("Ступени · 15 мин", "Снайпер · 5 мин",
  "Ранний снайпер · 15 мин", ~$3 a day); the new candidates are the SAME edge elsewhere: finance daily Up/Down + "closes above" late favourite 0.85-0.95 in the last 10 min before 16:00 ET (n=526, 96.0 % vs 90.7 % priced,
  +4.3 % after costs, t 4.6, but last / mid prices: paper logger, 12 trading days), US macro releases (prices reprice 4-19 s after CPI / jobs / JOLTS: free recording test 10 Dec 08:30 ET = 15:30 Kyiv, then a $20 probe
  only after >= 3 releases), Ornn GPU monthly-average markets (CLOSED 5 Dec, reports/121: Ornn's terms). Best case all together $10-15 a day, likely $3-8. Scripts: `reports/118_tools/`. Built 5 Dec: report 119.
- **`reports/119_points_5dec_probe_releases_findaily.md` (5 Dec, owner: "Делай все эти пункты и заливай в мейн"; the points: pause v3h / v7e / v7f, v8 to main, the
  two free tests of report 118, «замер разрешаю» + the NEX form)**. Live rules, limits and sizes untouched; the live maker stays off. Three new units, all START_ONCE,
  `ops.RESEARCH_UNITS` (shown in /status "📡 СБОР ДАННЫХ" with the note each writes to `ops.STATUS_FILES`), outputs copied hourly to server-reports `release/`,
  `findaily/`, `latprobe/` by `scripts/research_export.py` (content-addressed, deterministic gzip, never a wallet address or an order id: hex runs >= 40 -> `0x..`).
  - `pmbot-release-rec` = `config/release_rec.toml` (`pmbot/release.py`, `scripts/record_release.py`; no orders, no keys): books (top 5 on every change) + socket trades
    of the events' markets from 15 min before to 30 min after the FOMC decision (9 Dec 19:00 UTC) and the November CPI (10 Dec 13:30 UTC), polls of the publisher
    (Fed statement page, BLS page + BLS API, polite) to time when the number is visible, the window's public trades (wallets as `wallet_tag` hashes); plain
    `rec.jsonl` while recording, gzipped at the end (a cut gzip member breaks the file); summary = report 118's questions (seconds to visible, first book move /
    trade, winner bid to 0.90 / 0.97, paper buy at +0.3..+10 s = an upper bound). Exits after the last release (`done.json` per release). A $20 probe only after
    >= 3 recorded releases and on the owner's word.
  - `pmbot-findaily` = `config/findaily.toml` (`pmbot/findaily.py`, `scripts/run_findaily.py`; PAPER, no orders, no keys): the finance daily "Up or Down on" /
    "close(s) above" markets (Gamma tags daily-close + finance; 87 found for Mon 7 Dec, 72 ending 21:00 UTC), books every 10 s from 20 min before each end, a
    virtual $10 FAK at the REAL asks under 0.95 the first time a side stands in [0.85, 0.95) in the last 10 min (not in the last minute; < $1 of asks = no entry),
    fee 0.05 p (1 - p), next to the backtest's mid + 1 c entry; settled by Gamma. Close rules (`verdict`): > 9 lost of the first 100 -> close at once; after 100:
    < +1 % a dollar at the asks or a median of < $8 under 0.95 -> close; else live at $10 an entry only on the owner's word. ~10-15 entries a weekday expected.
  - `pmbot-latprobe` = `config/latprobe.toml` (`pmbot/latprobe.py`, `scripts/run_latprobe.py`, unit with `--live`; REAL ORDERS on the owner's «замер разрешаю»):
    BTC 5m, window s 20-200, one post-only 5-share BUY per side >= 20 c under that side's best bid and inside [0.05, 0.10] (<= $1 resting), each pair cancelled
    in ONE call by turns on a Binance futures move >= 1 bp / 1 s, a spot move, 0.5 s after a spot move, or a random 5-20 s timer (calm base), a signal only after
    the pair rested `min_rest_ms` 1000; every place / cancel timed (whole call + the SDK's HTTP time) with the moves before it, summary binned like
    `HONEST_STRESS_BP`. Sessions only: 7 Dec 14:00-17:00, 9 Dec 18:30-20:00, 10 Dec 13:00-15:00 UTC; exits after the last (`done.json`). The `MakerLiveBroker`
    (post-only GTD, order heartbeat, cancel by id, sweep by its tokens, NEVER cancel-all) with caps checked by `latprobe.check` (BTC, 5 shares, <= $1 resting,
    reserve >= $40, <= 1 500 orders an hour with the probe's own pacing under it, <= 9 000 in all); everything gone by window second 225 (the Sniper buys from
    ~238); stops for good after 3 fills or $1.50 (a fill = 5 shares at <= 0.10, held); honours the kill file STOP (no orders, the pair cancelled within 0.5 s);
    Telegram (live only, journal event `probe`): session start / end with the cancel medians by mode, every fill. Reading rules are fixed in report 119
    section 4 (futures-early cancels near calm speed = queue, earlier pulls help; all slow = only NEX; call minus HTTP > 30 ms = our process; replace the
    honest tables if > 30 % off), >= 30 cancels per mode in the >= 1.2 bp bucket before any conclusion.
  - Do NOT push to main inside 7 Dec 14:00-17:00, 9 Dec 18:30-20:00, 10 Dec 13:00-15:00 UTC (tests + bot restarts load the server; changes of the probe's or the
    recorder's own files restart them: their own blocks in `deploy/autoupdate.sh`, the general restart loop does not include them).
  - NEX form text (report 119 section 7) is the owner's to send (sent 5 Dec); never put the owner's name, mail or AWS account into the repo,
    and never add the owner's personal details (country etc.) to text meant for an outside service without asking. Polymarket geoblock docs
    (5 Dec): Ukraine is NOT restricted except Crimea UA-43, Donetsk UA-14, Luhansk UA-09 (blocked completely, OFAC); the check is by the
    requesting IP; IE is close-only on the frontend only (API allowed), GB close-only on frontend AND API; co-location in eu-west-2 needs KYC/KYB.
- **`reports/120_touch_race_market_survey.md` (5 Dec evening, owner: "давай пока ждём подумаем где еще можно наши стратегии применить, на каких
  рынках и как их расширить и будем тестить все на бумаге"; PAPER, built in the branch, main only on the owner's word)**. Survey of all 2830 Gamma
  series (`/series`, `/events?series_id=`): the "decided outcome" families are crypto Up/Down (ours), the TOUCH ladders "What price will <coin> hit"
  (daily / weekly / monthly, Binance 1m High >= X or Low <= X over the period in ET; ~$10M a day, BTC monthly $5.5M), the daily "above X at 12:00 ET"
  ladders (pmbot-above; series slug btc-multi-strikes-weekly), the 12:00 ET range buckets ("bitcoin-price-on-<date>", neg-risk weekly series), hourly
  "above" ladders (thin), GPU rental monthly averages (Ornn index, fee 0; CLOSED 5 Dec, reports/121: Ornn's terms forbid it), Elon
  tweet counts (xtracker.polymarket.com has a public JSON API), gold / silver / oil / natgas Up/Down 15m / 1h (Chainlink data streams, small), finance
  dailies (Pyth), sports (biggest, in-play: no). Touch ladders (BTC / ETH daily + weekly, 26 Oct - 5 Dec, `reports/120_tools`): a re-listed strike
  (weekly ladders re-list resolved strikes at ~17:57 UTC) counts touches only from its own startDate (with that 1128 of 1128 agree with Binance 1 s
  highs / lows); a touched market closes a median 725 s later; "far NO" by z is NEGATIVE on dailies at every threshold (1.6-12 % lost) and ~0 on
  weeklies: rejected. The RACE after a touch: 146 of 253 touches had YES bought below 0.99 within 30 s (chain time), ~$316 a day of "profit if won"
  in all, median 932 shares / $16.8 a touch, 38 wallets (the three fastest first in 82 of 146); no taker delay (no `itode`), fee 0.01. Built:
  PAPER `pmbot-lock-touch` = `config/touch.toml` = `pmbot/bot/touch.py` `TouchBot(AboveBot)` (`lock.zone = "touch"`, `touch_kinds`, `touch_near_bp`
  300; the loader refuses live): Binance spot aggTrade for BTC / ETH / SOL / XRP, the ladders from Gamma every 5 min (`TOUCH_SERIES`), books of the
  untouched strikes within 3 % of the last trade, on the first trade at / beyond a strike inside the market's period a paper FAK buy of YES at
  asks <= 0.99 (200 shares, `paper_exec_ms` 250), a strike touched before we saw it (Binance 1m klines since the market's start) never traded;
  journal `touch` (lag Binance -> us, asks), `touch_race` (asks <= 0.99 at 0 / 0.1 / 0.25 / 0.5 / 1 / 2 / 5 s), `provisional` (YES at once),
  `settle` from Gamma; journal fields never named `kind` (the ladder is `ladder`). START_ONCE, in ops.BOT_UNITS / notify.BOTS / autoupdate. Verdict
  after >= 30 touches with a book: >= 1/3 of them still with >= 50 shares at <= 0.99 at +250 ms and paper >= +$1 a touch -> propose a small real
  test (owner's word); < 10 % -> close. Next candidates: range buckets in AboveBot, Ступени on 1h Up/Down (replay first), Pyth prices in the
  finance logger, a GPU-average logger (done or closed in reports/121).
- **`reports/121_ranges_hourly_steps_pyth_gpu.md` (5 Dec night, owner: "Делай все 4"; PAPER, built in the branch, main only on the owner's
  word)**: the four candidates of report 120 section 4.
  - «Диапазоны» `pmbot-range` = `config/range.toml` = `pmbot/bot/buckets.py` `RangeBot(AboveBot)` (`lock.zone = "range"`, the loader refuses
    live): the 12:00 ET range buckets (`<coin>-price-on-<month>-<day>-<year>`, neg-risk, ~11 buckets [lo, hi): a close on a boundary goes up;
    704 of 704 BTC / ETH buckets of 4 Nov - 5 Dec match the Binance 1m close), BTC ETH SOL XRP. In the last 2 h: YES of the bucket the price is
    in when both edges are >= z_min 2.5 sigma sqrt(tau) away, NO of a bucket >= 2.5 away; asks 0.95-0.99, 100 shares on paper, up to 5 entries
    a bucket 60 s apart. Replay (public buys of 30 days, the first qualifying one per bucket = an upper bound): z >= 2.5 99 / 0 lost / +1.79 c a
    share, z >= 3 51 / 0 / +1.47 c, z 1-2 3.7 % lost. Verdict after ~100 paper buckets: 0-1 lost and a plus -> propose small money (owner's
    word); >= 2 lost -> close.
  - «Ступени · 1 час» `pmbot-lock-1h-tier` = `config/lock_1h_tier.toml`: the `[lock]` of `lock15_tier.toml` (a test keeps it equal but duration
    and assets) on the hourly Up/Down of 7 coins, 10 shares, up to 7 windows, `strike_published` on; paper (`LIVE_DURATIONS` refuses 1h).
    Replay (`reports/121_tools/fetch_last.py` + `steps_replay.py`: production `decide_state` + tiers on s 240-296, Binance 1 s for Chainlink,
    fills = tape trades at our price 1-2 s later after a 2 s shift): 1h 20 Nov - 4 Dec, 2513 windows -> 22 entries / 0 lost / +5.3 c a share
    (~1.5 a day, ~$0.8 a day at 10 shares); the same tool on 15m (19 Nov - 4 Dec) 113 / 10 lost / -1.2 c while live 15m Ступени earned (76 / 3 /
    +$10.34 since 24 Nov): the tool is harsher than live. Signals-only calibration: 1h 0.4 % lost vs 2.9 % priced, 15m 1.0 % vs 4.1 %; first
    signals after second 280 lost more than priced (15m 14 % vs 6 %, 1h 10.5 %), where Binance is the worst stand-in for Chainlink: check on the
    live journals, not a rule. Exam: 100 paper entries at <= the live 15m loss rate (~4 %) and a plus a share.
  - Pyth in `pmbot-findaily`: Hermes needs an API key since 26 Aug 2026 (`Authorization: Bearer`; prices answer 401 without; `/v2/price_feeds`
    stays public). Key-gated code (without a key nothing changes, status "нет ключа"): `PYTH_API_KEY` from the OPTIONAL `/etc/pmbot/pyth.env`
    (the unit's only EnvironmentFile: the wallet's env file is never read there); the feed from each market's resolutionSource
    (`findaily.pyth_symbol`), a sample every poll from `pyth_watch_s` 3600 before the end, sigma from the samples; ref = the previous
    session's close (`/v2/updates/price/<t>`: the first of 1-5 days back that traded at t AND at t - 240 s) or K of a "closes above" market,
    |ln(S / ref)| > 0.25 = no z; a third paper entry "z" (|z| >= `z_min` 2.5 in the entry zone, asks <= `z_cap` 0.97, $10; `res_z`, summary
    line "Правило по z"). Pyth prices go to `data/findaily/pyth/` and are NOT exported (the key's licence); entries.csv has no feed prices.
    The key is the OWNER's decision (Pyth Terminal free trial, then paid plans; Polymarket's Pyth package form): to switch on, the file with
    `PYTH_API_KEY=...` (mode 600) and /restart pmbot-findaily. Half days (24 Dec, after Thanksgiving) give a wrong ref.
  - GPU (Ornn): CLOSED. data.ornn.com/terms forbid scraping / systematic collection (API responses included) and the use of their data in a
    trading system or model without the company's written consent; `reports/120_tools/gpu_data.py` deleted, downloaded data wiped. Only if
    Ornn agrees in writing (the owner's call).
  - New units: START_ONCE, in `ops.BOT_UNITS`, `notify.BOTS`, autoupdate and KEEP_UNITS (tests/test_ops.py).
- **The brother's `reports/122_professor_review_6dec.md` + `reports/123_steps_daily_maker_8dec.md` (6-8 Dec, docs only)**: evidence
  per bot.
  - Early sniper 15m on 96 days of history: ETH / SOL / XRP 1877 entries, 0.32 % lost vs 0.94 % break-even, +0.62 c a share, t 4.3
    (proven); BTC 1.20 % vs 0.98 % (no edge); DOGE / BNB / HYPE 0.37 %, t 4.0; 5m about zero.
  - 15m Ступени (live 189 windows, +4.5 c a share, t 3.0) on Polymarket's own strikes at the real lag: +1.54 c, t 3.2; without XRP
    +2.01 c, t 4.1 (1316 entries, 3.72 % lost vs 5.73 % break-even); XRP -0.44 c, second half -6 c.
  - Losses of coins are correlated (11 Sep 03:15 UTC BTC, ETH and SOL lost in one window). Kelly at the loss bound allows ~94
    shares on the early alts and ~55 on Ступени: the books are the limit.
  - His unmerged proposals (branches): `claude/early-no-btc-122` (early sniper without BTC) and `claude/steps-20-no-xrp-123`
    (Ступени without XRP, 20 shares); the Sniper 5m stays as it is.
- **`reports/124_max_limits_maker_closed_8dec.md` (8 Dec, owner: "забери ... отчеты постоянные по мейкеру так как эта тема получается
  уже закрыта и подними лимиты рабочим стратегиям по максимуму"; REAL MONEY)**.
  - Early sniper live `lock15_early_live.toml` + twins (`lock15_early`, `lock15_early_alt`, `lock15_early_stop`): 50 shares, BTC 30
    (new `lock.asset_shares`), $50 an entry, $150 open, 3 windows, the first loss still ends the day (up to -$49.5, three at once
    -$148.5 = 40 % of the $370 wallet).
  - 15m Ступени live `lock15_live.toml` + twins (`lock15_tier`, `lock15_alt`): 40 shares on every tier (20 within 3 s of a Binance
    guard block), XRP 10 / 5, $40 / $40 / one window, day stop 36 (a 40-share loss -$36.4..-39.3 stops it, a 20-share or an XRP
    one does not; worst day ~-$69). The Sniper 5m and the hourly paper Ступени (`lock_1h_tier.toml`, 10 / 5) are unchanged.
  - `lock.asset_shares` = { coin = n }: that coin's sizes scale by n / max(shares, big_shares), whole shares, >= 1 (`asset_size`;
    zones close / early, taker entry; journal `asset_cap`). It is how a coin without a proven edge keeps its old size.
  - Back: early 2 losses in the next 100 entries -> 30; Ступени >= 4 lost in the first 40 entries at 40, or < +1 c a share after
    100 -> 20; a wallet under ~$250 -> 30 / 20; any early BTC loss or a new Ступени XRP loss -> propose removing that coin.
  - MAKER CLOSED: the hourly paper-maker message (`Watcher.paper_makers`) and the live maker's total after the digests
    (`Watcher.maker_total`) are gone; /maker and /makerall answer on request only; the maker is off the Telegram shelf.
  - Every maker unit (`pmbot-maker-v2` ... `-v8`, `-live`) and `pmbot-latprobe` are in RETIRED (`pmbot-maker-live` and
    `pmbot-latprobe` also in STOP_LIVE); `PAUSED` is empty; their journals stay on the server. The brother's free v8 check (report 123
    section 4) is dropped; to bring a unit back, take it out of RETIRED / STOP_LIVE.
  - Final paper numbers: v2 +$488 (13 days, plain paper), v2h +$66, v7 -$34, v8 +$42; real money -$37.11 on 128 windows.
  - The no-push windows 9 Dec 18:30-20:00 and 10 Dec 13:00-15:00 UTC still hold: `pmbot-release-rec` records FOMC / CPI then.
- **Other venues: the brother's `reports/124_other_venues_btc_xrp.md` (branch `claude/report-124`, not merged; it needs the next free
  number) + `reports/125_venues_check_hl_okx.md` (8 Dec, owner: "глянь и проанализируй"; analysis only, nothing changed)**.
  - The only live candidates are Hyperliquid HIP-4 outcome markets and OKX Event Contracts.
  - Kalshi and its partners are closed to Ukraine (never route around); Limitless, Opinion and Gemini are dead; Predict.fun was
    hacked; PancakeSwap and Thales take bets before the round starts.
  - The brother runs a read-only 72 h book recorder on the server (transient unit `xvenue-rec`, to 11 Dec 12:09 UTC,
    `/root/research/xvenue/`); a replay of our rules on it is the next step.
  - Report 125 judges the leader's ask against the model's chance (`reports/125_tools`: `hl_sample.py`, `hl_trades.py`,
    `hl_edge.py`, `hl_cheap.py`), not against Polymarket:
    - 5m fox candle markets: the leader costs 3-35 c MORE than its chance, spreads up to 90 c;
    - 15m markets (Outcome on the HL mark averaged 60 s, fox candle, fox Chainlink 60 s TWAP): within a few cents of fair;
    - the brother's own 11:45 table re-scored: leader 0.5-8 c above its chance;
    - at our live z >= 4: no 0.99 seller in the windows of 15:30 / 15:45; volume ~1.1k contracts per window on the busiest
      market.
  - HIP-4 deployer markets are settled by the deployer's own keys, with no published dispute process.
  - OKX: a real order book, taker fee 0.045 P (1 - P), no settlement fee since 6 May; average of the OKX index over the last
    30 s (5m) / 60 s (15m); not sold in the EEA (our server is in Ireland): only with OKX's written yes.
  - No money moves to another venue before the replay shows an edge and the owner says so (money would come out of the same
    wallet).
- **`reports/126_night_check_9dec.md` (night 8-9 Dec, owner: "проверь всё по 5 раз ... будь уверен ... отчёт в бота, брат прочитает,
  потом зальём"; REAL MONEY: merged to main a692fea 9 Dec 13:16 UTC on the owner's word "если ты уверен ... заливай", the live early
  sniper runs it since 13:17:41 UTC; 126 because 125 is taken by `claude/keen-tesla-ns5ptk`)**.
  The first pass of 8 Dec (missed orders, BTC band, top-ups, floor, retry) checked 5 ways by 9 independent agents (recompute, out of
  sample, real money, code + order path, devil's advocate); only what passed goes live:
  - Early 15m: ETH / SOL / XRP `ask_lo` 0.98 (was 0.985) and top-ups (`max_entries_per_window` 3, `fair_gap_s` 5: a top-up asks
    floor(full size - held) on the held side, >= `TOPUP_MIN_SHARES` 2, never after a paper sale, not a new open window); `retry_ms` 300.
  - BTC and DOGE / BNB / HYPE keep 0.985-0.99 and one entry (BTC: superseded on 12 Dec by the band 0.991-0.995, reports/127 + 132):
    `lock.asset_band` {coin = [ask_lo, a_max]} and the new `lock.asset_entries`
    {coin = n} (zone early; `max_entries(c, asset)`). BTC 0.991-0.995 FAILED the check (gap only Sep - mid Oct, Nov-Dec ~$1/day worse,
    ordinary among 1330 splits); BTC top-ups at 0.985-0.99 lost money in both halves. The 3-decimal cap path (`fine_tick_ok`) stays,
    dormant (no live band is off the 0.01 grid).
  - Ступени keep `retry_ms` 1000: windows bought on a later try earned +0.5 c a share vs +5.5 c first try (26 windows, 2 lost).
  - Ступени entries fell 7.8 -> 1.7 a day from 3 Dec 05:00 UTC: the MARKET (Binance 1 s vol 2.7-3.8 bp on 3-5 Dec, the only days > 2 bp
    in 96; FAK misses 41 % -> 67 %; latency not worse; the guard "Binance against the leader" (1 / 2 bp) blocks 26-38 % of decided
    seconds), not the 3 Dec server move (15 h later). No fix. Side finding: the RTDS Chainlink socket times out in every unit since
    30 Nov ~13-14 UTC: the bots run on PolyBolt alone (to fix separately).
  - Fee: the bot's 0.07*p*(1-p) (`pmbot/fees.py`) matches the wallet (journal P&L vs wallet within ~$1 on 3 and 8 Dec; report 77: $6.72
    charged vs $6.73); a reading of the public fee table as 0.01 / 0.05 did not match the wallet. Tests: `tests/test_lock_topup.py`,
    `tests/test_lock_night_review.py`.
- **`reports/127_fewer_minuses_10dec.md` (10 Dec, owner: "самое главное, чтобы минусов было меньше", "почему только BTC?";
  branch `claude/fewer-minuses-127`, REAL MONEY: in main since 12 Dec evening on the owner's "Вливай в мейн", reports/132
  section 6)**. Three agents went through every loss of the early sniper and Ступени (96-day tape, bot limits, choose on one
  half / test on the other):
  - Early: BTC at 0.985-0.99 = 20 of 24 losing windows (a BTC loss also stopped ETH/SOL/XRP for the day). `asset_band.btc =
    [0.991, 0.995]`: losing days 21 -> 5 (Nov-Dec 2 -> 0), worst week -$107 -> -$50, $/day +3.19 -> +4.75 (Nov-Dec +6.22 -> +5.44);
    both halves and every month, neighbouring bands the same. ETH/SOL/XRP: no filter survives (~285 variants).
  - Ступени: no feature separates losses (~70 variants per LAG); no change. Portfolio guards (2 windows a slot, per-coin stop, half
    size after a loss): next to nothing once the BTC band is on.
- **`reports/128_insurance_10dec.md` (10 Dec, owner: "guards cut income, we need $50 a day; how can we insure?"; docs only, same
  branch)**. Every insurance the bot could run was tested on the 96-day tape with bot limits (exit / hedge = sell into the real
  later tape trades after a LAG 4 Binance signal, with fee):
  - Early sniper: selling on a reversal is fair-priced (exit 0.78-0.86 where 80-87 % still win), turns one big loss into several small
    ones and trips the day stop (losing days 21 -> 34-36). "Smart" exit (Binance z < 2 while the price is still >= 0.95) helps
    only without the BTC band and fails one half; with the band C it adds nothing (1 saved / 28 needless exits).
  - Ступени smart exit (z < 0, price >= 0.90): +$1.6/day and 29 -> 23 losing days on 96 days, all from September; choose on one
    half / test on the other: +$0.08 and -$0.14 a day. Not added.
  - Buying the other side at entry costs 2-5x its expected payout (ETH/SOL/XRP lose 0.3-0.6 %, the other side costs 1-2 c); a
    wait-after-spike delay (1-10 s Binance move > 2-6 sigma) removes 0-1 loss and costs $0.1-1.0/day; a Binance short or the 5m
    window cannot hedge a binary cheaply. Real "insurance" = refuse underpriced risk (BTC band, report 127) + more independent
    lanes (paper 1h early 80/0, 4h 41/0, 1d 18/0 on 10 Dec; 15m DOGE/BNB/HYPE paper lost 2 in 8 days) + capital.
  - Live 9 Dec 21:4x UTC: ETH spiked -26 bp in 3 s and came back; the paper twin lost at 0.99, the live FAK was not filled (luck).
- **`reports/129_debate_plan_50_a_day.md` (10 Dec, owner: "создай 3-5 агентов ... план действий как нам выйти до 50$ в день ...
  подискутируют", then "продолжай сам, когда появляются лимиты"; analysis + plan, NOTHING changed on the server; 127 / 128 are the
  brother's, branch `claude/fewer-minuses-127`)**. Five agents (scale + execution, daily markets, explorer, model, skeptic), two rounds:
  - Status: real money since the 8 Dec raise to 10 Dec 21:00 = 48 windows, 0 lost, +$49.44 (early 29 / +$10.19, Ступени 19 / +$39.25
    at 0.911 average cost): a loss-free run, not the norm.
  - Expectation at today's sizes: MC `reports/129_tools/month_mc.py` (wallet $400) +$4.56/day (sd of a day ~$15, ~20 % negative days,
    P(month < 0) 5.7 %); ~$5-6 with the 9 Dec top-ups.
  - $50/day is NOT reachable with the decided-outcome family at our speed: all takers together make ~$480/day in our zones at our
    prices (`fifty.py`); books give ETH ~66 / SOL ~37 / XRP ~19 shares a window; Ступени entries get 23 of 40 shares. Ladder:
    $400 -> $4.5-6, $1000 -> $7-10, $3000 -> $11-18, family ceiling ~$20-25 (proven part ~$10.6).
  - The sellers we miss go to others 6-21 s earlier (our z threshold, not ms): speed is worth ~$0, top-ups are the lever.
  - Today's sizes already break the 5 % rule (early loss -$49.5 = 12 % of $409): no size growth before ~$1000.
  - Proposals (owner's word): BTC early = the brother's band 0.991-0.995 (report 127; report 126 had rejected it as a money rule, it
    returns as a losing-days guard) or remove BTC (MC +$0.45/day); Ступени S1 = 10 shares instead of 40 on the p 0.95-0.97 tier when
    the price is > 0.91 (tail -$37 -> -$9; weak evidence; code); early `max_open_entries` 3 -> 2 (worst slot -$148.5 -> -$99, ~$0.03/day);
    pre-registered SPRT back-off rules (early: 3 losses in the first 167 entries, 4 in 341, 5 in 516, 6 in 691 -> 30; Ступени:
    n <= 15.7 k - 42 -> 20); a wallet fuse (-25 % from the peak -> half sizes, -40 % -> paper) that MUST count positions, because
    the hourly wallet line is cash only (21:00 10 Dec showed $341 while ~$79 of the 21:00 slot awaited payout).
  - New lanes: early 1h / 4h / 1d (paper 87 / 45 / 21 windows, 0 lost) -> 96-day history replay (>= 1000 entries) -> live 10-20 share
    measurement with a $30 budget (needs `LIVE_DURATIONS`); daily "above" V3 at the 5 % size: $0.4-0.5 / $0.8-1.0 / $1.6-2.2 a day at
    $400 / $1000 / $3000 (turnover fell 3-5x; the paper above / range bots run rule P, not V3).
  - WEATHER RACE: the only lead with a pool larger than our family. A bucket dies when a routine METAR passes its edge, and its NO is
    then decided. 5-9 Dec: 746 dead buckets; the public AWC API serves the METAR 70 / 272 / 492 s after the observation; NO <= 0.99
    after the observation in 187 buckets, after AWC in 4 ($63 in 5 days); all takers ~$294/day within 120 s. Data risk: °F from the
    body instead of the T group is off by 1 °F in 43 % of reports (`wx_risk.py`); SPECI 6 %, COR 0.65 %. Next: a free arrival-time
    recorder of permitted public METAR sources (no orders). NWS needs a contact in its User-Agent: the owner decides which, never the
    owner's personal mail without asking. Gate: >= 60 s ahead of AWC in >= 50 % of deaths, and NO <= 0.97 with >= 50 shares in >= 1/3 of the
    dead buckets; then paper with zero data errors. Chance 10-30 %.
  - Closed: macro releases (FOMC 9 Dec / CPI 10 Dec: the market priced the number before our public source; $0 after it, 2 of 2);
    the touch bot (0 buys in 25 touches); the daily after-close race; 15m alts to money (paper 70 / 2 / -$35); Sniper -> 100.
  - Owner decisions: report 129 section 7. Strike mismatches since 9 Dec (5 / 344 15m, 15 / 702 5m) are not yet sized in bp.
  - The brother's answer, report 130 (branch `claude/wx-race-130`, not merged; 11 Dec): the owner rejected every share cut ("убираем акции и
    зарабатываем ещё меньше"): do not lead with cuts; propose income at the same risk per trade, or a real insurance priced against income.
    Losses are not predictable from what the bot sees (two agents, 1 Sep - 5 Dec). The weather race is closed on open sources: no seller of a
    dead bucket's NO at the first public sighting, 20 of 20.
- **`reports/131_loss_12dec_flip_dollar_order.md` (12 Dec, owner: "сегодня был первый минус ... на бтс, посмотри почему и случайно это не на
  той стратегии где ты говорил изменить что то с бтс"; analysis only, nothing changed)**.
  - The loss was 15m Ступени: BTC 03:00-03:15 UTC, -$38.36. It was not the early sniper, whose BTC entries won 9 of 9 that day. Neither the BTC
    band nor S1 would have touched it: it was a bottom-tier entry, p 0.93-0.95 at <= 0.91.
  - What happened:
    - BTC sat 0.7 bp under the start for 34 s, then rose +3.8 bp in 2 s, ~27 s before the end.
    - Our FAK left on the first sign (Down ask 0.96 -> 0.91, makers raising their Up bids), before our Binance feed showed the jump;
      `adv1_bp` 1.0 would have stopped it.
    - It matched at 0.23, after the flip. Up won by 0.56 bp.
  - Why the loss was that big: the live FAK BUY is a DOLLAR budget (shares x limit; `LiveTaker.buy` -> `place_market_order(amount=...)`).
    At 0.23 it bought 158 shares instead of 40: -$38.36 instead of -$9.70 at the planned 40.
  - The same on 11 Dec 18:24 UTC: Sniper XRP 5m, +24 bp in the last 10 s, filled at 0.27, 55 shares instead of 15, -$15.61 (-$4.23 at the
    planned size). The Sniper has been OFF since then (its day stop); `/restart pmbot-lock-99-live` is the owner's call.
  - All live windows 6 Nov - 12 Dec (union of the `settles.csv` versions): 11 fills >= 5 c below the rule's lowest ask, 8 won / 3 lost.
    - Result -$43.06, vs -$11.03 at the planned share count: +$32 (losses $41.47 smaller, lucky cheap wins $9.44 smaller).
    - They won 8 vs 7.15 priced: no edge on the extra shares, so on average ~0. Capping is a cut of big losses, not income.
  - Proposal (owner's word; live order code): never hold more than the planned shares.
    - Option 1, sell the excess at once: the lock bots have no live sale code yet, and the on-chain lag of 2-5 s may block an immediate sale.
    - Option 2, a share-sized order: the SDK's FAK / FOK BUY is in dollars only, and a GTC / GTD limit leaves a resting remainder.
  - Tools: `reports/131_tools` (public trades, Gamma, Binance; wallets only as hash tags).
  - Section 7 (owner: "остановили ступени до нового дня, что это даёт?"): 15m Ступени did NOT stop on 12 Dec (two wins first, the
    day was -$33.68 of its -$36 stop; it won 4 more windows, +$9.71); only the Sniper is off (its -$14 stop = the first loss; at the
    planned 15 shares the XRP loss -$4.23 would not have stopped it). Losses do not bunch within a UTC day (`cluster.py` on the union of
    daily `settles.csv` versions: Ступени family 621 windows after a day's first loss, 53 lost vs 57.2 expected; the 0.98-0.99 family
    42 / 0 without the closed 5m early paper). The 15m Ступени -$36 stop fires about once in 24-52 days and costs $0.06-0.15 a day
    (`stop_mc.py`); a -$76 stop changes nothing in money. Keep the stops: they cost little and stop a broken day after one big loss;
    the real cost is the manual restart of a stopped live bot (`killed_for_good` refuses a start on the day of the stop).
- **`reports/132_brother_fewer_losses_check.md` (12 Dec, owner: "брат провёл исследование ... уменьшить проигрыши, проанализируй гит";
  analysis only, nothing changed)**: the brother's reports 127 (BTC band 0.991-0.995 for the early sniper, branch
  `claude/fewer-minuses-127`, 704 tests green on 12 Dec, a fast-forward on today's main), 128 (no insurance adds money) and 130
  (losses not predictable; they bunch inside one slot) checked on the fresh public tape 6-12 Dec (out of sample for both).
  - BTC (Binance z >= 3.25, LAG 4, 300-120 s): 0.985-0.990 40 entries / 0 lost / +1.01 c / +$1.83 a day at 30 shares; the band
    47 / 0 / +0.60 c / +$1.27 (LAG 2: +$2.18 vs +$1.24). Our 48 live BTC windows (+$13.86): a seller at 0.991-0.995 in 30 (median 185
    shares) -> ~$9.6 with the band. The band is insurance: ~$0.6-0.9 a day in a calm week, one avoided BTC loss = ~$31 (30 shares +
    the day stop of ETH / SOL / XRP), break-even one avoided loss per ~34-52 days (live: 2 in the first 23 days, 0 in the next 22).
  - Near miss 9 Dec 21:40 UTC (also in the brother's report 128): ETH -85 bp on Binance in 15 s and back (Up won by 1.1 bp); the
    paper twin lost ETH at 0.99 (5 shares), the alt paper lost BNB in the same slot, the live FAK found no seller at 0.99 (luck).
    Not a BTC case: the day stop is the protection.
  - MERGED INTO MAIN 12 Dec evening on the owner's "Вливай в мейн" (REAL MONEY): the brother's band (BTC 30 shares, one entry, only
    0.991-0.995; review: >= 3 BTC losses in 150 band entries; the old rule's shadow = `ask_too_low` in the journal) + reports 129,
    131, 132. Next: the share cap of report 131 in this branch, main only on the owner's word. Ступени and ETH / SOL / XRP unchanged.
  - 12 Dec: Ступени live stopped by its day stop at 14:33 UTC (second loss, SOL -$19.15, day -$43.12; 37 entries / 2 lost / +$22.74
    since the 40-share raise, report 124's back-off not hit); the owner restarts it on 13 Dec. Real money 12 Dec -$31.74.
- **`reports/133_excess_shares_sale.md` (12 Dec evening; the share cap of report 131; live order code, REAL MONEY: in main since
  14 Dec ~10:00 UTC on the owner's "Бери уже его запускай, посмотрим как оно будет")**: `execution.excess_sell` (on in `lock15_live.toml`, `lock15_early_live.toml`,
  `lock_99_live.toml`; off in every paper config, a test checks it).
  - What it does: after a live FAK entry (not a hedge) the shares beyond the planned count (`floor(got - planned)`, >= 5 and >= $1.05)
    are sold at once. The sale:
    - one FAK SELL at >= min(fill, best bid) - 0.10 (>= 0.01), via `TakerLiveBroker.place_fak_sell`;
    - retried every 0.5 s only on "not enough balance / allowance" (the purchase is still settling on chain) or no bid;
    - <= 30 s, never in the last 2 s; the kill file stops it; any other answer or an unknown outcome = no second order.
  - Signed with `create_market_order` + `post_order`, NEVER `place_market_order`: its allowance recovery would send an on-chain
    approval from the wallet. A missing approval only stops the sale (`no_allowance`).
  - A sale is a negative entry like `stop_price`'s. Journal: `lock_excess`, `sale_*`, `sale_balance` (one read-only balance /
    approval check), `lock_excess_sale`, `lock_excess_done`, `lock_excess_result` (`saved` vs holding). Telegram "✂️" (live only);
    report_journal.py `excess_report`.
  - Insurance, not income. Expected cost ~2-4 c a sold share (spread + fee), ~$0.15-0.30 a day at today's sizes. Five past windows
    (6 Nov - 12 Dec) at today's sizes: hold +$22.15 vs sell +$16.06 (one lucky 12 Nov flicker); at those days' sizes +$11.81.
    12 Dec BTC -$38.36 -> -$25.97, not -$9.70: the shares are sellable only seconds later, when the price is lower still.
  - A share-sized entry (GTC limit + cancel) was NOT built: its unfilled part would rest at the full limit while the market turns.
  - Unknown until the first live case: how soon bought shares can be sold, and whether the wallet can sell at all (the bots never
    sold). Review after 3 live cases: never sold -> off (`excess_sell = false`) or the owner decides on the wallet approval.
- **`reports/135_steps_loss_14dec.md` (14 Dec, owner: "опять ступени в минус ушли ... почему ... что с ними делать дальше";
  analysis only, nothing changed)**: 15m Ступени lost ETH 00:45-01:00 UTC (Up 42.82 @ 0.85 ~40 s before the end, bottom tier
  p 0.93-0.95 @ <= 0.91, budget $36.40; Down won by 0.23 bp; -$36.78 = day stop on the day's first window; it resumes by itself at
  00:00 UTC 15 Dec, first stop day in a row). A coin-flip window (ETH +-5 bp around the strike, the market's Up 0.07 <-> 0.98 four
  times in the last minute); calm minute before the entry (Binance 1 s sigma 0.6 vs 0.77 bp an hour), 1.07 bp after. The old fixed
  2.5 bp shock pause would have blocked it; the volatility pause (reports/58) let it through, but entries after a > 2.5 bp jump in
  the run reports since 23 Nov are 35 / 1 lost vs 86 / 3 (`135_tools/shock_runs.py`): keep it. Live by tier since 16 Nov
  (`135_tools/tiers15.py`, tier from the budget = planned shares x cap): 181 windows / 7 lost / +$28.81 (+$56.76 at the planned
  shares); p 0.93-0.97 +$54.82 at planned, p >= 0.97 -$14.12 (the brother's replay: +3.97 c vs +0.19 c): never drop the bottom
  tier. 40-share era 42 / 3 / +$6.29 (+3.0 c a share at planned; P(>= 3 of 42 | 4 %) 22-27 %); the report-124 back-off (>= 4 in
  the first 40) not hit; next check at 100 entries (< +1 c a share -> 20). Owner 14 Dec: "Бери уже его запускай, посмотрим как оно
  будет, может это случайность ... если так будет и дальше то будем что то делать": the excess sale (reports/133) went to main,
  Ступени unchanged; "if it goes on" = that check at 100 entries, then the options (no XRP, reports/123; 20 shares).
- **`reports/137_day_fuse_14dec.md` (14 Dec, owner: "за 2 дня -100$ ... предохранители что бы такого не было ... если работает выкладывай";
  REAL MONEY, only stricter; sizes and entry rules untouched)**: the SHARED DAY FUSE of the real-money lock units: `risk.peer_state_files` +
  `risk.peer_loss_limit = 30` in `lock15_live.toml`, `lock15_early_live.toml`, `lock_99_live.toml` (`LockBot.peers_day_pnl` / `wallet_day_pnl`,
  `can_enter` -> `peer_stop`): no new entry while the unit's day PnL + the peers' day PnL (their state files, read every 2 s) <= -$30, until
  00:00 UTC; no kill, no stop streak, a broken peer file never blocks; journal `peer_stop` once a day -> Telegram "🧯". The early sniper holds
  TWO windows of a slot at most (`max_open_entries` 3 -> 2, `max_open_usd` 150 -> 100; twins `lock15_early`, `lock15_early_stop` mirror it):
  coins lose together in one slot (11 Dec research: 3 slots vs 0.2 expected; 14 Dec SOL + XRP -$54.48), worst slot -$148.5 -> -$99. On all 965
  real settles (`reports/137_tools/fuse.py`): +$22.47 -> +$69.87, worst day -$87.58 -> -$36.55, but that is two events (12, 14 Dec): an
  insurance against a second loss on the same day, expected cost = the wins of the rest of a loss day; it does not stop the first loss. Real
  money since the 8-10 Dec size raise: -$12.93 on 197 windows, all time +$22.47 on 965 = about zero; the size of a loss is the size of an entry
  (the owner's call). `reports/136_early_loss_14dec.md`: the 14 Dec early-sniper loss; `lock.shock_sigmas` in `decide_early` exists and is OFF.
  Review after ~30 days or 5 fuse days; off = `peer_loss_limit = 0`.
- **`reports/138_early_min_size_14dec.md` (14 Dec eve, owner: "сделай как считаешь нужным ... что бы мы проигрывали меньше"; REAL MONEY,
  only smaller)**: the live early sniper buys 5 shares on every coin (`asset_shares = { btc = 5, eth = 5, sol = 5, xrp = 5 }` in
  `config/lock15_early_live.toml`; `shares` stays 50 and the paper twins keep 50 / BTC 30, the twin tests compare everything but
  `asset_shares`; `notify.limits` prints "5 акций"). Why: 965 real windows by unit - Ступени 15m +$44.47 on $1 901 (mean +5.3 % a window,
  95 % interval +1.7..+8.8 %, the only proven plus), early sniper -$9.89 on $7 874 (+0.05 %, -0.9..+0.75 %; it needs < 1 loss in 107
  and has 1 in 110) with 69 % of the turnover. Checked and NOT changed: Ступени "cheap fills" (fill >= 3 c under the seen ask: 29
  windows, 6 lost, -$63; the other 208: 5 lost, +$107) are about zero at an equal stake, the excess is already sold (reports/133);
  coin / p / second / hour splits are noise on 11 losses. Sizes back (`{ btc = 30 }`) on the owner's word only. Tools: `reports/138_tools/`.
- **`reports/139_long_early_live_14dec.md` (14 Dec eve, owner: "запускай все их тогда на реальные деньги и будем смотреть и пробовать";
  REAL MONEY, paper -> live on the owner's word)**: three LIVE measurement units `pmbot-lock-1h-early-live` / `-4h-` / `-1d-`
  (`config/lock_{1h,4h,1d}_early_live.toml`) = the frozen rule of their paper twins on BTC / ETH / SOL / XRP, 5 shares, one entry a
  window, two open windows, the first loss ends the day (resume 00:00 UTC, hold_streak 2), and the shared -$30 day fuse now lists all
  SIX live state files. The loader (`LIVE_LONG_SHARES = 5`) refuses anything bigger on 1h / 4h / 1d windows: zone early, <= 5 shares,
  <= 2 open windows, max_usd_per_entry and daily_loss_limit <= 5 - growing it is the owner's decision after the measurement. Basis:
  paper 3-14 Dec on the four coins 99 + 63 + 16 windows, 0 lost (7 coins: 258 / 0, +$21.72) - NOT a proven plus (0 of 178 cannot tell
  0 % from ~1.7 %, break-even ~1 %; a paper fill is easier). Review at ~100 real windows (fill share vs paper), size talk not before
  ~300. Started once by `START_ONCE`.
- **`reports/141_early_binance_confirm.md` (14-15 Dec, owner: "Там еще один минус произошел"; written as 136, renumbered after the
  brother's 136-140; PREPARED in the branch, live entry rule = REAL MONEY: main only on the owner's word)**: the live early sniper lost
  the 13:00-13:15 UTC slot (Down at 0.99: ETH 50
  won, SOL 50 lost by 1 bp, XRP 5 lost by 4.6 bp; -$54.02, day stop, resumes 00:00 UTC; real money 14 Dec -$87.58 at 14:00).
  - Cause: the rule's z is Chainlink's lead over a 1 s Chainlink sigma, which lets in entries whose Binance lead is weak on the
    minute scale. z_h = Binance lead (strike = mean of Binance [T-62, T-3]) / (sigma of 60 s Binance returns over the last hour,
    per sqrt(s) x sqrt(tau0 + 19.5)); the 1 s Binance sigma is NOT used (SOL's $0.01 step = 1.75 bp inflates it). Today SOL z_h 1.99
    (the weakest of 282 live entries since 30 Nov), XRP 2.66, ETH 2.75 (won). Reports 107 / 122 replayed the live rule as Binance 1 s
    z >= 3.25 (the same NUMBER of entries, not the same entries): by z_h, 18 of 41 live ETH, 69 of 78 SOL, 29 of 42 XRP entries
    were weaker than that; all 3 live early losses since 30 Nov among them.
  - Replay of two months (16 Oct - 15 Nov, 16 Nov - 13 Dec; first public purchase, live bands and limits, LAG 4, an upper bound),
    ETH + SOL + XRP: z_h >= 2.0 (~ the live rule) 0.97 % / 1.16 % lost, +$243 / +$17; z_h >= 2.7 0.24 % / 0.55 %, +$327 / +$129,
    2.4-3x fewer entries; knee 2.6-2.7 in both months, money peak 2.7-2.8; the weak coin changes by month (no coin to drop); BTC in
    its band neutral (no gate). Live since 30 Nov: 63 of 161 ETH/SOL/XRP entries under 2.7 (incl. both losses, -$37.58 together =
    -$54.49 + $16.91 of wins: ~$1.1 a day of skipped wins), the other 98: 0 lost, +$23.05.
  - Built: `lock.asset_bn_z = { eth = 2.7, sol = 2.7, xrp = 2.7 }` (zone early only) in `lock15_early_live.toml` + twins
    (`lock15_early`, `_alt`, `_stop`); `decide_early` checks it LAST (`why = bn_z`, no inputs = `bn_z_na`, fail closed);
    `LockBot.bn_confirm_loop` (side loop, only when the key is set): minute sigma per coin from data-api.binance.vision 1 m
    klines every 60 s (20 s after a failure, unused when > 5 min old), the window's Binance strike from the bot's own seconds
    (`bn_strike`) else 1 s klines of [T-70, T-3] (journal `bn_strike` `src = "klines"`); strikes kept in the state file; journal
    `z_bn`, `lead_bn_bp`, `sigma_m_bp`, `bn_zmin`. `lockmodel.minute_sigma` (moved from above.py). Tests: test_lock_bn_confirm.py;
    the restart test of test_lock_night_review.py had a wall-clock-second flake (~1 in 25, also in main): fixed.
  - Stop 0.80 re-checked: with the gate ~0 in money, halves the worst day, needs a day stop a sale does not trip: stays on paper
    (exam ~25 Dec). Review of the gate: 3 losses in the first 150 gated ETH/SOL/XRP entries -> review (2.8-3.0 or the coin).
  - 15 Dec (section 7): merged with main (the brother's 5 shares a coin, two windows a slot, -$30 shared fuse). The brother's report
    136 replay (Binance 1 s z >= 3.5: 0.26 % vs live 0.91 %, "maybe bad luck") measured the STRONG entries; 116 of 161 live ETH/SOL/XRP
    entries since 30 Nov were below the 1 s z 3.25 level and held both losses. At 5 shares / 2 windows (`GATE_M=2 GATE_SHARES=5`
    gate_scan.py): from 2.0 0.96 / 1.29 % lost, +$23 / -$8 a month, 16 / 17 losing days; from 2.7 0.25 / 0.58 %, +$31 / +$11, 2 / 3.
    At 5 shares it is about which rule the live journal measures for report 138's size decision (t ~ 2 after ~200 windows at 0.25 %
    lost, ~600 at 0.4 %, ~1 900 at 0.6 %, never at 0.9 %), not money. 1h / 4h / 1d live units untouched (studied on 15m only).
- **Reports 142-152 (16-18 Dec, a Codex session on the owner's word, REAL MONEY)**: every live unit requests <= 5 shares
  (`risk.max_request_shares`); a shared budget of the five live units checked BEFORE the order (`pmbot/bot/day_budget.py`): $10.70 a UTC
  day (`peer_loss_limit`), $10.70 open at once (`peer_open_limit` = two 5-share positions for the whole fleet) and $40 below the best
  combined UTC day close since `capital_since = "2026-12-18"` (`capital_limit`; NO reset: at -$40 every live unit stops buying until a
  config change, and nothing is sent to Telegram, only /status "запас" shows it); Ступени `risk.min_signal_p = 0.95`; Ступени
  `bn_reference_ms = 0` (the Binance reference of the Chainlink nowcast was taken 999 ms after the Chainlink stamp); a recheck of the
  signal right before the order (b644116d); `/trades` coverage; `quote_trace` (book at +100 / 300 / 800 ms). Its local files:
  `audit-2026-12-16/` next to the repo (CONTINUE.md, live/RESULT.md).
- **`reports/153_brother_codex_review_18dec.md` (18 Dec, owner: "зайди везде и прочитай что он там делал ... зарабатывать по 50$ в день";
  docs + `reports/153_tools`)**: all-time journals: Ступени live 259 windows / 15 lost / -0.47 c a share, early 15m live 489 / 4 / -0.09 c,
  1h / 4h / 1d paper 336 / 0 / ~+1 c on thin books; $50 a day is not in these markets at the ~$315 wallet. On NEX (since 14 Dec) a FAK on the
  held 15m / 5m / 1h markets takes as long as before (p50 245 -> 249 ms), a 1d FAK 63-81 ms; the CANCEL of a resting order on NEX was never
  measured. Owner 18 Dec: "ну давай замеряй мейкер" -> `pmbot-latprobe` (reports/119) runs once more (REAL ORDERS: BTC 5m, 5 shares at
  0.05-0.10, >= 20 c under the bid, <= $1 resting, stops at 3 fills / $1.50): sessions 19 Dec 14-16 and 21 Dec 14-17 UTC, output
  `data/latprobe-nex` (the old engine's 7 Dec run stays in `data/latprobe`), START_ONCE `pmbot-latprobe@nex-1219`, out of RETIRED /
  STOP_LIVE. NEX fixes in `MakerLiveBroker`: open-order reads never by `asset_id` alone (HTTP 400 "asset_id requires market" since
  14 Dec: `note_market` + asset_id + market, else one unfiltered read counted by token), "could not process order" on a place and
  "could not cancel order" on a cancel make the token suspect (the order may rest) instead of "refused" / "gone". Rule written before the
  data (report 153 section 7): median cancel after a >= 2.5 bp spot move <= 100 ms and p90 <= 250 ms -> the maker back on the honest
  paper with the new tables; >= 200 ms -> the maker is closed for good. Do NOT push to main inside those sessions.
- **`reports/154_stakes_19dec.md` (19 Dec, REAL MONEY, owner: "брат сделай 2 пункта по красоте и запусти что бы начали зарабатывать
  уже")**: Ступени (`lock15_live.toml` + twins `lock15_tier`, `lock15_alt`) BTC / ETH / SOL 15 shares on a calm entry, 5 within 3 s of a
  Binance guard block (`big_shares` 15, `shares` 5), XRP 5 (`asset_shares`; 2 near a guard), `max_request_shares` 15, personal day stop
  16 (one 15-share loss keeps the day); the live 1h / 4h / 1d early units 10 shares (= paper twins; `LIVE_LONG_SHARES` 5 -> 10, $10 an
  entry, $20 open, the first loss still ends a unit's day); all six live configs: `peer_loss_limit` 25 and `peer_open_limit` 32 (were
  10.70), `capital_limit` 40 unchanged. NEW: `LockBot._capital_alert` journals `capital_stop` ONCE for the fleet (marker
  `data/state/.capital_stop-<since>-<limit>`, the other units `capital_stop_seen`; alerts.py + notify: "🛑 Сработал лимит просадки") when
  the realized drawdown leaves no room for 5 shares; it never touches a buy. /status shows the sizes live really asks. Evidence: Ступени
  (p >= 0.95) calm BTC / ETH / SOL 66 / 1 lost / +5.4 c a share, near a guard 32 / 2 / +1.2 c, XRP 19 / 2 / -3.6 c; slow paper 358 windows
  + live 30, none lost. Reduced orders: a loss of a budget-cut entry is judged at its requested size (two Ступени losses in a day stop the
  fleet); on the 22 Ступени entries since 14 Dec the new limits give 15 shares to 17, 14 to 1, none to 4 (others held $21-26). Back to 5:
  Ступени at 2 losses in the next 30 entries; slow at the 2nd loss in 100. Checked and NOT worth doing: chasing missed FAKs (missed windows
  lose 16.5 % vs 5.8 % entered), the early 15m at 0.99 (451 / 4 / +0.02 c), the 5m Sniper (81 / 1 / +$1.25), the paper stop sale (6 sales,
  -$3.79 vs holding, exam to 25 Dec). Tools: `reports/154_tools`. The mechanics tests of the 17 Dec numbers pin them explicitly
  (`tests/test_shared_budget.py` `current(legacy=False)`); the live numbers are in `test_19dec_*` and `test_all_live_peers_use_the_same_scope`.
  Section 7 (11:40 UTC, REAL MONEY, owner: "если ты уверен в этом и знаешь что так будет лучше то делай брат"): `peer_loss_limit` 25 -> 32
  (= the open limit) in all six live configs: two 10-share 4h / 1d positions ($21, held up to 2 h) left Ступени no day room in 9 % of
  the 15m closing minutes (7.5 days of paper: avg 13.4 -> 14.3 shares). BNB / DOGE / HYPE on the live slow units were NOT added: through
  the live two-window cap they take BTC / ETH slots (paper since 4 Dec +$2.65 in 15 days, the daily lane negative; books ~10 shares).
- **`reports/155_maker_nex_probe.md` (19 Dec, owner: "че там решилось с мейкером?"; PAPER, no money)**: the first NEX session of
  `pmbot-latprobe` (19 Dec 14:00-15:58 UTC, a Saturday: 481 places / 320 cancels, 0 refusals / errors) PASSED the rule of reports/153
  section 7: cancel after a >= 2.5 bp spot move 48 ms median / 63 ms p90 (old engine 7 Dec: 444 / 1459; calm 40 vs 196 ms; place 48 vs
  331 ms), i.e. faster than the 150 ms taker hold. Done: `paper.HONEST_PLACE_MS_NEX` / `HONEST_CANCEL_MS_NEX` (per bucket the max of its own
  and the pooled quantiles, `reports/155_tools/nex_tables.py`), `execution.paper_latency` "old" (default) | "nex" (honest paper only),
  PAPER units `pmbot-maker-v2n` (= maker_v2h, the live-capable v2 rule) and `pmbot-maker-v8n` (= maker_v8, the ladder; paper only),
  START_ONCE, NOT in `notify.PAPER_MAKERS` (owner 8 Dec: no permanent maker reports). Rebuild the tables after the Monday 21 Dec
  14-17 UTC session. Verdict (written before the data, report 155 section 4): `reports/116_tools/verdict.py data --units v2n,v8n`, look 1
  at >= 300 windows with fills and >= 2 UTC days: PASS = mid >= +0.5 c, out >= 0, full >= +1 c at t >= 2.5, no day > 60 % -> propose a live
  v2 test (5 shares, $20 total loss budget, $10 day stop) on the owner's word; mid < 0 and out < 0 -> the maker is closed for good.
  CLOSED FOR GOOD 23 Dec (report 155 section 5, owner: "Да, выключай бумажных мейкеров"): `pmbot-maker-v2n`, `-v8n`, `-v2nx` are in RETIRED.
  19-23 Dec on paper: v2n 759 windows / -$376 / -3.5 c a share (t -6.6), v8n 872 / -$348 / -2.5 c (t -2.8), v2nx 726 / -$343 / -3.3 c (t -6.2),
  every one of 15 bot-days negative, the book 60 s after the fill -2..-3 c. The futures signal + the first-tick pull changed nothing (702 common
  windows, t 0.65): the loss is who sells to us, not milliseconds. Do not propose a maker again.
- **`reports/156_maker_nex_fast.md` (19 Dec evening, owner: "подумай что бы мы заработали ... сделай что бы было как по настоящему, можешь
  там 2$ использовать на тесты"; PAPER, no money)**: first 71 min of v2n / v8n (15 / 20 fills, markout 5 s -4.8 / -1.7 c, noise). Checked:
  the exchange's WS timestamps are 12 ms (median) before our receive time, server NTP ~0 (`reports/156_tools/wsclock.py`), so the honest
  broker may compare exchange trade times with our cancel times; the 150 ms taker hold is still on (our live FAK since 14 Dec: 231 ms
  median filled, 209 ms unfilled). v2n's late cancels (5 of 16 fills, like 6 of 16 on the old engine) mean takers decide >= ~100 ms
  before our decision pass (up to 273 ms, it waits for its own calls; the v2 gate 0.5 bp / 3 s and the 4.3 bp pull fire too late).
  PAPER A/B `pmbot-maker-v2nx` = `config/maker_v2nx.toml` = v2n + `lock.fair_feed = "futures"` + NEW `maker.stale_c = 0.005` (FairMaker
  only, default 0 = off in every other unit: the urgent guard pulls a bid on the FIRST tick after which the side's fair value is below
  bid + stale_c, and no bid is placed closer than that; cancel why "stale", report group "gate"); START_ONCE, not in PAPER_MAKERS, same
  Nice / CPUWeight as v2n; `tests/test_maker_nex_fast.py`. Rule before data (section 3): at v2n's verdict look, on common windows, stale
  share >= 1/3 lower AND mid +1 c with t >= 2 -> the live test proposal uses v2nx's settings; else v2n stays the candidate. The owner's $2
  were NOT spent: a 5-share maker window is +-$2.5, a $2 test ends before it shows anything (keep them for the live test after the verdict).
  Section 5 (evening research, public data): NEX gave nothing to small makers on BTC / ETH / SOL / XRP 5m and 15m (the top-10 grew, the
  tail lost its edge), the after-end pool is ~$700/day at 0.999 (ours $1-4), mention markets ~$300/week for everyone; own race recording
  (`reports/156_tools/race_rec.py` + `race_an.py`, 67 moves >= 2 bp): our taker would arrive ~6th (8.3 orders ahead, background 1.4) and
  the trades at our arrival earned ~0 after fees -> the interceptor stays closed unless the Monday 21 Dec 14-17 UTC repeat (transient
  timer `race-rec-1221`, /tmp/race-1221) says otherwise.
- **`reports/157_steps_few_trades_speed.md` (20 Dec, owner: "почему ступени так мало работают?", "почему кто то быстрее нас?", then
  "если это нам поможет выигрывать а не проигрывать ... если мы улучшим время и нам поможет то давай сделаем"; REAL MONEY, timing only)**:
  - Few buys = the market: in the closing minute 97 % of windows are decided but the winning side has no ask 60-85 % of that time.
    Windows the rule wanted: ~12 a day (7-17 Dec), ~8 (18-20 Dec); ~3 a day blocked by `risk.min_signal_p` 0.95, ~1-1.5 FAK misses.
  - Equal stake since 16 Nov: the p .93-.95 zone is the best tier (98 / 6 lost / +4.27 c, t 2.0; its -$43 came from 158 / 43 / 40-share
    losses); the 14 signals the floor blocked since 17 Dec all won. Its return at 5 shares is the owner's call, NOT done.
  - Races (`reports/157_tools`): fill share 47 % / 53 % / 40 % (old engine / NEX / since the 17 Dec reservation + recheck, which take
    18 ms median, p90 ~44, before the post); the close zone decided on a 50 ms timer; ~10 rival wallets recur.
  - The windows of the races lost since 16 Nov won 103 of 106 (+4.0 c / +7.0 c a share vs +2.5 c for our first-order fills), so
    winning more races adds good windows.
  - DONE: `lock.close_react = true` in `lock15_live.toml` + `lock15_tier`, `lock15_alt`, `lock_1h_tier` (default false; the loader
    allows only zone close / taker). The close-zone loop wakes at once on a new Binance mid (`_on_tick`), a new Chainlink print
    (`State.on_cl` from `polybolt_feed`, `_on_cl`) or a new ask at or under `close_wake_cap` (= exactly where `decide()` buys) of a coin
    whose closing minute can still enter (`_hot`, `_caps`).
  - Guarantees: passes at most every `CLOSE_MIN_GAP_S` 5 ms, the 50 ms timer stays, the decision is unchanged.
  - Journal: `wake` in lock_state / lock_entry / lock_miss; `stats.wake_move / wake_cl / wake_book`. Tests:
    `tests/test_lock_close_react.py`.
  - Review after >= 30 orders: keep if the fill share >= 47 % and equal-stake losses <= ~6 %; off at < 40 % or 2x `lag_over_100ms`.
  - Also found: the Binance freshness checks blind XRP / SOL 4-15 % / 2-8 % of the closing minute (Binance silent = unchanged); the
    server steal ~30 %.
- **`reports/158_chainlink_key_21dec.md` (21 Dec, owner: "снова проигрыши и проигрыши ... не должно так быть же"; in main since 22 Dec
  together with report 159)**:
  - 21 Dec 16:57 UTC: early 15m + 1h (BTC Down, the same millisecond) and 4h (SOL Down) bought 2.5 min before the 17:00 close; crypto
    rose ~0.5 % in 100 s: -$20.83 (day -$15.23). One bet bought twice: since 3 Dec 11 of 342 live bets shared coin + side + closing
    second, the second lane earned +$0.74 on the won ones. Early lanes live since 15 Dec 202 / 3 / -$10.67 (~0 edge).
  - From ~17:00 UTC 21 Dec the WHOLE FLEET IS BLIND: PolyBolt serves Chainlink prices (spot and TWAP) only with the user's own Chainlink
    API key in the first auth frame (`chainlink_api_key`; error `chainlink_key_required` 4010; SDK 0.16 only times out). Free key:
    https://institutional.polymarket.com/request-chainlink-api-key (the owner applies); paid Chainlink Data Streams >= $150 a month.
    The value is the Data Streams Username. Pyth / Binance stay keyless; Gamma `priceToBeat` stays public.
  - Code: `feeds.chainlink_key` / `install_chainlink_key` / `chainlink_spec` (env `PMBOT_CHAINLINK_API_KEY`; SDK 0.16 has no field, so
    the key goes into its auth frame; the wire format of 0.16 and 0.24 is otherwise identical), `execution.cl_blind_alert` (only
    `lock15_live.toml`): `cl_blind` / `cl_back` alerts after `CL_BLIND_S` 120 s (`lock.cl_blind_step`). Tests: `tests/test_chainlink_key.py`.
  - Plan B measured, not built: Pyth through PolyBolt vs the published strike (recorder `pythcl-rec-1221`, /tmp/pythcl-1221; first window
    Pyth -0.07..+0.65 bp, Binance ~+10 bp); pre-registered rule in report 158 section 4.
- **`reports/159_pyth_instead_of_chainlink_22dec.md` (22 Dec, owner: "так что брат может решим вопрос с ботом нашим или нте?", then "ну доавбь
  pyth и запусти проверим", 23 Dec "давай включай и сделай по красоте"; code + paper twin in main since 22 Dec; REAL MONEY since 23 Dec: the live
  15m steps `lock15_live.toml` run on Pyth with `cl_feed = "auto"` and `pyth_max_shares = 5`, all other rules and limits unchanged)**:
  - `execution.cl_feed = "pyth"` | `"auto"` (Chainlink with `PMBOT_CHAINLINK_API_KEY`, else Pyth): keyless Pyth prints of PolyBolt moved onto
    the Chainlink scale by `pmbot/pythref.py` `PythRef` (offset = median gap of the last 6 five-minute windows to the published strike,
    0.75 s shift, the measured error as noise in `prob_up` / `early_z` via `basis`). The strike is ONLY the published one, never from
    Pyth. No offset (first ~15 min of a cold start, Gamma silent 45 min) = no price = no entry. Journal `pyth_gap`, status `stats.pyth`.
  - `gamma.fetch_strike(slug, n)`: Gamma caches an answer per URL for 5 min; with a new `n` the 5m `priceToBeat` is there 22-27 s after
    the start. It equals the 15m / 1h / 4h / 1d strike of the same start (208 of 208).
  - The report-158 rule FAILED on 24 h (XRP clearly); replay of the closing minute on 11 488 windows with Binance as a worse stand-in
    (`reports/159_tools/replay.py`): p >= 0.95 lost 0.45 %, p >= 0.99 0.09 %. Fresh-data rule: report 159 section 4 (>= 400 windows).
  - CHECK of 23 Dec 12:34 UTC (816 windows, one look): FAILED on one point of four. p >= 0.99 lost 3 of 758 = 0.40 % (limit 0.3 %): one market-wide jump
    of 19-32 bp in 3 s (11:54:06 UTC) on BTC / ETH / XRP at once, not an error of Pyth. p >= 0.95 6 of 794 = 0.76 %, error > 3 claimed 0.49 %, twin
    100 % / 268 of 268 strikes. Pyth's own close named the wrong winner in 5 of 816 windows, all closer than 0.5 bp (report 159 section 7).
    The owner was told that the point failed and switched the steps on anyway. Back to `cl_feed = "polybolt"` at 2 losses in the first 20 live trades on
    Pyth; 15 shares again only on the owner's word, to be proposed after 30 trades with <= 1 lost. The early snipers stay on Chainlink (wait for the key).
  - Telegram: `notify.price_feed` (the bot's choice of the price: "pyth", "chainlink", "" = waits for the key) feeds /status and the start message;
    `lock.PYTH_WARM_S`: the first ~16 min of a cold start on Pyth are not an outage for `cl_blind`.
  - FOUND at the switch: after two blind days the whole move came back as a one-second return (ClSigma 11.6 bp instead of ~0.6). `lock.SIGMA_GAP_S`
    300 s: a longer hole in the prints starts ClSigma over (then 15 min without entries); a saved sigma without `gap_s` is not restored.
  - `PythRef.watch`: Pyth repeating one price >= 2 s while Binance moved > 2 bp = frozen, the coin is not traded for 65 s (`why = pyth_frozen`,
    status `stats.pyth_frozen`). Calm-market pauses of 3-15 s are normal (SOL).
  - FOUND: a blind bot burned up to 80 % of a core (`bn_reference` walked 20 000 ticks for a day-old print on every pass; load 8 on 4 vCPU,
    late wake-ups 1 300-2 700 an hour instead of 20-35). `BN_REF_MAX_MS` 60 s ends it; no decision changes.
  - No key at all (report 159 section 6): Pyth stays; the next fallback is Binance (its replay is the table above; not built). Do NOT read the
    Chainlink reports that GMX's public API carries: Chainlink's rules want every consumer on its own credentials.
  - `execution.pyth_max_shares` lowers entries while on Pyth. An inflated error is not "safer": it delays the 15m steps' entries by 1-2 s.
- **`reports/160_pyth_paper_and_check_23dec.md` (23 Dec, owner: "нам врятли одобрят чейлинк поэтому нужно подключить pyth", then "Посмотри еще
  или брат нечего не сделал и что сил нет то выкладывай на сервер"; the rest of the fleet after the switch of report 159)**:
  - PAPER: `cl_feed = "auto"` in every running paper lock unit (`lock15_early`, `_alt`, `_stop`, `lock_1h_early`, `lock_4h_early`, `lock_1d_early`,
    `lock_1h_tier`, `lock_99_sigma`), so the paper exams go on; the paper twin of the 15m steps `pmbot-lock-15-tier` is a systemd unit again
    (START_ONCE `@pyth-1223`, AUTOSTART; the twin of report 159 was run by hand and is in no report). HYPE has no Pyth price on this socket: not
    bought. The live early units stay `"polybolt"` = they wait for the Chainlink key.
  - REAL MONEY, only smaller: `execution.pyth_max_shares` caps the FINAL size of an entry (`LockBot._size`, after `asset_size`). Capping the [lock]
    numbers had dropped XRP's own size: within 3 s of a Binance guard block the live steps would have asked 5 XRP shares instead of 2.
  - `scripts/pyth_check.py` (hourly from `push_reports.sh`, until 30 Dec, numbers only) repeats the tools of report 159 on the server's recording and on
    the prints the twin journals itself (`execution.pyth_journal`, `pyth_prints`: this unit only) -> server-reports `pyth/check.txt`. It only
    watches: the one look of the rule was the brother's on 23 Dec. Read it before 15 shares are proposed. Pyth price series never go to the
    public branch.
  - The first 5 h of the live steps on Pyth: no trade, 74 of 80 windows blocked by a Binance guard; the same as on Chainlink (20 Dec evening 73 of 80).
  - Live rehearsal without exchange keys: `reports/160_tools/smoke.py` (real books, strikes and Binance, the Pyth socket played by Binance mids).
  - Deployed 23 Dec 19:18-19:35 UTC, checked at 20:02 (report 160 section 7). `pyth/check.txt` of that evening also lists test files of the auto-update as
    recordings / journals: fixed in the branch (`pytest-of-*` folders skipped, a real-money journal is labelled "live").
- **`reports/161_daily_markets_without_chainlink.md` (23 Dec evening, analysis + `reports/161_tools`; nothing changed on the server)**: `pmbot-range` and `pmbot-above`
  decide and settle by Binance, no Chainlink needed. Paper 143 markets / 0 lost / +$663.55, but by the minute prices of Binance 2023 - Oct 2026 (4 coins) a bet of
  their rules loses about 1 in 100-110 (z 2.5 at 120-90 min before the end 2.40 %, at 30-10 min 1.11 %; a normal distribution would promise 0.13 % at z 3: use the
  table of section 2, never Phi). Public tape 5 Nov - 22 Dec: outcome by Binance right in 4224 of 4224 markets; prices 30 and 60 s old give the same edge (not a
  speed race). At 10 shares, one bet a level (an "above" strike and a range boundary at one price are ONE bet: 18 Dec ETH 1,500 lost on both), $60 in the market:
  paper rule + a margin >= 0.5 c against the table = 116 trades and 0.8 losses a month, +$12-13 on average, a bad month -$9, the worst day of four years -$39.
  Money for it only on the owner's word (asked 23 Dec evening): own budget apart from the $32 of the other live units (positions stay open up to 2 h), total test
  loss limit $40, stop at 3 losses in the first 100 markets; range markets are neg-risk (another exchange contract: check the wallet's allowance and payouts first).
- **`reports/162_daily_markets_bot.md` (24 Dec, owner 23 Dec: "возьми ночью подумай ... как улучшить или добавить стратегии для наших ботов"; REAL MONEY since
  24 Dec on the owner's "Да, запускай": 10 shares, <= $40 in the market, the whole test stops at -$40)**: `lock.zone = "daily"` = `pmbot/bot/daily.py` `DailyBot(AboveBot)`: both 12:00 ET families
  ("above K" z >= 3, range buckets z >= 2.5, `lock.day_z`) in the last 2 h, asks 0.95-0.99, AND the ask >= `lock.day_edge` 0.5 c after the fee below the chance by
  history (`config/daily_tables.npz`, `reports/162_tools/build_table.py`; never Phi). One bet a price level over both families (`used_levels`), best margin first, one
  entry a market, a re-check on the newest prices right before the post (`_recheck_buy`).
  - Units: `pmbot-daily` = `config/daily.toml` (paper twin, START_ONCE) and `pmbot-daily-live` = `config/daily_live.toml` (REAL MONEY, started once by
    START_ONCE `@owner-1224`, `capital_since` 2026-12-24). A test keeps `[lock]` equal. RETIRED the same day: the paper `pmbot-above` / `pmbot-range` (this rule came out of them) and three
    paper bots that failed: `pmbot-findaily` (62 of 135 lost), `pmbot-lock-touch` (one purchase in 20 days), `pmbot-lock-15-early-alt` (5 lost of 261 = twice the break-even).
  - Its OWN budget: no `peer_state_files`, `peer_budget = "enforce"`, $40 in the market, `capital_limit` 40 without reset, state in its own directory
    (`day_budget.reservation_lock` is per directory: it must never make a 15m bot wait); a lost state file refuses to start (`.born` marker). The loader
    (`_check_daily`) allows live only with <= 10 shares, <= $60 open, z >= 2.5, edge >= 0.5 c, limit <= $40: growing it is the owner's decision.
  - Replay of the production code on 48 tape days: 153 / 1 lost / +$18.05 (live order path with a fake exchange 148 / 1 / +$16.36); history: ~+$9.5 a month at 10
    shares, one month in five negative, worst day of four years -$39 (superseded by report 163, stop rule: 2 losses in the first 100 markets).
  - Since report 163 the rule has one more condition, `lock.day_p_min = 0.995` (the chance by history itself; live refuses less than 0.99), and the expectations above are replaced by those of report 163.
  - Winners of both families are paid out without a click (22 Dec: 91 of 102 within half a minute). The range family settles on the exchange's second (neg-risk) contract: `DailyLiveTaker.neg_risk_allowed`
    reads the wallet's approval once at the start (read-only); a zero leaves the range family out (journal `nr_allowance`, `nr_off`, Telegram). Giving an approval is the owner's.
- **`reports/163_daily_rule_older_months.md` (24 Dec, owner 23 Dec: "возьми ночью подумай новые идеи заработка и как улучшить или добавить стратегии"; the live rule of report 162)**: the daily rule of
  report 162 on five months it had not seen (1 Jun - 4 Nov, outcome by Binance right in 13 484 of 13 490 markets): 463 trades / 7 lost / +$11.52 = almost nothing. With the floor 0.995: 414 / 1 / +$44.25 there
  and 117 / 0 / +$14.52 on 5 Nov - 22 Dec (live order path 393 / 1 / +$41.06 and 109 / 0 / +$13.44). First offers from 0.995 on lost 1 in 1 105 (+1.3 c a share), below it 30 in 1 256.
  - Laid on every day since 2023 (`163_tools/boot.py`): a loss in ~280 trades; a month +$8 at 10 shares / $40, +$28 at 30 / $150, +$93 at 100 / $500, 7-8 % of the months negative, worst day -$40 / -$118 / -$395.
  - NOT a race: with a Binance price 64 s old the same (827 / 1 / +1.23 c, 201 / 0 / +1.33 c); a second buyer got the same price in 53-64 % of the cases, 39-65 s later. 2 200-5 100 shares a day trade in the
    zone: income here grows with the wallet (one loss = the whole stake), not with speed. Stop rule of a live test: 2 losses in the first 100 markets.
  - 2-8 h before the end the same zone is as good (876 / 4 lost / +0.9 c) with the geometric mean of the 1 h, 6 h, 24 h and 7 d sigma; 8-24 h before it loses. Next paper step.
  - PAPER `pmbot-daily-wide` = `config/daily_wide.toml` (`day_fav_min` 0.70, `day_fav_edge` 0.08; live refuses it): favourites 8 c under history, 97 trades / 13 lost / +$93 on 200 days, but with a price 30-60 s
    old the edge is gone: a race. Close it if fewer than half of its first 20 cheap orders fill or the mid 60 s later is below the price paid.
  - `pmbot-findaily` failed its own rule (38 lost of the first 100, limit 9; 135 entries / -40.9 % a dollar): retired 24 Dec.
- **`reports/164_hourly_above_paper.md` (24 Dec; PAPER)**: hourly "<coin> above K" ladders of BTC (20 strikes, $200) and ETH (16, $10), decided by one Binance minute close (73 080 of 73 080 right),
  takers held 150 ms (`itode`; the daily ladders have no hold). Asks 0.20-0.79 at least 3 c under the chance by history earned +5.3 c (t 6.9) / +3.5 c (t 3.9) a share, but half of those offers live < 0.44 s and the
  first taker empties them (five wallets take 70-77 %). `pmbot-hour-above` = `config/hour_above.toml` = `pmbot/bot/hours.py` (`lock.zone = "hour"`) measures how many we get. Exam: after 14 days
  < 1/3 of the orders filled -> close; after 100 entries < +1 c a share -> close; money not before 300 entries. Rejected: resting bids, 0.79-0.95, 0.95-0.99 (zero since October), mismatches between strikes.
  - PREPARED IN THE BRANCH, NOT STARTED (section 7, 25 Dec): `pmbot-hour-above-live` = `config/hour_above_live.toml` (5 shares, one order a market, $12 in the market, day stop $15). On the tape +$1.7..+$4.3 a
    day, a day swings by ~$10. Its test money counts from the START (`peer_loss_limit` 40, `capital_limit` 0): a limit trailing the best day ends even a right rule in 61-66 % of the months. Orders without an
    answer are looked up in the exchange's list of our trades (`HourBot.unknown_loop`) instead of blocking their dollars for good. The loader refuses anything larger. Start only on the owner's word, with
    `capital_since` = that day.
- **`reports/165_gpu_index_and_perps.md` (24 Dec; research + PAPER, no money)**: Polymarket Perps (api.perpetuals.polymarket.com, public data without keys).
  - The one candidate: the GPU rental perpetuals (H100, B300, B200; H200 since 18 Dec) follow an index that is the mean of 24 hourly prints, so its drift is partly known and the price follows late. Rule
    frozen 24 Dec 01:43 UTC: at hh:04 UTC index against 3 h ago, +-0.2 % -> long / short, else keep; 1x, a third each. 1-24 Dec after spread, fee and funding +20.6 % (t 4.2, worst day -0.7 %, 1-2 h later
    orders +17-18 %), checked with own code. One month, found among ~100 variants, open interest $30-50k a market: honest guess half or zero.
  - `pmbot-gpu-index` = `config/gpu_index.toml` + `scripts/run_gpu_index.py` + `pmbot/gpuidx.py` (`ops.RESEARCH_UNITS`): hourly paper log, $100 a market. Exam: after 14 complete days the three together plus,
    >= 9 days plus, H100 plus; else closed. Money = a new order path and a deposit into a Perps account: the owner's word. The index is Ornn's (reports/121: never touch their site); we read only the
    exchange's own public ticker and do not export the series to server-reports.
  - Perps orders are not allowed from the US, Canada, Cuba, Iran, North Korea, Syria, Crimea, Donetsk, Luhansk (docs, 24 Dec).
  - Dead: price lag behind Binance, basis against Hyperliquid, funding of BTC / ETH, night / weekend moves. Quoting rewards really pay small accounts, but need >= $1 500 (three GPU markets, central guess
    +$80 a day, -$60..+$200, shrinking): free check of the payout of 25 Dec first. That is not the closed 5m maker (reports/155).
- **`reports/166_daily_markets_earlier.md` (24 Dec; PAPER)**: the daily rule (chance by history >= 99.5 %, asks 0.95-0.99, 0.5 c margin, one bet a level) in the hours 8-2 before the end:
  `pmbot-daily-long` = `config/daily_long.toml` (`lock.day_sigma = "geo"`, its own `config/daily_long_tables.npz`; the bot refuses a table built with another sigma; live refuses "geo"). Production code on 201
  days with minute-old prices: 654 bets / 3 lost / +$57.6 at 10 shares, as much again as the last two hours. Two of the losses fell on one day (19 Aug), and a later start (6 h) would not have avoided
  them. For money it needs a second ~$40 in the market. Exam: 100 paper bets, 0-1 lost and a plus -> may be proposed, 3 lost -> closed.
- **`reports/167_second_price.md` (24 Dec; REAL MONEY since 24 Dec on the owner's "Да, запускай")**: the 15m steps, two findings.
  - The tier p 0.93-0.95 (off real money since 17 Dec by `risk.min_signal_p` 0.95) is on live buys as good as 0.95-0.97, not better: 92 / 6 lost / +4.0 c against 68 / 3 / +3.7 c at an equal stake
    (`167_tools/tiers_real.py`); 5 of its last 24 buys before the floor lost. The month replay on public trades reproduces our own buys badly: do not judge this rule by it.
  - THE SECOND PRICE: the same closing model fed by Binance alone (its own mids against its own mean of the opening minute, `lockmodel.second_opinion`, journal `p_bn`). Real 15m buys 11 Nov - 21 Dec:
    p_bn >= 0.90 156 / 4 lost / +5.7 c a share, below 105 / 11 / -0.4 c. The test written before the data passed on 11-23 Nov and FAILED on the old 5m bot's buys (193, no difference): promising, not proven.
  - `lock.bn_agree` (default 0 = off; zone close, taker; after a cold start ~15 min without entries while Binance's sigma warms up): a signal is bought only with p_bn >= it, checked again right before the order; no Binance strike or sigma = no entry (`why` bn_agree /
    bn_agree_na, listed in the hourly report). A coin without a tick for some seconds is not an outage while another coin of the connection ticks.
  - ON since 24 Dec: `min_signal_p` 0.93 (live) + `big_shares_p` 0.95 (5 shares on 0.93-0.95) + `bn_agree` 0.90 in `lock15_live.toml`, its twins and `lock_1h_tier.toml`. On the buys since 16 Nov at 5 shares: 135 / 3
    lost / +$1.02 a day against 119 / 5 / +$0.46 of today's rule (fitted; expect about half of the gain). Back to 0.95 at 2 losses in the first 20 buys of the tier.
- **`reports/168_resting_bids.md` (25 Dec, another session of the owner / brother; REAL MONEY on the owner's words of that night, in main `f0f5251f`)**: "Заявки заранее", live unit
  `pmbot-restbids-live` = `config/restbids_live.toml` = `pmbot/bot/restbids.py` (`RestBroker` on `MakerLiveBroker`): post-only bids of 5 shares 3 c and 8 c under the chance by history on the nearly decided side of
  the 12:00 New York markets of BTC / ETH / SOL / XRP, from 8 h (09:00 UTC) to 2 min before the end, held to the payout; <= $40 in bids and positions, the test stops for good at -$15. Expected ~$0.3-0.45 a day: a
  test whether real orders get such fills. By hand: stop at 3 lost in the first 60 bets, close below 0.7 bets a day after 14 full days. `pmbot-daily-live` is off since the evening of 24 Dec.
- **`reports/174` - `178`: "Ловушки" (25 Dec; REAL MONEY, built and started by another session of the owner on the owner's words)**: post-only bids far under the best bid; only an order that runs through a thin
  book reaches them. Code `pmbot/bot/traps.py`, the lists of markets `pmbot/traps.py`. Three live units with a paper twin each (the name without `-live`), $120 of the wallet left free: `pmbot-traps-live` (quiet and
  finance markets, a ladder 20 - 60 c under the best bid, sold at the old best bid; <= $40 in positions, the test ends at -$15), `pmbot-traps-games-live` (sports and esports before the game; $40 / -$15),
  `pmbot-traps-ingame-live` (during the game, fixed prices, sold when the best bid is back at 90 % of the old one, else held to the end; since 18:36 UTC $60 / -$30 and up to $5 a bid, `reports/178_cheap_bids_bigger.md`).
  `CAPS` in the code refuse more; one market has one owner at a time (`Traps.is_mine`).
  - Next size only on the owner's word: quiet + games after 20 closed live purchases with >= +10 % of the money (reports/176_deep_ladder_other_wallets.md), during the games after 30 with >= +20 % (reports/177).
  - `reports/181_traps_check_two_fixes.md`: all three checked with own code on public trades of 6 Oct - 25 Dec: quiet +70 % of the money (t 4.2), before the games +61 % (t 4.2), during the games +87 % (t 11.2, every
    week in the plus); real fills of ten small wallets show the same order by price; real books of 13 - 15 Nov say that about half of the return a dollar is left. Changed, the dollar limits as before: (1) no bids at 30
    and 20 cents in the LIVE in-game ladder (43 % of the money, 14 % of the income); (2) `pull_s` 1 again, not 4: what the slower pull adds loses 22 % (t -3.0, all three months), and 5 000 bids instead of 6 000, so
    the orders an hour stay the same; (3) `traps.skip_types` in `traps_games_live.toml`: no bid before a game in markets about one player (news about the line-up, +0 % against +77 % of the others). With (1) and (2)
    the chance that bad luck ends the test within 14 days falls from 28 - 62 % to 9 - 12 %. The paper twins keep the old rules, they are the check. One sweep through the whole quiet ladder can lose $38 at once.
    Wins in games are paid out by the exchange within minutes.
  - `reports/179_two_cheap_bids_and_room.md` (25 Dec 19:30 UTC, REAL MONEY, dollar limits as before): before games two bids at fixed prices, 15 c $10 + 5 c $10 (`traps.cheap`, each only while the best bid is 25 c
    above it, sold at the old best bid), instead of the ladder: 66 untouched days +243 % of the money against +63 % with half the places. During games 12 / 6 / 3 c stay (three other ladders were 8 - 12 % better there,
    the bar was 15 %). A forgotten `max_resting_usd` of 5 000 had held the in-game bot at ~1 000 bids: 40 000 now, the loader refuses less than the bids are worth. The three live bots share 20 000 places (12 000 until 20:30 UTC; the exchange took 11 608 without a refusal; pre-game 9 000 at most = 97 % of its history income, 5 500 = 68 %)
    (`together`, `yields_to`, `portion`; files `data/state/traps_ingame_live/wants.json` and `full.json`): the bids during games first, and when the exchange takes no more orders the two others go down, nobody is cut
    for six hours. The live in-game bot asks all best prices twice a second (`PollFeed`, `poll_s`; 2 % of a core, the stream of one NBA game took 14 - 30 %), its paper twin follows the stream. Pace of orders:
    24 a second during games, 6 for each of the others (`Traps.PACE`; the exchange takes 40 of a wallet). Do not lower `max_orders_hour` there: reached = the bot stops.
    25 Dec 21:00 UTC (addition 2, REAL MONEY, owner: "неделя-2 долго брат уже нужно"): during games $10 instead of $5 at 6 c and at 3 c (a ladder of $24; $60 at once and the stop at -$30 unchanged). Near the hourly
    runaway guard the traps bots wait (`TrapBroker.hot`, journal `trap_hot`) instead of stopping for good, and after "positions_full" their bids come back only with money for a whole purchase (`Traps.again`).
    21:30 UTC (addition 3): the bot during games stays in a market until $1M was traded (`max_volume`, was $100k: 42 untouched days, 61 purchases, +200 %, t 2.7), no "tennis match completed" there either. With more than
    2 000 markets `PollFeed.turn` asks the ones with our bids every round and a third of the others, at most 40 requests a second (the exchange allows 50). The best strangers' bots caught 7 - 21 % of the 647 sweeps of
    six weeks: expect 15 - 20 %, not 30 %. `research-2026-12-25/inplay/audit2.py` (owner's computer) compares all public trades with our order log.
  - `reports/182_short_updown_traps.md` (26 Dec, owner: "все верно ... я даю тебе все возможности так что думай и делай и зарабтывай!"): a FOURTH live unit of this kind, REAL MONEY, `pmbot-traps-updown-live` =
    `config/traps_updown_live.toml`: the bids of the bot during games in the short Up / Down markets (5m, 15m, 1h, 4h) of nine thin assets (`traps.assets`, `T.fetch_updown`; BTC, ETH, SOL failed and the loader refuses
    them live). Registered test on 32 untouched days: 415 sweeps $1 018 -> +$3 334 (t 4.9, 26 days in plus), late purchases zero. 12 / 6 / 3 c at $10 each, $60 at once, stop -$30 (CAPS "updown"), prices asked every
    0.25 s, pulled after 0.3 s and 10 s before the window ends. Its bids stand beside the common 20 000 of the others. Review at 30 closed purchases: >= +20 % of the money -> 20 / 20 / 10, below zero -> stop and
    examine. Rejected: a pause after a price spike (`Heat - Celtics` loss of 25 Dec): such purchases lose more often and still earn in both halves of 84 days. Temperature markets (local morning only) passed a test
    of their own by a hair ($9 - 13 a day with the volume counted): not live.
  - `reports/183_other_markets_traps.md` (26 Dec, owner: "возможно надйешь еще что то новое и еще запустишь, что бы зарабатывали как можно больше брат!"): a FIFTH live unit, REAL MONEY,
    `pmbot-traps-wide-live` = `config/traps_wide_live.toml`: the bids of the bot during games in the other kinds of markets in the last week before their listed end (`traps.kinds`, `T.kind_of` by the tags of the
    event, `T.fetch_wide`: coin prices on a date, culture, tweets, mentions, days up or down, tournaments; finance and politics only until 12 h before the listed end with >= $300 traded, `T.KINDS_EARLY`).
    Registered tests: 32 untouched days 214 sweeps $1 424 -> +$2 015 (t by event 3.5), 31 older days 239 sweeps +$4 451 (t 3.0), finance / politics / tech 150 sweeps +$2 525 (t 3.6); with what a bot knows (the
    listed end) and a third of the sweeps about $30 a day. Tech (zero in its last week) and weather (lost) stay out. 12 / 6 / 3 c at $4 / $10 / $10, $60 at once, stop -$30 (CAPS "wide"). `traps.neighbours` = the
    state files of "Ловушки" and "Заявки заранее", which can hold shares of the same markets: the bot stays out of such a market and leaves their shares out of its account; `RestBroker.adopts` and
    `TrapBroker.at_rung` keep each bot from taking the other's order for its own. All traps bots ask `want()` once more right before an order goes out. Review as for the updown bot (30 closed purchases).
    Markets that closed long before their listed end flatter every test by end date (only those where the event happened are seen): count the last week before the LISTED end only.
    **Public trades never show what is sold only because our bid still stands.** `pmbot-traps-updown-live` lost all three purchases of its first hour that way (25 Dec 22:48 - 23:54 UTC, -$29.51; paused by hand,
    `data/state/off-pmbot-traps-updown-live`): DOGE jumped, 207 ms later another bot sold to a bid that was to go after 300 - 600 ms. Since then `poll_s = 0` + `pull_s = 0` = the stream's own message pulls the bids
    (`Traps.fast`, `on_best`; stream 11 ms late on the server, a cancel 35 ms), and a stream 2 s behind the exchange's clock closes the gate (`BookFeed.lag`, `feed_late`). Both bots with `assets` / `kinds` work so;
    the one during games asks twice a second and has a watcher (184). No bids on coins (`T.KINDS_JUMPY`) in the last hour before the listed end. Recorders on the server: `rec-updown`, `rec-wide`, `rec-game` (transient units,
    `/home/pmbot/rec-updown`, exchange milliseconds); the updown bot goes on only if the new rule earns there.
  - `reports/184_watch_the_fall.md` (26 Dec 02:30 UTC): the bot during games now has `watch = true`: a process beside it (`pmbot/bot/watch.py`, no keys, the bot starts and restarts it) reads the stream of the
    markets with our bids and tells a fall of the best price under a bid's line within 65 ms (50 of them patience against flickers); the bid goes at once (`Traps.on_fall`), before it was 0.6 - 1.7 s (NFL,
    01:44 UTC: -$10 at 999 ms). On 1.9 h of recorded books: pulled after 0.1 s 2 purchases -$20, after 1.2 s 5 purchases -$48, no good one lost. The asking twice a second stays (it places the bids, and pulls them when
    the process is silent; an answer asked for before a fall does not count, `PollFeed.tell`). `watch.Line` reads a WebSocket in bulk: 38 against 87 microseconds of the server's processor a message with the
    `websockets` library: use it when a stream is heavy. The gamma API answers 406 to `limit` above 50 without `Accept-Encoding: gzip` (`requests` sends it by itself).
  - `reports/185_one_second_of_hold.md` (26 Dec 02:45 UTC): **in every sport but the NBA the exchange holds a taker's order for one second** (`secondsDelay` 1, NBA 0), so a bid that leaves within that second cannot be
    hit after the price fell. The old pull took 1.19 s (median), the watcher takes 0.12 s. `unheld = 0.25`: a quarter of the dollars where there is no hold (`traps.held_s`, `Traps.lot`). The watcher also follows the best
    2 500 markets of the list in advance (`WATCHED`), one token a market. Past trades of 84 days in the sports with the hold: +$284 a day if every big order is caught, 82 of 84 days in plus. A trap for studies: the
    final volume of a market is not known in advance and picks the winners (tennis favourites in play: +2 c under $100k, -4 to -8 c above).
  - `reports/186_wide_bot_stopped_more_places.md` (26 Dec): **`pmbot-traps-wide-live` lost $47.82 in one second and stays off** (`data/state/off-pmbot-traps-wide-live`): Bitcoin touched 49k and Solana 60, both
    "will it dip to" markets were over at that moment and the whole ladders on "No" were filled. The rule for any bid that rests: a side that ONE public moment ends for good (a level touched, a word said, a count
    passed) must not have one; look at every study by side, not by kind of market. Real wallets with cheap bids outside sports: 937 purchases, -3 % of the money; in soccer 2 963, +54 %; in the NBA 571, -34 %.
    The bot during games: 10 000 places instead of 5 000 (`max_bids`; $60 at once and -$30 as before), because 5 000 lose 22 % of a Saturday afternoon; `together` 25 000. Cancels: the exchange allows a signer 120
    at once + 80 a second and takes a request whole or not at all, so the bids during games go in requests of 20, sent again as soon as there is room (`TrapBroker._cancel_some`, `urgent`), the waiting bots pull
    slower (`yields`). `CPUWeight=1000` for that unit. New in its status: `loop_ms`, `pull_ms` = [median, 95 %, 99 %, worst]. Ready but off: `traps.high` / `high_x` = more dollars where the price before a fall is high.
    When a game ends the exchange takes all bids of its markets off by itself (700 of ours for one NFL game): they are not asked for inside the cancel any more (the pulls of other games waited 0.8 s, 200 balance
    questions in ten seconds are the exchange's limit), but one wallet look a token later, at most eight a second (`TrapBroker.doubt`, `look_late`, `Traps.late_loop`); the place stays busy until then.
    That look leaves out the shares of the other sports bot (`neighbours` in both configs) and of positions a result has closed (`TrapBroker.decided`: they lie in the wallet until they are redeemed).
    Money as well as places go to the in-game bot first: its `reserve_usd` is 60 (loader: >= 60 only for sports in play, >= 100 for the other traps bots, which keep 120). "low_balance" ends when there is money for a
    whole ladder (`Traps.again`); a bot with open purchases starts whatever the wallet holds (`TrapBroker.holding`).
  - `reports/187_quiet_two_cheap_bids.md` (26 Dec): quiet and finance markets, `traps_live.toml`: two bids at fixed prices, 15 c and 5 c at $15 each, half of it on "No" (`cheap`, `no_x = 0.5`, gap 25 c, best bid up to
    95 c, 7 days and more to the end, 3 000 places) instead of the ladder. Tape 15 Oct - 24 Dec with the live ranking: +$20.8 a day on $6.6 (t 4.3) against +$20.9 on $27.3 with 5 500 places; real books of last winter
    "Yes" +370 % / "No" +264 % against +66 % of the ladder. "No" earns as much a dollar, but one piece of news ends it at once: with half of the dollars the worst purchase is $15 = the test stop. Limits in dollars
    unchanged ($40 at once, -$15). Review at 20 closed purchases: >= +50 % -> bigger, below zero -> the ladder again. The other columns (days to the end, volumes, age) do not improve the ranking: WEIGHTS stay.
  - `reports/188_sides_and_late_bids.md` (26 Dec; analysis): a side that one event ends for good ("Under" after a goal, "No" of "will it touch") earns less a dollar in 8 of 8 groups of markets; in the NBA (no second of
    hold) it is +149 % (t 2.1, without the 5 best about zero) against +811 % of the other sides, in the held sports +348 % against +663 % (both fine). A bid must go AT ONCE when the price falls: my earlier advice
    "after 0.1 s" (a report 183 that never reached main) counted public trades only, not what is sold to a bid that still stands (after 200 ms 23 % of such bids are taken, after 500 ms 56 %). On real books of the
    short Up / Down markets: at once +$47 a day (without the best day zero), as slowly as on 25 Dec -$53. The best variant (at once when the ask fell too, 0.3 s when only the bids are gone: +$77, t 1.6 by day) is
    not enough for money: `reports/188_tools/two_speed.patch`.
  - `reports/193_only_under_dear_sides.md` (26 Dec, owner: "Нужно что то исправить , очень много минусов ночю"): the bot during games, REAL MONEY, only stricter, dollar limits as before: bids at 6 / 3 / 2 c ($10 /
    $8 / $6) and only under a side from 40 c (`lo = 0.40`, pulled under 38 c; `Traps.line`), no bids in the NBA (`unheld = 0`, `Traps.held`). Twelve weeks: $43 -> +$231 a day against $162 -> +$323; with 30 % of the
    sweeps caught and half (a third) of every gain a fortnight ends at -$30 in 6 (8) % of the cases instead of 24 (42) %, for the same money on average. Untouched September passed its four conditions (+376 % against
    +173 % a dollar, 8 against 19 % ended, 65 % of the income). Sides under 40 c: 47 % of the money, 20 % of the income. Prices often fall in two steps: 26 Dec 00:42 (PHI - LAL, -$23.91) the best bid was 0.49, then
    0.30 for a second (the old bids stay there by right), then one sale after another down to 0.02: the new line pulls at the first step. On the eight live purchases of 25 - 26 Dec the new rule would have been worse
    (the +$54.09 win was an NBA side at 0.31): eight purchases prove nothing. A tenth of the purchases brings 78 % of the income. Real strangers' purchases: one order through the whole book +164 %, a bid left standing
    alone -16 %. Review after 30 closed purchases (about ten days). CORRECTED 26 Dec 05:50 UTC: public trades come NEWEST FIRST, also inside one second; a stable sort by the second alone (my `gsim.py`) reads them
    backwards. In the right order (`193_tools/insec.py`) the rule holds in all 16 weeks at every speed; what is bought after the first order of a fall is worth about nothing (52 % of the purchases in plus, 71 % when the other
    bids leave at once), and with fast pulls the old ladder too ends less often than written above (7 / 17 % against 1 / 1 %).
    PLACES: on a Saturday at 15 - 17 UTC the bot wants ~17 000 bids and has 10 000. They go market by market, the busiest first, each with all its rungs (`Traps.rank_ingame`; until 26 Dec the cheap rungs of all markets came
    first and the first rung last: with the new ladder that would have lost 61 % of the income of those hours). 97 % of the income comes from the 1 500 busiest markets, so 5 000 places keep 95 - 97 % of it.
  - 26 Dec, "ошибки в Telegram" (owner: "постоянно какие-то ошибки присылает тг"): the exchange ends an HTTP/2 connection after 10 000 requests (`<ConnectionTerminated error_code:0, last_stream_id:19999>`: no error,
    but the orders and cancels under way are lost, about two breaks an hour in the evening). `pmbot/bot/conn.py` `FreshTransport` / `keep_fresh`: the orders of the traps bots move to a new connection after 9 000
    requests, opened beside the old one; status `conn` = [changes, requests on this one]. `alerts.passing`: a broken line, "rate limited" and 5xx are journalled, the phone hears of them only when they come in three
    different ten-second stretches within two minutes ("биржа отвечает с перебоями"); a stop reports only the bids it could not take off. Refused access, stops, fills that failed: at once as before.
  - `reports/194_pairs_two_sided_bids_in_games.md` (26 Dec, owner: "возьми и обойди их, что бы мы были лучше их", "возможно надйешь еще что то новое и еще запустишь"): a SIXTH live unit of the wallet, REAL MONEY when
    started (INSTALLED, NOT STARTED: 0 - 4 cents under the middle the model wallet itself earns only 0.4 cents a share, the money is 15 cents and more under it; the place is chosen on the recorded soccer of 26 Dec),
    **`pmbot-pairs-live`** = `config/pairs_live.toml` + `scripts/run_pairs.py` + `pmbot/bot/pairs.py` ("Пары"): in up to 100 markets of games in play a bid of 10 shares on each outcome, 1 cent under the best bid and
    >= 1.5 under the middle, one lot a market, the way out at the best ask, everything pulled within the exchange's second of hold (`LevelFeed` keeps whole books, our own orders are taken out: `Pairs.outside`).
    $40 of open purchases, stop -$15 (`pairs.CAPS`). No NBA (no hold), tennis, esports. The model is wallet 0x0a20f9 (+$4 343 in 29 days, every day in plus; soccer 2.9 cents a share). Beside "Ловушки: во время игры" in
    the same markets: `pairs.foreign` = its three prices, `neighbours` both ways, `TrapBroker.rungs` for both. Review: < 0 after 60 closed purchases -> off; 20 shares only after 200 with >= +1.5 cents, t >= 2.
    `rec-books` (transient unit, `/home/pmbot/rec-books`) records whole books of games in play for the test on soccer: the public recording of 14 Nov is full of holes (5 of 238 orders found), do not use it.
  - `reports/195_second_ladder_during_games.md` (26 Dec, owner: "возможно надйешь еще что то новое и еще запустишь", "нужно что бы постоянно"): another live unit, REAL MONEY, **`pmbot-traps-mid-live`** = `config/traps_mid_live.toml`
    (`traps.py`, `role = "mid"`, "Ловушки: средние"): during games $5 at 20 c and $5 at 12 c on a side whose best bid is 30 c above the bid, sold at 90 % of the old price, own money ($40 at once, stop -$15: the money of
    "Пары"). 84 days: +$113 a day on $58, 83 of 84 in plus; September untouched, all five conditions written down before: +$110 on $56, 28 of 28 days, t 10.4. Beside the cheap ladder it adds about $60 a day if everything is
    caught and turns 51 of 84 days in plus into 71 (30 % caught). Inside the common $60 dearer bids earn nothing more (reports/181): the own purse is the point. An order belongs to the bot of its price (`TrapBroker.rungs`),
    `neighbours` both ways; pace 5.9 a second, so "updown" and "wide" have no room beside it (`Traps.PACE`). Installed by the deploy, started by hand. Review at 40 closed purchases.
  - `reports/196_offer_and_third_ladder.md` (26 Dec, owner: "сделай как те коешльки которые зарабатывают но лучше что бы мы их обгоняли", "если ты уверен и все проверил я даю тебе разрешение запускать все на деньги"): **the
    numbers of reports 177 - 195 count single sweeps only and are too good**; later orders of the same second reach our bids too (44 ms, a pull needs 40 - 130) and mostly lose. With every order counted both ladders are still in plus in
    August and September. (1) "Средние" sells by `offer = 0.3`: shares stand a cent under the other sellers from the third second on, never under 30 % of the old price (September +110 -> +129 a day, August +104 -> +114, passed);
    the same sale FAILED for "Во время игры" (keeps `back` 0.9). (2) a new live unit, REAL MONEY, **`pmbot-traps-top-live`** = `config/traps_top_live.toml` (`role = "top"`, "Ловушки: верхние"): 5 shares at 60 / 50 / 40 / 30 c, no
    soccer / NHL / NFL / NBA, at most $25 at once, stop -$15; August +$11 a day (t 6.8), esports +$10 (t 6.5), both untouched days. $5 a bid failed September. Installed by the deploy, started by hand.
    An unknown SELL order is never ours by its price (`TrapBroker.may_be_ours`): the ladders offer shares at each other's bid prices. Review at 60 closed purchases.
  - `reports/197_soccer_for_the_third_ladder.md` (26 Dec): soccer for `pmbot-traps-top-live` waits for one measurement: which part h of the later sales comes within 250 ms after the fall (the first recorded goal: none, they came
    0.7 - 2.2 s later, at the end of the hold). h <= 0.25 passed September and August (+24 / +34 a day, five shares, gap 30 c), more failed. On = take "soccer" out of `skip_fams` (the loader wants `gap_fams.soccer` >= 0.30).
    **`deploy/autoupdate.sh`: a push that changes only `config/*.toml` (and documents, tests) restarts only the bots whose unit names these files.**
  - `reports/198_orders_a_second.md` (26 Dec): the exchange takes 40 new orders a second from the wallet, and quotes of thin soccer markets flicker: 50 placements a minute and game for the cheap ladder, 45 for the middle one. So the cheap
    ladder has `slack = 0.12` (a bid stays from 40 down to 28 cents: half the orders, the same income in September and August; the middle one FAILED August with it), and `pace` (orders a second) stands in the settings: 14 / 15 / 3 / 3.3 / 3.3,
    together under 40 (`tests/test_traps_top.py` adds them up).
  - `reports/199_updown_second_start.md` (26 Dec 11:00 UTC, owner: "ты пока не заработаешь 100$ и не отобьешь не закрываешся а работаешь, так что думай давай"): `pmbot-traps-updown-live` runs AGAIN with REAL MONEY,
    12 / 6 / 3 c at $5 each, $40 at once, stop -$20 counted from the second start (`test_since`), `pace` 2 a second (the upper ladder gave one: 3 -> 2). Measured on the exchange's own clock (recorded books, our own order
    ids): from the fall of the best price to the empty place of our bid 92 ms in the median, 157 at 95 % for the bots during games, 50 of them are the patience of `watch.py`; the bot of the coins has none (40 - 50). On the
    thin coins nobody sold to a fallen bid sooner than 86 ms after the fall, on BTC / ETH / SOL ten times within 3 - 90 ms: those stay out. A stranger's wallet with the same bids and slow pulls: sweeps $233 -> +$840, late
    purchases $1 183 -> -$247. $5 bids keep 80 % of the income of $10 bids at half the loss of one sweep. Review at 30 closed purchases (>= +20 % -> $10 again, tell the owner; below zero -> off).
  - `reports/200_idle_orders_and_quicker_coins.md` (26 Dec): `Traps.gap_s`: the exchange tells with every answer how many new orders may go at once (one count for the wallet, 60 at rest, +40 a second); with 25 and more left
    the ladders during games go 3.3 times their `pace`, with 45 and more the waiting ones too, under 10 everybody slows down. A stopping bot cancels 50 every 1.4 s, so that the others can pull. The coin bot reads the stream through
    `watch.py` like the others (`patience_s = 0`): alone it was up to 0.36 s late when a price jumped; to check on its first 100 pulls. pUSD approvals of the wallet: the largest possible (needed from 29 Dec 2026).
  - `reports/201_nba.md` (26 Dec): the three ladders during games also bid in the NBA (`unheld = 1.0`; with real money no other sport without the exchange's second of hold is let in, `Traps.held`). Passed on last season's games that nobody had looked at. Not for the big markets
    ($100k - 1M) of the middle and the upper ladder, nothing in the first seconds of a game.
  - `reports/202_fall_with_a_trade.md` (26 Dec): a bid during games waited 50 ms after a fall of the price (quotes flicker); when the fall comes with a trade it now goes at once (`watch.HIT_S`, `Falls.on_trade`; the stream is asked for both tokens, because
    a trade comes only under the one the taker traded). Three of four late sales of 26 Dec came 44 - 83 ms after such a fall; flickers with a trade: 28 - 59 in 4 000 hours of a standing bid.
  - `reports/203_late_on_a_saturday.md` (26 Dec): a purchase nobody has bid more than 2 cents for during two minutes counts for the stop at once (`Traps.gone_for_good`; "Средние" had $19.84 in dead purchases beside -$4.97 booked and went
    on buying). With thousands of markets the loop must never do anything for all places at one go: the five-second round goes in parts (`Traps.part`), old orders are looked through every ten minutes, the watcher hears its whole list every
    five seconds. Read `loop_ms` and `pull_ms` in the 10-minute `status` after every change here; recorders and other research on this server make the stream late when a goal falls: the best prices and trades of all games in play are
    written down by the bot's own watcher (`data/watch-ingame/<hour>.csv`, `watch.Tape`), nobody has to record them again.
  - `reports/205_wallets_that_earn_on_falls.md` (26 Dec, owner: "проанализировать кошельки которые на этом зарабатывают много и подумать как обыграть их, улучшить ихнюю стратегию или скорость"; analysis, nothing changed):
    two steady robots (59 000 purchases of a month, +$4 069 and +$5 839) earn nothing at the first price, +4 .. 7 % at 2.5 - 4.5 cents under it, +8 .. 12 % to 8.5, +18 .. 50 % to 15.5, +46 .. 89 % below. A family of 7
    wallets keeps $200 - 700 a fall at 21 - 36 cents under sides from 50 cents and sells on the rebound (median 33 s): 66 falls in 35 days, $47 700 -> +$27 700, without its 4 best -$4 300, worst -$3 810. All bids
    together got ~$4 900 a day in 109 days (no NBA, >= 20 cents under a side from 40): 1 - 10 cents $172 a day in -> +$1 181, 11 - 20 $593 -> +$1 150, 21 - 60 $4 545 -> +$2 591. A bid that leaves before the second
    sale of a fall earns (+8 / +33 / +57 % at 10 / 20 / 30 cents under the best price), one that stands to the end of that second loses (-8 / -4 / -1 %). Held to the result beats a sale after minutes.
    GROWTH: the same three bids (6 / 3 / 2 cents) with 1 / 2 / 4 / 8 times the dollars: +$31 / 42 / 51 / 61 a day in the model (30 % of the falls caught, half of every gain left; not confirmed live), deepest fall of a month
    $69 / 123 / 207 / 301 (95 %): a wallet of ~$190 / 330 / 600 / 800. More prices (12 - 30 cents) with our limits earn no more and end three to six times as often. First step after 30 closed live purchases with >= +20 %.
  - `reports/206_nba_open_sides_and_fights.md` (26 Dec; analysis): bids during games where the live bots do not stand, every order of the second counted. NBA only on "open" sides (no single basket can end them for good: winner,
    spread, Over, Yes): 5 Jan - 1 Mar 2026 205 purchases, $758 -> +$2 395, t 4.2, 9 of 9 weeks: PASSED, but there is no second of hold: money only after the recorded games of 26 - 28 Dec show late purchases under $3 a game.
    UFC fights Feb - Aug 2026 287, $1 436 -> +$2 551, t 2.5: PASSED (next evenings in January). Small soccer markets for the upper ladder: FAILED. The final volume does not flatter the tests of the live ladders.
  - `reports/207_soccer_until_the_end_game.md` (26 Dec; PREPARED IN THE BRANCH, not in main): the upper ladder (5 shares at 60 / 50 / 40 / 30 c) loses in soccer only after about the 70th minute of play. Bids that go 90 minutes after
    the listed start (first-half markets after 35), every late sale counted, rule and conditions written down before: June - July 2 090 purchases, $65 -> +$32 a day (+49 %, t 10.9, 9 of 9 weeks), August $51 -> +$14 (+28 %, t 4.5,
    4 of 4); after that minute -7 / -14 %. `traps.until_fams`, `Traps.closing`, `Traps.first` (orders are short on a Saturday: esports and tennis first, then the first-half markets, then the rest by volume), no exact scores,
    `max_event` 70 (35 markets a game: at a goal nearly all bids of this ladder go at once, the exchange takes 120 cancels at once and 80 a second from the wallet), `poll_s` 2; limits unchanged ($25 at once, -$15). With the neighbours about +$8 a day if everything is caught. Four more prices between the rungs earn nothing on top. Also passed on June - July: twice the dollars of the cheap
    ladder where a side stood at 60 c and more (+$27 a day on $7, t 2.4; August had just failed at t 1.8): after 30 closed live purchases with >= +20 %.
  - `reports/208_weather_no_bot.md` (26 Dec; PREPARED IN THE BRANCH, NOT STARTED: its start is the owner's word): a live unit of its own for the daily temperature markets, `pmbot-traps-weather-live` =
    `config/traps_weather_live.toml` (`kinds = ["temperature"]`, `sides = [1]`): bids at 12 / 6 / 3 c on "No" only ($4 / 8 / 8), each while the best bid of "No" is 20 c above it, gone at the first word of the stream, $40 at once, stop
    -$15, `pace` 0.3. Four tests written down before the data passed, among them the hours the older tests had missed: from 14:00 UTC of the day until the exchange closes the market (`T.TEMP_AFTER_S`, a day at the latest) $7.2 -> +$19.4 a
    day, t 5.5, 5 of 5 months, every later seller of the second counted +86 %. The whole ladder since August $17 -> +$50 a day, the last five weeks $10 -> +$15 (upper bounds). "Yes" and the dearer bids (20 - 60 c) add nothing. Open:
    which part of the later sales reaches us before the bid is gone (recording with milliseconds since 26 Dec 14:22 UTC, rule in `208_tools/RULE_WX_UP.md`). Review at 30 closed purchases: >= +20 % -> more, below zero -> off.
  - The hourly run text of these bots, of "Заявки заранее" and the exam of "Часовой порог": `trap_report`, `bids_report`, `hour_report` in `scripts/report_journal.py`.
- **`reports/173_almost_decided_games.md` (24 Dec; PAPER, on the server since 25 Dec 08:01 UTC on the owner's "Вылаживай"; first games 27 Dec 19:00 UTC)**: "Почти решённый матч". Near the end of US college
  basketball games (Gamma series 10470 men, 10471 women) the almost certain side is sold too cheaply. Rule (frozen): chance >= 98 % at an ask of 0.90-0.985 with >= 1 c left after the fee, or >= 99 % at
  0.95-0.995 with >= 0.5 c; the chance from score, time left and the price before the tip-off (models fitted on 2023-24 and 2024-25 only), for the winner's market the lower of ours and ESPN's.
  - Public trades, the score 60 s old, one bet a game and kind: winner men 1 456 / 11 lost / +1.3 c and 213 / 2 / +1.9 (seasons 2025-26, 2026-27 to 23 Dec), women 2 217 / 3 / +2.0 and 171 / 0 / +2.3,
    spreads + totals (men) 2 015 / 11 / +2.1 and 186 / 2 / +1.7. One wallet of $300 at 5 % a bet: +$11.3 / +$2.9 a day if every such trade were ours, +$3.5 / +$0.8 counting only what a second buyer still
    got. An upper bound: only real books show what we can buy.
  - `pmbot-hoops` = `config/hoops.toml` + `scripts/run_hoops.py` + `pmbot/hoops.py` (`ops.RESEARCH_UNITS`, no keys, no orders): Gamma, ESPN's scoreboard every 7 s, the exchange's books; a virtual order takes
    what is in the book 1.3 s later (sports markets hold a taker 1 s). Spreads and totals: the number comes from the QUESTION (the field `line` had the wrong sign in Nov 2025), their books are heard from a
    97 % chance on (`subscribe` / `unsubscribe` on an open connection). ESPN refuses client names like "pmbot-research/1.0"; its score rows stay on the server, the public branch gets our orders and results.
  - Exam, apart for the winner's market and for the lines: of the first 100 bets >= 4 lost -> closed; <= 1 lost and >= $2 a day for a $300 wallet -> passed; else to 200 bets with <= 4 lost.
  - FAILED the same rule: NBA, WNBA, NHL, NFL, college football, cricket (20 overs, Jun - Dec 2026: 95 / 6 lost). Do not re-test them with this rule.
- **`reports/169_questions_with_a_date.md` (24 Dec; PAPER, on the server since 25 Dec 08:01 UTC on the owner's "Вылаживай")**: "Вопросы с датой". Yes / No questions "will X happen by <date>?" (no prices, counts, mentions,
  elections, games), 3-75 days before the date: when the side "nothing happens" (S) was at >= 0.90 a day ago and somebody buys it at 0.65-0.85 now, buy it from the book 1 min - 6 h later, once a question,
  rest a sale at 0.93, else hold to the payout. Rule frozen 24 Dec 12:00 UTC.
  - Own re-computation, one minute after the first buyer at a cautious price: fitted Oct 2024 - Apr 2026 974 / 67 lost / +7.5 c a share, May - Sep 2026 456 / 27 / +8.2; new Oct - 23 Dec 142 / 12 / +5.2 (t 2.3),
    dates after 23 Dec 222 / 16 / +7.1 (t 4.7); before Oct 2024 31 / 8 / -10.8. The helper's own strict test on Oct - Dec had t 1.6 (< 2): hence paper. Not a race (10 min or 1 h later the same).
  - ~2.7 signals a day, 4-8 days each; $300 at 5 % a purchase, one open position a theme: +$1.3..+3.2 a day, deepest fall -$51; $1 000 +$3.9..+8.3.
  - `pmbot-dates` = `config/dates.toml` + `scripts/run_dates.py` + `pmbot/dates.py` (`ops.RESEARCH_UNITS`, no keys, no orders). The resting sale counts only when S trades above 0.93 or is bid at it. The
    group "book" (an ask in the band without anybody's trade, mostly abandoned books) is recorded outside the exam.
  - Exam: first 100 closed: >= 13 lost -> closed, <= 8 lost and >= +3 c a share -> passed; else 200 with <= 20 lost. Break-even is ~15 of 100. Do not tune it before that.
  - Dead next to it: "nothing happens" at 0.97-0.995 before the date (+0.1 c), nearly certain events at 0.95-0.995 (-3.5 c), decided questions after the date (-1.9 c).
- **`reports/170_stocks_last_day.md` (24 Dec; PAPER, on the server since 25 Dec 08:01 UTC on the owner's "Вылаживай"; first session Monday 28 Dec 14:30 UTC)**: "Акции США". Markets decided by today's close of a US
  stock (Up or Down, above K, the week's range) or by a touch in the rest of the day, 17 stocks and funds + the S&P 500: buy a side with a chance >= 99.5 % at an ask of 0.95-0.99, >= 0.5 c margin after the
  fee, once a market, 7 min after the open to 1 min before the close, held to the payout; no Fed decision days, no short sessions. The chance = distance / (the stock's usual rest of the day x how lively
  today is), read from a table of history, never Phi.
  - Public trades, price of another venue 60 s old, own code: 1 May - 31 Aug 3 603 / 7 lost / +0.99 c a share, 1 Sep - 23 Dec 2 579 / 4 / +1.04 c (break-even ~1.2 % lost); 5 min old the same = not a race; one
    bet a stock, day and direction 1 313 / 1 and 1 100 / 1. The bot's own code (`reports/170_tools/replay.py`) gives the same. $300 at 5 % a bet, <= half on one direction: +$2.2..+3.4 a day if every trade were
    ours, +$1.2..+1.8 as second buyer; worst day -$33. Bets of one day and direction lose together (9 Apr 2025: 36 %; > 10 % on 10 of 775 days): keep that cap, stricter with money.
  - `pmbot-stocks` = `config/stocks.toml` + `scripts/run_stocks.py` + `pmbot/stocks.py` (`ops.RESEARCH_UNITS`, no keys, no orders). Prices: the index price of the exchange's perpetuals and Hyperliquid's oracle, both
    public; > 10 bp apart = no trade. The usual day of each stock starts from `config/stocks_model.npz` and is kept up to date in `data/stocks/curves.npz`. The calendar in `pmbot/stocks.py` ends 31 Dec 2027.
    Apart, outside the exam: best asks 0.50-0.95 ("cheap", 85 / 0 and 79 / 2 on the tape) and the month-end families. The S&P fund stops on `spy_until` (dividend of 19 Mar 2027: set a new `spy_ratio`).
  - Exam: 500 closed bets on >= 15 days with <= 2 lost and a plus -> passed; 5 lost -> closed at once; 3-4 -> on to 1 000 with <= 6. Do not tune it before that.
  - Section 6: 837 small steady wallets. Weather at the end of the local day and Netflix weekly charts ~$1 a day each; "No" at 0.50-0.70, favourites 0.85-0.99, tennis / esports by price, tweets, copying: dead. The one
    new effect became reports/171.
- **`reports/171_sudden_dips.md` (24 Dec; PAPER, on the server since 25 Dec 08:01 UTC on the owner's "Вылаживай")**: "Резкий провал". In every market but games, crypto, prices, weather and up-or-down: somebody buys a side >= 20 c under its
  value of an hour ago (middle of the last ask and bid trades >= 1 h old) while the market is QUIET (< 10 trades in the last hour); buy it 1-60 min later if the book still offers it that cheaply, rest a sale 3 c under the
  old value, after 24 h sell to the bids at a spread <= 10 c, after 72 h at any. Two open purchases an event at most.
  - Own code on the taker trades of closed markets, bought at the next buyer's price: fitted May - Sep 2026 2 938 / +11.4 c a share (t 28, 29 % in the red), Oct - 23 Dec 1 010 / +9.5 (t 10.9), ended before May 2026
    1 821 / +8.1 (t 14.2); every month since Nov 2024 and every family positive. 10-20 trades in the hour +3..+5.5 c, more than 20 -2..+4 (news). Not a race: 30 min later +10.7 / +7.2 / +7.1; the first later offer
    taken by another +11.2 / +8.2 / +7.5. The quiet condition was chosen with all three samples in view.
  - Frozen rule on markets outside the study (25 Dec): sports without games +11.2 c (612) / -0.4 (91, October - December: the losses came on the days of play-off games) / +9.3 (353, before May), crypto without
    prices +12.9 (42) / +10.2 (11) / +14.2 (122). Sports stay out. Quiet dips of 10-20 c also return (+3.5..+4.7 c in 2026, +0.5..+3.2 before): bought apart on
    paper (group "small", outside the exam, places of its own). A bid resting 20 c under the price loses; dips before the start of games: nothing (46 / +1.5 c / t 0.5).
  - Markets still OPEN on 25 Dec (the study had closed ones only): October - 24 December 727 / +9.8 c (t 12), 15 min later +8.7, first to another +9.6: no selection by closing.
  - $300 at 3 % a purchase: +$7..+19 a day if every offer were ours, +$4..+7 if the first always goes to another, deepest fall -$54; $1 000 +$11..+33 / +$7..+13. An upper bound: real books after a dip are thin and wide.
  - `pmbot-dips` = `config/dips.toml` + `scripts/run_dips.py` (on the runner of pmbot-dates) + `pmbot/dips.py` (`ops.RESEARCH_UNITS`, no keys, no orders): every 45 s all new trades of the exchange (`/v2/trades` without a
    market: newest first, 2-3 s behind; one address is cached for 5 min, so `limit` changes every round), purchases from the real book. "loud" dips and "never sold to a bid" are recorded beside the exam.
  - Exam: 100 closed quiet purchases <= 0 -> closed; 200 on >= 14 days with >= +3 c a share and t >= 2.5 (by event and by day) -> passed, <= +1 c -> closed; else 400. Do not tune it before that.
  - BEING FIRST (section 7, rule written 25 Dec 04:00 UTC): on the tapes the signal's own buyer earned +7.9 c (5 860, before May) / +11.9 (10 688) / +10.7 (4 172 = 51 a day, Oct - 24 Dec), three times as many
    chances as the leftovers; 10-20 c dips +1.2 / +3.4 / +4.1 (152 a day). The tape shows only offers that somebody TOOK; those nobody takes may be worse, so it is measured on live books: every 10 s the best
    prices of all ~14 500 markets (`POST /prices`, <= 400 a request, the sides that can be a dip; once a minute both sides of all, also of those within 5 c of 0 / 1), an ask >= 20 c under the value, nobody's purchase needed, both old trades
    known and <= 20 c apart, quiet, the best ask >= 10 c under its LOWEST of the last half hour (quotes of market makers flicker: an ask that comes back is no dip) and a bid of at least the ask of now in
    that half hour (new markets: two $10 trades at silly prices are no value), still in the book 1 s later -> bought. Group "first" = a second exam with the same numbers; "first10" (10-20 c) and "firstx" (one
    old trade missing, the two far apart, or no such bid) beside it. The last trades of all markets live in `tapes.json` (read again after > 20 min off, less than an hour).
  - FOR MONEY no order has to rest (section 8, `171_tools/exits.py`): sold only to bids of the old value - 5 c or better, else by the same 24 / 72 h rule, keeps ~80 % of the profit (first buyer since October
    +9.0 c instead of +10.7, after somebody else +7.5 instead of +9.2). The paper bot books it as the third result of every purchase (`taker`); a live version would need FAK buys and FAK sells only. The wallet
    can sell (16 Dec: 6 shares 1.6 s after the purchase); selling on neg-risk markets is unchecked.
  - SIZE OF IT (section 10, `171_tools/size.py`, sold to real bids piece by piece): dips of 10-20 c, first buyer, are four times as many and earned +4.8..+7.4 c a share May - Sep, +6.1..+9.8 since October (t 24-29; before May
    +2.1..+4.6); from 20 c on +13..+20. The whole market since October ~$250 a day at 10-20 c + $115 from 20 c on, half of the purchases under $8: the share of the chances we get decides, not the wallet. $1 000 at 10 % / 30 % of the
    chances +$30 / +$55 a day, $300 +$16 / +$27 (a ceiling). The group "first10" has an exam since 25 Dec 09:48 UTC, by `taker`: 150 closed in the red -> closed; 300 on >= 14 days with >= +2 c and t >= 2.5 -> passed.
    Dead: the same dips on markets about prices (0 since October), our own bid resting 8-25 c under the value after a dip (-4..-19 c), following an expensive purchase; selling after 6 h instead of 24 changes nothing.
  - Checked beside it and left: No at 0.20-0.65 is 2-5 c too cheap in politics, culture, tweets, mentions, but the money is locked for 4-51 days and a day swings by 10 % of the wallet; ladders ("by date", "above K")
    contradict each other by <= 2 c.
  - ON REAL BOOKS (section 11, 25 Dec 15:00 UTC, `171_tools/real_books.py`: best prices of 6 978 of these markets, Oct 2025 - Mar 2026, EVERY cheap offer, taken or not): from 20 c on, old trades agree: first
    +3.4 c a share sold to the bids (t 1.9), +4.1 with a resting ask; after somebody else +4.4 / +4.7 (t 3.0 / 3.5); almost all of it at a spread <= 5 c (+7.6..+9.3, t 3.5-4.3). Old trades differ: -5..-1. Dips of
    10-20 c LOSE (-2.5 c, t -4.8 / -2.2, t -5.3): the sums of section 10 are about three times too high and its 10-20 c lines wrong. The exams stay as written. "Ловушки" (reports/174 - 178) take the same falls for
    +12 c: money goes there first; a live copy of this bot repeats only purchases with agreeing old trades and a spread <= 5 c.
- **`reports/172_soccer_goals.md` (25 Dec; PAPER, on the server since 25 Dec 08:01 UTC on the owner's "Вылаживай"; the first full games are on 26 Dec from 12:30 UTC)**: "Сколько голов". Soccer, second half, only the "O/U" goals markets of the
  whole game: the two price rules of reports/173 (chance >= 98 % / 99 %) with a chance from minute, goals, red cards and an Elo from results (no prices in it), AND a fitting offer of the same side must have stood there
  60-900 s before too (after a goal the market moves at once, the score arrives later). One bet a game; it is always "Under".
  - Public trades, score 10 s old: October - 23 December (fitted there) 917 / 9 lost (8.3 promised) / +1.64 c a share (t 5.1); August - September, rule frozen and looked at once, 337 / 3 (3.0) / +1.69 c (t 3.3). First offer to
    another: 634 / 6 / +1.70, 233 / 1 / +2.17. A score 60 s old changes nothing, 120 s old does (15 lost against 7.4 promised; 7 against 2.5). $300 at 5 % a bet +$3.4 / +$1.4 a day, as second buyer +$1.8 / +$1.2.
  - Dead with the same model: the winner's market (1 320 / 54 lost, 15 promised), one team's goals; spreads too few; "Over" after the goal is a race with goals that get cancelled.
  - `pmbot-soccer` = `config/soccer.toml` + `scripts/run_soccer.py` (a subclass of the bot in run_hoops.py: a change there restarts and concerns both) + `pmbot/soccer.py` (`ops.RESEARCH_UNITS`, no keys, no orders). It measures how
    late ESPN's goals arrive (`d` rows, line "счёт опаздывает" of the summary) and marks bets made after a goal nobody had told us of (`unseen`). ESPN does not cover every league: such games are skipped.
  - The exchange's score socket names a game by `gameId` / event `id`, mostly without a slug (25 Dec): `hoops.ids_of` + `Bot.game_of`.
  - Exam: 10 lost among the first 300 bets -> closed at once; after 300 <= 4 lost and >= $1 a day for a $300 wallet -> passed; else 600 with <= 10 lost. Do not tune it before that.
- **`reports/190_live_copy_of_a_paper_bot.md` (25 Dec; PREPARED IN THE BRANCH, NOT STARTED)**: the live version of the five new paper bots is one process, `pmbot/bot/mirror.py` + `scripts/run_mirror.py`:
  the paper bot writes a line per purchase (`pmbot/buys.py` -> `<out_dir>/buys.jsonl`; dips, dates, hoops, soccer, stocks), the follower sends ONE FAK buy at the highest price of the rule or better and sells by
  FAK into the bids (`tgt`, `exit_h`, `last_h` = the third result `taker` of reports/171), else it waits for the payout. No order of it ever rests; no approvals, no cancels; the paper exam goes on unchanged.
  - First config `config/dips_live.toml`, unit `pmbot-dips-live` (only installed): ~5 shares, $5 a purchase, $40 in the market, 20 positions, one an event, the whole test -$20 (what is open counts as lost already, so at
    most $20 are in the market until there is a profit), $60 of the wallet stay free, own state file, no peers. `CAPS` refuse more than 10 shares / $10 / $40 / a loss of $40: growing it is the owner's decision.
  - On the tapes (`reports/190_tools/stage.py`, an upper bound): +$4.4..+7.0 a day at ~$36 in the market, never at -$20 in 30 days from any start; if half of the purchases have no advantage +$1.5..+3 a day and
    7-23 % of the starts end at the limit; without any advantage the test costs $20. A deeper dip pays more a dollar, but a minimum of 25-50 cents does not raise the sum a day: the rule stays.
  - Three exchange contracts: new markets (all crypto ones, the daily ranges too) are on `exchange_v3`, where the wallet has bought and sold; 44 % of the markets of the dip rule are still on the old neg-risk contract:
    the bot asks the exchange for both approvals before its first order there and leaves such markets out when one is missing. Giving an approval is the owner's.
  - Propose it after the first 100 closed paper purchases (groups first + quiet) with >= +3 c a share by `taker`; at the start `test_since` = that day and entries in START_ONCE + AUTOSTART. Off: -$20 by itself,
    < 1/3 of 60 orders filled, or > 5 c a share worse than the paper on the same 40 closed purchases.
- **`reports/209_plan_for_next_session.md` (26 Dec 15:20 UTC) = THE ENTRY POINT for the session that goes on after the owner's limits ended (new ones on 31 Dec)**: money by bot (the traps bots lost $114 in their first 21 hours: late sales
  of the same second reached our bids; since 13:02 UTC a bid goes at once, count from there), what waits for the owner's word, the checks whose rules were written before the data, the ready patches (`reports/209_ready_for_main/`, made on
  main `e941cda3`, 1 528 tests passed) and how to put them in. Decide a ladder only after 30 closed live purchases (>= +20 % keep, < 0 off); no higher amounts and no new ladder with money before that. The "common guard of -$25" named in
  `config/traps_mid_live.toml` was not found in the code. The tape of all games in play (`data/watch-ingame/<hour>.csv` on the server) is kept for three days only.
- **`reports/189_dota2_almost_decided_and_game_items.md` (26 Dec; PAPER, prepared in the branch, main only on the owner's word)**: "Почти решённая игра", Dota 2: the leader by minute and gold (OpenDota's public live
  list, 30-47 s late; `radiant_lead` = net worth) at a chance >= 98 % is still sold at 0.90-0.985. Frozen rule F on 16 Nov - 24 Dec 184 bets / 1 lost / +2.8 c a share (t 5.0), the wider W (>= 95 %) 752 / 16 / +2.8 c, League
  of Legends unseen 1 837 / 23 / +2.2 c (no permitted live source of its state). $1-2 a day on $300. `pmbot-dota` = `config/dota.toml` + `scripts/run_dota.py` + `pmbot/dota.py` on the runner of run_hoops.py; exams in
  `D.EXAM`: do not tune before them. Betting by team strength or price alone: zero. The exchange's score line shows CS2 rounds of finished maps only. Items: DMarket is the only site where a bot may do the whole trade; CS2 $0.3-0.9 a
  day on $300.
- **`reports/192_weather_no_side.md` (26 Dec; analysis)**: temperature markets, resting bids at 12 / 6 / 3 cents on "No" only: a rule written before the data passed on 1 Apr - 19 Nov 2026 (3.3 purchases a day, $20.8 -> +$53.8, t 9.8,
  8 of 8 months in plus) and on real books of last winter (+470 %, t 5.0); both sides together FAILED. Since 20 Nov about +$14 a day (upper bound). A paper bot would show nothing new (the public trades can be counted afterwards for
  free); next step = a small live test, not before the bids during games show which share of the history can be caught.
- **`reports/191_traps_check_and_next_steps.md` (25 Dec afternoon; the first check of the quiet "Ловушки" with own code, when it had one bid of 10 shares; the ladder came later, `reports/178`)**: real books of
  Oct 2025 - Mar 2026 366 proven purchases / +12.1 c a share / 14 % lost; all public orders 1 Oct - 24 Dec 2026 937 / +11.9 c / 16 % (the tape finds too many purchases: 72 % of them are confirmed by books).
  - 269 wallets that bought at the bottom of 5+ such falls: 80 % in the plus since October; one lives on it with 15 shares (+$864 in 86 days).
  - Markets 1 - 7 days before the end earn the same (246 / +12.7 c; under one day they do not). Not useful: waiting before a bid is pulled, a richer ranking, other exits. $50 a day = 250 sides x 100 shares x 4
    depths, up to ~$1 000 in positions. `python reports/191_tools/today.py <since> [days]` = what the bot should have bought.
  - Volumes of the exchange count SHARES, not dollars. `/v2/trades` ignores `start` and `end` for a list of markets (25 Dec): stop reading at the first older row.
- **Weather (temperature) markets, `reports/78_weather_start.md` (16 Nov, owner: "давай начнем работу с погодой")**: ~90
  "Highest temperature in CITY on DATE" events a day, 11 buckets, resolved by the ROUTINE METAR reports of one airport
  (T-group tenths else body whole C, SPECI excluded, local date, round half up, F = C*9/5+32): `pmbot/weather/rules.py`
  rebuilt 639 of 640 winners of 3-16 Nov. `pmbot/weather/__init__.py` re-exports the old module (now `pmbot/weather/legacy.py`,
  reports 19 and 35, used by scripts/collect_weather.py, analyze_weather.py, weather_forecast_*). Findings: market-wide prices
  are calibrated (+-1-2c), the end of the day is fully priced (the running-max bucket trades at >= 0.98), an observations-only
  model loses, the raw ECMWF + GFS ensemble was WORSE than the market (report 35); specialists earn on forecasting 6-24 h ahead.
  So the strategy = a forecast model better than the market, not proven. Data recorder (no orders) `scripts/record_weather.py`,
  unit `pmbot-weather-rec` (`ops.WEATHER_UNITS`, not enabled at boot, /restart pmbot-weather-rec): METAR + books every 10 min,
  ECMWF/GFS/ICON forecasts (Open-Meteo) hourly, events on change -> `data/weather/DATE/*.jsonl.gz`; stations
  `config/weather_stations.json`. Next: model v1 after ~7 days; go on only if its log loss beats the market on >= 300 events.
  19 Nov (owner: "что там с тестом по погоде, уже можно что-то увидеть?"): the recorder's files stay on the server, so
  `scripts/weather_extract.py` (run by `deploy/push_reports.sh` every 3 hours, nice 19, never fails the report) writes one
  compact table per event date into server-reports `weather/extract-DATE.csv.gz` (event x decision time 36..2 h before the end
  of the local day x bucket: last book bid/ask before it, each model's max of the local day from the latest forecast fetched
  before it, routine-METAR max so far, the winner); a date file is rewritten only when it changes. Report 84 (19 Nov, first look,
  ~110 events of 16-19 Nov, 48 cities): the market beats a plain model (mean of the 3 models' day max + leave-one-date-out
  normal error, floor = observed max) at EVERY horizon (log loss 24 h: 1.70 vs 1.21; 12 h: 1.32 vs 0.77; 6 h: 0.63 vs 0.035),
  trading its disagreements loses 11-33 %; forecast error of the day max +0.6 C mean, 1.2-1.6 C sd a day ahead. Next: record to
  23 Nov, model v1 (station bias, the forecast's remaining hours, time of day, model spread); close weather if it does not beat
  the market on 300 events. Tool: `reports/84_tools/wx_check.py`.
  CLOSED 21 Nov (report 84, last section): 225 events of 15-21 Nov, model v1 (`reports/84_tools/wx_v1.py`: station bias + model
  spread) loses to the market at every horizon (24 h log loss 1.59 vs 1.18), any blend with the model is worse than the market
  alone, every price band loses after spread + fee: no edge from free forecasts. The recorder can be switched off.
- `pmbot-5m-g2` = `config/g2.toml` (brother, `reports/46`): G with `strategy.favorite_only = 0.02` (opening bids only on
  the side priced >= 0.52), paper, judged against G.
- Stopped and disabled 9 Nov (owner: "не нужное с сервера можешь удалить"): F (`pmbot-5m-f`) and H (`pmbot-5m-h`);
  at 12:55 UTC also G, G2 (makers with a 10 ms tick, 20 % of a core each) and `pmbot-arb` (11 %, no set in 24 h) to
  free the CPU for live L (owner: "с сервером беда ... мы не успеваем", `reports/49_server_diagnosis.md`).
  Makers stay paper only: the owner does not want a maker live while it has many losing windows, and in
  live our own bid would sit in the public book that `target_quotes` reads (G improves the best bid by 1c, so it would
  ratchet itself up to ask - 1c; the books of Up/Down are mirrored, so our Up bid is also a Down ask). Fix that before
  any maker goes live again.
- **Server facts** (9 Nov; upgraded in place 3 Dec to 4 vCPU / 8 GB, same address): is*hosting KVM VPS in Dublin, 2 vCPU Xeon Gold 6154,
  2 GB — NOT AWS (no CPU credits, no IMDS). THE REPO IS PUBLIC: never write the server's IP address, host names, SSH details or anything
  that points at the machine into it (the address was in CLAUDE.md for one commit on 3 Dec and stays in that commit's history).
  The VPS host steals 7-32 % of the CPU time (`vmstat` column `st`; 16 % on the first hour after the upgrade); keep the process count low, live first
  (`CPUWeight=500` vs 20 for paper/recorder). Latency from here: CLOB book updates ~20 ms after the exchange stamp,
  Binance ~130 ms (exchange in Tokyo), Chainlink RTDS ~1.4 s (inherent). `/server` and the hourly report show
  busy / disk wait / steal / pressure lines (`ops.load_report`).
- **Paper experiments vs F** (`reports/42` section 5): `pmbot-5m-g` = `config/g.toml` (front of the queue, no model
  filters), `pmbot-5m-h` = `config/h.toml` (imbalance guard 0.50/0.60). Judge by markout-60 in the hourly report
  (`ops.format_quality`), not by a few windows. B, D, E are stopped since 8 Nov evening (old one-tick-below scheme).
- Real wallet balance: `pmbot-wallet.timer` → `data/state/wallet.json` (numbers only) → `/status` and the report.
- The owner's brother works in `claude/*` branches (his own Claude Code session): read his newest reports and
  reconcile before changing strategy; his branches are merged only when the owner says so.
- `pmbot/ops.py`, `scripts/tg_bot.py` — Telegram control bot (`/status /chart /review /trades /server /log /stop /resume /update`);
  all Telegram texts (HTML) are built in `pmbot/notify.py`, bot labels A/B/C/D live in `notify.BOTS`.
- `deploy/` — systemd units and server scripts (`bootstrap.sh`, `setup.sh`, `autoupdate.sh`, `push_reports.sh`, `cleanup.sh`).
- Python ≥ 3.11 (`tomllib`). Tests: `python -m pytest -q`.
