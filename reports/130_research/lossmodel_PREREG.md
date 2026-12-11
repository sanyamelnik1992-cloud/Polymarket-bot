# PREREG - lossmodel (written 11 Dec 2026 BEFORE any feature-vs-outcome result was looked at)

Only schemas, row counts of the files and the FACTS/HIST docs were read before this file. Amendments are listed at the bottom with a
reason; nothing below is edited after the fact.

## 1. Question
Can decision-time information (second tb-4, LAG 4) tell in advance which sniper entries lose, so that they can be skipped or sized
down? Power comes from POOLING: learn at prices 0.90-0.995 / z >= 2.5 (thousands of losses, hundreds of thousands of near-misses),
CHECK (never fit) on the live band (15m early lane: BTC 0.991-0.995, ETH/SOL/XRP 0.98-0.99, Binance z >= 3.25, x 115-300; the
first qualifying purchase per window = `pick` of reports/126_tools/cap.py, pnl = won - price - 0.05 p (1-p)).

## 2. Populations
P_pool (learn + evaluate): LAG-4 row files (15m 4 coins, 15m alts, 5m, 1h). Rows: lead_ok, 0.90 <= price <= 0.995, 57 <= x <= XMAX
(15m/alts 300, 5m 200, 1h 930), z >= 2.5 (5m: z >= 3.0 because the 5m file is pre-filtered by Binance zmax >= 2.95 - below 3.0 it is a
selected sample). First purchase per (window, side). PLUS every live-proxy `pick` entry (so they can be scored) flagged live=1.
Not used: `depth` as a FEATURE (it counts shares bought in [tb, tb+5], i.e. the future); it is used only as the fill cap of $/day, like
money.py.
P_live (check only): live=1 rows (15m, z >= 3.25, x 115-300; BTC 0.991-0.995, ETH/SOL/XRP 0.98-0.99; first per window).
P_stup (second population, only if time allows, reported separately): 15m 4 coins, x <= 60, price 0.91-0.98, TWAP-lock probability p >= 0.93.

## 3. Targets
(a) loss = not won (Gamma truth). (b) margin_z: final Binance TWAP lead = mean of 1 s closes [end-62, end-3] vs strike K (mean [start-62,
start-3], same alignment as the row files), position-signed, divided by sigma_bp*sqrt(tau) of the decision second (same normaliser as z)
=> Delta = margin_z - z is the standardised remaining move; margin_z < 0 ~ loss. Near-miss NM1 = margin_z < 1.0, NM05 = margin_z < 0.5.
Check: agreement of sign(margin) with `won` is reported; Chainlink-vs-Binance mismatches are a known limit of (b).

## 4. Features (all computable by the live bot at second tb-4 from its own feeds / book / tape; none uses anything after tb-4)
BASE0 (market + model baseline): coin dummies, lane (kind) dummies, z, z^2, log(1-price).
BASE1 = BASE0 + log|lead_bp|, log sigma_bp, log x, hour sin/cos, weekend, slot-minute-is-0.
PATH: strike crossings in window (raw sign changes; hysteresis 0.5*sigma*sqrt(60)), max lead so far (z units), retracement (z units and
fraction), min lead so far (z units), seconds since the lead had the opposite sign (log1p, cap 1800), vol ratios sd(60 s)/sigma and
sd(300 s)/sigma, largest 1 s move of last 60 s in sigma units, count of > 4 sigma moves in 300 s, 30 s and 120 s drift in the lead's
direction (sigma units), lead growth over 60 s / 120 s (z units), lead sign flags at t-60 / t-120.
CROSS: for the other core coins (btc/eth/sol/xrp minus own) in the same slot (same start, same kind): mean / min / max signed z in the
position's direction, number agreeing, number that crossed their strike in the last 300 s, own coin crossed in the last 300 s, dispersion.
TAPE (public purchases >= 0.90 of the same window with tape time <= tb-4): counter-flow count and shares of the OTHER outcome in 30 s and
in the whole window so far, same-side count/shares in 30 s, price change vs the same-side 30 s mean, price - Phi(z) (market vs model),
log(entry size).
Transforms are fixed: log1p for counts/shares/ratios >= 0, winsorise at train 0.5/99.5 pct, standardise with train mean/sd.

