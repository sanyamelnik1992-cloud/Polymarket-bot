# Report 125 — what else earns: missed orders, BTC's bad price, top-ups (8 Dec 2026)

Owner, 8 Dec (after the limits went to the maximum in reports/124): "анализируй ещё что мы можем улучшить ... я тебе доверяю, сделай
так, чтобы мы заработали много". Read-only work on the server journals (Ступени live 11 Nov - 8 Dec, early live 19 Nov - 8 Dec), the public outcomes of the missed windows
(Gamma) and the 96-day public tape of reports/122 (`research-2026-12-06/hist`, Binance z at LAG 4). Code on branch
`claude/improve-125`, NOT in main: the live part goes out only on the owner's «заливай».

## 0. Summary

| # | finding | change (branch) | money |
|---|---|---|---|
| 1 | Ступени 15m: 99 windows (11 Nov - 8 Dec) were signalled and never bought: the order came ~0.27 s after the ask was taken. They were NOT the bad windows: 4 lost of 99 (4.0 %) = the bought ones (8 of 195, 4.1 %); +3.5 c a share at the ask seen | a missed order tries again after 0.3 s, not 1 s (`retry_ms` 300, live + twins; same for the early sniper: 49 never-bought windows, 0 lost) | the missed windows are worth ~$3 a day at 40 shares (3.7 a day x ~25 shares x 3.5 c); how much a faster retry wins back is unknown (today 26 of 125 missed windows filled on a later try) |
| 2 | Early sniper BTC: the losing price is exactly 0.990 (2166 entries, 1.15 % lost vs 0.95 % break-even); at 0.991-0.995 BTC lost 2 of 832 (0.24 % vs 0.64 %, +0.40 c a share) | BTC buys only at 0.991-0.995 (`lock.asset_band`), the cap goes out with 3 decimals when the market's tick is 0.001 | 96 days: BTC -$1.18 -> +$0.78 a day; Nov-Dec: +$2.50 (3 losses of -$30) -> +$1.41 (0 losses) |
| 3 | Top-ups (7 Dec study): the window's later in-band volume is not adverse; 2nd entries lost 2 of 941 | up to 3 entries a window, 5 s apart, each asks only what is missing to the coin's full size (50, BTC 30) | +12-25 % shares, ~+$0.3-0.7 a day |
| 4 | Ask floor 0.98 (7 Dec study): 57 more windows on ETH/SOL/XRP, 0 lost | `ask_lo` 0.985 -> 0.98 (BTC has its own band) | ETH/SOL/XRP at 50 shares: $2.34 -> $2.79 a day (96 days), $2.76 -> $3.17 (Nov-Dec) |

Early sniper as a whole (first entries; top-ups on top): now ~$1.2 a day over 96 days / ~$5.3 over Nov 1 - Dec 5; with 2-4 ~$4.1 /
~$5.2 a day. The change makes the lane steady (it removes the Sep-Oct BTC drain and three -$30 losses of Nov-Dec), it does not make a
good week bigger. Rejected (section 4): a higher cap for ETH/SOL/XRP, "BTC at 0.99 after a print above".

## 1. Real money now

Since 24 Nov (settles.csv): early sniper 272 entries / 0 lost / +$24.72, Ступени 15m 76 / 3 / +$14.00, Sniper 5m (L99) 48 / 0 /
+$10.96; maker -$37.11 (closed). ~$3.6 a day at the old sizes (early 5 -> 30, Ступени 10). Since 8 Dec 12:20 UTC (reports/124)
the sizes are 50 (BTC 30) and 40 (XRP 10): first fills ETH 50 / SOL 10 / BTC 30.

## 2. Missed orders (live journals: Ступени 11 Nov - 8 Dec, early 19 Nov - 8 Dec; outcomes of every missed window from Gamma)

| unit | windows bought at the 1st try | missed, bought later | missed, never bought | never bought: lost | at the ask seen | bought windows: lost |
|---|---|---|---|---|---|---|
| Ступени 15m | 169 | 26 (2 lost) | 99 | 4 (4.0 %) | +3.46 c a share | 8 of 195 (4.1 %) |
| early 15m | 269 | 26 (0 lost) | 49 | 0 | +0.97 c | 2 of 295 (both BTC, 19-20 Nov) |

