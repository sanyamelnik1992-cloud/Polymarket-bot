# Daily "above K" and range rules on all public history (BTC + ETH), 7 Dec 2026

Public data only: Gamma (events, winners), data-api v2 trades (taker rows of the last 2 h of every market), data.binance.vision
1 s klines. No server, no wallet, no orders, no config touched. Tools and data: `tools/`, `data/`, `out/` in this folder.

## Bottom line

| rule (BTC + ETH, LAG 4) | period | strike-days | lost | loss rate [95 % CP] | b/e at mean p | c/share | t (by day) | halves (c/share) | verdict |
|---|---|---|---|---|---|---|---|---|---|
| «Дневной порог» as paper (z >= 3, 2 h) | 3 Jan 2025 - 7 Dec 2026 (daily from 13 Aug 2025) | 1257 | 10 | 0.80 % [0.38-1.46] | 1.45 % (p 0.985) | +0.50 | +1.6 | +0.54 / +0.46 | **NOT PROVEN** (CI touches b/e, t < 2) |
| «Диапазоны» as paper (z >= 2.5, 2 h) | 14 Feb 2025 - 7 Dec 2026 (daily from Sep 2025) | 1895 | 24 | 1.27 % [0.81-1.88] | 1.59 % (p 0.984) | +0.57 | +1.7 | +1.01 / +0.15 | **NOT PROVEN** |
| above, **V3** (z >= 4 in the whole 2 h, z >= 3 only in the last 30 min) | same | 780 | 3 | 0.38 % [0.08-1.12] | 1.36 % | +0.95 | +3.6 | +0.66 / +1.25 | **PROVEN** (out of sample too) |
| range, **V3** (z >= 4 in the whole 2 h, z >= 2.5 only in the last 30 min) | same | 1249 | 5 | 0.40 % [0.13-0.93] | 1.44 % | +1.20 | +8.0 | +1.18 / +1.22 | **PROVEN** (out of sample too) |

1. **The 0-loss record of reports/109 and /121 and of the paper bots is a calm stretch.** The replay reproduces those reports on their own
   dates (above 5 Nov - 2 Dec: 76 strike-days / 159 entries / 0 lost / +1.43 c vs 77 / 161 / 0 / +1.49 c in report 109; range 4 Nov - 5 Dec:
   117 buckets / 0 lost / +1.65 c vs 99 / 0 / +1.79 c in report 121), but over 16 months both rules lose about 1 strike-day in 80-125, close to
   the break-even of ~1.5 % at the prices they pay (mean 0.985). Both are positive (+0.5 c a share) but not proven; as paper-configured they
   are not a main income lane.
2. **The losses sit in entries made 30-120 min before noon at z < 4** (by time to the end: range 0-15 min 0.16 % lost, 60-120 min 1.91 %;
   by z: z >= 4 lost 0.38 % (above) / 0.17 % (range), z 2.5-3 lost 1.5 %). 33 of 34 lost strike-days of the paper rules are on markets of the older
   wording (resolved on the candle *opening* at 12:00 ET, one minute later; see the method); 4 of the 8 losses of V3 come from one day
   (20 Oct 2025, ETH -135 bp in the last 7 min).
3. **V3 = "z >= 4 at any time in the 2 h window, or the rule's z (3 / 2.5) in the last 30 min"** was fixed on the part of the tape that
   arrived first (15 Jun - 7 Dec 2026) before the older 10 months were read, together with 3 other variants (V1 last 30 min only, V2 z >= 4,
   V4 both). On the unseen older tape V3 is PROVEN for both rules (above 555 strike-days / 2 lost / +0.86 c / t 2.5; range 855 / 5 / +1.16 c / t 5.5);
   V1, V2 and V4 are positive but fail the CI test out of sample. 4 variants x 2 rules were tried, so treat V3 as the best supported candidate,
   not as certainty; it also passes at LAG 1, in every half, for BTC and ETH separately, and for YES and NO buckets separately.
