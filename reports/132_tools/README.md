# reports/132 tools

Fresh out-of-sample check of the brother's BTC band (reports/127) on the public tape of 6-12 Dec.

1. `python reports/107_tools/fetch_tape.py 2026-12-06 2026-12-13 TAPE btc,eth,sol,xrp 15m` (public trades + Gamma winners) and
   `python reports/107_tools/bn_fetch.py 2026-12-05 2026-12-13 bn1s.npz BTCUSDT ETHUSDT SOLUSDT XRPUSDT` (Binance 1 s; run it in a
   scratch folder, it caches the zips in ./bn). Keep downloads in their own folder and run Python on them with `-I`.
2. `LAG=4 python fresh_rows.py rows.parquet bn1s.npz TAPE`: candidate purchases of the leading side with Binance LAG seconds
   before the tape time (the tape time is the chain time, ~2-3 s after the match; the brother used LAG 4).
3. `python fresh_check.py rows.parquet 6.625`: by coin, z 3.25 / 3.5 / 4, zone 300-120 s; BTC 0.985-0.990 vs 0.991-0.995,
   lost windows and money by day.
4. `python live_band.py settles.csv TAPE`: our live early BTC windows of the tape period, whether a seller of our side at
   0.991-0.995 was there, and what 30 shares at that price would have earned. settles.csv = server-reports `settles.csv` or a
   union of its daily versions (`reports/131_tools/cluster.py` explains the union).

The tape has wallet addresses (column 6 of trades.json): keep it out of the repo.
