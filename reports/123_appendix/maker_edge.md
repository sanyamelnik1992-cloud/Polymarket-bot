# Can a maker earn? Decided-side resting bid on the 96-day tape + v8 journal diagnostics (7 Dec 2026)

Data: the 96-day public tape of research-2026-12-06/hist (1 Sep - 5 Dec 2026, read-only, nothing re-fetched) and the v7 / v8 / v2h paper
journals on the server (read-only dump through reports/116_tools/verdict.py v3 `load()`, `nice -n 19`; nothing written on the server).
Tools and full outputs: `tape/tape_maker.py`, `tape/analyze_maker.py` -> `tape/tables.md` (full grid); `v8/dump_fills.py`, `v8/analyze_v8.py` -> `v8/v8_tables.md`.

## Answer

1. **Decided-side resting bid: NO.** Over 96 days, on 15m and 5m BTC/ETH/SOL/XRP, a bid of 0.95-0.98 on the side the model has at p >= 0.97,
   p >= 0.99 or z >= 3.25 **loses money in every pessimistic cell and in all but three optimistic cells, in every month and in both halves**.
   At p >= .99, with the queue on our side (optimistic), it loses 0.1-1.7 c a share; with fills only on trades through the bid (pessimistic)
   it loses 1.7-3.4 c. At 10 shares a window that is about -$1 to -$11 a day on each of 15m and 5m. No bid level and no threshold reaches break-even. The best optimistic cell, 5m BTC z >= 3.25 at 0.97,
   is +0.49 c (t 1.7) with an optimistic queue and -0.86 c with a pessimistic one. On the most crowded book there is no reason to expect first place in the queue.
2. **Why: adverse selection.** The filled windows lose 2-10 % (the deeper the bid, the more), against 0.8-0.9 % for the sniper's taker entries at z 3.25. A third to a half of the filled shares arrive with a
   Binance move of >= 1 sigma*sqrt(3) against the leader in the ~1.5 s around the match. Our cancel cannot beat that (p90 1.2 s). Those fills lose 4-5 c a share.
   Fills in flat or favourable seconds earn +0.9 to +2.2 c, but nothing known before the fill picks them out. A pull rule on the 3 s before
   the decision (as LM2/LM3 `adv3_bp`) changes nothing. This matches the paper LM3 of November: the same idea in the closing minute,
   265 entries, 27 lost, -$31.49 (reports/74, 82, 89).
3. **v8 journal (5 Dec 11:21 - 7 Dec 19:32 UTC): no edge, no robust filter.** Market mark -0.2 c a share (t -0.3), v7 -0.3 (t -0.8). The
   +$41.7 by outcome (v7 +$3.9) is noise (outcome +1.0 c, t 0.5). After a fill the mid moves **6.8 c against us in 30 s** (drift, t -10).
   The rungs sit ~6.5 c under the mid, which only pays for that drift. Of ~30 buckets, 9 are positive in both halves, while ~7.5 are expected by
   chance alone. The only one that can be applied before the fill, has a reason behind it and is positive on all three measures in v8 is **G1 gap >= +10 c**:
   the bought token is underpriced by >= 10 c against our fair value. It has 44 fills in 25 windows, mid +8.5 c (t 2.2), drift +8.0 (t 1.3), outcome +10.7 (t 1.6).
   In v7 the same bucket is weak: mid +2.7 (t 1.0), drift 0.0, 20 windows.
4. **Recommendation: no maker variant has evidence.** Do not build or run a decided-side maker. The one hypothesis left can be tested at zero cost
   as a pre-registered partition of the v8 journal that is already running (section C). It needs no new unit and no config change.

## A. Decided-side resting bid on the tape

