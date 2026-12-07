# Top-ups for the 15m early sniper, alts only (public tape 1 Sep - 5 Dec 2026, 96 days)

Question: how much more could the early sniper take per window by TOPPING UP (re-entering on later seconds of the zone while the rule
still holds: Binance z >= 3.25 at LAG 4 ~ live Chainlink z 4, ask in band, 300-120 s before the end) until 30 shares, and is that extra
size adversely selected? Coins: ETH, SOL, XRP (PROVEN on 6 Dec) and DOGE, BNB, HYPE (PROVEN as a group); BTC only as a robustness sample.
Data: the 6 Dec files only (read-only; nothing fetched): `research-2026-12-06/hist/out/rows_15m_lag4.parquet` and `rows_15alt_lag4.parquet`
(every public purchase >= 0.90 in the last 330 s, Binance z at trade second - 4). Fee 0.05 p (1 - p) a share for all periods
(the 6 Dec tables used 0.07, so c/share here is ~0.01 c higher at 0.99). Verdicts are read at LAG 4.

**Reproduction**: the first entries are exactly the 6 Dec ones: ETH+SOL+XRP 1877 entries / 6 lost, DOGE+BNB+HYPE 1623 / 6, BTC 2248 / 27.
**Calibration of the first fill**: the replay gives a 30-share FAK min(30, depth within 5 s) = ETH 17.6, SOL 17.2, XRP 13.6 shares in the
live period 24 Nov - 5 Dec (96 days: 19.7 / 14.5 / 15.8); live 30-share orders got ETH 23, SOL 13, XRP 16 on average. Same scale
(ETH understated by ~5, SOL overstated by ~4), so the first-entry depth model is usable and top-ups are measured on top of it.

## Bottom line

1. **Top-ups help, but modestly: +12-25 % shares, about +$0.4-0.7 a day.** Only 28 % of ETH/SOL/XRP windows (27 % of
   DOGE/BNB/HYPE) have both room left after the first entry (< 30 shares) and any later public purchase in the band while the rule
   holds: the later qualifying volume is 0 in 56 % of the trio's windows (62 % of all six coins'), 38 % of the trio's windows are
   already at 30 on the first entry, and 38 % of the later in-band volume falls in those full windows. Of all later same-side volume
   in the zone (trio), 42 % trades in the band with the rule holding, 32 % above 0.99, 18 % below the 0.985 floor, 8 % in the band
   with z < 3.25. Even the ceiling (unlimited re-entries, every later public share ours, f = 1) only takes ETH+SOL+XRP from 17.8 to
   22.1 shares a window.
2. **No adverse selection of the extra size; if anything the opposite.** Within each coin, the later in-band volume is SMALLER in
   windows that lose (mean within-coin percentile of the losing windows 0.41, permutation p 0.05, 39 losses incl. BTC; 0.38, p 0.00
   at z 3.0 with 68 losses). The rule protects itself: when a window turns, the ask leaves the band or z drops, so top-ups stop.
   On the six coins (3 entries, 5 s gap) 941 windows got a top-up and 2 of them lost; the top-up shares alone earned +0.90 c a
   share against +0.59 c for first-entry shares. The first entry's own depth shows no selection once coins are separated (percentile
   0.49-0.55 for six or seven coins; the pooled p 0.02 in 9c is a BTC composition effect); ETH+SOL+XRP alone 0.67 (p 0.16): 4 of the
   5 ETH losses were full 30-share first fills - a hint against a BIGGER first order, not significant.
3. **Later entries are not riskier**: 2nd entries 0.21 % lost (2 of 941), 3rd 0 of 223, 4th+ 0 of 66, against 0.34 % for first
   entries; windows where the rule still holds 30 s after the first entry lost 0.15 % (1 of 649) vs 0.39 % (11 of 2851) for the rest.
   BTC (robustness): 2nd entries 1.28 % (4 of 313) = its base rate of 1.20 %.
4. **max_entries_per_window**: 2 entries get ~70-75 % of the ceiling gain, 3 entries ~85-90 %, more adds ~0.05 $/day.
   **Gap**: 2 s and 5 s are the same; 10 s loses about a fifth of the gain, 20 s about two fifths. -> **3 entries, 5 s gap.**
5. **$ a day** (joint replay of all coins of a slot, live limits: day stop at -$3, max_open_usd 90 / 3 windows; f = 0.5 central,
   f 0.25-1 range): ETH+SOL+XRP now $1.91 -> **$2.46 ($2.31-2.62)**; Nov 1 - Dec 5 $2.07 -> $2.42. Positive in every month
   (Sep $3.85, Oct $1.15, Nov $2.60, Dec 1-5 $1.36 a day with top-ups). Adding DOGE + HYPE: $2.63 -> $3.32.
6. **Ask floor**: for ETH/SOL/XRP/DOGE/HYPE 0.98 adds 57 new windows with 0 losses and cheaper entries in the windows we take anyway
   (+$0.4-0.5 a day); **BNB at 0.98 lost 2 of its 28 new windows** (its $/day halves). 0.975 adds 3-5 entries over 0.98: pointless.
7. **Same-slot exposure**: with all six coins 741 of 2368 slots had >= 2 entries (469 two, 177 three, 95 four or more), 97 % of them in
   one direction, but no slot had 2 losses at LAG 4 (0 of the 8 co-entries of a losing slot lost). The 6 Dec LAG 1 replay has one
   such slot (11 Sep 03:15: ETH + SOL + BTC Down lost), so it can happen: treat a slot as one bet. Top-ups to 30 do not raise the worst
   case of a window (-$29.7) or of a slot (max_open_usd); they fill the 30 more often.

## Key table: per coin (z 3.25 LAG 4, asks 0.985-0.99, 30-share window target, independent windows: no day stop, no open-risk cap)

| coin | entries / day | lost (rate) | first-entry shares | after top-ups, unlimited, f 0.25 / 0.5 / 1 | after 3 entries, gap 5 s, f 0.5 | $/day first entry only | $/day 3 entries gap 5 f 0.5 |
|---|---|---|---|---|---|---|---|
| ETH | 11.1 | 5 / 1064 (0.47 %) | 19.7 | 23.2 / 24.0 / 24.6 | 23.5 | $0.70 | $1.07 |
| SOL | 2.8 | 1 / 269 (0.37 %) | 14.5 | 16.0 / 16.8 / 17.8 | 16.2 | $0.33 | $0.37 |
| XRP | 5.7 | 0 / 544 (0 %) | 15.8 | 17.7 / 18.5 / 19.3 | 18.2 | $0.85 | $0.99 |
| DOGE | 3.5 | 0 / 337 (0 %) | 14.7 | 17.8 / 18.7 / 19.4 | 18.2 | $0.50 | $0.61 |
| BNB | 10.9 | 5 / 1044 (0.48 %) | 10.6 | 11.6 / 12.3 / 13.3 | 12.2 | $0.56 | $0.70 |
| HYPE | 3.3 | 1 / 242 (0.41 %) | 13.3 | 14.1 / 14.6 / 15.4 | 14.6 | $0.41 | $0.45 |
| ETH+SOL+XRP | 19.6 | 6 / 1877 (0.32 %) | 17.8 | 20.6 / 21.3 / 22.1 | 20.9 | $1.88 | $2.43 |
| DOGE+BNB+HYPE | 17.7 | 6 / 1623 (0.37 %) | 11.9 | 13.2 / 13.9 / 14.9 | 13.8 | $1.47 | $1.76 |

The window loss rate does not change with top-ups (same windows). Size-weighted c/share, ETH+SOL+XRP: first entry +0.54 c (t 2.7),
with top-ups +0.59 / +0.60 / +0.61 c (f 0.25 / 0.5 / 1, t 3.3-3.6). HYPE is $/day over its 72.5 active days (Binance data from 24 Sep).

## Candidate configs through the joint slot replay (day stop -$3, open-risk caps as the live code applies them; f = top-up share)