- Order time: median 266 ms on a miss, 284 ms on a fill (p90 711 / 470); the ask seen had a median of 30 shares; asks at the miss:
  0.91 (38), 0.90 (23), 0.93 (18), 0.95 (16). After a miss the next state ~1 s later is mostly `no_ask` (38) or `ask_too_high` (34):
  the level was swept. BTC has 44 of the 99.
- An earlier count on the 21 windows another unit had settled said "12 of 21 would have lost": that subset was biased (windows the
  twins entered on the other side); with all 99 outcomes the misses are ordinary windows.
- Faster than 1 s: today the first retry comes ~1.2 s after a miss; 26 windows were won back at 1.2-22 s, fill price within +-4 c
  of the first ask. A 0.3 s retry is a new decision under the same rule (all guards again), a clean miss creates no order
  (`fak_not_filled`), a pending / unclear answer still blocks the window. No adverse selection was found on misses or on retries.

## 3. BTC on the early rule (96 days, z 3.25 at LAG 4, x 115-300 s before the end; first trade of a window in the band)

| BTC price band | entries | /day | lost | loss % [CP 95] | b/e % | c/share | t | halves | depth med |
|---|---|---|---|---|---|---|---|---|---|
| 0.980-0.984 | 1422 | 14.8 | 20 | 1.41 [0.86-2.16] | 1.86 | +0.46 | +1.4 | +0.08 / +1.08 | 81 |
| 0.985-0.987 | 515 | 5.4 | 5 | 0.97 [0.32-2.25] | 1.33 | +0.36 | +0.8 | -0.43 / +0.98 | 61 |
| 0.988-0.989 | 637 | 6.6 | 3 | 0.47 [0.10-1.37] | 1.08 | +0.61 | +2.3 | +0.19 / +1.09 | 64 |
| **0.990** | 2166 | 22.6 | 25 | **1.15** [0.75-1.70] | 0.95 | **-0.20** | -0.7 | -0.66 / +0.49 | 169 |
| 0.991-0.993 | 530 | 5.5 | 2 | 0.38 [0.05-1.36] | 0.75 | +0.38 | +1.4 | -0.23 / +0.75 | 28 |
| 0.994-0.995 | 553 | 5.8 | 0 | 0.00 [0.00-0.66] | 0.51 | +0.51 | n/a | +0.51 / +0.51 | 25 |
| **0.991-0.995** | 832 | 8.7 | 2 | **0.24** [0.03-0.87] | 0.64 | **+0.40** | +2.4 | +0.05 / +0.64 | 28 |
| 0.985-0.99 (live now) | 2248 | 23.4 | 27 | 1.20 [0.79-1.74] | 1.00 | -0.20 | -0.7 | -0.69 / +0.56 | 144 |

By month (0.991-0.995): Sep 151 / 1 lost / -0.06 c, Oct 346 / 1 / +0.36, Nov 290 / 0 / +0.63, Dec 45 / 0 / +0.65; by time before the end
115-180 s +0.28, 181-240 s +0.63, 241-300 s +0.30. Windows that traded at 0.985-0.99 but never above: 1642 / 25 lost (1.52 %, -0.54 c);
windows that also traded at 0.991-0.995: 606 / 2 lost. Reading: 0.990 is where the deep BTC sellers stand; a BTC book that does not
go above 0.99 is the market saying "not sure". Not PROVEN at 95 % (the band was chosen on this sample, first half +0.05 c); it
replaces a band that is NO on the same 96 days. ETH / SOL / XRP do not show it (0.991-0.995: 3 lost of 392, -0.15 c): their band stays.

Money (first entries, depth within 5 s capped at the size, 30 shares):

| BTC | period | entries / day | shares | c/share | $/day | lost |
|---|---|---|---|---|---|---|
| 0.985-0.99 (now) | 96 days | 23.4 | 27.1 | -0.19 | -1.18 | 27 |
| 0.985-0.99 (now) | Nov 1 - Dec 5 | 15.7 | 27.8 | +0.57 | +2.50 | 3 |
| 0.991-0.995 (new) | 96 days | 8.7 | 20.2 | +0.44 | +0.78 | 2 |
| 0.991-0.995 (new) | Nov 1 - Dec 5 | 9.6 | 22.9 | +0.64 | +1.41 | 0 |