**Fill model.** For each window and bid level b, one bid of Q = 10 shares is placed on the Binance leader. It is live while the model
condition holds at t = trade second - 4 (LAG 4: tape time is chain time, 2-3 s after the match). The bid is hit by a taker SELL of the
leader at q <= b, or by a taker BUY of the other token at 1 - q (complementary matching). In the hist purchase convention that is a purchase
of the trailing outcome at 1 - q. (The brief wrote "buys of the opposite token at <= 1 - bid". In the book a buy of the opposite token
reaches our bid only at >= 1 - bid, which is the same thing as leader-equivalent price q <= b.) Each qualifying trade fills min(its size,
the rest of Q) at our price b; makers pay no fee.
- **opt**: any trade at q <= b fills us (we are first at b). **pess**: only trades strictly through the bid (q < b).
- **clean** (main): a fill is dropped when the last purchase of the leader in the 30 s before it was at <= b. In that case the ask was at or under
  our bid, so a post-only bid could not rest there and a plain bid would have been a taker. Without this filter every result is worse (T6).
- Model: the hist conventions (strike = mean Binance [start-62, start-3], 1 h sigma, z with the TWAP term). Inside the closing TWAP minute the
  TWAP-aware form is used: the known closes of the minute plus sd = sigma sqrt(n(n+1)(2n+1)/6)/60 for the n closes still to come.
  p >= .97 means z >= 1.88, p >= .99 means z >= 2.33, and z >= 3.25 is the live sniper's Binance equivalent.
- Lanes: 15m BTC/ETH/SOL/XRP, all 36.8k windows, x = 5-330 s before the end (clean, no selection). 5m and 15m alts were fetched only
  where Binance z reached 2.95 in the zone. To avoid look-ahead, their rows are kept only after the first second with z >= 3.0, when inclusion is
  already known. So 5m means "windows already decided early". x = 5-200 s on 5m.
- Verdict as in the hist study: Clopper-Pearson 95 % CI of the window loss rate vs break-even 1 - b, day-clustered t, halves = days 1-48 / 49-96.

**Main grid, p >= .99, Q 10, clean** (full grid incl. p >= .97 and z >= 3.25: `tape/tables.md` T1; uncapped size available ~100-110 shares a
filled window on 15m, ~165-175 on 5m):

| lane | bid | queue | windows | /day | loss % [95 % CI] | b/e % | c/share | t | $/day | H1 c | H2 c |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 15m | 0.95 | opt | 3832 | 39.9 | 6.45 [5.69-7.27] | 5 | -1.72 | -3.8 | -6.49 | -2.45 | -0.60 |
| 15m | 0.95 | pess | 2821 | 29.4 | 8.29 [7.30-9.37] | 5 | -3.40 | -6.1 | -9.53 | -4.19 | -2.20 |
| 15m | 0.96 | opt | 4778 | 49.8 | 5.02 [4.42-5.68] | 4 | -1.19 | -3.3 | -5.60 | -1.62 | -0.56 |
| 15m | 0.96 | pess | 3255 | 33.9 | 6.64 [5.80-7.55] | 4 | -2.84 | -5.9 | -9.20 | -3.47 | -1.91 |
| 15m | 0.97 | opt | 6046 | 63.0 | 3.80 [3.34-4.32] | 3 | -0.97 | -3.0 | -5.76 | -1.37 | -0.45 |
| 15m | 0.97 | pess | 3798 | 39.6 | 5.61 [4.90-6.39] | 3 | -2.74 | -6.0 | -10.32 | -3.35 | -1.91 |
| 15m | 0.98 | opt | 7643 | 79.6 | 2.67 [2.32-3.06] | 2 | -0.78 | -3.1 | -5.78 | -1.18 | -0.27 |
| 15m | 0.98 | pess | 4190 | 43.6 | 4.18 [3.59-4.83] | 2 | -2.29 | -5.7 | -9.49 | -2.91 | -1.47 |
| 5m | 0.95 | opt | 5167 | 53.8 | 6.41 [5.75-7.11] | 5 | -1.48 | -3.3 | -7.52 | -1.68 | -1.17 |
| 5m | 0.95 | pess | 4105 | 42.8 | 7.65 [6.85-8.50] | 5 | -2.68 | -4.8 | -10.88 | -2.90 | -2.32 |
| 5m | 0.96 | opt | 6852 | 71.4 | 4.77 [4.28-5.30] | 4 | -0.85 | -2.5 | -5.72 | -0.95 | -0.68 |
| 5m | 0.96 | pess | 4932 | 51.4 | 6.20 [5.55-6.91] | 4 | -2.23 | -5.3 | -10.90 | -2.41 | -1.96 |
| 5m | 0.97 | opt | 9284 | 96.7 | 3.36 [3.00-3.75] | 3 | -0.44 | -1.8 | -3.99 | -0.46 | -0.41 |
| 5m | 0.97 | pess | 5984 | 62.3 | 4.91 [4.38-5.49] | 3 | -1.92 | -5.5 | -11.45 | -2.14 | -1.60 |
| 5m | 0.98 | opt | 13275 | 138.3 | 2.00 [1.77-2.26] | 2 | -0.09 | -0.5 | -1.15 | -0.17 | +0.03 |
| 5m | 0.98 | pess | 6789 | 70.7 | 3.62 [3.19-4.10] | 2 | -1.68 | -5.7 | -11.32 | -1.96 | -1.32 |