4. **Size (V3, both rules, BTC + ETH): 15 % of the wallet / 0.99 per strike-day, at most 6 strike-days a day** (risk bound at $360, capital
   bound everywhere): $360 -> 54 shares a strike (about 11 x 5 entries), **+$1.9-2.0 a day**, worst historical day -$49 (13.6 %), an unseen
   lost strike -$53 (14.8 %); $1,000 -> 151 shares (30 x 5), **+$4.6-5.1 a day**, worst day -$97; $2,000 -> 303 shares (60 x 5), **+$7.9-9.2 a
   day**, worst day -$168 (range books start to bind). The paper rules at the same size earn ~$0.8 (above alone) and ~$0 a day (range needs a
   cap of 1 strike a day to keep the worst day within 15 %).

## Recommended live config (V3; needs one code change: a second z threshold before the last 30 min)

| key | above.toml | range.toml | note |
|---|---|---|---|
| assets | btc, eth | btc, eth | SOL / XRP: see the SOL / XRP section (3 months only) |
| z_min (rel >= -1500 = last 30 min) | 3.0 | 2.5 | unchanged |
| **z_min_early (rel -6900 .. -1500)** | **4.0** | **4.0** | new key; the 30-120 min zone at z 3-4 / 2.5-4 is where 30 of 34 paper losses started |
| a_min / ask_lo / a_max, guards, 5 entries 60 s apart | unchanged | unchanged | asks 0.95-0.99; guards change nothing (no-guard replay is the same) |
| shares per entry ($360 wallet) | 11 | 11 | 5 entries -> <= 55 shares (<= $54) a strike-day |
| max_usd_per_entry / per strike-day | $11 / $54 | $11 / $54 | scale with the wallet: 15 % / 0.99 per strike-day |
| strike-days a day (both bots together) | 3 | 3 | or one pooled cap of 6; open $ <= 6 x $54 = $324 at $360 |
| daily_loss_limit | $54 | $54 | positions resolve together at noon: the open cap is the real limit |

## Data and coverage

- Events (Gamma, all pages of series 45 / 42 = BTC / ETH "multi strikes", 10041 / 10065 = BTC / ETH "neg risk" price buckets): above
  `<coin>-above-on-<month>-<day>[-<year>]` daily from 13 Aug 2025 (11 strikes a coin a day; before that, Jan - Aug 2025, one weekly strike
  `bitcoin-above-<K>-on-<date>`, 46 + 43 markets, included); range `<coin>-price-on-<date>` weekly from 14 Feb 2025, daily from Sep 2025.
  BTC + ETH resolved markets: above 10,106, range 10,093 (508 event dates, last 7 Dec 2026). SOL / XRP exist since Aug / Sep 2025 (not fetched
  in full).
- Tape: 20,199 markets, 21,190 requests (7 a second, no 429), every market paged to E - 2 h - 2 min; 412,051 purchases at 0.90-0.9995 in
  the last 2 h.
- Binance: 1 s closes for every event date, [E - 9 h, E + 3 min], 1,015 coin-days (819 daily zips, 194 from the 6 Dec study's cache, 2 from
  the klines API). **Sigma was not approximated**: the 1 s sigma of the last hour and the 60 s sigma of the last 6 h are computed exactly as
  the bot does (rms of log returns, max of the two).
- **Resolution** (checked on every market with Binance): markets worded "closing at 12:00 ET" (since ~Oct 2026) resolve on the close of E - 1 s
  (2684 / 2684 above, 2684 / 2684 range; E + 59 s fails 9); the older wording "candle for BTC/USDT 12:00 in the ET timezone" resolves on the
  candle OPENING at 12:00 ET, close at E + 59 s (9533 / 9533 above, 9521 / 9521 range; E - 1 s fails 41). The replay uses the true resolving
  close (tau to E or E + 60 s). E = 12:00 America/New_York of the date (16:00 UTC under EDT, 17:00 under EST); Gamma's endDate is wrong on
  ~600 early / DST-week markets and was not used.

## Method

