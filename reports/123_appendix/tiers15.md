# «Ступени 15м» (pmbot-lock-15-live): 96-day replay with Polymarket's own strikes, 1 Sep - 5 Dec 2026

Method: `tools/replay.py` (the live tiers rule on Binance 1 s data, entry = the first public purchase the rule allows, LAG L = the
rule reads the Binance second ts - L of the tape time ts; LAG 4 = realistic). New: `PTB=data/ptb_15m.parquet` puts the strike on
Chainlink's scale (the window's published priceToBeat, converted to Binance units by the Chainlink/Binance basis of the 5m window that
starts 5 min before the end; the live bot uses the published strike since 4 Dec, `strike_published = true`). Outcomes: the tape's
outcomes were already Polymarket's resolutions (they agree with finalPrice >= priceToBeat in 99.96 % of 36,828 windows; the rest have
no finalPrice), so only the strike changed. Verdict: PROVEN = CP-95 upper loss rate < b/e AND day-clustered t >= 2 AND both halves
(1 Sep-18 Oct / 19 Oct-5 Dec) positive; NO = c/share <= 0. Fee 0.05 p (1 - p). Full tables: `out/study1.md`, `out/study1b.md`
(scripts `tools/study1.py`, `tools/study1b.py`, `tools/replay_variant.py`).

## 1. Main table with Chainlink strikes: the verdict changes from UNCLEAR to PROVEN

| LAG 4 (realistic) | Binance strike (old) | Chainlink strike (PTB, new) |
|---|---|---|
| all coins, 1 per window | 1852, 5.02 % [4.07-6.12] vs b/e 5.84 %, +0.82 c, t 1.52 UNCLEAR | 1733, 4.27 % [3.37-5.33] vs 5.81 %, **+1.54 c, t 3.23, PROVEN** (halves +1.78 / +1.12; Sep-Dec +1.8 / +1.4 / +1.2 / +2.5) |
| all coins, 1 per slot (live) | 1591, +0.80 c, t 1.50 UNCLEAR | 1493, 4.22 % [3.26-5.37] vs 5.85 %, **+1.63 c, t 3.22, PROVEN** |
| BTC | +0.76, t 0.86 UNCLEAR | **+1.72, t 2.65 PROVEN** (3.63 % [2.48-5.12] vs 5.36 %) |
| ETH | +1.11 UNCLEAR | +1.50, t 1.30 UNCLEAR (halves +0.01 / +3.67) |
| SOL | +1.99 UNCLEAR | +2.94, t 2.44 UNCLEAR (CP upper 6.62 vs b/e 6.49; halves +2.98 / +2.89) |
| XRP | -0.54 NO | **-0.44 NO** (6.80 % vs 6.36 %; halves +2.84 / -5.97; Nov -7.9 c) |
| low tiers T93+T95 (limit <= .93) | +2.03, t 1.85 UNCLEAR | **+3.97, t 4.44 PROVEN** (621; halves +4.92 / +3.05; every month +: +4.8 / +4.6 / +3.1 / +1.0) |
| top tiers T97+T99 (limit >= .95) | +0.13 UNCLEAR | +0.19, t 0.34 UNCLEAR (1112; halves +0.58 / **-0.85**; Nov -1.4) |
| no XRP, 1 per slot | +1.11, t 1.91 UNCLEAR | **+2.01, t 4.07 PROVEN** (1316, 13.7/day; 3.72 % [2.77-4.89] vs 5.73 %; halves +1.66 / +2.61; every month +) |

LAG 2 (reference): all coins +2.40 -> +3.00 c (t 8.2), PROVEN either way; with PTB every coin except XRP (+1.97, half 2 -2.89,
UNCLEAR) and every tier is PROVEN. Why the strike matters: with the Binance strike 31 of the 93 LAG-4 losses were windows where
Binance's closing TWAP was on our side but Chainlink settled the other way (basis noise the live bot does not have).