| # | assets | ask_lo | entries / window, gap | f | max_open_usd / entries | $/day 96 d | $/day Nov 1 - Dec 5 | entries/day (lost) | shares | c/share | worst slot | worst day | max DD | losing days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A0 | ETH+SOL+XRP | 0.985 | 1 (live now) | - | 90 / 3 | $1.91 | $2.07 | 18.9 (5) | 17.7 | +0.57 | -29.7 | -29.1 | 45.9 | 5 |
| A1 | ETH+SOL+XRP | 0.985 | 3, 5 s | 0.25 | 90 / 3 | $2.31 | $2.34 | 18.9 (5) | 19.9 | +0.61 | -29.7 | -29.1 | 44.1 | 5 |
| **A2** | **ETH+SOL+XRP** | **0.985** | **3, 5 s** | **0.5** | **90 / 3** | **$2.46** | **$2.42** | **18.9 (5)** | **20.7** | **+0.63** | **-29.7** | **-29.1** | **42.7** | **5** |
| A3 | ETH+SOL+XRP | 0.985 | 3, 5 s | 1.0 | 90 / 3 | $2.62 | $2.51 | 18.9 (5) | 21.6 | +0.64 | -29.7 | -29.1 | 40.8 | 5 |
| B0 | ETH+SOL+XRP | 0.98 | 1 | - | 90 / 3 | $2.41 | $2.35 | 19.3 (5) | 17.3 | +0.72 | -29.7 | -28.5 | 44.7 | 5 |
| B2 | ETH+SOL+XRP | 0.98 | 3, 5 s | 0.5 | 90 / 3 | $2.86 | $2.78 | 19.3 (5) | 20.7 | +0.72 | -29.7 | -28.9 | 40.5 | 5 |
| C0 | ETH+SOL+XRP+DOGE+HYPE | 0.985 | 1 | - | 90 / 3 | $2.63 | $2.40 | 24.4 (6) | 16.8 | +0.64 | -29.7 | -29.1 | 44.2 | 5 |
| **C2** | **ETH+SOL+XRP+DOGE+HYPE** | **0.985** | **3, 5 s** | **0.5** | **90 / 3** | **$3.32** | **$2.77** | **24.4 (6)** | **19.8** | **+0.69** | **-29.7** | **-29.1** | **40.7** | **5** |
| C2' | ETH+SOL+XRP+DOGE+HYPE | 0.985 | 3, 5 s | 0.5 | 120 / 4 | $3.38 | $2.79 | 24.7 (6) | 19.8 | +0.69 | -29.7 | -29.1 | 40.7 | 5 |
| C2-98 | ETH+SOL+XRP+DOGE+HYPE | 0.98 | 3, 5 s | 0.5 | 90 / 3 | $3.79 | $3.23 | 24.9 (6) | 19.7 | +0.77 | -29.7 | -28.9 | 38.5 | 5 |
| D0 | all 6 | 0.985 | 1 | - | 90 / 3 | $2.81 | $3.01 | 32.4 (11) | 15.0 | +0.58 | -29.7 | -28.9 | 48.4 | 9 |
| D2 | all 6 | 0.985 | 3, 5 s | 0.5 | 90 / 3 | $3.56 | $3.44 | 32.4 (11) | 17.5 | +0.63 | -29.7 | -28.8 | 45.0 | 9 |
| D2' | all 6 | 0.985 | 3, 5 s | 0.5 | 120 / 4 | $3.69 | $3.50 | 33.3 (11) | 17.5 | +0.64 | -29.7 | -28.8 | 45.0 | 9 |
| D2-98 | all 6 | 0.98 | 3, 5 s | 0.5 | 90 / 3 | $3.61 | $3.07 | 32.5 (13) | 17.4 | +0.64 | -29.7 | -29.0 | 48.7 | 11 |

"worst slot" = the worst 15-minute slot of the replay (one coin lost at a full 30 shares); the possible worst slot is -$89
(3 windows x 30 shares, the max_open_usd 90 cap) because 97 % of multi-coin slots point one way. BNB (D vs C) adds +$0.24 a day over
96 days but 5 more losses and 4 more losing days; it was good in Nov-Dec (+$0.67 a day) and weak in Sep-Oct.

## Recommendation: alts-only early sniper (needs a small code change, see below)

```
[lock]  (zone "early", 15m; signal as live: z_min 4.0 Chainlink, z_agree 3.5, guards unchanged)
assets = ["eth", "sol", "xrp"]        # step 2: + "doge", "hype" (0 and 1 loss in 96 days); "bnb" last or never (weakest, bad at 0.98)
ask_lo = 0.985                        # keep for the first switch; 0.98 is a separate later step for a unit without BNB (+$0.4-0.5/day)
a_max  = 0.99
shares = 30                           # the WINDOW target: first FAK 30, each top-up asks floor(30 - held) shares (>= 2, i.e. >= $1)
max_entries_per_window = 3            # first entry + up to 2 top-ups
top-up gap = 5 s after a fill         # as fair_gap_s of zone "fair" (validation there already demands >= 5 s when N > 1)
[risk]
max_usd_per_entry = 30.0              # unchanged
max_open_usd = 90.0                   # unchanged: 3 windows x 30 shares; never binds for 3 coins; with 5 coins 120 / 4 adds only $0.06/day
max_open_entries = 3                  # unchanged
daily_loss_limit = 3.0                # unchanged (first loss ends the day; with 6 coins this stop costs ~$0.30/day, with 3 coins ~0)
```

Expected (replay, f = 0.5, range f 0.25-1): ETH+SOL+XRP **$2.46 a day ($2.31-2.62)**, recent Nov-Dec $2.42, against $1.91 / $2.07
for the same coins without top-ups; with DOGE + HYPE $3.32 ($2.77 in Nov-Dec); with DOGE + HYPE and ask_lo 0.98 $3.79 ($3.23).
The worst window stays -$29.7 and the worst possible slot -$89 (25 % of a $362 wallet; ~ Kelly at the CI-upper loss rate if a slot
is one bet).
A bigger window target is not recommended now: 45 / 60 shares would give $3.07 / $3.55 a day for ETH+SOL+XRP but -$44.6 / -$59.4 a
loss, and the share of shares in losing windows creeps up (0.34 -> 0.37 %) (section 8d).

**Code changes this needs** (pmbot/bot/lock.py in the 9f3ba6a snapshot; not made here): (1) the validation of zone "early" raises
unless `max_entries_per_window == 1`: allow 1-3 with a gap >= 5 s, as zone "fair" does; (2) after a fill, `next_try = now + gap` is set
only `if self.fair` (line ~1831): apply it to zone "early" too; (3) a top-up must ask `floor(shares - filled(key))`, not `shares`
(today every entry asks `c.shares`), skip below 2 shares; (4) the paper twin `config/lock15_early.toml` carries the same `[lock]`
(a test checks it). **What to watch live**: log requested vs filled for top-ups; f = top-up shares got / replay pool is the one number
the tape cannot give. If top-ups add < 1 share a window after ~300 windows, they are not worth the extra orders.

## What public trades can and cannot tell (caveats)

- The tape shows what OTHER takers got, not the book we would hit. Resting asks nobody took are invisible (they could only add top-up
  room); volume others took may not have been ours: f (0.25 / 0.5 / 1) is an assumption, not a measurement. Our own buying would also
  change what the 0.99 sniper competitor and the makers do.
- Top-ups are triggered by a later public purchase in the band (evidence that an ask was there) and get f x the same-side volume at
  <= that price within 5 s (as the 6 Dec first-entry depth), never counting a trade twice. With a 5 s gap the windows do not overlap;
  for shorter gaps the replay cannot say whether our bot would beat others to fresh asks within 1-5 s.
- Binance stands in for Chainlink; the live guards (z_agree, adv1 / adv3, jump, shock) are not replayed (they would block some top-ups
  on adverse moves, which can only help the loss side). LAG 4 = Binance close ~0-1 s before the match.
- 12 losses on the six coins: every loss-side statement is thin; adverse-selection tests borrow BTC and z 3.0 (68 losses) for power.
  The ask floor and the coin list are chosen on the same sample (optimistic). t with 0-1 losses (XRP, DOGE, SOL, HYPE) is not meaningful.
- The first-entry fill is the 6 Dec 5-s depth (matches live on average, per coin +-4 shares). The day stop is modelled as "nothing more
  that UTC day" (live needs a human restart). The open-risk cap skips an order that does not fit (as the code); priority between a
  top-up and another coin's first entry is plain time order. HYPE trades only from 24 Sep (72.5 days).
- Not done (cut for time): a target above 30 beyond one sensitivity table; per-coin floors in one unit (the code has one ask_lo); z other
  than 3.25 for top-ups; book data (none public for the past).

## Commands (PY = <research>/Polymarket-bot/.venv/bin/python -I, run in research-2026-12-07/topup)