- **p >= .97**: 15m opt -0.97 to -1.65 c, pess -2.36 to -3.08. 5m opt -0.18 to -1.68, pess -1.80 to -2.92. All NO.
- **z >= 3.25** (sniper strictness): 15m opt -0.83 to -3.32, pess -2.71 to -5.19. 5m opt -1.87 / -0.70 / -0.12 / **+0.12** (0.98, t 0.7, H1 -0.01),
  pess -1.57 to -2.87. Stricter z means fewer fills, not better ones: at z >= 3.25 the 15m filled windows lose 4.4 % (bid .97, opt) where
  the sniper's taker entries lose 0.80 %.
- **Coins** (p >= .99, bid .97, opt / pess): 15m BTC -0.65 / -2.49; 15m ETH+SOL+XRP -1.54 / -3.13 (worse than BTC, unlike the sniper);
  5m BTC +0.17 (t 0.7) / -1.34; 5m ETH+SOL+XRP -1.40 / -2.73. 5m BTC at z >= 3.25: +0.49 (t 1.7, both halves +) / -0.86.
  15m DOGE/BNB/HYPE: 3.4 filled windows a day, 7 shares, -1.64 / -1.09; the single-coin z >= 3.25 cells hold 11-146 windows and <= $0.2 a day (noise).
- **Seconds before the end** (p >= .99): the closing minute is the worst place (15m x 5-59: -3.19 / -4.65 at .97; 5m: -1.98 / -3.57).
  15m x 180-330 is the least bad (.97: -0.01 / -1.18; .95: +0.50 t 0.9 with H1 -0.90 / -0.58).
- **Months** (p >= .99, .97): 15m opt Sep -1.56 / Oct -0.65 / Nov -0.69 / Dec -0.18, pess -3.59 / -2.25 / -2.31 / -1.60.
  5m opt -0.52 / -0.16 / -0.61 / -1.68, pess -2.21 / -1.57 / -1.76 / -4.05. Every month is negative.

**Adverse selection** (p >= .99, opt, clean). The move is the leader's Binance move from ts-4 to ts-1, which straddles the match at ~ts-2.5. Decision at ts-4 plus
cancel p90 1.2 s means these fills could not have been cancelled, so they count as filled. Unit: sigma*sqrt(3).

