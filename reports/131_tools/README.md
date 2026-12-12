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