```
$PY tools/check_calib.py > out/res_calib.md        # reproduce the 6 Dec first entries + first-fill calibration (seconds)
$PY tools/topup_report.py out > out/res_coins.md   # sections 1-7 (per coin, money, adverse selection, later entries, N x gap, months, floor)
$PY tools/slots.py out > out/res_slots.md          # section 8 (same-slot exposure, joint replay with the live limits, target 45 / 60)
$PY tools/extra.py out > out/res_extra.md          # section 9a-9d (gain by month, marginal c/share, Fisher / Mann-Whitney, floor detail)
$PY tools/strat.py > out/res_strat.md              # section 9e (adverse selection stratified by coin, permutation p)
$PY tools/final_configs.py > out/res_final.md      # the candidate-config table above
```
Library: tools/topup_lib.py (rule, first entry, top-up simulation). Inputs (read-only): research-2026-12-06/hist/out/rows_15m_lag4.parquet,
rows_15alt_lag4.parquet. Outputs: out/*.md, out/windows_z325_985.parquet (per window: first entry, later pool), out/entries_disc_gap5_f1.parquet.

# Generated sections

## 1. Per coin: first entry and top-ups to 30 shares (z >= 3.25 at LAG 4, asks 0.985-0.99, fee 0.05 p (1 - p))

Top-ups here = unlimited re-entries without a gap (the ceiling): a fraction f of every later qualifying public purchase.

| coin | entries | /day | lost | loss rate [95 % CP] | b/e | c/share (per entry) | first-entry shares mean (depth median) | after top-ups f 0.25 / 0.5 / 1 | windows at 30: first / f 0.5 / f 1 |
|---|---|---|---|---|---|---|---|---|---|
| ETH | 1064 | 11.1 | 5 | 0.47 % [0.15-1.09] | 0.97 % | +0.50 | 19.7 (25) | 23.2 / 24.0 / 24.6 | 46% / 65% / 69% |
| SOL | 269 | 2.8 | 1 | 0.37 % [0.01-2.05] | 0.96 % | +0.59 | 14.5 (10) | 16.0 / 16.8 / 17.8 | 29% / 34% / 39% |
| XRP | 544 | 5.7 | 0 | 0.00 % [0.00-0.68] | 0.96 % | +0.96 | 15.8 (12) | 17.7 / 18.5 / 19.3 | 28% / 38% / 41% |
| DOGE | 337 | 3.5 | 0 | 0.00 % [0.00-1.09] | 0.96 % | +0.96 | 14.7 (10) | 17.8 / 18.7 / 19.4 | 26% / 39% / 45% |
| BNB | 1044 | 10.9 | 5 | 0.48 % [0.16-1.11] | 0.96 % | +0.48 | 10.6 (6) | 11.6 / 12.3 / 13.3 | 10% / 12% / 15% |
| HYPE | 242 | 3.3 | 1 | 0.41 % [0.01-2.28] | 0.96 % | +0.54 | 13.3 (10) | 14.1 / 14.6 / 15.4 | 19% / 22% / 24% |
| ETH+SOL+XRP | 1877 | 19.6 | 6 | 0.32 % [0.12-0.69] | 0.96 % | +0.64 | 17.8 (18) | 20.6 / 21.3 / 22.1 | 38% / 53% / 56% |
| DOGE+BNB+HYPE | 1623 | 17.7 | 6 | 0.37 % [0.14-0.80] | 0.96 % | +0.59 | 11.9 (7) | 13.2 / 13.9 / 14.9 | 15% / 19% / 22% |
| all 6 | 3500 | 37.3 | 12 | 0.34 % [0.18-0.60] | 0.96 % | +0.62 | 15.1 (10) | 17.2 / 17.9 / 18.8 | 27% / 37% / 41% |

## 2. Money at 30 shares a window: first entry only vs top-ups (unlimited, no gap)

$/day = sum over coins of (coin P&L / coin active days; HYPE 72.5 days). c/share is size-weighted, t day-clustered.

| coin | first only: $/day, c/share (t) | top-ups f 0.25 | top-ups f 0.5 | top-ups f 1 |
|---|---|---|---|---|
| ETH | $0.70, +0.32 c (t +1.0), 19.7 sh | $1.06, +0.41 c (t +1.5), 23.2 sh | $1.13, +0.42 c (t +1.6), 24.0 sh | $1.17, +0.43 c (t +1.6), 24.6 sh |
| SOL | $0.33, +0.80 c (t +5.2), 14.5 sh | $0.37, +0.82 c (t +5.9), 16.0 sh | $0.39, +0.83 c (t +6.2), 16.8 sh | $0.42, +0.84 c (t +6.6), 17.8 sh |
| XRP | $0.85, +0.96 c (t n/a, 0 lost), 15.8 sh | $0.96, +0.96 c (t n/a, 0 lost), 17.7 sh | $1.00, +0.96 c (t n/a, 0 lost), 18.5 sh | $1.05, +0.96 c (t n/a, 0 lost), 19.3 sh |
| DOGE | $0.50, +0.96 c (t n/a, 0 lost), 14.7 sh | $0.60, +0.96 c (t n/a, 0 lost), 17.8 sh | $0.63, +0.96 c (t n/a, 0 lost), 18.7 sh | $0.66, +0.96 c (t n/a, 0 lost), 19.4 sh |
| BNB | $0.56, +0.48 c (t +2.0), 10.6 sh | $0.65, +0.51 c (t +2.3), 11.6 sh | $0.71, +0.53 c (t +2.5), 12.3 sh | $0.79, +0.54 c (t +2.7), 13.3 sh |
| HYPE | $0.41, +0.92 c (t +29.4), 13.3 sh | $0.44, +0.93 c (t +31.2), 14.1 sh | $0.45, +0.93 c (t +32.4), 14.6 sh | $0.48, +0.93 c (t +34.3), 15.4 sh |
| ETH+SOL+XRP | $1.88, +0.54 c (t +2.7), 17.8 sh | $2.38, +0.59 c (t +3.3), 20.6 sh | $2.52, +0.60 c (t +3.5), 21.3 sh | $2.63, +0.61 c (t +3.6), 22.1 sh |
| DOGE+BNB+HYPE | $1.47, +0.68 c (t +4.8), 11.9 sh | $1.68, +0.70 c (t +5.5), 13.2 sh | $1.79, +0.71 c (t +5.8), 13.9 sh | $1.92, +0.72 c (t +6.2), 14.9 sh |
| all 6 | $3.35, +0.59 c (t +4.4), 15.1 sh | $4.06, +0.63 c (t +5.3), 17.2 sh | $4.31, +0.64 c (t +5.5), 17.9 sh | $4.55, +0.65 c (t +5.7), 18.8 sh |

## 3. Adverse selection: is the extra size bigger in windows that LOSE?

pool = qualifying public volume after the first entry (rule still holds, asks 0.985-0.99, not counted by the first entry's depth), uncapped; extra = top-up shares at f (capped at 30 - first).

| group | windows won / lost | pool mean won / lost (median) | extra f 0.5 mean won / lost | extra f 1 mean won / lost | share of shares in lost windows: windows / first entry / with top-ups f 0.5 / f 1 |
|---|---|---|---|---|---|
| ETH+SOL+XRP | 1871 / 6 | 39 (0) / 32 (5) | 3.5 / 0.4 | 4.3 / 0.8 | 0.32 % / 0.42 % / 0.36 % / 0.35 % |
| DOGE+BNB+HYPE | 1617 / 6 | 9 (0) / 1 (0) | 2.1 / 0.4 | 3.0 / 0.8 | 0.37 % / 0.28 % / 0.25 % / 0.24 % |
| all 6 | 3488 / 12 | 25 (0) / 16 (0) | 2.9 / 0.4 | 3.7 / 0.8 | 0.34 % / 0.37 % / 0.32 % / 0.31 % |
| BTC (robustness) | 2221 / 27 | 714 (359) / 296 (130) | 2.5 / 2.4 | 2.5 / 2.4 | 1.20 % / 1.19 % / 1.18 % / 1.18 % |
| all 7 incl. BTC | 5709 / 39 | 293 (3) / 210 (48) | 2.7 / 1.8 | 3.2 / 1.9 | 0.68 % / 0.81 % / 0.76 % / 0.75 % |

The losing windows (ETH, SOL, XRP, DOGE, BNB, HYPE), first entry and what came after it:

| window end (UTC) | coin | side | first entry x / z / price | first shares (depth) | pool after: total (0-10 s / 10-30 / 30-60 / 60+ s) | top-ups f 0.5 / f 1 | shares f 1 |
|---|---|---|---|---|---|---|---|
| 2026-09-11 03:15 | eth | Down | 177 / 3.68 / 0.990 | 30.0 (211) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 30.0 |
| 2026-09-12 03:45 | bnb | Up | 177 / 3.52 / 0.990 | 16.0 (16) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 16.0 |
| 2026-09-15 01:30 | bnb | Up | 276 / 3.62 / 0.990 | 21.0 (21) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 21.0 |
| 2026-09-28 09:15 | sol | Down | 300 / 3.33 / 0.990 | 6.0 (6) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 6.0 |
| 2026-10-03 10:30 | eth | Down | 147 / 3.30 / 0.990 | 30.0 (51) | 5 (5 / 0 / 0 / 0) | 0.0 / 0.0 | 30.0 |
| 2026-10-03 12:30 | eth | Up | 286 / 3.73 / 0.990 | 16.0 (16) | 5 (0 / 0 / 0 / 5) | 2.5 / 5.1 | 21.1 |
| 2026-10-05 00:15 | hype | Down | 116 / 3.64 / 0.990 | 1.0 (1) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 1.0 |
| 2026-10-09 22:30 | bnb | Up | 266 / 3.81 / 0.990 | 1.1 (1) | 5 (0 / 5 / 0 / 0) | 2.4 / 4.8 | 6.0 |
| 2026-10-11 09:15 | bnb | Up | 129 / 3.43 / 0.990 | 10.0 (10) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 10.0 |
| 2026-10-21 08:45 | eth | Down | 150 / 3.80 / 0.987 | 30.0 (37) | 176 (176 / 0 / 0 / 0) | 0.0 / 0.0 | 30.0 |
| 2026-10-22 06:00 | bnb | Down | 254 / 3.38 / 0.990 | 5.0 (5) | 0 (0 / 0 / 0 / 0) | 0.0 / 0.0 | 5.0 |
| 2026-10-27 19:15 | eth | Up | 255 / 3.30 / 0.990 | 30.0 (217) | 5 (0 / 5 / 0 / 0) | 0.0 / 0.0 | 30.0 |

## 4. Are later entries in the zone safer or riskier?

### 4a. Entries by order in the window (max entries unlimited, gap 5 s, f 1, up to 30 shares)

| group | entry # | entries | in lost windows | loss rate [CP] | mean x (s before end) | mean shares | windows with this entry: share of all |
|---|---|---|---|---|---|---|---|
| ETH+SOL+XRP | 1 | 1877 | 6 | 0.32 % [0.12-0.69] | 216 | 17.8 | 100% |
| ETH+SOL+XRP | 2 | 511 | 1 | 0.20 % [0.00-1.09] | 209 | 12.0 | 27% |
| ETH+SOL+XRP | 3 | 138 | 0 | 0.00 % [0.00-2.64] | 201 | 8.6 | 7% |
| ETH+SOL+XRP | 4+ | 38 | 0 | 0.00 % [0.00-9.25] | 185 | 6.3 | 2% |
| DOGE+BNB+HYPE | 1 | 1623 | 6 | 0.37 % [0.14-0.80] | 202 | 11.9 | 100% |
| DOGE+BNB+HYPE | 2 | 430 | 1 | 0.23 % [0.01-1.29] | 197 | 9.1 | 26% |
| DOGE+BNB+HYPE | 3 | 85 | 0 | 0.00 % [0.00-4.25] | 201 | 8.4 | 5% |
| DOGE+BNB+HYPE | 4+ | 28 | 0 | 0.00 % [0.00-12.34] | 202 | 5.4 | 2% |
| all 6 | 1 | 3500 | 12 | 0.34 % [0.18-0.60] | 210 | 15.1 | 100% |
| all 6 | 2 | 941 | 2 | 0.21 % [0.03-0.77] | 204 | 10.7 | 27% |
| all 6 | 3 | 223 | 0 | 0.00 % [0.00-1.64] | 201 | 8.5 | 6% |
| all 6 | 4+ | 66 | 0 | 0.00 % [0.00-5.44] | 192 | 5.9 | 2% |
| BTC (robustness) | 1 | 2248 | 27 | 1.20 % [0.79-1.74] | 217 | 27.1 | 100% |
| BTC (robustness) | 2 | 313 | 4 | 1.28 % [0.35-3.24] | 209 | 14.3 | 14% |
| BTC (robustness) | 3 | 48 | 0 | 0.00 % [0.00-7.40] | 207 | 10.7 | 2% |
| BTC (robustness) | 4+ | 6 | 0 | 0.00 % [0.00-45.93] | 215 | 10.8 | 0% |

### 4b. Windows with vs without a later qualifying purchase (the rule still holds >= g s after the first entry)

| group | g | windows with a later signal: n, lost, rate | without: n, lost, rate |
|---|---|---|---|
| ETH+SOL+XRP | 5 s | 823, 3, 0.36 % | 1054, 3, 0.28 % |
| ETH+SOL+XRP | 10 s | 683, 2, 0.29 % | 1194, 4, 0.34 % |
| ETH+SOL+XRP | 30 s | 406, 1, 0.25 % | 1471, 5, 0.34 % |
| ETH+SOL+XRP | 60 s | 226, 1, 0.44 % | 1651, 5, 0.30 % |
| DOGE+BNB+HYPE | 5 s | 508, 1, 0.20 % | 1115, 5, 0.45 % |
| DOGE+BNB+HYPE | 10 s | 436, 1, 0.23 % | 1187, 5, 0.42 % |
| DOGE+BNB+HYPE | 30 s | 243, 0, 0.00 % | 1380, 6, 0.43 % |
| DOGE+BNB+HYPE | 60 s | 109, 0, 0.00 % | 1514, 6, 0.40 % |
| all 6 | 5 s | 1331, 4, 0.30 % | 2169, 8, 0.37 % |
| all 6 | 10 s | 1119, 3, 0.27 % | 2381, 9, 0.38 % |
| all 6 | 30 s | 649, 1, 0.15 % | 2851, 11, 0.39 % |
| all 6 | 60 s | 335, 1, 0.30 % | 3165, 11, 0.35 % |
| BTC (robustness) | 5 s | 1670, 20, 1.20 % | 578, 7, 1.21 % |
| BTC (robustness) | 10 s | 1482, 14, 0.94 % | 766, 13, 1.70 % |
| BTC (robustness) | 30 s | 1005, 11, 1.09 % | 1243, 16, 1.29 % |
| BTC (robustness) | 60 s | 578, 5, 0.87 % | 1670, 22, 1.32 % |

### 4c. First entries by their time in the zone (x = seconds before the end, chain time)

| group | x 250-300 | x 200-249 | x 160-199 | x 115-159 |
|---|---|---|---|---|
| ETH+SOL+XRP | 613 / 3 lost (0.49 %), 17 sh | 472 / 0 lost (0.00 %), 16 sh | 392 / 1 lost (0.26 %), 19 sh | 400 / 2 lost (0.50 %), 20 sh |
| DOGE+BNB+HYPE | 419 / 3 lost (0.72 %), 11 sh | 328 / 0 lost (0.00 %), 11 sh | 427 / 1 lost (0.23 %), 13 sh | 449 / 2 lost (0.45 %), 12 sh |
| all 6 | 1032 / 6 lost (0.58 %), 15 sh | 800 / 0 lost (0.00 %), 14 sh | 819 / 2 lost (0.24 %), 15 sh | 849 / 4 lost (0.47 %), 16 sh |
| BTC (robustness) | 843 / 9 lost (1.07 %), 27 sh | 454 / 3 lost (0.66 %), 27 sh | 422 / 4 lost (0.95 %), 27 sh | 529 / 11 lost (2.08 %), 27 sh |

### 4d. Every public purchase where the rule holds (not only the first per window), by x: trades / volume on losers

| group | x 250-300 | x 200-249 | x 160-199 | x 115-159 |
|---|---|---|---|---|
| ETH+SOL+XRP | 1465 tr, 0.41 % tr / 0.42 % vol | 1772 tr, 0.06 % tr / 0.01 % vol | 1415 tr, 0.28 % tr / 0.58 % vol | 1410 tr, 0.50 % tr / 0.69 % vol |
| DOGE+BNB+HYPE | 652 tr, 0.46 % tr / 0.32 % vol | 649 tr, 0.15 % tr / 0.06 % vol | 782 tr, 0.13 % tr / 0.13 % vol | 851 tr, 0.24 % tr / 0.10 % vol |
| all 6 | 2117 tr, 0.43 % tr / 0.40 % vol | 2421 tr, 0.08 % tr / 0.02 % vol | 2197 tr, 0.23 % tr / 0.47 % vol | 2261 tr, 0.40 % tr / 0.56 % vol |
| BTC (robustness) | 8363 tr, 0.94 % tr / 0.43 % vol | 9226 tr, 0.33 % tr / 0.30 % vol | 7902 tr, 0.61 % tr / 0.52 % vol | 8504 tr, 1.09 % tr / 0.97 % vol |

## 5. max_entries_per_window x minimum gap (discrete top-ups to 30 shares)

Cells: mean shares a window / $ a day / size-weighted c/share. 'unl.' = unlimited entries.

### ETH+SOL+XRP

| f | gap | N = 1 | N = 2 | N = 3 | N = 5 | unl. | unl., no gap (cont) |
|---|---|---|---|---|---|---|---|
| 0.25 | 2 s | 17.8 / $1.88 / +0.54 | 19.6 / $2.20 / +0.57 | 20.1 / $2.29 / +0.58 | 20.4 / $2.36 / +0.59 | 20.5 / $2.36 / +0.59 | 20.6 / $2.38 / +0.59 |
| 0.25 | 5 s | 17.8 / $1.88 / +0.54 | 19.6 / $2.19 / +0.57 | 20.0 / $2.28 / +0.58 | 20.3 / $2.34 / +0.59 | 20.4 / $2.34 / +0.59 | 20.6 / $2.38 / +0.59 |
| 0.25 | 10 s | 17.8 / $1.88 / +0.54 | 19.2 / $2.12 / +0.57 | 19.6 / $2.19 / +0.57 | 19.8 / $2.24 / +0.58 | 19.8 / $2.24 / +0.58 | 20.6 / $2.38 / +0.59 |
| 0.25 | 20 s | 17.8 / $1.88 / +0.54 | 18.9 / $2.07 / +0.56 | 19.2 / $2.12 / +0.57 | 19.2 / $2.13 / +0.57 | 19.2 / $2.13 / +0.57 | 20.6 / $2.38 / +0.59 |
| 0.5 | 2 s | 17.8 / $1.88 / +0.54 | 20.4 / $2.33 / +0.59 | 21.0 / $2.44 / +0.60 | 21.2 / $2.50 / +0.60 | 21.2 / $2.50 / +0.60 | 21.3 / $2.52 / +0.60 |
| 0.5 | 5 s | 17.8 / $1.88 / +0.54 | 20.3 / $2.32 / +0.58 | 20.9 / $2.43 / +0.59 | 21.1 / $2.48 / +0.60 | 21.1 / $2.48 / +0.60 | 21.3 / $2.52 / +0.60 |
| 0.5 | 10 s | 17.8 / $1.88 / +0.54 | 19.8 / $2.23 / +0.57 | 20.3 / $2.32 / +0.58 | 20.5 / $2.35 / +0.59 | 20.5 / $2.35 / +0.59 | 21.3 / $2.52 / +0.60 |
| 0.5 | 20 s | 17.8 / $1.88 / +0.54 | 19.4 / $2.15 / +0.57 | 19.7 / $2.20 / +0.57 | 19.7 / $2.21 / +0.57 | 19.7 / $2.21 / +0.57 | 21.3 / $2.52 / +0.60 |
| 1.0 | 2 s | 17.8 / $1.88 / +0.54 | 21.2 / $2.46 / +0.59 | 21.8 / $2.58 / +0.60 | 22.0 / $2.61 / +0.61 | 22.0 / $2.61 / +0.61 | 22.1 / $2.63 / +0.61 |
| 1.0 | 5 s | 17.8 / $1.88 / +0.54 | 21.1 / $2.44 / +0.59 | 21.7 / $2.56 / +0.60 | 21.9 / $2.59 / +0.61 | 21.9 / $2.59 / +0.61 | 22.1 / $2.63 / +0.61 |
| 1.0 | 10 s | 17.8 / $1.88 / +0.54 | 20.5 / $2.34 / +0.58 | 21.1 / $2.44 / +0.59 | 21.2 / $2.45 / +0.59 | 21.2 / $2.45 / +0.59 | 22.1 / $2.63 / +0.61 |
| 1.0 | 20 s | 17.8 / $1.88 / +0.54 | 19.9 / $2.22 / +0.57 | 20.2 / $2.27 / +0.58 | 20.2 / $2.28 / +0.58 | 20.2 / $2.28 / +0.58 | 22.1 / $2.63 / +0.61 |

### DOGE+BNB+HYPE

| f | gap | N = 1 | N = 2 | N = 3 | N = 5 | unl. | unl., no gap (cont) |
|---|---|---|---|---|---|---|---|
| 0.25 | 2 s | 11.9 / $1.47 / +0.68 | 12.8 / $1.61 / +0.69 | 13.1 / $1.66 / +0.70 | 13.2 / $1.68 / +0.70 | 13.2 / $1.68 / +0.70 | 13.2 / $1.68 / +0.70 |
| 0.25 | 5 s | 11.9 / $1.47 / +0.68 | 12.8 / $1.61 / +0.69 | 13.1 / $1.65 / +0.70 | 13.2 / $1.68 / +0.70 | 13.2 / $1.68 / +0.70 | 13.2 / $1.68 / +0.70 |
| 0.25 | 10 s | 11.9 / $1.47 / +0.68 | 12.7 / $1.59 / +0.69 | 12.9 / $1.63 / +0.70 | 13.0 / $1.64 / +0.70 | 13.0 / $1.64 / +0.70 | 13.2 / $1.68 / +0.70 |
| 0.25 | 20 s | 11.9 / $1.47 / +0.68 | 12.5 / $1.56 / +0.69 | 12.6 / $1.58 / +0.69 | 12.6 / $1.58 / +0.69 | 12.6 / $1.58 / +0.69 | 13.2 / $1.68 / +0.70 |
| 0.5 | 2 s | 11.9 / $1.47 / +0.68 | 13.4 / $1.70 / +0.70 | 13.8 / $1.76 / +0.71 | 13.9 / $1.79 / +0.71 | 14.0 / $1.79 / +0.71 | 13.9 / $1.79 / +0.71 |
| 0.5 | 5 s | 11.9 / $1.47 / +0.68 | 13.4 / $1.70 / +0.70 | 13.8 / $1.76 / +0.71 | 13.9 / $1.78 / +0.71 | 13.9 / $1.78 / +0.71 | 13.9 / $1.79 / +0.71 |
| 0.5 | 10 s | 11.9 / $1.47 / +0.68 | 13.2 / $1.67 / +0.70 | 13.5 / $1.71 / +0.70 | 13.6 / $1.73 / +0.70 | 13.6 / $1.73 / +0.70 | 13.9 / $1.79 / +0.71 |
| 0.5 | 20 s | 11.9 / $1.47 / +0.68 | 12.9 / $1.61 / +0.69 | 13.1 / $1.64 / +0.69 | 13.1 / $1.64 / +0.69 | 13.1 / $1.64 / +0.69 | 13.9 / $1.79 / +0.71 |
| 1.0 | 2 s | 11.9 / $1.47 / +0.68 | 14.3 / $1.83 / +0.71 | 14.8 / $1.90 / +0.71 | 14.9 / $1.92 / +0.72 | 14.9 / $1.92 / +0.72 | 14.9 / $1.92 / +0.72 |
| 1.0 | 5 s | 11.9 / $1.47 / +0.68 | 14.3 / $1.82 / +0.71 | 14.7 / $1.89 / +0.71 | 14.8 / $1.91 / +0.72 | 14.8 / $1.91 / +0.72 | 14.9 / $1.92 / +0.72 |
| 1.0 | 10 s | 11.9 / $1.47 / +0.68 | 14.0 / $1.77 / +0.70 | 14.3 / $1.82 / +0.71 | 14.4 / $1.84 / +0.71 | 14.4 / $1.84 / +0.71 | 14.9 / $1.92 / +0.72 |
| 1.0 | 20 s | 11.9 / $1.47 / +0.68 | 13.5 / $1.69 / +0.69 | 13.7 / $1.71 / +0.69 | 13.7 / $1.71 / +0.69 | 13.7 / $1.71 / +0.69 | 14.9 / $1.92 / +0.72 |


## 6. $ a day by month at 30 shares (independent windows, no day stop, no open-risk cap)

| group | variant | Sep | Oct | Nov | Dec 1-5 | all 96 days |
|---|---|---|---|---|---|---|
| ETH+SOL+XRP | first entry only | $3.32 | $0.27 | $2.25 | $1.01 | $1.88 |
| ETH+SOL+XRP | N 3, gap 5 s, f 0.5 | $4.10 | $0.81 | $2.60 | $1.36 | $2.43 |
| ETH+SOL+XRP | N 3, gap 5 s, f 1 | $4.28 | $0.96 | $2.68 | $1.49 | $2.56 |
| ETH+SOL+XRP | unlimited, f 0.5 | $4.23 | $0.92 | $2.65 | $1.44 | $2.52 |
| ETH+SOL+XRP | unlimited, f 1 | $4.37 | $1.05 | $2.72 | $1.53 | $2.63 |
| DOGE+BNB+HYPE | first entry only | $2.92 | $1.02 | $0.97 | $1.19 | $1.47 |
| DOGE+BNB+HYPE | N 3, gap 5 s, f 0.5 | $3.69 | $1.14 | $1.06 | $1.29 | $1.76 |
| DOGE+BNB+HYPE | N 3, gap 5 s, f 1 | $4.10 | $1.18 | $1.09 | $1.35 | $1.89 |
| DOGE+BNB+HYPE | unlimited, f 0.5 | $3.74 | $1.17 | $1.06 | $1.32 | $1.79 |
| DOGE+BNB+HYPE | unlimited, f 1 | $4.15 | $1.22 | $1.10 | $1.36 | $1.92 |
| all 6 | first entry only | $6.23 | $1.29 | $3.22 | $2.20 | $3.35 |
| all 6 | N 3, gap 5 s, f 0.5 | $7.79 | $1.95 | $3.66 | $2.66 | $4.19 |
| all 6 | N 3, gap 5 s, f 1 | $8.38 | $2.15 | $3.77 | $2.84 | $4.46 |
| all 6 | unlimited, f 0.5 | $7.96 | $2.09 | $3.71 | $2.75 | $4.31 |
| all 6 | unlimited, f 1 | $8.52 | $2.27 | $3.82 | $2.89 | $4.55 |

## 7. Ask floor 0.985 vs 0.98 vs 0.975 (first entry and top-ups use the same band [floor, 0.99])

| group | floor | entries | lost | loss rate [CP] | b/e | c/share per entry | mean entry px | first shares | first only $/day (c/share) | N 3 gap 5 f 0.5 $/day (sh, c/share) | unl. f 1 $/day (sh, c/share) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ETH | 0.985 | 1064 | 5 | 0.47 % [0.15-1.09] | 0.97 % | +0.50 | 0.9898 | 19.7 | $0.70 (+0.32) | $1.07 (23.5, +0.41) | $1.17 (24.6, +0.43) |
| ETH | 0.98 | 1091 | 5 | 0.46 % [0.15-1.07] | 1.10 % | +0.64 | 0.9885 | 19.2 | $1.02 (+0.47) | $1.29 (23.3, +0.49) | $1.46 (24.7, +0.52) |
| ETH | 0.975 | 1093 | 5 | 0.46 % [0.15-1.06] | 1.11 % | +0.66 | 0.9883 | 19.3 | $1.08 (+0.49) | $1.34 (23.4, +0.50) | $1.52 (24.8, +0.54) |
| SOL | 0.985 | 269 | 1 | 0.37 % [0.01-2.05] | 0.96 % | +0.59 | 0.9899 | 14.5 | $0.33 (+0.80) | $0.37 (16.2, +0.82) | $0.42 (17.8, +0.84) |
| SOL | 0.98 | 274 | 1 | 0.36 % [0.01-2.02] | 1.00 % | +0.63 | 0.9895 | 14.3 | $0.35 (+0.85) | $0.40 (16.2, +0.86) | $0.45 (18.0, +0.88) |
| SOL | 0.975 | 274 | 1 | 0.36 % [0.01-2.02] | 1.01 % | +0.64 | 0.9894 | 14.4 | $0.36 (+0.87) | $0.41 (16.3, +0.88) | $0.46 (18.0, +0.89) |
| XRP | 0.985 | 544 | 0 | 0.00 % [0.00-0.68] | 0.96 % | +0.96 | 0.9899 | 15.8 | $0.85 (+0.96) | $0.99 (18.2, +0.96) | $1.05 (19.3, +0.96) |
| XRP | 0.98 | 554 | 0 | 0.00 % [0.00-0.66] | 1.02 % | +1.02 | 0.9893 | 15.3 | $0.89 (+1.01) | $1.06 (18.2, +1.01) | $1.13 (19.5, +1.01) |
| XRP | 0.975 | 555 | 0 | 0.00 % [0.00-0.66] | 1.03 % | +1.03 | 0.9892 | 15.4 | $0.91 (+1.02) | $1.08 (18.3, +1.02) | $1.17 (19.7, +1.03) |
| DOGE | 0.985 | 337 | 0 | 0.00 % [0.00-1.09] | 0.96 % | +0.96 | 0.9899 | 14.7 | $0.50 (+0.96) | $0.61 (18.2, +0.96) | $0.66 (19.4, +0.96) |
| DOGE | 0.98 | 342 | 0 | 0.00 % [0.00-1.07] | 1.07 % | +1.07 | 0.9888 | 13.7 | $0.51 (+1.04) | $0.65 (17.7, +1.04) | $0.72 (19.6, +1.04) |
| DOGE | 0.975 | 343 | 0 | 0.00 % [0.00-1.07] | 1.07 % | +1.07 | 0.9887 | 13.6 | $0.51 (+1.04) | $0.65 (17.6, +1.04) | $0.72 (19.6, +1.04) |
| BNB | 0.985 | 1044 | 5 | 0.48 % [0.16-1.11] | 0.96 % | +0.48 | 0.9899 | 10.6 | $0.56 (+0.48) | $0.70 (12.2, +0.53) | $0.79 (13.3, +0.54) |
| BNB | 0.98 | 1072 | 7 | 0.65 % [0.26-1.34] | 1.04 % | +0.39 | 0.9891 | 10.1 | $0.25 (+0.22) | $0.44 (12.1, +0.33) | $0.58 (13.5, +0.38) |
| BNB | 0.975 | 1076 | 7 | 0.65 % [0.26-1.34] | 1.05 % | +0.39 | 0.9890 | 10.1 | $0.26 (+0.23) | $0.45 (12.0, +0.33) | $0.59 (13.5, +0.39) |
| HYPE | 0.985 | 242 | 1 | 0.41 % [0.01-2.28] | 0.96 % | +0.54 | 0.9899 | 13.3 | $0.41 (+0.92) | $0.45 (14.6, +0.93) | $0.48 (15.4, +0.93) |
| HYPE | 0.98 | 252 | 1 | 0.40 % [0.01-2.19] | 1.01 % | +0.61 | 0.9894 | 13.5 | $0.46 (+0.98) | $0.51 (14.9, +0.99) | $0.54 (15.7, +0.99) |
| HYPE | 0.975 | 252 | 1 | 0.40 % [0.01-2.19] | 1.01 % | +0.61 | 0.9894 | 13.5 | $0.46 (+0.99) | $0.51 (14.9, +0.99) | $0.54 (15.7, +0.99) |
| ETH+SOL+XRP | 0.985 | 1877 | 6 | 0.32 % [0.12-0.69] | 0.96 % | +0.64 | 0.9899 | 17.8 | $1.88 (+0.54) | $2.43 (20.9, +0.59) | $2.63 (22.1, +0.61) |
| ETH+SOL+XRP | 0.98 | 1919 | 6 | 0.31 % [0.11-0.68] | 1.06 % | +0.75 | 0.9888 | 17.4 | $2.26 (+0.65) | $2.74 (20.8, +0.66) | $3.04 (22.3, +0.68) |
| ETH+SOL+XRP | 0.975 | 1922 | 6 | 0.31 % [0.11-0.68] | 1.07 % | +0.76 | 0.9887 | 17.5 | $2.35 (+0.67) | $2.83 (20.9, +0.68) | $3.15 (22.4, +0.70) |
| DOGE+BNB+HYPE | 0.985 | 1623 | 6 | 0.37 % [0.14-0.80] | 0.96 % | +0.59 | 0.9899 | 11.9 | $1.47 (+0.68) | $1.76 (13.8, +0.71) | $1.92 (14.9, +0.72) |
| DOGE+BNB+HYPE | 0.98 | 1666 | 8 | 0.48 % [0.21-0.94] | 1.04 % | +0.56 | 0.9891 | 11.4 | $1.22 (+0.56) | $1.61 (13.7, +0.63) | $1.84 (15.1, +0.65) |
| DOGE+BNB+HYPE | 0.975 | 1671 | 8 | 0.48 % [0.21-0.94] | 1.04 % | +0.57 | 0.9890 | 11.3 | $1.23 (+0.56) | $1.62 (13.6, +0.63) | $1.86 (15.1, +0.66) |
| all 6 | 0.985 | 3500 | 12 | 0.34 % [0.18-0.60] | 0.96 % | +0.62 | 0.9899 | 15.1 | $3.35 (+0.59) | $4.19 (17.6, +0.64) | $4.55 (18.8, +0.65) |
| all 6 | 0.98 | 3585 | 14 | 0.39 % [0.21-0.65] | 1.05 % | +0.66 | 0.9889 | 14.6 | $3.48 (+0.62) | $4.35 (17.5, +0.65) | $4.89 (18.9, +0.67) |
| all 6 | 0.975 | 3593 | 14 | 0.39 % [0.21-0.65] | 1.06 % | +0.67 | 0.9888 | 14.6 | $3.57 (+0.63) | $4.45 (17.5, +0.66) | $5.01 (19.0, +0.69) |

## 8. Per-slot exposure and the live risk limits (joint replay of the coins of a slot)

### 8a. How often several coins enter the same slot and lose together (first entries, no caps)

| coins | slots with an entry | entries per slot: 1 / 2 / 3 / 4+ | multi-entry slots all one direction | slots with 1 loss | with >= 2 losses | P(another entry of the slot lost given one lost) |
|---|---|---|---|---|---|---|
| ETH+SOL+XRP | 1516 | 1212 / 247 / 57 / 0 | 302 / 304 | 6 | 0 | 0 / 1 |
| DOGE+BNB+HYPE | 1394 | 1174 / 211 / 9 / 0 | 215 / 220 | 6 | 0 | 0 / 2 |
| all 6 | 2368 | 1627 / 469 / 177 / 95 | 721 / 741 | 12 | 0 | 0 / 8 |

Slots with a loss, every coin of the 6 that entered there (first entries):

- 2026-09-11 03:15 UTC: eth Down LOST
- 2026-09-12 03:45 UTC: bnb Up LOST
- 2026-09-15 01:30 UTC: bnb Up LOST
- 2026-09-28 09:15 UTC: sol Down LOST
- 2026-10-03 10:30 UTC: eth Down LOST
- 2026-10-03 12:30 UTC: eth Up LOST
- 2026-10-05 00:15 UTC: bnb Down won, hype Down LOST, sol Down won
- 2026-10-09 22:30 UTC: bnb Up LOST, eth Up won, xrp Up won
- 2026-10-11 09:15 UTC: bnb Up LOST, eth Up won, hype Up won
- 2026-10-21 08:45 UTC: eth Down LOST
- 2026-10-22 06:00 UTC: bnb Down LOST
- 2026-10-27 19:15 UTC: eth Up LOST, hype Up won, sol Up won

### 8b. Money and risk with the live limits (day stop at -$3, 96 days; $ a day = total / 96)

Columns: $/day, entries (lost), mean shares a window, size-weighted c/share, worst slot $, worst day $, max drawdown $, losing days, orders skipped by the caps, windows not traded after a day stop, slot cost p99 / max.

| assets | floor | top-ups | max_open_usd | max_open_entries | $/day | entries (lost) | shares | c/share | worst slot | worst day | max DD | losing days | skipped | after stop | slot cost p99 / max |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ETH+SOL+XRP | 0.985 | none | 90 | 3 | $1.91 | 1813 (5) | 17.7 | +0.57 | -29.7 | -29.1 | 45.9 | 5 | 0 | 64 | 64 / 89 |
| ETH+SOL+XRP | 0.985 | none | 60 | 3 | $1.84 | 1769 (5) | 17.7 | +0.56 | -29.7 | -29.1 | 46.1 | 5 | 44 | 64 | 59 / 59 |
| ETH+SOL+XRP | 0.985 | none | none | none | $1.91 | 1813 (5) | 17.7 | +0.57 | -29.7 | -29.1 | 45.9 | 5 | 0 | 64 | 64 / 89 |
| ETH+SOL+XRP | 0.985 | N2 gap 5 f 0.5 | 90 | 3 | $2.35 | 1813 (5) | 20.1 | +0.62 | -29.7 | -29.1 | 43.7 | 5 | 0 | 64 | 76 / 89 |
| ETH+SOL+XRP | 0.985 | N2 gap 5 f 0.5 | 60 | 3 | $2.26 | 1766 (5) | 20.2 | +0.61 | -29.7 | -29.1 | 43.9 | 5 | 48 | 64 | 59 / 59 |
| ETH+SOL+XRP | 0.985 | N2 gap 5 f 0.5 | none | none | $2.35 | 1813 (5) | 20.1 | +0.62 | -29.7 | -29.1 | 43.7 | 5 | 0 | 64 | 76 / 89 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 0.5 | 90 | 3 | $2.46 | 1813 (5) | 20.7 | +0.63 | -29.7 | -29.1 | 42.7 | 5 | 0 | 64 | 81 / 89 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 0.5 | 60 | 3 | $2.36 | 1765 (5) | 20.7 | +0.62 | -29.7 | -29.1 | 43.0 | 5 | 48 | 64 | 59 / 59 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 0.5 | none | none | $2.46 | 1813 (5) | 20.7 | +0.63 | -29.7 | -29.1 | 42.7 | 5 | 0 | 64 | 81 / 89 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 1 | 90 | 3 | $2.62 | 1813 (5) | 21.6 | +0.64 | -29.7 | -29.1 | 40.8 | 5 | 0 | 64 | 84 / 89 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 1 | 60 | 3 | $2.51 | 1762 (5) | 21.6 | +0.63 | -29.7 | -29.1 | 41.1 | 5 | 51 | 64 | 59 / 59 |
| ETH+SOL+XRP | 0.985 | N3 gap 5 f 1 | none | none | $2.62 | 1813 (5) | 21.6 | +0.64 | -29.7 | -29.1 | 40.8 | 5 | 0 | 64 | 84 / 89 |
| ETH+SOL+XRP | 0.98 | none | 90 | 3 | $2.41 | 1850 (5) | 17.3 | +0.72 | -29.7 | -28.5 | 44.7 | 5 | 0 | 69 | 64 / 89 |
| ETH+SOL+XRP | 0.98 | N2 gap 5 f 0.5 | 90 | 3 | $2.71 | 1850 (5) | 19.9 | +0.71 | -29.7 | -28.9 | 41.9 | 5 | 0 | 69 | 73 / 89 |
| ETH+SOL+XRP | 0.98 | N3 gap 5 f 0.5 | 90 | 3 | $2.86 | 1850 (5) | 20.7 | +0.72 | -29.7 | -28.9 | 40.5 | 5 | 0 | 69 | 84 / 89 |
| ETH+SOL+XRP | 0.98 | N3 gap 5 f 1 | 90 | 3 | $3.06 | 1850 (5) | 21.6 | +0.73 | -29.7 | -28.9 | 38.3 | 5 | 0 | 69 | 85 / 89 |
| all 6 | 0.985 | none | 90 | 3 | $2.81 | 3111 (11) | 15.0 | +0.58 | -29.7 | -28.9 | 48.4 | 9 | 104 | 285 | 72 / 89 |
| all 6 | 0.985 | none | 60 | 3 | $2.72 | 2995 (9) | 14.9 | +0.58 | -29.7 | -28.9 | 48.9 | 8 | 257 | 248 | 59 / 60 |
| all 6 | 0.985 | none | 120 | 4 | $2.92 | 3196 (11) | 15.0 | +0.59 | -29.7 | -28.9 | 48.4 | 9 | 19 | 285 | 87 / 104 |
| all 6 | 0.985 | none | 150 | 6 | $2.95 | 3215 (11) | 15.0 | +0.59 | -29.7 | -28.9 | 48.4 | 9 | 0 | 285 | 89 / 119 |
| all 6 | 0.985 | none | 180 | 6 | $2.95 | 3215 (11) | 15.0 | +0.59 | -29.7 | -28.9 | 48.4 | 9 | 0 | 285 | 89 / 119 |
| all 6 | 0.985 | none | none | none | $2.95 | 3215 (11) | 15.0 | +0.59 | -29.7 | -28.9 | 48.4 | 9 | 0 | 285 | 89 / 119 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | 90 | 3 | $3.42 | 3111 (11) | 17.0 | +0.62 | -29.7 | -28.8 | 45.6 | 9 | 104 | 285 | 80 / 89 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | 60 | 3 | $3.26 | 2969 (9) | 16.9 | +0.62 | -29.7 | -28.8 | 46.1 | 8 | 294 | 248 | 59 / 60 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | 120 | 4 | $3.54 | 3196 (11) | 17.0 | +0.63 | -29.7 | -28.8 | 45.6 | 9 | 19 | 285 | 94 / 114 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | 150 | 6 | $3.58 | 3215 (11) | 17.0 | +0.63 | -29.7 | -28.8 | 45.6 | 9 | 0 | 285 | 97 / 134 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | 180 | 6 | $3.58 | 3215 (11) | 17.0 | +0.63 | -29.7 | -28.8 | 45.6 | 9 | 0 | 285 | 97 / 134 |
| all 6 | 0.985 | N2 gap 5 f 0.5 | none | none | $3.58 | 3215 (11) | 17.0 | +0.63 | -29.7 | -28.8 | 45.6 | 9 | 0 | 285 | 97 / 134 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | 90 | 3 | $3.56 | 3111 (11) | 17.5 | +0.63 | -29.7 | -28.8 | 45.0 | 9 | 104 | 285 | 84 / 89 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | 60 | 3 | $3.38 | 2963 (9) | 17.4 | +0.63 | -29.7 | -28.8 | 45.1 | 8 | 302 | 248 | 59 / 60 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | 120 | 4 | $3.69 | 3196 (11) | 17.5 | +0.64 | -29.7 | -28.8 | 45.0 | 9 | 19 | 285 | 97 / 118 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | 150 | 6 | $3.73 | 3215 (11) | 17.5 | +0.64 | -29.7 | -28.8 | 45.0 | 9 | 0 | 285 | 100 / 134 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | 180 | 6 | $3.73 | 3215 (11) | 17.5 | +0.64 | -29.7 | -28.8 | 45.0 | 9 | 0 | 285 | 100 / 134 |
| all 6 | 0.985 | N3 gap 5 f 0.5 | none | none | $3.73 | 3215 (11) | 17.5 | +0.64 | -29.7 | -28.8 | 45.0 | 9 | 0 | 285 | 100 / 134 |
| all 6 | 0.985 | N3 gap 5 f 1 | 90 | 3 | $3.81 | 3111 (11) | 18.4 | +0.64 | -29.7 | -28.8 | 44.9 | 9 | 104 | 285 | 87 / 89 |
| all 6 | 0.985 | N3 gap 5 f 1 | 60 | 3 | $3.60 | 2956 (9) | 18.3 | +0.64 | -29.7 | -28.8 | 44.9 | 8 | 310 | 248 | 59 / 60 |
| all 6 | 0.985 | N3 gap 5 f 1 | 120 | 4 | $3.95 | 3196 (11) | 18.3 | +0.65 | -29.7 | -28.8 | 44.9 | 9 | 19 | 285 | 100 / 118 |
| all 6 | 0.985 | N3 gap 5 f 1 | 150 | 6 | $3.99 | 3214 (11) | 18.4 | +0.65 | -29.7 | -28.8 | 44.9 | 9 | 1 | 285 | 105 / 144 |
| all 6 | 0.985 | N3 gap 5 f 1 | 180 | 6 | $3.99 | 3215 (11) | 18.4 | +0.65 | -29.7 | -28.8 | 44.9 | 9 | 0 | 285 | 105 / 150 |
| all 6 | 0.985 | N3 gap 5 f 1 | none | none | $3.99 | 3215 (11) | 18.4 | +0.65 | -29.7 | -28.8 | 44.9 | 9 | 0 | 285 | 105 / 150 |
| all 6 | 0.98 | none | 90 | 3 | $2.94 | 3123 (13) | 14.6 | +0.62 | -29.7 | -29.0 | 47.8 | 11 | 111 | 351 | 69 / 89 |
| all 6 | 0.98 | none | 180 | 6 | $3.09 | 3234 (13) | 14.5 | +0.63 | -29.7 | -29.0 | 47.8 | 11 | 0 | 351 | 88 / 121 |
| all 6 | 0.98 | N2 gap 5 f 0.5 | 90 | 3 | $3.42 | 3123 (13) | 16.8 | +0.63 | -29.7 | -29.0 | 48.8 | 11 | 111 | 351 | 77 / 89 |
| all 6 | 0.98 | N2 gap 5 f 0.5 | 180 | 6 | $3.61 | 3234 (13) | 16.8 | +0.64 | -29.7 | -29.0 | 48.8 | 11 | 0 | 351 | 95 / 136 |
| all 6 | 0.98 | N3 gap 5 f 0.5 | 90 | 3 | $3.61 | 3123 (13) | 17.4 | +0.64 | -29.7 | -29.0 | 48.7 | 11 | 111 | 351 | 79 / 89 |
| all 6 | 0.98 | N3 gap 5 f 0.5 | 180 | 6 | $3.82 | 3234 (13) | 17.4 | +0.65 | -29.7 | -29.0 | 48.7 | 11 | 0 | 351 | 102 / 136 |
| all 6 | 0.98 | N3 gap 5 f 1 | 90 | 3 | $3.94 | 3123 (13) | 18.4 | +0.66 | -29.7 | -29.0 | 48.6 | 11 | 111 | 351 | 87 / 89 |
| all 6 | 0.98 | N3 gap 5 f 1 | 180 | 6 | $4.16 | 3234 (13) | 18.4 | +0.67 | -29.7 | -29.0 | 48.6 | 11 | 0 | 351 | 108 / 150 |

### 8c. No day stop (for comparison), 0.985, caps as live

| assets | top-ups | max_open_usd / entries | $/day | entries (lost) | worst day | max DD |
|---|---|---|---|---|---|---|
| ETH+SOL+XRP | none | 90 / 3 | $1.88 | 1877 (6) | -37.4 | 45.2 |
| ETH+SOL+XRP | N3 gap 5 f 0.5 | 90 / 3 | $2.43 | 1877 (6) | -39.3 | 47.6 |
| all 6 | none | 180 / 6 | $3.25 | 3500 (12) | -34.8 | 44.9 |
| all 6 | N3 gap 5 f 0.5 | 180 / 6 | $4.08 | 3500 (12) | -36.3 | 47.3 |

### 8d. Bigger window targets (first FAK and top-ups up to TARGET shares), 0.985, N 3 gap 5 f 0.5, day stop, no open-risk cap

| assets | target | $/day | mean shares | c/share | share of shares in lost windows | worst slot | worst day | max DD |
|---|---|---|---|---|---|---|---|---|
| ETH+SOL+XRP | 30 | $2.46 | 20.7 | +0.63 | 0.34 % | -29.7 | -29.1 | 42.7 |
| ETH+SOL+XRP | 45 | $3.07 | 27.1 | +0.60 | 0.36 % | -44.6 | -43.7 | 61.6 |
| ETH+SOL+XRP | 60 | $3.55 | 31.9 | +0.59 | 0.37 % | -59.4 | -58.4 | 74.0 |
| all 6 | 30 | $3.73 | 17.5 | +0.64 | 0.33 % | -29.7 | -28.8 | 45.0 |
| all 6 | 45 | $4.59 | 21.8 | +0.63 | 0.33 % | -44.6 | -43.4 | 63.4 |
| all 6 | 60 | $5.19 | 24.9 | +0.62 | 0.34 % | -59.4 | -58.1 | 75.8 |

### 8e. Month by month for the recommended alts-only configs (day stop, caps)

| config | Sep | Oct | Nov | Dec 1-5 | 96 days |
|---|---|---|---|---|---|
| ETH+SOL+XRP, first entry only, 90 / 3 | $3.10 | $0.57 | $2.25 | $1.01 | $1.91 |
| ETH+SOL+XRP, N 3 gap 5, f 0.5, 90 / 3 | $3.85 | $1.15 | $2.60 | $1.36 | $2.46 |
| ETH+SOL+XRP, N 3 gap 5, f 1, 90 / 3 | $4.02 | $1.37 | $2.68 | $1.49 | $2.62 |
| all 6, first entry only, 180 / 6 | $4.50 | $1.31 | $3.22 | $2.20 | $2.95 |
| all 6, N 3 gap 5, f 0.5, 180 / 6 | $5.81 | $1.95 | $3.66 | $2.66 | $3.73 |
| all 6, N 3 gap 5, f 0.5, 120 / 4 | $5.75 | $1.92 | $3.66 | $2.50 | $3.69 |
| all 6, N 3 gap 5, f 1, 180 / 6 | $6.27 | $2.18 | $3.77 | $2.84 | $3.99 |

## 9. Robustness checks

### 9a. Top-up gain by period (mean shares a window: first entry -> N 3 gap 5 f 0.5 / f 1)

| group | Sep | Oct | Nov | Dec 1-5 | live period 24 Nov - 5 Dec |
|---|---|---|---|---|---|
| ETH+SOL+XRP | 19.5 -> 22.9 / 23.6 (n 728) | 16.5 -> 19.2 / 20.3 (n 718) | 17.4 -> 20.2 / 20.8 (n 398) | 15.6 -> 21.1 / 23.1 (n 33) | 16.7 -> 21.2 / 22.1 (n 97) |
| DOGE+BNB+HYPE | 11.9 -> 14.3 / 15.4 (n 889) | 9.8 -> 11.1 / 11.8 (n 516) | 16.7 -> 18.4 / 18.8 (n 179) | 16.1 -> 17.3 / 18.0 (n 39) | 16.4 -> 17.6 / 18.1 (n 74) |
| all 6 | 15.3 -> 18.2 / 19.1 (n 1617) | 13.7 -> 15.8 / 16.7 (n 1234) | 17.2 -> 19.6 / 20.2 (n 577) | 15.9 -> 19.1 / 20.3 (n 72) | 16.6 -> 19.6 / 20.4 (n 171) |

### 9b. Marginal shares: what the top-up shares alone earned

| group | variant | top-up shares | in lost windows | windows topped up (lost) | c/share of top-up shares | c/share of first-entry shares |
|---|---|---|---|---|---|---|
| ETH+SOL+XRP | N 3 gap 5 f 0.5 | 5715 | 3 | 511 (1) | +0.92 | +0.54 |
| ETH+SOL+XRP | N 3 gap 5 f 1 | 7338 | 5 | 511 (1) | +0.89 | +0.54 |
| ETH+SOL+XRP | unlimited f 1 | 7996 | 5 | 534 (1) | +0.90 | +0.54 |
| DOGE+BNB+HYPE | N 3 gap 5 f 0.5 | 3110 | 2 | 430 (1) | +0.88 | +0.68 |
| DOGE+BNB+HYPE | N 3 gap 5 f 1 | 4620 | 5 | 430 (1) | +0.85 | +0.68 |
| DOGE+BNB+HYPE | unlimited f 1 | 4900 | 5 | 437 (1) | +0.86 | +0.68 |
| all 6 | N 3 gap 5 f 0.5 | 8825 | 5 | 941 (2) | +0.90 | +0.59 |
| all 6 | N 3 gap 5 f 1 | 11958 | 10 | 941 (2) | +0.88 | +0.59 |
| all 6 | unlimited f 1 | 12895 | 10 | 971 (2) | +0.89 | +0.59 |
| BTC (robustness) | N 3 gap 5 f 0.5 | 4786 | 63 | 313 (4) | -0.33 | -0.19 |
| BTC (robustness) | N 3 gap 5 f 1 | 4978 | 63 | 313 (4) | -0.28 | -0.19 |
| BTC (robustness) | unlimited f 1 | 5639 | 65 | 350 (5) | -0.16 | -0.19 |

### 9c. Adverse selection with more losses: is a later qualifying volume (pool > 0) more frequent / bigger in losing windows?

pool = qualifying public volume after the first entry not counted by its depth (uncapped). Fisher exact (two-sided) on pool > 0; Mann-Whitney (two-sided) on pool size.

| sample | windows won / lost | pool > 0: won / lost | Fisher p | pool mean won / lost | MW p | first depth median won / lost | MW p (depth) |
|---|---|---|---|---|---|---|---|
| z 3.25 ETH+SOL+XRP | 1871 / 6 | 44% / 67% | 0.41 | 39 / 32 | 0.58 | 18 / 44 | 0.11 |
| z 3.25 DOGE+BNB+HYPE | 1617 / 6 | 31% / 17% | 0.67 | 9 / 1 | 0.39 | 7 / 8 | 0.46 |
| z 3.25 all 6 | 3488 / 12 | 38% / 42% | 0.77 | 25 / 16 | 0.92 | 10 / 16 | 0.58 |
| z 3.25 BTC | 2221 / 27 | 77% / 74% | 0.65 | 714 / 296 | 0.04 | 144 / 103 | 0.41 |
| z 3.25 all 7 | 5709 / 39 | 53% / 64% | 0.20 | 293 / 210 | 0.25 | 27 / 51 | 0.02 |
| z 3.0 ETH+SOL+XRP | 2970 / 19 | 44% / 32% | 0.36 | 38 / 15 | 0.21 | 19 / 33 | 0.19 |
| z 3.0 DOGE+BNB+HYPE | 2255 / 11 | 32% / 18% | 0.52 | 9 / 3 | 0.35 | 8 / 6 | 0.21 |
| z 3.0 all 6 | 5225 / 30 | 39% / 27% | 0.26 | 25 / 10 | 0.16 | 11 / 13 | 0.63 |
| z 3.0 BTC | 2674 / 38 | 78% / 66% | 0.11 | 724 / 302 | 0.00 | 153 / 114 | 0.98 |
| z 3.0 all 7 | 7899 / 68 | 52% / 49% | 0.63 | 262 / 173 | 0.64 | 25 / 47 | 0.02 |

### 9d. What the 0.98 floor adds (first entries)

| coin | entries 0.985 / 0.98 | new windows (lost) | same window, earlier + cheaper first entry (lost) | first entries priced < 0.985: n (lost) |
|---|---|---|---|---|
| eth | 1064 / 1091 | 27 (0) | 116 (2) | 158 (2) |
| sol | 269 / 274 | 5 (0) | 6 (0) | 12 (0) |
| xrp | 544 / 554 | 10 (0) | 24 (0) | 37 (0) |
| doge | 337 / 342 | 5 (0) | 31 (0) | 39 (0) |
| bnb | 1044 / 1072 | 28 (2) | 62 (0) | 95 (2) |
| hype | 242 / 252 | 10 (0) | 4 (0) | 14 (0) |

### 9e. Adverse selection stratified by coin (mean within-coin percentile of the LOST windows; 0.50 = none)

| sample | lost | first-entry depth: pct, perm p | later pool: pct, perm p | capped first entry min(30, depth): pct, perm p |
|---|---|---|---|---|
| z 3.25 ETH+SOL+XRP | 6 | 0.67, p 0.16 | 0.52, p 0.88 | 0.65, p 0.20 |
| z 3.25 DOGE+BNB+HYPE | 6 | 0.44, p 0.63 | 0.43, p 0.46 | 0.44, p 0.63 |
| z 3.25 all 6 | 12 | 0.55, p 0.51 | 0.47, p 0.72 | 0.54, p 0.58 |
| z 3.25 BTC | 27 | 0.45, p 0.41 | 0.39, p 0.04 | 0.48, p 0.57 |
| z 3.25 all 7 | 39 | 0.49, p 0.75 | 0.41, p 0.05 | 0.50, p 1.00 |
| z 3.0 ETH+SOL+XRP | 19 | 0.57, p 0.26 | 0.40, p 0.10 | 0.56, p 0.32 |
| z 3.0 DOGE+BNB+HYPE | 11 | 0.40, p 0.26 | 0.43, p 0.32 | 0.40, p 0.24 |
| z 3.0 all 6 | 30 | 0.51, p 0.84 | 0.41, p 0.05 | 0.50, p 0.94 |
| z 3.0 BTC | 38 | 0.50, p 0.98 | 0.36, p 0.00 | 0.49, p 0.86 |
| z 3.0 all 7 | 68 | 0.50, p 0.91 | 0.38, p 0.00 | 0.50, p 0.96 |

## 10. Reproduction and first-fill calibration (tools/check_calib.py)

```
rows 1325634
eth+sol+xrp entries 1877 lost 6
alts entries 1623 lost 6
btc entries 2248 lost 27
depth recomputed != stored: 7 of 5748

first-entry shares min(30, depth0): mean / median depth0, all period and live period 24 Nov - 5 Dec
bnb: n 1044 mean min30 10.6, median depth 6; live period n 37 mean min30 18.3; Nov 24+ only z>=3.25
btc: n 2248 mean min30 27.1, median depth 144; live period n 109 mean min30 25.1; Nov 24+ only z>=3.25
doge: n 337 mean min30 14.7, median depth 10; live period n 10 mean min30 14.9; Nov 24+ only z>=3.25
eth: n 1064 mean min30 19.7, median depth 25; live period n 57 mean min30 17.6; Nov 24+ only z>=3.25
hype: n 242 mean min30 13.3, median depth 10; live period n 27 mean min30 14.5; Nov 24+ only z>=3.25
sol: n 269 mean min30 14.5, median depth 10; live period n 18 mean min30 17.2; Nov 24+ only z>=3.25
xrp: n 544 mean min30 15.8, median depth 12; live period n 22 mean min30 13.6; Nov 24+ only z>=3.25
```