## 2. Which LAG matches live: LAG 3-4. Live's +4.5 c is the bottom-tier edge plus ~1 SE of luck, not speed

| live period 11 Nov 22:45 - 5 Dec (24.1 d) | entries/day | lost | c/share | c/share at live's tier mix |
|---|---|---|---|---|
| **live** (188 entries, mean price 0.907) | **7.8** | **4.26 %** | **+4.66** (SE ~1.5) | - |
| replay PTB LAG 4, 1 per slot | 10.4 | 4.80 % | +2.64 | +3.16 |
| replay PTB LAG 3 | 11.6 | 5.00 % | +2.53 | +2.99 |
| replay PTB LAG 2 | 14.1 | 3.25 % | +4.14 | +4.71 |
| replay PTB LAG 1 | 16.7 | 2.24 % | +5.13 | +5.66 |

- Timing: live fills reach the tape a median 1.75 s after the bot's decision (`out/live_fill_in_tape.csv`) and the bot reads
  Chainlink ~1.4 s late, so its information is ~3-4 s older than the tape time: structurally LAG 3-4.
- Entries per day (7.8, below even LAG 4's 10.4: FAK misses) and the loss rate (4.26 % vs 4.8 % at LAG 4, 3.25 % at LAG 2) say
  LAG 3-4. Only c/share sits nearer LAG 2, and it is 1 SE from LAG 4.
- Live bought mostly bottom tiers: T99 / T97 / T95 / T93 = 14 / 18 / 47 / 109 (T93 alone +6.2 c on 109). The 96-day LAG 4 replay
  at this tier mix expects **+3.1 c/share**; live's +4.66 is +1.5 c above it (about 1 SE), and its 8 losses match the expected
  ~9.4. Since 26 Nov (10 shares): 55 entries in the export, 3 lost, +2.6 c/share counting every entry equally
  (the money-weighted figure is lower, ~+1.4 c, because the losses were 10-share entries). Both are within that expectation.
- Plain answer: not skill in speed. Most of the +4.5 c is real (the bottom tiers earn ~+4 c at LAG 4), and the rest is ordinary
  luck. Plan on **~+2 c/share for the whole lane** (LAG 4, no XRP) and ~+3 c if live keeps buying mostly the bottom tiers.

## 3. Decisions

**(a) 20 shares instead of 10: justified, together with dropping XRP.** The lane is PROVEN at LAG 4 with real strikes (no XRP, 1 per
slot: +2.01 c, t 4.07, CP upper 4.89 % < b/e 5.73 %, both halves and every month positive). Kelly at the CP upper loss rate on $353:
f 0.146 = 55 shares (4 coins: 31), so 20 is well inside. Depth at the entry price: public purchases <= the tier limit within 5 s
reach 20 shares for 90 % of BTC entries, 62 % ETH, 42 % SOL (mean fill of a 20-share order 17.3 without XRP); live best ask at
entry >= 20 shares: BTC 89 %, ETH 91 %, SOL 54 %. Replay money (96 d, LAG 4, depth-capped VWAP, no XRP, 1 per slot):

| size | $/day | with daily stop | worst day |
|---|---|---|---|
| 10 shares | +2.60 | +2.13 (stop $9) | -14.1 |
| 20 shares | +4.73 | +4.08 (stop $19) | -27.1 |

Honest live expectation: the live bot takes ~75 % of the replay's entries, and Nov-Dec have fewer chances than Sep-Oct (10.4 vs 15.6
a day), so about half the replay: **10 shares ~$1.2-1.8/day, 20 shares ~$2.3-3.4/day** (about 6-7 entries/day without XRP, ~+2-3 c a
share). Risk: a loss costs ~$18.3-19.6 instead of ~$9. About 1 day in 4-5 has a loss, and that day ends about -$12. Keep the
pre-registered check from reports/122 (after 100 windows at 20 shares, real money < +1 c/share -> back to 10). With ~2 c of noise
over 100 windows, it will roll back in ~30 % of cases even if the edge is real; that is acceptable.