- Purchase of side X at p = a taker BUY of X at p or a taker SELL of the other side at q (p = 1 - q): an ask of X at p existed.
- Decision second t_d = trade second - 4 (tape time is chain time, 2-3 s after the match; LAG 1 as a check). At t_d: S = Binance 1 s close,
  sigma = max(1 s sigma of [t_d - 1 h, t_d], 60 s sigma of [t_d - 6 h, t_d]), tau = resolving close - t_d,
  above z = ln(S/K) / (sigma sqrt(tau)) of the bought side; range: YES inside z = min(ln(S/lo), ln(hi/S)) / (sigma sqrt(tau)), NO outside z = distance
  to the nearest edge / (sigma sqrt(tau)); guards adv1 5 bp, adv3 10 bp, jump 15 bp on the side's direction (as above.py / buckets.py).
- Entry = a purchase with z >= z_min, guards ok, p 0.95-0.99, tau 10 s - 2 h; at most 5 a strike-day, 60 s apart. These are the first public
  purchases that met the rule, i.e. we would have had to be first (upper bound on fills, as reports/109 and /121).
- P&L a share = won - p - 0.01 p (1 - p) (fee of the code, applied to all history; early 2025 markets had none). Unit = one strike (bucket)
  of one day; lost = any entry lost; CP 95 % interval; b/e = 1 - p - fee at the mean entry price; t = c/share over its standard error clustered by
  event date; halves split at the median date of the strike-days. **PROVEN = CI upper < b/e AND both halves > 0 AND t >= 2.**

## «Дневной порог» (above), rule as paper (z >= 3), LAG 4

| subset | days | strike-days | entries | lost | loss rate [95 % CP] | mean p / b/e | c/share | t |
|---|---|---|---|---|---|---|---|---|
| all | 439 | 1257 | 3786 | 10 | 0.80 % [0.38-1.46] | 0.985 / 1.45 % | +0.50 | +1.6 |
| 1st half (< 20 Mar 2026) | 200 | 628 | 1866 | 4 | 0.64 % [0.17-1.62] | 0.985 / 1.45 % | +0.54 | +1.2 |
| 2nd half | 239 | 629 | 1920 | 6 | 0.95 % [0.35-2.06] | 0.985 / 1.45 % | +0.46 | +1.0 |
| BTC | 385 | 665 | 2038 | 4 | 0.60 % [0.16-1.53] | 0.985 / 1.45 % | +0.77 | +2.1 |
| ETH | 366 | 592 | 1748 | 6 | 1.01 % [0.37-2.19] | 0.985 / 1.45 % | +0.19 | +0.4 |
| LAG 1 (all) | 440 | 1270 | 3805 | 10 | 0.79 % [0.38-1.44] | 0.985 / 1.45 % | +0.58 | +2.0 |
| z 2.5-3 (outside the rule) | 446 | 1250 | 3859 | 19 | 1.52 % [0.92-2.36] | 0.982 / 1.82 % | +0.19 | +0.4 |
| z 3-4 | 429 | 1069 | 3111 | 10 | 0.94 % [0.45-1.71] | 0.985 / 1.48 % | +0.42 | +1.2 |
| z >= 4 | 293 | 520 | 1258 | 2 | 0.38 % [0.05-1.38] | 0.987 / 1.33 % | +1.01 | +4.0 |
| 0-15 min before the end | 184 | 236 | 439 | 1 | 0.42 % [0.01-2.34] | 0.986 / 1.38 % | +0.47 | +0.5 |
| 15-30 min | 205 | 268 | 604 | 1 | 0.37 % [0.01-2.06] | 0.986 / 1.39 % | +0.89 | +1.8 |
| 30-60 min | 293 | 461 | 1254 | 5 | 1.08 % [0.35-2.51] | 0.986 / 1.34 % | +0.07 | +0.1 |
| 60-120 min | 369 | 716 | 2233 | 7 | 0.98 % [0.39-2.00] | 0.985 / 1.51 % | +0.79 | +2.5 |
| asks 0.95-0.97 | 119 | 141 | 258 | 1 | 0.71 % [0.02-3.89] | 0.966 / 3.40 % | +1.84 | +1.2 |
| asks 0.97-0.98 | 263 | 395 | 894 | 7 | 1.77 % [0.72-3.62] | 0.977 / 2.25 % | +0.79 | +1.3 |
| asks 0.98-0.99 | 438 | 1232 | 3634 | 9 | 0.73 % [0.33-1.38] | 0.987 / 1.28 % | +0.53 | +1.9 |