| lane | bid | fills that came with | share of shares | share loss % | c/share |
|---|---|---|---|---|---|
| 15m | 0.97 | move against < -1 | 34 % | 7.74 | -4.74 |
| 15m | 0.97 | flat (-1..1) | 60 % | 2.15 | +0.85 |
| 15m | 0.97 | move with > +1 | 6 % | 1.39 | +1.61 |
| 15m | 0.95 | move against < -1 | 45 % | 10.33 | -5.33 |
| 15m | 0.95 | flat | 51 % | 3.89 | +1.11 |
| 5m | 0.97 | move against < -1 | 38 % | 6.65 | -3.65 |
| 5m | 0.97 | flat | 53 % | 1.48 | +1.52 |
| 5m | 0.95 | move against < -1 | 57 % | 9.09 | -4.09 |
| 5m | 0.95 | flat | 37 % | 2.84 | +2.16 |

- Who hits the bid: 72-83 % of the filled shares come from taker BUYS of the losing token (complementary); they lose -0.9 to -2.2 c.
  Taker SELLS of the leader give +0.2 to +0.7 c (-0.5 c on 5m at 0.95).
- Pull rule on information we have in time (Binance >= 1 sigma*sqrt(3) against the leader in the 3 s before the decision second): 15m .97
  opt -1.01 c vs -0.97 main; 5m -0.30 vs -0.44 (T6). It does not help. The deeper the bid (0.95), the larger the share of toxic fills.

**Versus the taker sniper (hist RESULT.md, LAG 4, band 0.985-0.99, z 3.25):** 15m 4 coins 0.80 % lost vs b/e 0.96 %, +0.16 c (t 1.0);
15m ETH+SOL+XRP +0.62 c (t 4.3, PROVEN, ~$1-2 a day); 5m +0.02 c. The taker buys a leader that is not yet moving against it. The maker gets filled mostly
when it is. Resting lower (0.95-0.98) does not pay for a loss rate 2-13 times higher.

## B. v8 paper journal (BTC 5m, honest broker)

Period 5 Dec 11:21 - 7 Dec 19:32 UTC; halves split at 6 Dec 15:27. c a share, size-weighted, window-clustered t. mid = book mid 30 s after the fill
(or the payoff) minus the price. drift = mid(t+30) - mid at the match. out = payoff - price.

| unit | fills | windows | mid c | drift c | out c | $ by outcome | mid H1 / H2 |
|---|---|---|---|---|---|---|---|
| v8 | 1194 | 409 | -0.2 (t -0.3) | -6.8 (t -10.0) | +1.0 (t 0.5) | +41.74 | -0.2 / -0.1 |
| v7 | 2421 | 578 | -0.3 (t -0.8) | -6.6 (t -14.2) | +0.0 (t 0.0) | +3.92 | -0.2 / -0.4 |
| v2h | 1276 | 372 | +0.0 (t 0.1) | | +0.4 (t 0.5) | +19.79 | +0.1 / -0.0 |