**(b) Coins: keep BTC, ETH, SOL; drop XRP.** BTC PROVEN (+1.72 c, deepest book). ETH (+1.50) and SOL (+2.94) are UNCLEAR alone at
LAG 4 but positive in both halves, PROVEN at LAG 2, and positive live (ETH +3.5 c on 43, SOL +7.8 c on 24). XRP is NO at LAG 4 with
both strikes (-0.44 c; half 2 -6.0 c; its top tiers -2.6 c) and lost live (30 entries, 3 lost, -1.3 c). Without XRP the lane goes
from +1.63 to +2.01 c/share, $/day (10 sh) from +2.46 to +2.60, and the worst day from -18.6 to -14.1.
15m DOGE/BNB/HYPE (Chainlink strikes from their own published levels, `data/ptb_15alt.parquet`; sigma scale unknown, so it was run
raw and x 0.78), LAG 4:
- DOGE: NO (-2.9 c raw; +1.9 c with the 0.78 scale but half 2 -0.8). Do not add.
- BNB: +3.4 c raw (t 2.76, CP upper 6.22 vs b/e 5.56, UNCLEAR); +3.5 c with the 0.78 scale (t 4.70, PROVEN). Positive in both
  halves at both settings and at LAG 2. It qualifies statistically, but the depth is median 10 / p25 5 shares (mean fill of a
  10-share order 7.5), so it is worth ~$0.3-0.6/day. Do not put it in the live unit: with max_open_entries 1 it would take slots
  from deeper coins. Only as a separate small unit, after the alt paper twin confirms the sigma scale.
- HYPE: +2.8-3.1 c, UNCLEAR at both settings. Paper only.

**(c) Tiers: no change.** The bottom tiers are robust (PROVEN; both halves; every month positive). The top tiers (limit >= .95) have
no proven edge at LAG 4 (+0.19 c, half 2 -0.85 c, Nov -1.4 c) but are not proven harmful. Removing them would cost ~$0.2/day.
Config cannot express "no entry above p .97": the tier list maps every higher p to the highest listed limit. The only expressible
shrink, `tiers = [[0.95, 0.93], [0.93, 0.91]]`, is worse. It was replayed: no XRP, LAG 4, +2.67 c on 8.1 entries/day = +$2.00/day
at 10 sh vs +$2.60 with the live tiers, and the worst day at 20 sh is -32.5 vs -27.1. Entries at p >= .97 bought at <= .93 lose
7.4 % (+0.5 c): when the book sells that cheap, it knows something.

**Recommended config (config/lock15_live.toml), only on the owner's word «ступени 20»:**
```
[lock]
assets = ["btc", "eth", "sol"]     # drop "xrp"
big_shares = 20                    # was 10; big_shares_p 0.93 and big_calm_s 3.0 unchanged (5 shares within 3 s of a guard block)
[risk]
max_usd_per_entry = 20.0           # must fit big_shares x a_max = 19.6
max_open_usd = 20.0
daily_loss_limit = 18.0            # below the smallest 20-share loss (20 x 0.90 + fee = 18.1): one loss on a day without wins stops it, as now
```
Tiers, theta, guards, shares = 5: unchanged. If the owner wants only one change, drop XRP first: it is free money (+$0.14/day at
10 sh) and less risk.

## 4. 1h tiers (paper pmbot-lock-1h-tier)
18 days of history (the 1h markets exist since 18 Nov): LAG 4 41 entries, 0 lost, b/e 5.24 %, CP upper 8.6 %. The earliest
possible PROVEN needs **69 entries with no loss (~28 more, ~12 more days at 2.3/day)**. With 1 loss it needs ~107 (~4 more weeks),
with 2 losses ~140 (~6 weeks). History cannot speed this up. Judge it around 20 Dec if it still has 0 losses, otherwise mid-January.