Execution: `_execute` used to put every cap on the 0.01 grid (0.995 -> 0.99). With `asset_band` the cap goes out as 0.995 only when the
market's tick is 0.001 (`fine_tick_ok`: the window saw `tick_size_change` to 0.001, or the best ask itself has a third decimal, and
the ask is above 0.96); otherwise on the 0.01 grid, i.e. a miss, never a refused order. The exchange client (polymarket_client
0.16.0, same version on the server) re-reads the market and retries the build when its cached tick refuses a price.

## 4. Rejected today (same data)

- Cap 0.995 for ETH+SOL+XRP: 0.991-0.995 lost 3 of 392 (0.77 % vs 0.61 % break-even, -0.15 c, NO); the whole 0.985-0.995 band
  +0.54 c vs +0.645 c now. DOGE/HYPE/BNB at 0.991-0.995: ~0.5 entries a day.
- BTC "buy 0.985-0.99 only after the side already traded >= 0.991": 357 / 5 lost (1.40 %, -0.37 c, NO). A fall from 0.995 back to
  0.99 is the bad case, not a confirmation.
- 0.996-0.999 on any coin: ~0 c a share (BTC -0.01 to +0.10 c; trio -0.02 c).

## 5. Pre-registered checks (journal fields: `lock_entry.topup`, `held`, `band`, `lock_state` why `ask_too_low` with `band`)

- Top-ups: after 300 windows with a top-up chance, if they add < 1 share a window on average -> `max_entries_per_window` 1 again.
- BTC band: after 150 BTC entries in the band, >= 3 lost -> back to review; the shadow is in the journal (BTC signals at 0.985-0.99 are
  logged as `ask_too_low` with the band: their outcomes say what the old band would have done).
- Retry 0.3 s: share of missed windows bought on a later try (baseline Ступени 26 of 125 = 21 %, early 26 of 75 = 35 %); after 100
  missed windows, if not higher -> 1 s again (no money either way).
- The rules of reports/124 still hold (early: 2 losses in the next 100 entries -> 30 shares; Ступени >= 4 lost in the first 40 at 40).

## 6. Next (each needs the owner's word; no code yet)

- DOGE (+HYPE) in the live early sniper when the paper unit `pmbot-lock-15-early-alt` reaches its own rule (>= 100 entries, <= 1 lost;
  50 / 1 today, the loss HYPE -$29.7 on 7 Dec): history DOGE 337 / 0, HYPE 242 / 1; ~+$0.7-0.9 a day.
- Early sniper 1h live: paper 50 / 0 since 3 Dec, history 226 / 0 (18 days); ~+$1-1.5 a day; needs a live unit (registration in ops,
  notify, autoupdate, units) and `LIVE_DURATIONS`.
- Daily «Выше X» V3 (reports/123: z >= 4 before the last 30 min, PROVEN out of sample): ~$2 a day at $370, ~$5 at $1k (bankroll-capped).
- Hyperliquid / OKX: replay of the 72 h recording after 11 Dec 12:09 UTC (branch `claude/report-124`, to be renumbered: 124 is taken).

## 7. Files

- `pmbot/bot/lock.py`: `LockCfg.asset_band`, `decide_early(band=)` (+ `fine` flag), `fine_tick_ok`, `TOPUP_MIN_SHARES`, early top-ups in
  `decide_once` (full size minus held, same side, no buy-back after a paper sale), a top-up does not count as a new open window,
  the gap after a fill (`fair_gap_s`) also in zone early; validation (1-3 entries, gap 5-120 s, bands).
- Configs: `lock15_early_live.toml` + twins `lock15_early`, `lock15_early_alt`, `lock15_early_stop` (ask_lo 0.98, BTC band, 3 entries,
  gap 5 s, retry 300); `lock15_live.toml` + twins `lock15_tier`, `lock15_alt`, `lock_1h_tier` (retry 300). Hourly / 4h / daily early
  paper units keep their rule.
- `pmbot/notify.py`: the early sniper's description. Tests: `tests/test_lock_topup.py` (new), updated pins; 683 passed.
- Tools: `reports/125_tools/` (cap.py = price bands, btcband.py, btcconf.py, money.py, miss.py, gamma_win.py).