(z, time and price rows = the rule replayed inside that band only.) By month (lost / strike-days, c/share): Aug 25 0/22, Sep 0/55, **Oct 2/93 (-1.25)**,
Nov 0/72, Dec 0/113, **Jan 26 2/98 (-1.53)**, Feb 0/89, Mar 0/96, Apr 1/86 (+0.82), May 1/76 (+1.09), Jun 1/70 (-0.24), Jul 0/46, Aug 1/49 (-1.91),
Sep 1/80 (-0.44), Oct 1/90 (+0.71), Nov 0/82 (+1.48), Dec 0/17. Seven of 16 months had a loss.

## «Диапазоны» (range), rule as paper (z >= 2.5), LAG 4

| subset | days | strike-days | entries | lost | loss rate [95 % CP] | mean p / b/e | c/share | t |
|---|---|---|---|---|---|---|---|---|
| all | 470 | 1895 | 5714 | 24 | 1.27 % [0.81-1.88] | 0.984 / 1.59 % | +0.57 | +1.7 |
| 1st half (< 27 Mar 2026) | 232 | 945 | 2815 | 9 | 0.95 % [0.44-1.80] | 0.984 / 1.58 % | +1.01 | +4.0 |
| 2nd half | 238 | 950 | 2899 | 15 | 1.58 % [0.89-2.59] | 0.984 / 1.60 % | +0.15 | +0.3 |
| BTC | 418 | 1019 | 3194 | 12 | 1.18 % [0.61-2.05] | 0.983 / 1.68 % | +0.55 | +1.1 |
| ETH | 410 | 876 | 2520 | 12 | 1.37 % [0.71-2.38] | 0.985 / 1.48 % | +0.60 | +1.7 |
| YES (inside the bucket) | 416 | 647 | 1948 | 9 | 1.39 % [0.64-2.62] | 0.982 / 1.77 % | +0.44 | +0.8 |
| NO (outside) | 455 | 1248 | 3766 | 15 | 1.20 % [0.67-1.97] | 0.985 / 1.49 % | +0.64 | +2.3 |
| LAG 1 (all) | 472 | 1916 | 5770 | 23 | 1.20 % [0.76-1.80] | 0.984 / 1.60 % | +0.63 | +2.0 |
| z 2.5-3 | 437 | 1440 | 3505 | 21 | 1.46 % [0.90-2.22] | 0.982 / 1.75 % | +0.35 | +0.7 |
| z 3-4 | 414 | 1137 | 2738 | 10 | 0.88 % [0.42-1.61] | 0.986 / 1.41 % | +0.79 | +2.7 |
| z >= 4 | 302 | 575 | 1225 | 1 | 0.17 % [0.00-0.97] | 0.987 / 1.25 % | +1.17 | +14.3 |
| 0-15 min before the end | 296 | 636 | 1136 | 1 | 0.16 % [0.00-0.87] | 0.985 / 1.46 % | +1.28 | +7.4 |
| 15-30 min | 270 | 546 | 1297 | 5 | 0.92 % [0.30-2.12] | 0.985 / 1.52 % | +1.14 | +4.9 |
| 30-60 min | 329 | 717 | 1928 | 9 | 1.26 % [0.58-2.37] | 0.985 / 1.53 % | +0.60 | +1.1 |
| 60-120 min | 400 | 892 | 2635 | 17 | 1.91 % [1.11-3.03] | 0.983 / 1.64 % | -0.03 | -0.0 |
| asks 0.95-0.97 | 206 | 338 | 644 | 5 | 1.48 % [0.48-3.42] | 0.964 / 3.52 % | +1.66 | +1.4 |
| asks 0.97-0.98 | 351 | 776 | 1771 | 13 | 1.68 % [0.89-2.85] | 0.977 / 2.25 % | +0.61 | +0.8 |
| asks 0.98-0.99 | 469 | 1850 | 5328 | 18 | 0.97 % [0.58-1.53] | 0.987 / 1.31 % | +0.44 | +1.4 |