Where v8 wins and loses (all in `v8/v8_tables.md`, with v7 in the same buckets):
- **Seconds into the window**: 0-60 s +1.7 (both halves +; v7 -0.3), 60-180 s -1.3, 180-240 s +2.1 (both +; v7 +0.4). This does not replicate in v7.
- **Hour**: 18-24 UTC +4.1 (t 2.7, both halves +). v7 in the same hours shows -0.1. Two and a third days give 2-3 instances of each hour, so this is noise.
- **Price, side, regime**: nothing consistent. Hot -0.2, calm -0.2 (29 windows). U -0.0, D -0.4.
- **Gap at the quote** (fair - mid of the bought token): G1 4-10 c, the bulk of v8 (727 fills): -0.8 (drift -6.1, t -8.4). G2 -10..-4: mid +1.4,
  but drift -9.4. Its mark is the mechanical wedge (the rung sits far under the mid; the Skeptic's point 6 in verdict v3).
  **G1 >= +10 c: +8.5 (t 2.2), drift +8.0 (t 1.3), outcome +10.7 (t 1.6), 25 windows.** v7 in the same bucket: +2.7 / 0.0 / +4.6, 20 windows.
- **Model edge at the fill** (fair - price) >= 8 c: mid +5.4 (t 3.5) in v8 and +6.8 in v7. This cannot be a filter. The fairmaker logs `edge` with the fair value
  at the time of the fill (fairmaker.py:745), which is information we only have after the fill. Its drift is only +1.2 (t 0.6) and its outcome +0.9, so the mark is the wedge.
  Fills at edge < 3 c (45 % of v8's) give -2.7 (t -2.7) with drift -10.5: those are rungs picked off after the fair value moved, before the pull landed.
- **Multiple testing**: 9 of ~30 buckets are positive in both halves. Under pure noise each bucket has a 1 in 4 chance, so ~7.5 are expected.
  Only G1 >= +10 c has a mechanism ("the market lags our fair value", reports/117) and is positive in v7 as well, and there only weakly.

## C. Recommendation: no maker variant has evidence; one zero-cost check

- **Decided-side maker**: do not run it, on paper or live. The tape verdict is NO in every configuration, and LM3 already lost on paper in November.
- **v8**: its gate is KILLED by its own pre-registered rule; the journal shows no edge. If the owner wants one more maker hypothesis tested, use
  **G1 >= +10 c** as a pre-registered partition of the v8 journal that is already running. No new unit, no config change, no extra server load:
  - Sample: v8 fills logged after 2026-12-07 19:33 UTC, BTC 5m, whose STRICT quote (verdict v3 join: the quote resting at the match) has
    gap = fair - book mid of the bought token >= +10 c. Hot and calm are pooled. The unit is the window with >= 1 such fill.
  - One look at **150 such windows**. The in-sample rate is ~11-12 a day, so this is about 13-14 days (~20-21 Dec). If fewer than 150 by 31 Dec, look at what exists,
    flag it underpowered, and KILL unless PASS holds.
  - **PASS only if all hold**: drift (mid(t+30) - mid at the match) >= +2.0 c with window-clustered t >= 2.0; market mark (mid) >= +2.0 c;
    outcome >= 0; mid > 0 in both time halves of the sample. Otherwise **KILL**, and that is final (no re-cut of the threshold).
  - If PASS: a dedicated paper unit v9 = `config/maker_v8.toml` with `gap_min_c = 10.0`, `gap_mode = "G1"` (both keys exist), own
    `journal_dir` / `state_file`, gets a second look of 300 windows before any live money. Size of the prize if real: ~84 shares a day (12 windows) were filled in
    this bucket in-sample, so at most a few dollars a day, probably much less.

## Caveats

- Binance 1 s stands in for Chainlink, and chain time is 2-3 s after the match. LAG 4 gives the bot information up to ~1.5 s before the match. The tape
  cannot see the order book: queue position is bracketed by opt / pess, and the clean filter is a proxy for post-only.
- 5m and 15m alts are windows that were already decided early (the inclusion condition); 15m covers all windows. The study covers 1 Sep - 5 Dec only.
  Fees: the real taker fee is 0.05 p(1 - p), so a taker that is our counterparty pays it; makers pay none.
- The v8 numbers are 2.3 days of paper on the honest broker. Its real exchange latency tails (cancel p90 1.2 s) are longer than the broker's medians,
  so live would be worse, not better.

## Commands (PY = Polymarket-bot/.venv/bin/python -I)

```
$PY tape/tape_maker.py research-2026-12-06/hist tape 15m,5m,15alt      # candidate fills -> tape/cand_{15m,5m,15alt}.parquet
$PY tape/analyze_maker.py tape > tape/tables.md                         # T1 grid, T2 coins, T3 x zones, T4 months, T5 adverse, T6 filters
ssh ... 'cd /home/pmbot/Polymarket-bot && nice -n 19 .venv/bin/python -I - v7 v8 v2h' < v8/dump_fills.py > v8/fills.csv   # read-only
$PY v8/analyze_v8.py v8/fills.csv > v8/v8_tables.md
```
