# FACTS for the 11 Dec 2026 loss-avoidance research (read this first, then do your task)

You are one of several independent research agents. Nobody else sees your work until you write `RESULT.md`. Work ONLY in your own
folder `research-2026-12-11/<your-name>/` (create it). Read-only everywhere else. No server access, no git pushes, no orders, no
secrets. Public-data downloads are allowed only if you really need them (say why in RESULT.md).

## 0. Why this research exists (owner's words, 11 Dec, Russian, paraphrased)
The owner's goal: >= $50/day with losses "close to 0". Told that is impossible, the owner does not accept it: "other competitors lost
wallets too; we can find out WHEN we lose and NOT enter at such moments; or insure; or invent something else; there are definitely ways to
improve". Earlier the owner rejected: (a) "just remove the coin / the tier / fewer trades" (reads it as giving up), (b) any protection that
costs income. The owner's rule from 11 Nov: **keep the trade count, cut the loss SIZE or avoid identifiable bad moments.**
So every idea is judged by BOTH: losing days / loss size AND $/day (lead with the $/day number). A rule that costs income is reported
as such, honestly, with its price.

## 1. The bots (REAL MONEY, wallet $440 on 11 Dec 12:00 UTC)
All three are "buy the almost-decided side late in a window" snipers on Polymarket crypto Up/Down markets. A win pays +1..9 c a share,
a loss costs ~ -90..-99 c a share (one loss = 10-100 wins). Resolution = Chainlink price (mean of the last 60 one-second prints) vs a
strike (mean of 60 prints just before the window start). Our price feed = Chainlink via PolyBolt+RTDS ("cl_feed = both").
| bot | where | rule (see `repo/config/*.toml`, comments are long and useful) |
|---|---|---|
| Early sniper 15m (`pmbot-lock-15-early-live`) | 15m BTC/ETH/SOL/XRP | zone 120-300 s before the end; Chainlink z >= 4 (= Binance z ~3.25); ask 0.98-0.99 (BTC only 0.991-0.995, 30 sh); ETH/SOL/XRP 50 sh with top-ups; <= 3 windows at once; FIRST loss ends the day |
| "Ступени" 15m (`pmbot-lock-15-live`) | 15m BTC/ETH/SOL/XRP | last ~60 s of the window, TWAP-lock probability p in 4 tiers (p>=.99 @<=.98, .97 @<=.95, .95 @<=.93, .93 @<=.91), 40 sh (XRP 10), one entry at a time, shock pause; day stop -$36 |
| L99 (`pmbot-lock-99-live`) | 5m | p >= 0.99 model, asks 0.96-0.99, 15 sh |

Real money since 27 Nov (settles.csv, maker excluded): early 241 windows / 0 lost / +$34.75 (+0.96 c/share); Ступени 74 / 2 lost / +$65.80
(+6.8 c/share; +8.75 c since the 8 Dec size raise = luck, tape history says +1.5..2 c); L99 45 / 0 / +$10.49. Real losses ever: early BTC 19-20 Nov
(both at ask 0.990, Chainlink z 4.0), Ступени BTC 29 Nov (-$4.93), Ступени ETH 1 Dec (-$9.25), 12 Nov XRP, and older. Per day since 3 Dec:
+3.6 +3.1 +2.9 +4.0 +3.9 (small size), then after the size raise +14.8 +14.7 +26.2 +15.0. Brother's long-run expectation at today's sizes: $4.5-6/day, one
loss -$30..-50, about 1 day in 5 negative. A loss in one 15m slot is correlated across coins (they decide in the same second).

## 2. What was ALREADY tested (do not repeat; build on it). Reports in `repo/reports/` (127, 128, 126, 122) and `brother129/`
- Early sniper, 96-day public tape (1 Sep - 5 Dec): ETH+SOL+XRP 1877 entries / 6 lost (0.32 %), BTC 2248 / 27 lost (1.20 %, no edge at any z).
  The ONLY surviving loss filter: BTC buy band 0.991-0.995 (losing days 21 -> 5). It was found in-sample and failed out-of-sample once before
  (band 0.990), so treat it as "plausible protection", not proof.
- ~285 filter variants on ETH/SOL/XRP early (z, time in zone, 1 s volatility, Binance momentum, imbalance, book depth) and ~70 per LAG on Ступени:
  none held on the second half of days. They were single-feature THRESHOLD filters on tiny loss counts (6 losses for ETH/SOL/XRP!).
- Insurance variants (report 128), all on the tape: sell/hedge after a reversal (fair-priced: losing days 21 -> 34..36, worse), smart exit
  on Binance z < 2, other side bought at entry (2-5x overpriced), wait after a spike, Binance short hedge, 5m hedge: none adds money.
- Portfolio guards: per-coin day stop (+$1.1/day alone, ~0 with the BTC band), <= 2 windows per slot (weak), half size after a loss (no).
- Brother's report 129: the pie that ALL takers share in our zones/prices is ~ $480/day; we earn ~$5/day; $50/day needs 10x; wallet ladder
  $400 -> $4.5-6, $1000 -> $7-10, $3000 -> $11-18/day; only "new class" candidate = weather METAR race (10-30 % chance).
- z lower than 4 / later top-ups for BTC / macro releases / touch markets / alts at 15m: closed.
NOT yet done (your opportunity): pooled models that use ALL losses of ALL lanes for statistical power; path-shape features; cross-coin
state; calendar/regime flags; continuous "how close to losing" targets; confidence-weighted SIZE; clustering / cool-down; honest numbers.