By month (lost / strike-days): Jul 25 1/27, **Oct 25 5/101 (-1.56 c)**, Nov 1/106, Jan 26 1/143, Mar 1/163, **Apr 3/123 (-0.88)**, May 2/126,
**Jun 4/114 (-2.44)**, Jul 2/106, **Aug 3/90 (-0.84)**, Oct 1/118; all other months 0 lost.

## V3 and the other variants: in sample (15 Jun - 7 Dec 2026) and OUT of sample (everything before 15 Jun 2026)

| rule / variant | in sample: strike-days / lost / c | OUT of sample: strike-days / lost | OUT loss rate [95 % CP] vs b/e | OUT c/share, t | OUT verdict |
|---|---|---|---|---|---|
| above as paper | 397 / 4 / +0.05 | 860 / 6 | 0.70 % [0.26-1.51] vs 1.46 % | +0.70, +2.1 | NOT PROVEN |
| above V1 last 30 min | 105 / 0 / +1.47 | 338 / 2 | 0.59 % [0.07-2.12] vs 1.37 % | +0.46, +0.7 | NOT PROVEN |
| above V2 z >= 4 | 160 / 1 / +1.04 | 360 / 1 | 0.28 % [0.01-1.54] vs 1.33 % | +1.01, +3.0 | NOT PROVEN (CI) |
| **above V3** | 225 / 1 / +1.18 | **555 / 2** | **0.36 % [0.04-1.30] vs 1.36 %** | **+0.86, +2.5** | **PROVEN** |
| above V4 z >= 4 and last 30 min | 37 / 0 / +1.41 | 140 / 1 | 0.71 % [0.02-3.92] vs 1.29 % | +0.14, +0.1 | NOT PROVEN |
| range as paper | 629 / 10 / +0.05 | 1266 / 14 | 1.11 % [0.61-1.85] vs 1.61 % | +0.82, +2.4 | NOT PROVEN |
| range V1 last 30 min | 278 / 0 / +1.38 | 696 / 5 | 0.72 % [0.23-1.67] vs 1.54 % | +1.12, +4.1 | NOT PROVEN (CI) |
| range V2 z >= 4 | 184 / 0 / +1.18 | 391 / 1 | 0.26 % [0.01-1.42] vs 1.28 % | +1.17, +10.0 | NOT PROVEN (CI) |
| **range V3** | 394 / 0 / +1.31 | **855 / 5** | **0.58 % [0.19-1.36] vs 1.49 %** | **+1.16, +5.5** | **PROVEN** |
| range V4 | 64 / 0 / +1.23 | 228 / 1 | 0.44 % [0.01-2.42] vs 1.26 % | +1.00, +3.8 | NOT PROVEN |

