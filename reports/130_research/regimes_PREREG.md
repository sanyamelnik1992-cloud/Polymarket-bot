# PREREG - "regimes" study (written 11 Dec 2026, BEFORE any flag-vs-outcome result was computed)

What I had looked at before writing this file (counts only, no feature-outcome link): entries / losses / near-misses per population and period;
agreement of the Binance label with the truth; the unconditional distribution of the final margin; the share of entries each flag marks.
Two flag definitions were changed on EXPOSURE grounds only (R8: "any crossing" marked 57 % of slots -> now "late reversal from a >= 2 sigma lead",
1.3 % of slots; day-level flags added). No flag is tuned on outcomes.

## 1. Question
Owner: "we know when we lost - find the KIND of moment (time, market regime, a recent loss) and do not enter / enter smaller".
Lead metric = $/day (money.py convention, depth-capped size), then losing days / worst day / lost windows. A rule that costs income is reported with its price.

## 2. Data, populations, sample (all public tape, LAG 4, Binance z; first qualifying purchase per window, as reports/126_tools/cap.py)
- P1 early live proxy: 15m, lead_ok, z >= 3.25, x 115-300; BTC price 0.991-0.995, ETH/SOL/XRP 0.98-0.99. Money sizes 30 sh (BTC) / 50 sh (trio), size = min(depth, cap).
- P2 15m broad: 7 coins (BTC ETH SOL XRP DOGE BNB HYPE), price 0.97-0.99, z >= 3.25, x 115-300.
- P3 5m: 4 coins, price 0.97-0.99 (instead of ">= 0.97": uniform bands), z >= 3.25, x 57-180.
- P4 1h (18 days, all in period 2, 0 losses): descriptive only, never used for a verdict.
- POOL = P2 + P3 (disjoint windows). PRIMARY population for significance = POOL; P1/P2/P3 are reported separately.
- Sample = entries with tb >= 6 Sep 00:00 UTC (5 days of warm-up for trailing-30-day percentiles). Period 1 = choose = 6 Sep - 3 Nov (59 d);
  period 2 = test = 4 Nov - 5 Dec (32 d). Blocks (leave-one-block-out): 4 x 24 days counted from 1 Sep (block 1 = 6-24 Sep, 19 d).
- Features known at second tb - 4 (grid minute); all from Binance 1 s closes (live bot has the same feeds) + the loss history.

## 3. Labels
- LOSS = not won (truth from Gamma).
- fin_z = signed final Binance TWAP lead (mean of closes [end-62, end-3] vs strike, sign = position) / (sigma_1h * sqrt(rem + 59/3)) = the same units as the entry z.
  Unconditional on POOL: P(fin_z < 0) = 1.04 % (= the loss rate), P(fin_z < 1.0) = 3.73 % (3.6 x the losses). 235 of 252 losses have fin_z < 0.
- NEAR-MISS (NM) = fin_z < 1.0 (includes losses). PRIMARY label = NM (power), SECONDARY = LOSS. innov = fin_z - z is shown descriptively (sd 1.70 > 1 = z understates dispersion).

## 4. The 29 pre-registered flags (direction of danger fixed in advance = flag -> MORE NM/loss; N_flags = 29)
Calendar (UTC; entry-time buckets except C9/C10 = by window END time): C1 00-02; C2 07-09; C3 12:00-12:45; C4 13:15-14:00; C5 15:30-16:30; C6 18-20; C7 21-23;
C8 weekend (Sat+Sun); C9 end minute-of-hour in [0,5]; C10 end minute-of-hour in [25,35].
Regime (market state before the entry; "pct" = rank of the value among 5-min samples of the previous 30 days): R1 BTC rv1h pct >= .90; R2 BTC rv6h >= .90; R3 BTC rv24h >= .90;
R4 own-coin vol ratio rms(300 s)/rms(3600 s) pct >= .90 (stale sigma); R5 BTC rms(900 s)/rms(3600 s) pct >= .90; R6 >= 2 of the 4 majors moved > 3 sigma_1h*sqrt(t) in the last 300 s;
R7 same for 900 s; R8 previous slot of the same lane: a major had |lead| >= 2 sigma-units at zone start (end-300 / end-180) and the final TWAP on the other side;
R9 chop = BTC 24 h efficiency ratio |ret|/range pct <= .10.
Day-level (state at 00:00 UTC from the previous 24 h, constant over the UTC day): D1 BTC range top tercile (rank vs previous <= 30 days); D2 |BTC 24 h return| top tercile;
D4 max 15-min BTC move in sigma units top tercile; D5 previous UTC day had >= 1 loss in P2; D6 BTC 24 h efficiency ratio bottom tercile (chop day). (weekend = C8.)
Cluster/cool-down (pool = any P2 or P3 loss, any coin, any lane): CLk = a pool loss window ended 60 s .. (60 + 900 k) s before the entry, k = 1, 2, 4, 8, 24 slots (15 min each).

## 5. Test (same for every flag)
- Strata = lane x coin group (btc/eth/sol/xrp/alts) x price band (<0.98, >=0.98) x entry-z bin (3.25-4, 4-5, >=5); expected rate per stratum from the same group/period.
  This controls coin, price band and z (the flag must add information BEYOND z).
