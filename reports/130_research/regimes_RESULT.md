ВЕРДИКТ: заранее вычислить «опасный момент» (час суток, день недели, всплеск волатильности, «шторм», прошлый день, недавний проигрыш) для раннего 15-минутного бота НЕ получилось: из 29 заранее записанных проверок (+6 дополнительных) ни одна не подтвердилась на второй половине данных (4 нояб – 5 дек).
Что проверяли: 91 день, 24 тыс. входов по всем рынкам; у самого раннего бота за 91 день всего 8 проигрышей (во втором периоде 0), а по всем 15- и 5-минутным рынкам вместе — 230 проигрышей и 808 «чуть не проиграл». Проигрыши раннего бота случаются в обычных условиях, не «в бурю» и не в особые часы; похожи на случайные редкие события.
Что реально есть: (1) несколько монет проигрывают ВМЕСТЕ в одном 15-мин. слоте (3 таких слота против 0,2 по случайности) — но после этого следующие часы и остаток дня НЕ опаснее обычного (дней с 2+ проигрышами 9 при 8,8 ожидаемых); (2) «шторм» (≥2 из 4 монет резко сдвинулись за 15 мин) — «почти-проигрышей» в 1,7–1,8 раза больше, в обоих периодах, но только на 5-минутных рынках (на 15-минутных эффекта нет) и реальных проигрышей во втором периоде больше не стало.
Цена фильтров: любое «не входить в такие-то часы/дни/режимы» режет доход раннего бота на 0,2–2,5 $/день (база на прокси ≈ +3,4 $/день осенью, +4,4 ноябрь–декабрь) и почти не убирает проигрыши; уменьшать размер в «опасные дни» тоже отнимает доход (0,2–1,2 $/день), а худший день почти не меняется. Дневной стоп в симуляции раннего бота полезен: худший день −87 → −46 $, +0,5 $/день осенью (на широком наборе монет он, наоборот, стоит 0,5–0,8 $/день).
Мощность: по «почти-проигрышам» всех рынков во втором периоде крупный «опасный момент» (×2 при ≥ 6 % входов) мы нашли бы с вероятностью 92–98 % — значит такого нет; эффекты ×1,5 и слабее могли спрятаться (шанс найти ≈ 60 %). По 8 проигрышам самого раннего бота проверить нельзя ничего (шанс найти даже ×3 всего 30–38 %); подтвердить ×2 по его проигрышам нужно ≈ 2 года данных, по «почти-проигрышам» ≈ 4–5 месяцев.
РЕКОМЕНДАЦИЯ: ничего не включать, дневной стоп оставить как есть. На бумагу (наблюдать, не торговать) — две идеи: «пауза 1 слот после любого проигрыша» (15-мин. входы сразу после проигрыша почти-проигрывали в 2,5 раза чаще: 12 случаев против 4,8, пока не доказательство) и «шторм» для 5-мин. бота L99 (если эффект на него переносится; он зарабатывает ≈ 0,4 $/день, выигрыш ≤ 0,1 $/день).

# "regimes" - can we find the KIND of moment in which the sniper loses? (11 Dec 2026; scripts, PREREG.md and CSVs in this folder)

**Answer: nothing found that holds out of sample for the early 15m lane.** One market-state signal holds for near-misses on the 5m lane only (storm15, x1.7-1.8, both periods, 4 of 4 blocks); on the
15m lane it has no effect and on real losses it did not replicate in period 2. Power was the limit: the early-lane proxy has 8 losses in 91 days (0 in period 2).
**Recommendation:** change nothing (keep the day stop; every stand-down tested costs $0.03-2.5/day on the early lane and avoids 0-3 of 6 lost windows in period 1, 0 in period 2); paper-test two cheap ideas only: a 1-slot pause after any pool loss (CL1) and storm15 for 5m bots.

## 1. Method (PREREG.md was written before any flag-vs-outcome number; amendments are in its ADDENDUM)
- Data: public tape (LAG 4) + Binance 1 s; sample 6 Sep - 5 Dec = 91 days (first 5 days = percentile warm-up). Choose = 6 Sep-3 Nov (59 d), test = 4 Nov-5 Dec (32 d); 4 blocks of 24 d. No downloads.
- Populations (first qualifying purchase per window, z >= 3.25): P1 early live proxy (2625 entries, 8 lost on 6 days; period 2: 689 / 0); P2 15m, 7 coins, 0.97-0.99 (5633 / 45 lost);
  P3 5m, 4 coins, 0.97-0.99 (15960 / 185); POOL = P2+P3 (21593 entries, 230 lost, 808 near-misses). P4 1h (235 / 0 lost) carries no information, unused.
