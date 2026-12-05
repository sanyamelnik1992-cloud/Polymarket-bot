# BRIEF - Polymarket BTC-5m market maker: can it be made profitable? (4 Dec 2026, ~21:15 UTC)

## Mission
The owner (small trader, Ukraine, phone-driven) wants the maker to EARN. We settle it with data. Deliver either (a) a concrete, testable rule change that plausibly gives robust positive PnL after realistic execution, or (b) an honest, evidence-based "no / not at our size". Both outcomes are acceptable; wishful thinking is not.
Real money so far: the live maker lost -$37.11 over 128 windows (26 Nov-2 Dec); real wallet ~$354, flat. Everything since 2 Dec is PAPER on the "honest" broker.

## Setting
- Polymarket CLOB, BTC Up/Down 5-minute markets, key `btc-<unix start of window>`, 288 windows/day. Up and Down tokens settle $1/$0 (Chainlink). We rest BIDS on both tokens (buy-only maker, holds to settle). Maker fee 0, rebates negligible (~0.04 c/share).
- The exchange delays takers by 250 ms. The exchange's own answer time to OUR cancel: median 195 ms after a calm 2 s, 435 ms after a 0.6-1.2 bp Binance move, 743 ms after >= 2.5 bp (reports/110). Our server: Dublin, 4 vCPU shared (steal 15-37 %), ping 28 ms, loop lag 14-100 ms. We cannot out-run colocated makers; speed is not a purchasable lever now (the exchange's new NEX engine may change this later in 2026).
- Capital $354. Order size 5 shares per rung. BTC only (ETH/SOL/XRP 5m volume is 10-50x thinner).
- Fair value p: Binance futures price vs the window strike, sigma from a 30-min window. edge = p - price at fill. mo30 = change of p 30 s after the fill. value30 = edge + mo30 = the low-noise estimate of PnL per share. "outcome PnL" = binary settle result (high variance; second opinion only).
- Units (journals: d5/j/<unit>/<session>/events.jsonl):
  maker-live = old real-money rule (v2), 26 Nov-2 Dec, OFF.
  maker-v2 = PLAIN (dishonest) paper twin of that rule, long history from 26 Nov, covers CALM and hot days.
  maker-v2h = honest-broker twin of v2; maker-v3h = honest, "wide" rule (both since 3 Dec 19:54 UTC).
  maker-v7 = 'ladder' (LadderMaker): 3 resting rungs per side, depth = max(min_c, k x 1-s fair move), a rung is pulled when eff - price < ladder_in x depth, re-placed nearer only after a delay; futures fair feed.
  maker-v7e = same, ladder_in 0.7, mins 4/6/8 c.  maker-v7f = ladder_in 0.85, k 1.5/2.25/3.0, mins 5/7/9 c. (v7e/v7f since 4 Dec 12:24 UTC.)
  Exact parameters: bot/config/maker_*.toml; code: bot/pmbot/bot/{laddermaker,fairmaker,paper}.py (paper.py = HonestPaperBroker: latency tables from live data, calls really wait, queue shortens, fills known 0.5-1.9 s late, post-only refusals). It may STILL be too kind (see below).

## Journal events (one JSON per line)
mm_quote {t,key,side U|D,rung,depth,price,size,p,ref,eff,q (queue ahead),bb,ba,rel (second in window),up,dn (inventory)}; mm_cancel; mm_fill {t,key,side,price,size,p,edge,rel,up,dn,bn2 (Binance move in the last 2 s in bp, negative = price fell - verify),lag_ms}; mm_markout {key,side,h (s),price,size,p0,p1,d}; mm_pull {asset,move_bp,limit_bp,guard}; fv {t,key,mid,p} (every few seconds per window); settle {key,winner,up,down,cost,payoff,pnl}.
d5/outcomes.json = Gamma outcome (1.0 = Up won) for ALL windows seen, also those without fills.
Reference parser: /Users/maksym/Projects/Polymarket-strategy/research-2026-12-04/tools/fills.py (load(name) -> fills, settles; value30 by second-of-window and by edge). It reads ../data/j: COPY it and point D to d5/j. Other tools in that folder: pairs, depth, signal, calib, wins, 115_tools/verdict.py.

## First look at 21:08 UTC today (d5/verdict_21utc.txt)
ALL honest data so far is a HOT regime (Binance sigma >= 1.3 bp/s); the live loss happened in a CALM regime (96 % of its shares).
 unit  windows shares value30 c/sh (se)  outcome c/sh
 v2h     159   1816   +1.17 (0.90)       +3.30
 v3h      95    632   +1.39 (1.91)       +2.40
 v7      158   2342   +1.40 (0.91)       -0.40
 v7e      70    813   +1.58 (1.40)       -0.90
 v7f      48    383   +2.55 (2.65)       -5.08
 live maker (real money, calm regime): value30 -1.63 c/sh.
