# reports/133 tools: the price at which the excess of a live purchase could have been sold

1. `python reports/131_tools/trades.py CONDITION_ID /path/outside/repo/m.json`: every public trade of the market (data-api v2). The output
   holds public wallet addresses: keep it outside the repo. Condition id: `https://gamma-api.polymarket.com/events?slug=<coin>-updown-15m-<start>`.
2. `python -I reports/133_tools/sale_px.py m.json OUTCOME SHARES`, e.g. `python -I reports/133_tools/sale_px.py btc.json Down 158.2609`:
   our trade, found by its exact total size from `settles.csv` (up + down of the window; one transaction must match), and the "bids" of
   our side 0-2 / 0-5 / 2-8 / 5-15 s after it: taker SELLs of our outcome plus 1 - taker BUYs of the other outcome (the books are
   mirrors). Tape time = on-chain time, 2-3 s after the match. Prints sizes, prices and times only.

Section 2 of the report: the sale price is the 2-8 s VWAP (XRP 11 Dec: 0-5 s, the window ended 8 s after our trade); the excess at
today's size = floor(bought then x planned today / planned then - planned today), sold only when >= 5 shares and >= $1.05.