- Labels: LOSS (Gamma truth) and NEAR-MISS (NM) = final Binance TWAP margin < 1 sigma-unit, margin = signed (mean close [end-62,end-3] - strike) / (sigma_1h*sqrt(rem+59/3));
  includes losses, 3.7 % of entries (3.5x the losses); 235 of 252 losses have margin < 0 (Binance proxy of Chainlink). Continuous margin (innov = margin - z) is shown in tables_extra.md.
- 29 pre-registered flags (calendar 10, market regime 9, day state 5, cool-down after a pool loss 5), exact definitions in PREREG.md section 4. Features known at second tb-4.
- Test: expected rate per stratum (lane x coin x price band x entry-z bin: coin, band AND z are controlled); T = sum(y-p)/sqrt(sum p(1-p)+2); null = 10,000 circular SHIFTS of the flag series against the entries
  (keeps slot/day clustering of both series); one-sided p; family-wise maxT over the 29 flags. Ratio = observed / expected events of the flagged group (POOL, NM, controlled).
- SURVIVE needs S1 (period 1: adj p <= 0.10 and ratio >= 1.3) AND S2 (period 2: p <= 0.05/m, ratio >= 1.3, loss ratio > 1) AND S3 (ratio > 1 in >= 3 of 4 blocks, every leave-one-block-out ratio >= 1.2, 15m alone > 1 in both periods).
- N_trials: 29 pre-registered flags (primary POOL x NM); post-hoc +6 flags (35); 12 pre-specified policy variants; 1 ceiling model; descriptive tables select nothing.

