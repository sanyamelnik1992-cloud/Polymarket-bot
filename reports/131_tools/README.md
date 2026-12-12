# reports/131 tools: one live loss traced on public data

The server journals are not needed: the public trade tape, Gamma and Binance show what happened in a window.

1. `python trades.py CONDITION_ID /path/outside/repo/m.json`: every public trade of the market (data-api v2). The output holds
   public wallet addresses: keep it outside the repo.
2. `python find_ours.py m.json Down 158.2609 WINDOW_START DURATION`: our fill, found by its exact share count in `settles.csv`
   (up + down of the window); writes `m.json.ours` with short hash tags only.
3. `python tape.py m.json WINDOW_START FROM_S TO_S`: the taker trades by window second (chain time, 2-3 s after the match).
4. `python bn_path.py klines.json WINDOW_START DURATION STRIKE FROM_S TO_S`: Binance 1 s closes
   (`https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1s&startTime=MS&limit=1000`) against the Binance
   mean of [T-62, T-3] and the closing average so far.
5. `python cheap_fills.py settles_live_all.csv [GAP]`: every live window whose average fill price is GAP (0.05) below the lowest ask
   the rule accepts, with the result at the planned share count. The server's `settles.csv` keeps ~14 days; take the union of its
   versions in the `server-reports` history (command in the report, section 6).

Condition ids and the strike / final price: `https://gamma-api.polymarket.com/events?slug=btc-updown-15m-<start>` (`eventMetadata`).
6. `python cluster.py settles_union.csv UNIT [UNIT ...]` (section 7): windows after each unit's first loss of a UTC day, their
   losses against the unit's own loss rate (a Poisson tail), their money. `settles_union.csv` = one `settles.csv` a day from the
   `server-reports` history plus the current one, deduplicated; the script keeps the last row of a (unit, window).
7. `python stop_mc.py settles_union.csv` (section 7): Monte Carlo of the 15m Ступени day stop at the live 40-share sizes since
   8 Dec (no stop / -$36 / -$76): money a day, how often it fires, the worst 1 % and 5 % days. Losses independent (what
   `cluster.py` found); cheap fills are left out of the entry prices.
