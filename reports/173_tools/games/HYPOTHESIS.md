# College basketball, college football, NFL in play: written 24 Dec 2026 08:22 UTC, before any price of these leagues was compared with a chance

Same three rules as for the NBA (HYPOTHESIS.md there), nothing tuned; the chance now is ESPN's own win probability of the last play LAG s before the trade:
A chance >= 0.98, margin >= 1 c after the fee 0.05 p (1 - p), price 0.90-0.985; B chance >= 0.95, margin >= 2 c, price 0.80-0.97; C chance >= 0.99, margin >= 0.5 c, price 0.95-0.995.
One bet a game (first qualifying offer), LAG 60 s is the main number (30 and 120 s for information), game not over.
First look: season 2026-27 (NFL, CFB, CBB). Confirmation for whatever passes: season 2025-26, looked at once.
Pass: >= +1 c a share (A, C) or >= +1.5 c (B), t >= 2, in BOTH seasons; losses <= 1.5 x what the chance promises.

## Results (24 Dec, LAG 60 s)
First look 2026-27: NFL and CFB failed on all three rules; CBB: A 151 / 1 lost / +3.00 c (t 4.4), B 226 / 11 / +2.74 (t 1.9), C 133 / 0 / +1.62 (t 21.9).
Confirmation, CBB season 2025-26 (looked at once, 11:36 UTC, 4 379 matched games, $61.6M in play):
A 739 / 11 lost / +1.72 c, t 3.9, promised 7.6 lost -> PASS (11 <= 11.4); B 753 / 43 / +1.44 c, t 1.7 -> FAIL; C 1 116 / 5 / +1.12 c, t 5.6, promised 4.7 -> PASS.
So A and C passed in both seasons. Everything below this line (splits, sizes, other lags) is exploration, not confirmation.

## Women's college basketball (series 10471): written 24 Dec 11:41 UTC before any of its trades was seen
The same rules A and C, LAG 60 s, one bet a game, nothing tuned. Both seasons (2025-26 and 2026-27 to 23 Dec) are one test: pooled >= +1 c a share and t >= 2 for the rule to count,
losses <= 1.5 x the chance's promise. Its use: an independent check of the men's result and more games for the same bot.

### Result of the women's test (24 Dec 11:42 UTC): PASS
Pooled 2025-26 + 2026-27, 5 534 games, LAG 60: A 1 416 bets / 7 lost / +2.80 c (t 14.9), C 2 450 / 4 / +1.59 c (t 19.1), A+C 2 611 / 9 / +1.89 c (t 16.1). LAG 120 the same (+1.82 c).
Newly matched games (build2.py): 694 / 4 / +1.58 c (t 5.5). 2026-27 alone 267 / 3 / +1.33 c (t 2.1): fewer offers than last year.

### Own chance (own_fit.py: score, clock, pre-game strength; fitted on men's 2023-24 and 2024-25 only), A+C, LAG 60
men 2025-26 2 926 / 46 / +0.88 c (t 3.8), 2026-27 592 / 10 / +1.06 (t 2.0); women 2 274 / 3 / +2.01 (t 24.8), 197 / 0 / +2.32 (t 18.7).
Both chances must agree ("min"): men 1 456 / 11 / +1.29 (t 5.7), 213 / 2 / +1.93 (t 2.9); women 2 217 / 3 / +1.99 (t 23.9), 171 / 0 / +2.25 (t 18.0).
=> the result does not come from hindsight in ESPN's stored numbers.

## NHL and WNBA: written 24 Dec 11:47 UTC before any of their trades was seen
Own chance only (ESPN has none for NHL): logistic regressions of "home wins" by seconds left on lead + pre-game strength, NHL fitted on 2023-24 and 2024-25, WNBA with ESPN's chance (the same rule as
the other leagues). Rules A and C, LAG 60 s, one bet a game. NHL: seasons 2025-26 and 2026-27 (to 23 Dec) pooled; WNBA: 2026 season. Pass: >= +1 c a share, t >= 2, losses <= 1.5 x promised.

### Result (24 Dec 11:51 UTC): NHL and WNBA FAIL
NHL, LAG 60, A+C: 2025-26 458 bets / 10 lost / +0.72 c (t 1.0), 2026-27 218 / 9 / -1.28 c (t -1.0); pooled 19 lost against 7.4 promised. LAG 10 last season +1.63 c (t 3.2), this one -0.18: a race at best. Closed.
WNBA 2026, A+C: 185 / 6 / +0.24 c (t 0.2). Closed. (Both leagues: median volume $170-570k a game; the college edge is in games under $100k.)

## How long the cheap prices last (minutes2.py, 24 Dec, minute prices of the Data API, games since 17 Dec, own chance, the minute's price = mid / last, NOT the ask)
- men 300 games: the rule holds in 96 (32 %), 0 lost, first such minute's price .982 -> +1.71 c; median 4 minutes a game (mean 11.2); a run of >= 3 min in 53 %, >= 5 min in 44 %.
- women 228 games: 142 (62 %), 3 lost, -0.46 c; median 4 minutes (mean 8.1); >= 3 min 48 %, >= 5 min 27 %.
- So it is a matter of minutes, not of milliseconds. The last week of the women's games was slightly negative by these prices.

## The strength input (own_var.py, 24 Dec; A+C, own chance, chance 60 s old)
- strength from ESPN's pre-game chance / from the market's own price before the tip-off / a fixed one (0 = even sides, 0.67 = the leader is a 25 % side, 1.3 = a 10 % side):
  men 2025-26 2 926 / 46 / +0.88, 2 583 / 36 / +0.94, 2 296 / 37 / +0.73, 1 746 / 21 / +0.78, 1 371 / 11 / +1.07;
  men 2026-27 592 / 10 / +1.06, 397 / 4 / +1.87, 413 / 6 / +1.53, 267 / 2 / +2.06, 179 / 2 / +1.69;
  women 2025-26 2 274 / 3 / +2.01, 1 959 / 0 / +1.85, 2 073 / 0 / +1.98, 1 920 / 0 / +1.83, 1 811 / 0 / +1.73;
  women 2026-27 197 / 0 / +2.32, 65 / 0 / +1.93, 94 / 1 / +1.24, 55 / 0 / +1.92, 39 / 0 / +1.66.
- Every variant is positive in all four samples: the result does not hang on the strength input. The bot uses the market's own price before the tip-off, else the leader taken for a 25 % side.