## 2. The 29 flags (POOL near-miss; share = % of entries flagged, period 1 / period 2; min detect = smallest ratio detectable with 80 % power)
| flag | meaning | share of entries % (p1/p2) | NM ratio p1 [adj p] | NM ratio p2 [p] | LOSS ratio p1/p2 | 15m-only NM ratio p1/p2 | min detect ratio p1/p2 |
|---|---|---|---|---|---|---|---|
| C1 | 00-02 | 10.8/11.5 | 1.06 [1.00] | 1.26 [0.071] | 1.03/1.63 | 1.56/1.88 | 1.35/1.55 |
| C2 | 07-09 | 8.6/8.3 | 0.96 [1.00] | 0.82 [0.750] | 0.79/0.50 | 1.18/1.20 | 1.40/1.65 |
| C3 | 12:00-12:45 | 3.9/4.4 | 1.22 [0.99] | 1.40 [0.154] | 1.89/1.58 | 1.95/0.77 | 1.61/1.93 |
| C4 | 13:15-14:00 | 5.1/3.5 | 0.86 [1.00] | 0.34 [0.977] | 0.63/0.00 | 0.56/0.76 | 1.53/2.03 |
| C5 | 15:30-16:30 | 2.6/1.8 | 0.49 [1.00] | 1.52 [0.239] | 0.43/0.00 | 0.00/4.48 | 1.77/2.37 |
| C6 | 18-20 | 7.9/5.6 | 0.68 [1.00] | 0.87 [0.664] | 0.78/0.36 | 0.77/0.44 | 1.41/1.78 |
| C7 | 21-23 | 9.1/9.1 | 0.91 [1.00] | 0.88 [0.699] | 0.95/1.56 | 0.71/0.61 | 1.38/1.62 |
| C8 | weekend | 32.2/33.4 | 0.95 [1.00] | 0.71 [0.920] | 1.19/1.10 | 0.68/0.56 | 1.17/1.53 |
| C9 | end min :00-:05 | 17.1/17.0 | 0.97 [1.00] | 0.99 [0.556] | 1.08/0.73 | 0.76/1.53 | 1.24/1.46 |
| C10 | end min :25-:35 | 25.7/25.8 | 1.03 [1.00] | 1.10 [0.250] | 0.92/0.94 | 1.24/0.93 | 1.20/1.37 |
| R1 | BTC rv1h high | 6.1/16.9 | 1.25 [0.90] | 0.77 [0.896] | 1.33/1.03 | 0.34/0.77 | 1.46/1.48 |
| R2 | BTC rv6h high | 6.8/21.0 | 1.14 [1.00] | 0.87 [0.775] | 0.63/1.02 | 0.78/0.75 | 1.44/1.42 |
| R3 | BTC rv24h high | 7.4/33.4 | 1.11 [1.00] | 0.92 [0.754] | 1.16/1.18 | 1.58/1.03 | 1.45/1.33 |
| R4 | own 5m/1h vol ratio high | 22.0/33.5 | 1.12 [0.93] | 1.06 [0.319] | 1.05/0.95 | 1.07/1.27 | 1.22/1.32 |
| R5 | BTC 15m/1h vol ratio high | 19.3/24.3 | 1.22 [0.34] | 1.07 [0.322] | 1.46/0.61 | 1.07/1.11 | 1.25/1.39 |
| R6 | storm 5 min | 4.8/7.2 | 1.64 [0.08] | 1.30 [0.135] | 2.25/0.69 | 1.66/0.00 | 1.47/1.73 |
| R7 | storm 15 min | 4.0/5.5 | 1.74 [0.06] | 1.61 [0.028] | 2.48/1.08 | 0.77/0.81 | 1.49/1.79 |
| R8 | prev slot late reversal | 1.7/1.6 | 1.27 [1.00] | 0.63 [0.728] | 1.61/0.00 | 1.08/3.13 | 1.75/2.40 |
| R9 | chop 24h | 10.9/12.0 | 1.11 [1.00] | 0.97 [0.531] | 1.14/0.69 | 1.18/1.00 | 1.34/1.55 |
| D1 | prev-24h range high | 34.4/54.6 | 1.11 [0.84] | 0.95 [0.706] | 1.18/1.00 | 1.39/1.02 | 1.17/1.26 |
| D2 | prev-24h abs return high | 32.1/42.3 | 1.11 [0.86] | 0.91 [0.779] | 1.03/0.88 | 1.31/1.04 | 1.21/1.29 |
| D4 | prev-24h max 15m move high | 33.7/12.4 | 1.08 [0.98] | 1.45 [0.014] | 0.95/1.02 | 1.11/1.22 | 1.20/1.53 |
| D5 | prev day had a loss | 48.5/18.5 | 1.10 [0.72] | 0.90 [0.768] | 1.33/1.07 | 1.15/0.89 | 1.16/1.43 |
| D6 | prev-24h chop | 42.3/46.2 | 0.88 [1.00] | 1.07 [0.204] | 0.88/1.02 | 0.78/0.84 | 1.16/1.27 |
| CL1 | pool loss <=1 slot ago | 4.1/2.8 | 1.34 [0.82] | 1.34 [0.210] | 1.33/1.27 | 2.22/4.64 | 1.53/2.09 |
| CL2 | <=2 slots | 7.0/4.8 | 1.14 [1.00] | 1.08 [0.381] | 1.34/0.75 | 1.24/2.68 | 1.42/1.82 |
| CL4 | <=4 slots | 11.5/7.6 | 1.10 [1.00] | 1.12 [0.326] | 1.37/1.46 | 1.21/1.96 | 1.33/1.67 |
| CL8 | <=8 slots | 20.6/12.6 | 1.06 [1.00] | 1.25 [0.130] | 1.18/1.82 | 0.86/2.54 | 1.25/1.53 |
| CL24 | <=24 slots | 48.5/30.0 | 1.04 [1.00] | 1.03 [0.404] | 1.14/1.24 | 1.06/1.59 | 1.14/1.34 |
'Stale 1 h sigma' (R4 own-coin 5m/1h vol ratio, R5 BTC 15m/1h): ratios 1.12/1.06 and 1.22/1.07, not significant. R8 flags only 1.6 % of entries (min detect 1.75-2.4: untestable).
Calibration: null sd of T ~1.0 (POOL NM), so the shift test is not inflated by clustering. Calendar buckets (Bonferroni x10): none significant (smallest raw one-sided p: C3 LOSS period 1 0.053, C1 NM period 2 0.071); weekend and the two minute-of-hour buckets are flat.
Post-hoc (35 trials): calm-BTC flags R1L/R2L/R3L (NM ratio 0.84-1.02 in period 1, 0.75-0.90 in period 2), own-coin calm R4L (0.70 / 0.74), DST-aware US-Eastern 8:15-9:00 data window (1.30 / 0.34) and 9:30-10:30 cash open (1.00 / 1.34): nothing.