V3 on the whole history (LAG 4): above 780 / 3 lost, halves +0.66 c (t 1.3) / +1.25 c (t 12), BTC 2 / 386 (+0.94 c), ETH 1 / 394 (+0.95 c),
LAG 1 794 / 3 PROVEN; range 1249 / 5 lost, halves +1.18 / +1.22 c, BTC 3 / 644 (+1.32 c), ETH 2 / 605 (+1.07 c), YES 3 / 547, NO 2 / 702, LAG 1
1263 / 4 PROVEN. Months with a V3 loss: Oct 2025, Jan 2026, Apr 2026 (range), Aug 2026 (above); the other 13 months had none.
The 8 lost V3 strike-days: 20 Oct 2025 ETH above 4000 YES, range 4000-4100 YES and 3900-4000 NO (ETH 4033 -> 3979 in the last 7 min, the
12:00 ET candle closed 25 bp below its open: under today's wording these three would have won); 21 Jan 2026 BTC above 88000 YES and range
88-90k YES (entries 25-28 min before the end at z 3.5 / 2.6, BTC -205 bp in 45 min); 9 Apr 2026 BTC range 70-72k YES and 72-74k NO (entries exactly
at 30 min, z 2.5); 19 Aug 2026 BTC above 68000 NO (z 4.0 at 46 min, BTC +530 bp in 2 h).

## Correlation and tails

- Every public purchase that met the paper rule (not only the first five): above 17,687 purchases, 5.39 M shares, 89 lost (20,225 shares)
  in the same 10 strike-days; range 22,452 purchases, 3.03 M shares, 239 lost (53,059 shares) in 24 strike-days. Losses come in clusters: a
  move that kills one strike usually kills the bucket next to it.
- Worst days, both paper rules traded together, 1 share per entry: 9 Apr 2026 -12.36 (BTC through 72000: 3 BTC strike-days + 1 ETH bucket),
  19 Aug 2026 -10.28, 20 Jun 2026 -9.77, 18 Jun 2026 -9.43, 20 Oct 2025 -7.24; worst coin-day 9 Apr 2026 BTC -11.51. Up to 17 strike-days a day
  (10 of one coin). With V3: 20 Oct 2025 -7.37 (ETH, 3 strike-days), 21 Jan 2026 -3.50, 9 Apr 2026 -1.83, 19 Aug 2026 -0.63; at most 15 strike-days
  a day, 8 of one coin.
- The largest 2-hour Binance moves before noon (crash days) were mostly harmless because the price ran away from the strikes the rule held:
  9 Dec 2025 ETH +766 bp (paper: 7 strike-days, 0 lost), 19 Aug 2026 ETH +761 bp (range 1 lost), 22 Aug 2025 ETH +723, 10 Oct 2025 ETH -600 bp
  (the crash day: 4 strike-days, 0 lost), 20 Nov 2026 ETH -587, 19 Aug 2026 BTC +530 bp (paper: 3 lost, -8.4 a share-entry; V3: 1 lost, -0.8).
  The killers are moderate moves that cross a strike the rule thought safe: 9 Apr 2026 BTC +190 bp, 21 Jan 2026 BTC -200 bp.
- At the recommended size ($360, 54 shares a strike, V3, <= 6 strike-days a day) the worst historical day is -$49 (two lost strikes on
  20 Oct 2025, partly depth-limited) and a lost strike at full size is -$53; without the cap of 6 the worst day doubles (-$100).

## Depth (public purchases after the rule's first signal, per strike-day; an upper bound of what we could have taken)

| set | strike-days | shares at 0.95-0.99 while the rule held: median / p25 / p75 | at <= the first entry price: median / p25 | first entry trade size, median |
|---|---|---|---|---|
| above, paper rule | 1257 | 1135 / 236 / 3884 | 344 / 74 | 45 |
| range, paper rule | 1895 | 365 / 99 / 1144 | 101 / 25 | 20 |
| above, V3 | 780 | 787 / 136 / 2485 | 297 / 62 | 49 |
| range, V3 | 1249 | 226 / 55 / 831 | 100 / 24 | 20 |

The paper bots' ~300 shares a window sit between the median at the first price and the median at <= 0.99. A 54-share strike fits almost always;
300 shares a strike are depth-limited on range buckets (p25 55).

## Sizing (V3, both rules, BTC + ETH; per strike-day Q = 15 % of the wallet / 0.99; fills min(Q, depth) at the strike-day's replay prices)

| wallet | Q shares a strike-day | per entry (5 entries) | strike-days a day | $/day, 16 months (half of depth .. depth) | $/day, last 3 months | worst historical day | one strike lost at Q |
|---|---|---|---|---|---|---|---|
| $360 | 54 | 11 | <= 6 | +1.87 .. +1.98 | +1.83 .. +2.09 | -$49 (13.6 %) | -$53 (14.8 %) |
| $1,000 | 151 | 30 | <= 6 | +4.61 .. +5.09 | +3.72 .. +4.66 | -$97 (9.7 %) | -$148 (14.8 %) |
| $2,000 | 303 | 60 | <= 6 | +7.88 .. +9.24 | +5.72 .. +7.46 | -$168 (8.4 %) | -$297 (14.8 %) |

V3 makes ~4.3 strike-days a day (above 1.7, range 2.6), 4 losing days in 452. Six strike-days at Q is ~0.9 of the wallet, so 6 is also the
capital bound (other bots need their share: at $360, 4 a day gives +$1.5-1.6 and the same worst day). These are upper bounds in one more way:
the replay buys at the first public prices; a larger order walks the book towards 0.99 (b/e 0.99 %, still above V3's 0.4 %, about +0.6 c a share).
For comparison, the paper rules at Q = 54: above alone +$0.8 a day (worst day -$52); range needs a cap of 1 strike a day (two lost buckets on
9 Apr and 20 Jun 2026) and then earns ~$0; both together ~$0.

## Caveats

- Fills are the first public purchases that met the rule (we would have had to be first); depth is what the public took, not what was resting.
- V3 is a post-hoc variant: chosen on 15 Jun - 7 Dec 2026, validated on the 10 older months. 4 variants x 2 rules were looked at.
- 33 of 34 paper losses and all 8 V3 losses are on the older wording (one more minute of risk after 12:00 ET); since ~Oct 2026 every market
  is "closing at 12:00", whose risk at the end is slightly smaller. The replay prices that minute in (tau to E + 60 s), it does not remove it.
- The fee 0.01 p (1 - p) is applied to all history; Polymarket raised other crypto fees in Nov 2026 (memory: BTC 5m/15m 0.05). If the daily
  markets' fee rises to 0.05, V3 loses ~0.06 c a share (p 0.985) - immaterial; above 0.25 it would matter.

SOL / XRP: not finished (the study stopped on a usage limit; thin markets: SOL ~$47k, XRP ~$7k a day).

## Files and commands (PY = Polymarket-bot/.venv/bin/python -I, run from this folder)

```
$PY tools/enum_events.py data/ev_above.json 45,42,10022,10024          # all events of the 4 "above" series (Gamma, gzip pages)
$PY tools/enum_events.py data/ev_range.json 10041,10065,10107,10247    # all events of the 4 range series
$PY tools/normalize.py data/ev_above.json data/ev_range.json data/markets.json   # strikes / buckets, E = 12:00 ET
$PY tools/fetch_trades.py data/markets.json data/trades.jsonl bitcoin,ethereum above,range 7 8                       # tape, 7 req/s
$PY tools/fetch_trades.py data/markets_solxrp.json data/trades_solxrp.jsonl solana,xrp above,range 7 8           # SOL/XRP Sep-Dec 2026
$PY tools/bn_windows.py data/markets.json data/bn_win.npz ../../research-2026-12-06/hist/data/bn1s.npz data/zips BTCUSDT ETHUSDT
$PY tools/rows.py data/markets.json data/trades.jsonl data/bn_win.npz out/rows_lag4.json 4      # + out/rows_lag1.json with LAG 1
$PY tools/stats.py data/markets.json out/rows_lag4.json out/rows_lag1.json > out/res_full.md                 # paper rules + variants
RULE=V3 $PY tools/stats.py data/markets.json out/rows_lag4.json out/rows_lag1.json > out/res_full_v3.md     # V3 as the main rule
$PY tools/size_n.py data/markets.json out/rows_lag4.json out/strike_days_v3.json 2025-09-01 4 6 99         # $/day at N strike-days a day
```

Full tables: `out/res_full.md` (paper rules, variants, tails, depth, sizing), `out/res_full_v3.md` (V3), `out/res_partial_jun_dec2026.md`
(the in-sample run the variants were fixed on), `out/strike_days_*.json` (every strike-day). The copies of reports/109 and /121 tools that
were read are in `tools/109_tools_*`, `tools/121_tools_*`.