Nothing is significant. The verdict tool subtracts a "broker bias" = v2h - live = 2.80 c, but this mixes REGIME and BROKER effects (unresolved). Hypothesis for v7e/v7f: pulling earlier reduces stale fills; expected v7f > v7e > v7. Not visible yet (v7e - v7 = +0.18 c, v7f - v7 = +1.15 c, both t < 0.5). Fills per window with fills fall from 3.9 (v7) to 3.1 (v7e) to 2.2 (v7f).

## Established facts (do not re-derive; challenge only with data)
1. Real vs paper: plain paper v2 -0.2 c/sh vs live -2.6 c/sh on the same 101 windows. The live loss = fills within 1 s of the order's answer (45 % of shares, -4.1 c/sh).
2. STALE fills (edge < 0 at the fill; 26-51 % of shares) hold the whole loss in 4 datasets (3,362 shares): -3.4..-7.1 c/sh. Dropping fills with edge < 0/1/2 c would lift value30 from -0.51 to +2.0/+2.7/+3.7 c (hindsight upper bound).
3. The loss lives in fills after a >= 3 bp adverse Binance move in the last 2 s (11 % of shares, value30 -4 c, outcome -15.7 c).
4. Fair value carries information vs mid: outcome - mid = 0.24 x (fair - mid) (t 2.4, 2,247 windows).
5. Public tape (141 windows 1-3 Dec, /Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/tape; tape time = on-chain time, 2-3 s AFTER the match): average maker fill +0.23 c/sh; top-10 makers +0.47, ranks 11-50 +0.50, ~1,600 other wallets -0.10, ours -4.70. Touch fills from takers <= 100 shares lose (-0.2..-0.6 c); fills 2 / 3-4 / 5+ c deep earn +2.3 / +4.3 / +6.6 c (~2,200 shares/window across ~1,000 wallets). Winners: 100-450k shares/day, ~5,200 fills/day, standing on many levels; on 15-minute markets 9 of 9 top makers are positive, +5 c/sh vs +1.2 on 5m (reports/101) - a hypothesis, unverified.
6. Both-sides windows were +$54, one-side windows -$91 (paper v7, first 68 windows, a night downtrend).

## Dead ends already tested (do not redo unless you bring a NEW angle + data)
pause after a jump-pull (fills 0-10 s after a pull are even plus); volatility regime as a gate (live calm lost, hot ~0); deeper quotes (not better); quote age; averaging down; trend from previous window outcomes (P(same direction) = 0.489); ETH/SOL/XRP; tape-based ladder simulations (1 s stamps + 0-7 s lag jitter => inconclusive).

## Rules for you
- READ-ONLY world: no ssh, no server access, no pushes, no Telegram, no orders, no edits to bot/ (copy what you need). Public HTTP read only if essential.
- Work in /private/tmp/claude-501/s/439239089489/scratchpad/debate/<your role>/ . Python: /private/tmp/claude-501/s/439239089489/scratchpad/venv312/bin/python (numpy, pandas, scipy, matplotlib).
- Paths: fresh data d5 = /private/tmp/claude-501/s/439239089489/scratchpad/d5 (j/, outcomes.json, settles.csv, verdict_21utc.txt); code + reports clone = /private/tmp/claude-501/s/439239089489/scratchpad/bot (reports/101, 110, 111, 112, 115); earlier work = /Users/maksym/Projects/Polymarket-strategy/research-2026-12-03 (REPORT_110, REPORT_111, tape, Binance ticks work/agg + bn1s.npz, tools) and research-2026-12-04 (REPORT_115_v7_review.md, tools). Read REPORT_115 first.
- Statistics: windows are the unit (cluster by window, not by fill); report n windows, se/t; make a holdout (by day or alternating windows); COUNT the variants you tried and say so; give effects in c/share AND $/day at our size (a window with fills holds ~15 shares in v7; 288 windows/day); keep value30 and outcome PnL apart; regime (hot/calm) matters.
- Budget: at most ~45 tool calls. Be decisive; stop when the marginal result is small.
- You are one of four debaters (Toxicity, Markets, Execution, Skeptic). A second round follows in which each of you must rebut the others WITH DATA, so be precise and falsifiable.

## Output
Write the full report to <your folder>/report.md. Reply with <= 450 words: (1) your verdict in 3 lines; (2) the 1-3 concrete proposals (exact rule/parameter change) with effect size, n windows, t, holdout evidence and $/day; (3) what would falsify it and the cheapest test; (4) the strongest objection you expect from the other debaters.