Power by simulation (inject rate ratio r on the flagged entries of a real flag, same T + shift test, 300 sims, one-sided 5 %): size 0.02-0.10 at r = 1.
| case (events) | flag (share) | power r=1.5 | r=2 | r=3 |
|---|---|---|---|---|
| POOL near-miss, test period 4 Nov-5 Dec (177) | R7 (6 %) / R9 (12 %) / C8 (33 %) | 0.55 / 0.63 / 0.65 | 0.92 / 0.98 / 0.95 | 1.00 |
| 15m P2 near-miss, 91 d (161) | R7 (4 %) / R9 (11 %) | 0.26 / 0.58 | 0.52 / 0.96 | 0.92 / 1.00 |
| 15m P2 loss, 91 d (45) | R9 (11 %) / C8 (33 %) | 0.25 / 0.34 | 0.62 / 0.61 | 0.94 / 0.88 |
| early P1 near-miss, 91 d (48) | R9 (11 %) / C8 (30 %) | 0.29 / 0.35 | 0.61 / 0.71 | 0.95 / 0.93 |
| early P1 loss, 91 d (8) | R9 (11 %) / C8 (30 %) | 0.12 / 0.07 | 0.16 / 0.17 | 0.38 / 0.30 |
So a x2 danger state covering >= 6 % of entries would have been found in the test period (>= 92 %); x1.5 or weaker, and anything about the 8 early-lane losses alone, could hide.

## 3. Survivors (PREREG gates) and the one 5m signal
| flag | S1 (adj p, ratio) | S2 (p, ratio, loss ratio) | S3 | verdict |
|---|---|---|---|---|
| R6 storm 5 min | 0.083, 1.64 pass | 0.135, 1.30 FAIL | 15m ratio 1.66 / 0.00 FAIL | no |
| R7 storm 15 min | 0.059, 1.74 pass | 0.028 (needs 0.025), 1.61, 1.08 FAIL | 15m ratio 0.77 / 0.81 FAIL | no (POOL) |
| R7 on the 5m lane alone (post-hoc subpopulation) | 0.019, 1.84 pass | 0.0175, 1.72, 1.14 pass | blocks 1.88 1.50 2.15 1.59, LOBO >= 1.65 pass | holds for NM; LOSS 20 vs 7.0 expected in p1 (x2.9), 3 vs 2.6 in p2 |
5m lane (P3, proxy 15 sh, no stop): storm15 marks 4.3 % / 5.8 % of entries (p1 / p2): NM 8.9 % vs 3.9 % / 6.9 % vs 3.5 %; loss 3.79 % vs 1.04 % / 1.38 % vs 1.14 %; c/share -2.00 vs +0.35 / +0.28 vs +0.13;
skipping them: $/day 6.71 -> 9.29 (lost 142 -> 122) in period 1, 1.85 -> 1.73 (43 -> 40) in period 2. 15m lane: R7 marks 3.3 % / 4.5 % of P2 entries, 0 losses and 3 near-misses inside; the 15m lane gets no benefit.

## 4. Clustering and cool-down (item 4)
Losses vs independent entries (sim with stratum rates, 5000 sims), blocks holding >= 2 losses, observed vs expected:
| lane | same 15-min slot | 1 h | 6 h | 1 day |
|---|---|---|---|---|
| 15m (45 losses) | 3 vs 0.2 (p 0.0004) | 3 vs 0.6 (0.02) | 5 vs 3.0 (0.19) | 9 vs 8.8 (0.52) |
| 5m (185 losses) | 22 vs 3.3 (<1e-4) | 27 vs 10.1 (<1e-4) | 45 vs 36 (0.065) | 43 vs 52 (none) |
Losses cluster INSIDE a slot / hour (coins decide together), not across hours or days at 15m: after a loss the rest of the day is not more dangerous.
Loss rate of POOL entries after a pool loss (base 1.08 % / 1.00 % in p1 / p2): next 1 slot 1.46 / 1.48 %, 2 slots 1.44 / 0.86, 4 slots 1.45 / 1.65, 8 slots 1.27 / 1.98, 24 slots 1.23 / 1.31 (adj p 0.8-1.0). Near-miss next slot 5.2 % vs 3.8 % in both periods.
15m entries only, next slot: near-misses 12 vs 4.8 expected (x2.5; p1 9 vs 4.1, p2 3 vs 0.6; p 0.005, adj 0.14), losses 2 of 173 vs 1.3 expected: a paper forward-test candidate, not a finding.