## 3. Data on this Mac (all public tape + Binance; 96 days, 1 Sep - 5 Dec 2026)
`HIST=<local>/research-2026-12-06/hist` (read its `RESULT.md`, `tools/early_rows2.py` docstring, `tools/analyze.py`)
- `HIST/out/rows_15m_lag4.parquet` (1.28 M rows, BTC/ETH/SOL/XRP 15m), `rows_15alt_lag4` (DOGE/BNB/HYPE 15m), `rows_5m_lag4` (79 MB, 5m BTC/ETH/SOL/XRP,
  pre-filtered by Binance zmax >= 2.95), `rows_1h_lag4` (1h, 7 coins, only from 18 Nov). Same files without `_lag4` = LAG 1 (leaks 2-3 s of the future: do NOT use for verdicts).
- One row = one PUBLIC taker purchase of an outcome at `price` >= 0.90, `x` = seconds before the window end (`end - tb`), with features computed from
  Binance 1 s closes at second (tb - LAG), LAG = 4 s (the tape is chain time, 2-3 s behind the match): `lead_bp` (signed distance to the strike in bp,
  strike = mean Binance close [start-62, start-3]), `sigma_bp` (rms 1 s log return over 3600 s, bp), `z = |lead| / (sigma * sqrt((end-62-t) + 59/3))`,
  `lead_ok` (the purchase is on the leader's side), `won` (the purchased outcome won; truth from Gamma), `depth` (shares bought at the same or a better price within
  5 s, only for lead_ok rows with price >= 0.95), `asset`, `kind`, `slug`, `start`, `end`, `tb`, `side`, `size`, `buy`.
- `HIST/data/bn1s.npz`: Binance 1 s closes, keys `t0` (epoch of index 0) and `BTCUSDT ETHUSDT SOLUSDT XRPUSDT DOGEUSDT BNBUSDT HYPEUSDT`
  (index i = second t0+i), 31 Aug - 5 Dec. Use it to build PATH features at any second (flip counts, retracement, vol ratios, cross-coin state...).
- Raw tape per lane: `HIST/data/t15|t5|t1h|t15alt/{tr,st}/YYYY-MM-DD.parquet` + `windows.json` (slug, asset, start, end, win).
- Harness to copy: `repo/reports/126_tools/cap.py` (`pick(d, z, plo, phi, xlo=115, xhi=300)` = the first qualifying purchase per window; pnl per share =
  won - price - 0.05*p*(1-p)); `money.py` ($/day with a depth-capped size); `repo/reports/122_tools/{evidence,scoreboard}.py`; `HIST/tools/analyze.py` (`cp` Clopper-Pearson, `tclust`).
  Live-rule proxy used in all reports: early lane = `lead_ok`, Binance z >= 3.25, x 115-300, price 0.98-0.99 (ETH/SOL/XRP) / 0.991-0.995 (BTC).
- Live journals are NOT on this Mac (they are on the server; the orchestrator reads them). Real settled windows: `research-2026-12-11/settles.csv`.
- Other earlier agent data: `research-2026-12-07/{topup,tiers15,daily,l99,maker_edge}/`, `research-2026-12-04/`.

## 4. How to run Python
`PY=<repo>/.venv/bin/python` (3.12, numpy, pandas, pyarrow, scipy, matplotlib; NO sklearn). Do not use `-I` if you import
your own modules from your folder. If you need scikit-learn/lightgbm, make your OWN venv inside your folder (`/opt/homebrew/bin/python3.12 -m venv`, `pip install scikit-learn`)
- never install into the project venv. The Mac is shared: keep memory < 6 GB, no process longer than ~15 min.

## 5. Rules of evidence (non-negotiable; this project was burned by in-sample "discoveries")
1. Pre-register: write your candidate list, split and success rule in `PREREG.md` BEFORE looking at test results.
2. Choose on one period, judge on another: primary = chronological (fit/choose on 1 Sep - 3 Nov, test on 4 Nov - 5 Dec), secondary = a leave-one-block-out check on 4 blocks
   (~24 days). A rule counts only if it passes BOTH. Count every variant you tried (N_trials) and say it in RESULT.md; with N_trials large, demand p < 0.01 one-sided.
3. Every verdict shows, side by side: entries/day kept, c/share, $/day (size-weighted with depth cap as in `money.py`), lost windows, LOSING DAYS (UTC), worst day, and for
   the BASELINE too. Report absolute numbers, not only percentages. Clopper-Pearson for rates; day-clustered t for money.
4. Losses in a slot are correlated (coins decide in the same second): the independent unit is the slot/day, not the entry. Do not claim t from 30 correlated losses.
5. A result that only works at LAG 1 is dead. Features must be computable in real time by the live bot from its own Chainlink/Binance feeds and the order book (say which).
6. If you find nothing, say so plainly with the power you had (what size of effect you could have detected). "No signal at this power" is a valid, useful answer.

## 6. Deliverable
`research-2026-12-11/<your-name>/RESULT.md` (<= 150 lines): FIRST 6 lines = plain-Russian verdict for a non-technical owner (what we can/cannot know in advance, how much
money/losses it changes, one recommended action or "nothing found"). Then English: method, N_trials, table of results (baseline vs rule, both periods), the exact rule
definition (code snippet), the biggest weakness, what would falsify it. Keep scripts in your folder. Budget: aim for <= ~100 tool calls; do not wander.