## 5. Models (every fit is logged in trials.log = N_trials)
M_base0 / M_base1: L2-logistic on BASE0 / BASE1 (IRLS). M_full: BASE1 + PATH + CROSS + TAPE (logistic). Group ablations: BASE1+PATH,
+CROSS, +TAPE. Ridge strength lambda in {1, 10, 100, 1000} x n_features-scaled, chosen by blocked 4-fold CV inside the training period.
M_t: heteroskedastic Student-t regression of Delta (location and log-scale linear in features; nu on the grid {3, 5, 8, 15} by train
likelihood) -> P(loss) = F_nu((-z - mu)/s); baselines: constant scale per coin x lane. M_nm: logistic on NM1 (full features), scored on
losses. M_gbm: sklearn HistGradientBoosting binary (own venv), small depth, early stopping on a blocked train fold. Primary model =
whichever of {M_full, M_t, M_gbm} has the lowest blocked-CV binary log-loss on the TRAIN period restricted to price >= 0.95 (fixed now;
decided by train only).

## 6. Splits
Chronological: fit tb < 4 Nov 2026 00:00 UTC (1793750400), test tb >= that. Blocked: 4 blocks of 24 days from 1 Sep (embargo 1 day
around the held-out block), fit on the other 3, predict the held-out one; the four predictions are pooled. Lane transfer: fit on
{5m, 15m alts, 1h} only (chronological and "any time"), test on 15m. Price-band transfer: fit on price < 0.97, test on price >= 0.97
(pooled test period). Calendar blocks are used for tables of results; entries of one slot (same start) are one cluster.

## 7. Evaluation (what counts)
(i) OOS gain: binary log-loss and AUC of M_full vs M_base0/M_base1 on the test period of P_pool, overall and by price band, with day-block
bootstrap (2000 draws) CIs. (ii) On P_live: share of ALL losses / NM1 / NM05 in the riskiest 5/10/20 % (rank within the evaluated set),
Clopper-Pearson CIs, one-sided exact binomial p versus the null share, plus an explicit power statement (smallest capture k that
rejects at 0.05 and the capture rate needed for 80 % power given the number of losses). (iii) SKIP rule = drop the riskiest q (q in
{5, 10, 20} %; threshold q-quantile of the TRAIN-period P_live scores applied to test; rank version also shown); SIZE rule = halve
the riskiest 20 %, quarter the riskiest 5 % (size-weighted, depth-capped $/day exactly as money.py: target 50 trio / 30 BTC); table of
entries/day, c/share, $/day, lost windows, loss $, losing days, worst day, for baseline and rule, in test period AND in the blocked
predictions of all 96 days.
A rule / feature is called SUPPORTED only if (1) it improves OOS log-loss over BASE1 in BOTH the chronological test and the blocked
check, (2) the P_live capture of NM1 in the top 20 % is > 20 % with one-sided p < 0.01 in both, (3) the same sign holds with BTC removed,
(4) lane transfer (fit without 15m) gives the same direction on 15m, and (5) the money table does not lose $/day beyond noise.
With N_trials counted, a single p < 0.01 is not enough on its own; "nothing predicts beyond coin/price/z" is a valid verdict and the
minimum detectable effect will be stated.

## 8. Second population (P_stup) and extras
Same pipeline with z replaced by the TWAP-lock z (Phi^-1 of the Gaussian lock probability from the closes already inside the final
60 s average + sigma*sqrt for the rest), margin normalised by the sd of the unknown part. Reported separately.

## Amendments
A1 (11 Dec, before any test-period number was read): the ridge grids were extended (logit lambda up to 3e5, t-model lambda up to 1e6) because the
train-CV optimum sat on the edge of the first grid (lambda 3000 / 1e4). Run time is seconds, so no compute limit.
A2: the pool turned out to hold 46,095 entries / 659 losses / 2,457 near-misses (NM1); P_live = 2,751 entries / 8 losses over 96 days (0 losses and 9 NM1 in the
chronological test period). The loss count in the pool is therefore ~660, not 'thousands'; the live-band loss test is only possible as blocked 96-day check.
A3 (written AFTER the main pool/live tables had been read, so these are exploratory, not pre-registered): left-tail quantile regression (tau .02/.05),
the add-one single-feature and group scans (scan.py), the nested stacking test (stack.py), the extreme-value flags and autopsy (diagnostics.py), the
wide pool with z >= 1.5 for 15m/alts/1h (wide/, added for power after the pool null was seen), and the details of the Stupeni replica (x 6-60 s, own Gaussian
TWAP-lock p, tier price limits, sigma floor 0.5 bp, nominal 40 shares / XRP 10 because `depth` is undefined for x < 40 s). The primary model (full-feature
ridge logistic) was fixed from train-period CV before any test-period number was read; the pre-registered success criteria of section 7 are applied
unchanged in RESULT.md section 7.