## 4b. What the losses look like (descriptive, nothing selected from it)
- P1 (8 losses, 6 days): 6 of 8 were razor-thin (final margin within 0.6 sigma-units of the strike), 1 real reversal (BTC 4 Oct, -4.6); NONE had a high-vol (R1-R3) or storm (R6/R7) flag; 2 were second losses of a day (28 Sep BTC 05:40 then SOL 09:10; 3 Oct ETH 10:27 then 12:25).
- P2 (45 losses): 25 thin (< 0.6), 9 deeper than -1.5; share of LOSSES vs share of ENTRIES with the flag on: R1 2.2 vs 7.8 %, R2 2.2 vs 9.6 %, R6 2.2 vs 5.6 %, R7 0 vs 3.5 %: 15m losses are not concentrated in volatile moments.

## 5. Money, both periods, absolute (early-lane proxy P1, live limits: <= 3 windows/slot, size min(depth,30 BTC/50), day stop at the first own loss)
Columns: period 1 (59 d) $/day | entries/day | lost | losing days | worst day $ ;  period 2 (32 d) the same. Baseline = A1 (current rule).
| rule | p1 $/day | n/day | lost | lose-d | worst | p2 $/day | n/day | lost | lose-d | worst |
|---|---|---|---|---|---|---|---|---|---|---|
| A1 CURRENT day stop (baseline) | +3.40 | 30.5 | 6 | 5 | -45.6 | +4.44 | 21.4 | 0 | 0 | +0.7 |
| A0 no stop | +2.92 | 32.5 | 8 | 4 | -87.0 | +4.44 | 21.4 | 0 | 0 | +0.7 |
| A2 stand down 2 h / 6 h after own loss | +3.70 / +3.67 | 32.2 / 31.7 | 7 / 6 | 5 | -45.0 / -45.5 | +4.44 | 21.4 | 0 | 0 | +0.7 |
| A3 half size 6 h after own loss | +3.27 | 32.5 | 8 | 5 | -65.6 | +4.44 | 21.4 | 0 | 0 | +0.7 |
| A4 stop only the coin that lost | +3.55 | 31.7 | 7 | 5 | -45.4 | +4.44 | 21.4 | 0 | 0 | +0.7 |
| A5 + 1 slot pause after ANY pool loss | +3.15 | 29.5 | 6 | 5 | -45.8 | +4.38 | 21.0 | 0 | 0 | +0.7 |
| skip storm15 (R7) | +3.18 | 29.2 | 6 | 5 | -46.0 | +4.22 | 20.1 | 0 | 0 | +0.7 |
| skip BTC 15m/1h vol ratio high (R5) | +2.14 | 23.7 | 6 | 6 | -46.4 | +3.24 | 15.3 | 0 | 0 | +0.3 |
| skip weekend (C8) | +2.46 | 21.5 | 4 | 4 | -45.5 | +3.12 | 15.1 | 0 | 0 | +1.7 |
| skip day after a loss day (D5) | +1.21 | 15.7 | 3 | 3 | -45.5 | +3.74 | 17.9 | 0 | 0 | +0.7 |
| x0.5 on wide-range days (D1) | +2.80 | 30.5 | 6 | 5 | -45.5 | +3.20 | 21.4 | 0 | 0 | +0.3 |
Price of a stand-down on P1 (skip flagged, under the live rule; cost = lost $/day; period 1 / period 2; baseline +3.40 / +4.44): regime flags R1-R9 cost $0.10-1.26 / $0.03-1.53, remove 0.5-7.5 / 0.2-7.8 entries/day and avoid 0-1 / 0 of the
6 / 0 lost windows; calendar C1-C10 cost -0.40..1.08 / 0.11..1.32 (0-2 / 0 lost avoided); day-level D1-D6 cost 0.44-2.19 / 0.66-2.49 (1-3 / 0 avoided); cool-down CL1-CL24 cost 0.25-1.51 / 0.06-1.21 (0-3 / 0 avoided). Full list: econ_flags.csv.
Day state (tables_extra.md B): P2 losses per 100 entries on flagged vs other days, period 1 / 2: D1 1.25 vs 0.70 / 0.50 vs 0.40; D2 1.31 vs 0.68 / 0.43 vs 0.47; D5 1.07 vs 0.70 / 0.51 vs 0.44; weekend 0.74 vs 0.95 / 0.54 vs 0.41 - day effects exist in period 1 only.
Same on P2 (all coins, 50 sh, a bigger sample of the same lane): A1 +5.10 (26 lost, 21 lose-d, worst -41.6) / +4.98 (5, 4, -32.4); A0 +5.55 (36, 19, -83.6) / +5.81 (5, 4, -27.0);
A4 +6.69 (29, 19, -36.4) / +5.39 (5, 4, -27.4); A2(2 h) +6.20 (33, 19, -61.1) / +6.54 (4, 3, -27.3); A5 +4.77 (26, 21, -41.6) / +5.93 (4, 3, -32.4); skip D5 +4.11 (11, 9, -37.3) / +3.95 (4, 3, -32.4).
Reading: the day stop caught 2 of the 8 P1 losses (second losses of a day) and halves the worst day, but costs $0.45-0.83/day on the broad lane; no variant beats it on all metrics in both periods and both populations
(A4 = per-coin stop gains $0.0-0.15/day on P1 and $0.4-1.6/day on P2, same or better worst day, +1..3 lost windows in period 1). Period 2 has 0 P1 losses, so every stand-down can only cost money there. D5 shows the trap: in period 1 on P2 it cut losses 26 -> 11 for -$1.0/day, in period 2 5 -> 4 for -$1.0/day.

