# 197. Soccer for "Ловушки: верхние": which of the later sellers reach our bids? (26 Dec 2026)

The owner, 26 Dec: "брат ты пока не заработаешь 100$ и не отобьешь не закрываешся а работаешь, так что думай давай".

Report 196 left soccer out of the third ladder: with **every** order of the second counted, bids at 60 - 30 cents earn nothing there (first orders +48 %, later ones -50 %). But do the later ones reach us? A tape in whole seconds
cannot tell. The first goal our own recorder has seen (`rec-books`, 26 Dec 08:58:56 UTC, second Indonesian league, 79 markets) says: hardly. The makers moved their quotes at once; the sales that ran down to our prices came **685, 850, 908,
915, 1 995 and 2 249 ms** later, at the end of the exchange's one-second hold. Our pull needs about 0.1 s (38 ms median, 137 ms at 99 %, plus 11 - 15 ms of the stream). One goal proves nothing; today's games will.

## What was written down before looking (`research RULE_LAG.md`, 09:03 and 09:10 UTC)

- **h** = the part of the later sales that comes within 250 ms after the price has fallen under our line. Measured on the soccer of 26 Dec, at least 60 such sales from at least 15 games.
- Bids for soccer: five shares at 60 / 50 / 40 / 30 cents, but **30 cents** under the best bid instead of 20 (84 days: a little less income, a fourth of the risk), same sale by an offer, same purse of $25.
- A value of h passes when in September AND August: >= +15 % of the money with t by game >= 2.5, >= 60 % of the days in plus, no day under -$20, chance of the -$15 stop within a fortnight <= 20 %. The measured h, rounded up, must be one that passed.

## One look at the two months (soccer of this ladder had not been opened before)

| h | September, $ a day | t | days in plus | worst | stop | August, $ a day | t | days in plus | worst | stop | |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.10 | 38.5 -> **+24.9** | 7.6 | 26 of 28 | -2 | 2 % | 59.1 -> **+36.0** | 10.1 | 28 of 28 | 0 | 1 % | pass |
| 0.25 | 44.0 -> **+23.6** | 6.8 | 22 of 28 | -9 | 5 % | 66.6 -> **+33.6** | 8.7 | 27 of 28 | -5 | 2 % | pass |
| 0.50 | 52.6 -> +19.5 | 5.2 | 21 of 28 | -19 | 28 % | 79.8 -> +29.9 | 7.0 | 26 of 28 | -8 | 14 % | fail |
| 1.00 | 73.8 -> +10.5 | 2.5 | 16 of 28 | -28 | 86 % | 104.8 -> +27.2 | 5.8 | 24 of 28 | -23 | 56 % | fail |

So soccer is switched on (one word in `config/traps_top_live.toml`: "soccer" out of `skip_fams`) only when today's h is 0.25 or less. The result goes below.

## What this commit changes (soccer stays off)

- `gap_fams = { soccer = 0.30 }`: a sport can have a wider gap of its own. A live bot of this role refuses soccer with less than 30 cents.
- "Верхние" may have 4 000 bids (1 500 before) and places 3.9 a second; the sum of all live ladders stays under the 40 orders a second the exchange takes from one wallet (22.6 + 3.4 + 3.4 + 5.9 + 3.9 = 39).
- `deploy/autoupdate.sh`: an update that changes nothing but settings files (`config/*.toml`) restarts only the bots that read these files. Until now every push cost each ladder half an hour of its bids.
- No limit in dollars changes: $25 at once, stop -$15.

## Also tried today, nothing in it

- One cent above the round prices (21 / 13 instead of 20 / 12, 7 / 4 / 3 instead of 6 / 3 / 2), to stand before the queue there: "Средние" +125 instead of +133 a day, "Во время игры" the same income on more money.
- Bids that follow the best price at a distance (`relsim.py`, sports without soccer, NHL, NFL): 12 cents +13 % of the money, 20 +33 %, 30 +70 % (75 of 84 days in plus), but about $11 a day with ten shares: no more than "Верхние" at fixed prices, with many more
  orders.
