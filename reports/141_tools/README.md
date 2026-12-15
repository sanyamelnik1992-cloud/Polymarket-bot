# reports/141 tools

Public data only: the exchange's public trades (data-api), Gamma outcomes, Binance klines (`data-api.binance.vision`,
`data.binance.vision`). No wallet address is written anywhere: `early_z.py` finds our wallet as the only taker whose BUY shares
of one known outcome sum to a known number and prints a 6-character hash tag of it.

| Tool | What it does |
|---|---|
| `early_z.py` | Every live early-sniper 15m entry since a time (our wallet's BUYs at >= 0.98, chain time 300-110 s before the end) with its Binance z: `z_h` (minute sigma, the measure of the confirmation) and `z_1s` |
| `early_rows_lo.py` | `reports/107_tools/early_rows.py` with `ZKEEP 1.0` and `t = chain time - 4` (LAG 4): every public purchase on the leading side with its Binance z (1 s sigma) |
| `add_zh.py` | Adds `sig_h` / `z_h` to those rows: sigma from the overlapping 60 s Binance returns of the last hour (no tick noise) |
| `hist_z2.py` | Loss rate (Clopper-Pearson 95 %), break-even and c a share by coin and z threshold; `ZCOL=z_h` for the minute measure |
| `gate_scan.py` | The confirmation threshold scanned 0-3.25 per month and coin with the live limits (the first public purchase of a window 115-300 s before the end in the coin's band: ETH / SOL / XRP 0.98-0.99, BTC 0.991-0.995; 3 windows a slot, 50 shares, BTC 30; the first loss ends the day) |
| `stop_robust.py` | "Sell when our side trades at <= 0.80": first bid trade vs walking the later bid trades for 50 shares, four day-stop rules, by week and coin |

Commands (each tape month in its own new directory; Python with `-I`):

```
python -I reports/107_tools/fetch_tape.py ...   # 15m windows + trades of btc, eth, sol, xrp for the month -> DIR/tape
python -I reports/107_tools/bn_fetch.py ...     # Binance 1 s closes -> DIR/bn1s.npz
python -I reports/141_tools/early_rows_lo.py DIR/rows.parquet DIR/bn1s.npz DIR/tape
python -I reports/141_tools/add_zh.py DIR/rows.parquet DIR/bn1s.npz DIR/rows_h.parquet
ZCOL=z_h python -I reports/141_tools/hist_z2.py DIR/rows_h.parquet
python -I reports/141_tools/gate_scan.py DIR1/rows_h.parquet DIR2/rows_h.parquet
GATE_M=2 GATE_SHARES=5 python -I reports/141_tools/gate_scan.py DIR1/rows_h.parquet DIR2/rows_h.parquet   # the limits of 15 Dec
ZB=2.75 python -I reports/141_tools/stop_robust.py DIR1/rows_h.parquet DIR1/tape DIR2/rows_h.parquet DIR2/tape
python -I reports/141_tools/early_z.py KNOWN_SLUG OUTCOME SHARES SINCE_UNIX CACHE_DIR OUT.csv
```

Months used: 16 Oct - 15 Nov 2026 (11 868 windows, 3.62 M trades) and 16 Nov - 13 Dec 2026 (10 752 windows, 2.89 M trades).