- Statistic T = sum over flagged entries (y - p_stratum) / sqrt(sum p (1 - p) + 2), y = NM (primary) or LOSS (the +2 stabilises rare flags; amended
  after the first 3000-shift run showed a threshold artefact of an earlier 'T = 0 if variance < 2' rule; the amendment is on stability, not on outcomes of any flag).
- Null = circular SHIFT of the flag series relative to the entries (shift uniform in [2 days, span - 2 days], multiples of 1 min; calendar flags use the shifted clock;
  10000 shifts). It keeps the autocorrelation of both series and the day/slot clustering of losses (the independent unit is the time block, not the entry).
  One-sided p = (1 + #{T_null >= T_obs}) / (1 + n_shifts); family-wise: single-step maxT over the 29 flags (period 1).
- Power: for each flag the null sd of T and expected NM in the flagged group give the minimal detectable rate ratio (80 % power, one-sided 5 %) = 1 + 2.49 sd / sqrt(E).

## 6. A flag "SURVIVES" only if ALL hold
S1 choose (period 1, POOL, NM): maxT-adjusted p <= 0.10 and rate ratio flagged/unflagged >= 1.3.
S2 test (period 2, POOL, NM): shift p <= 0.05 / m (m = number of flags passing S1) and ratio >= 1.3 and LOSS ratio > 1 (point).
S3 blocks: NM ratio > 1 in >= 3 of 4 blocks and every leave-one-block-out ratio >= 1.2; P2 alone (15m) has NM ratio > 1 in BOTH periods (it must be a 15m effect, not only a 5m one).
S4 economics (reported, not a gate): P1 $/day, entries/day, lost windows, losing days, worst day, baseline vs "skip flagged" (and x0.5), both periods;
  a rule is called USEFUL only if period-2 and period-1 $/day of the rule >= baseline - 0.25 $/day AND losing days or worst day improve in both periods.
N_trials: 29 flags (primary, POOL x NM). Reported-but-not-selecting extras: x 2 labels x 4 populations x 3 periods (descriptive), 12 policy variants (section 7).

## 7. Clustering / cool-down policy simulation (early lane P1 with real limits: <= 3 windows per 15m slot, size min(depth, 30/50), day stop at the first own loss, UTC day)
Variants (12): A0 no stop; A1 CURRENT = first own loss ends the UTC day; A2(N) first own loss -> all coins stand down N slots, N = 4, 8, 24; A3(N) first own loss -> size x0.5 for N slots,
N = 8, 24, rest of day; A4 first own loss -> only that coin stops for the day; A5(N) ANY pool loss (any coin/lane, public) in the last N = 1, 2, 4 slots -> stand down.
Repeated on P2 as a larger "early-lane analog" (all coins, 0.97-0.99, sizes 50 sh). Output per period: $/day, entries/day, lost windows taken, losing days, worst day.
Clustering significance = the CLk flags of section 4 (is NM/loss higher after a pool loss than the matched null) plus the table of loss rates in the next 1,2,4,8,24 slots.

## 8. Day-level size multiplier (item 5)
Day flags D1, D2, D4, D5, D6 and C8: x0.5 size on flagged days (P1, real limits). Reported with $/day, losing days, worst day, both periods. Only flags that SURVIVE section 6 are candidates.

## 9. Combined danger score (item 6)
Built only from flags that survive section 6 in BOTH periods: score = number of active surviving flags; stand down (or x0.5) at score >= 1; evaluated once on period 2 (and 4 blocks).
If nothing survives: "nothing found" + the power table (section 5) is the answer.

## 10. Known weaknesses stated in advance
P1 has 8 losses (period 1) and 0 (period 2): money statements about P1 are anecdotal; the evidence for any flag comes from POOL (182 losses / 631 NM in period 1,
48 / 177 in period 2). 5m behaviour may differ from 15m (S3 requires P2 consistency). Trailing-30-day percentiles drift up in period 2 (BTC vol rose), so regime flags
mark 17-34 % of entries in period 2 vs 6-7 % in period 1 (cost of a stand-down is very different in the two periods). DST: US-clock events sit at 12:30/13:30 UTC (EDT, to 1 Nov)
and 13:30/14:30 UTC (EST, after), so C3/C4 mix events across periods. The Binance label approximates the Chainlink resolution (13 wins have fin_bp < 0).

## ADDENDUM (written AFTER the results; everything below is post-hoc and is labelled as such in RESULT.md)
1. Statistic amended once (T denominator + 2) after the first 3000-shift run: the earlier rule created a threshold artefact for rare flags (stability, not outcome based).
2. Run after seeing the screen: (a) post_hoc.py: 6 extra flags (calm BTC vol R1L/R2L/R3L, calm own-coin R4L, US-Eastern-aligned data window E1 8:15-9:00 ET and cash open E2 9:30-10:30 ET)
   -> N_trials 35; (b) score.py: ridge-logistic score on all 29 flags fit on period 1, judged on period 2 (ceiling check; PREREG item 6 would have allowed only survivors, and there are none);
   (c) extra.py: overdispersion simulation, day-level / calendar / storm / loss-list / continuous-margin tables (descriptive, nothing selected from them).
3. The 12 policy variants of section 7 were run exactly as pre-specified.