## 6. Combined danger score (item 6)
No flag survived in both periods on POOL, so by PREREG nothing is combined. Ceiling check (post-hoc): ridge-logistic on ALL 29 flags + strata, fit on period 1, scored on period 2: AUC gain over strata-only
-0.006 [-0.025, +0.014] (near-miss, POOL; 15m alone +0.023 [-0.014, +0.060]) and -0.022 [-0.057, +0.018] (loss); top-decile capture of period-2 near-misses 12.4 % vs 10.4 % expected. Coin + band + z alone give AUC 0.57 / 0.65.

## 7. Rules that came closest (exact definitions; none recommended for live)
```python
# storm15 (R7), known at t = tb - 4, Binance 1 s closes P[c]; sig = rms of 1 s log-returns (bp) over the last 3600 s (the sigma of z)
storm15 = sum(abs(log(P[c][t] / P[c][t-900])) * 1e4 / (sig(c, t) * sqrt(900)) > 3.0 for c in ("btc","eth","sol","xrp")) >= 2
# CL1: any pool loss (any coin, 15m or 5m, public tape) whose window ended 60..960 s before the entry  -> pause this entry
# A4 (per-coin day stop): skip an entry if the same coin has a realised loss earlier on the same UTC day (other coins keep trading)
```

## 8. Biggest weakness / what would falsify
- Power: 8 early-lane losses; POOL evidence comes mostly from the 5m lane (P3 holds 80 % of the losses) whose mechanics differ (the 15m-alone gate S3 kills storm15). In period 2 the early proxy has no losses at all.
- Near-miss is a Binance-based label; 13 wins and 17 losses disagree with it. Percentile flags drift (BTC 1 s vol: Sep 0.50, Oct 0.46, Nov 0.84, 3-5 Dec 2.7-3.8 bp): exposure of R3 7 % -> 33 %, D1 34 % -> 55 %.
- Falsify storm15 on 5m: loss rate of flagged <= unflagged over the next 3 months of 5m tape; falsify CL1 on 15m: >= 100 post-loss 15m entries with near-miss ratio < 1.2. Confirm a x2 flag at 10 % exposure: ~700-1000 days of early-lane losses or ~4-5 months of its near-misses.
- Files: PREREG.md, power.py, sanity.py, common.py, build_entries.py, feats.py, flags.py, core.py, screen.py, survive.py, survive_p3.py, econ.py, extra.py, post_hoc.py, score.py; screen_long.csv, survive_table.csv, econ_flags.csv, econ_out.txt, tables_extra.md, tables_main.md.
