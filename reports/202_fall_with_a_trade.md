# A bid goes at once when the price falls together with a trade (26 December 2026)

**What changes.** All bots that hear the stream through `pmbot/bot/watch.py` (the three ladders during games; the coin bot has no patience anyway): a bid whose side falls under its line was taken off after 50 ms of patience, because
quotes flicker. Now it is taken off at once when somebody has traded in that market within the last 30 ms, or trades during the 50 ms. All other falls keep the patience. No new bids, no new dollars, no new limits.

## Why

"Средние" (20 / 12 cents) bought five times on 26 December until 12:15 UTC, four of them lost or will. With the exchange's own milliseconds (recorder `rec-game2`), from the fall of the best price to the sale that hit us:

| time (UTC) | market | after the fall | how it ended |
|---|---|---|---|
| 08:02:33 | mlbb-navij-ah | 44 ms | -$2.72 |
| 08:42:35 | cs2-wc3-rba | the same order ran through the book | -$5.00 |
| 09:21:44 | aus-wsw-new, first half over 2.5 | the same order | +$2.75 |
| 11:47:54 | tha1-bur-bgk, first half over 0.5 | 5 ms (20 cents), 34 ms (12 cents) | about -$9.92 |
| 12:12:20 | tha1-pra-ayu, draw at halftime | 58 ms | about -$5.00 |

A bid is gone 92 ms after the fall (median, the exchange's clock), 50 of them are the patience. In all of these a taker had taken the best bids first: a goal or a lost round, known to somebody a second before the others.
In 150 days of soccer the later sellers who would have met the bids of "Средние" (all of them counted) cost 17 % of their money ($6 610 -> -$1 095), the orders that run through the whole book brought +228 % ($5 804 -> +$13 213).

## What it costs, what it saves

`rec-game2`, 26 Dec 02:25 - 12:24 UTC, 3 272 markets in play, our three ladders placed by the rule of the bots (written down before the count):

| line of | hours a bid stood | real falls | flickers under 50 ms without a trade | **flickers with a trade** | lost time if these pull the bid |
|---|---|---|---|---|---|
| cheap ladder | 4 478 | 21 292 | 85 507 | **28** | 0.001 % |
| 12 cents | 4 348 | 27 366 | 81 768 | **37** | 0.001 % |
| 20 cents | 4 134 | 28 238 | 77 378 | **59** | 0.001 % |
| 30 - 60 cents | 1 225 - 1 848 | 9 282 - 21 025 | 4 829 - 9 356 | **20 - 56** | 0.002 - 0.003 % |

So the patience is right for falls without a trade (three to four flickers a real fall) and costs nothing to drop for the others. Later sales within 92 ms of a fall: four moments, all after a fall with a trade; three of the four
would not have reached a bid that is gone after 42 ms (the coin bot, which has no patience: 37 ms median, 47 in three of four cases).

## In the code

- `Falls.on_trade`, `HIT_S` = 0.03 s. `Stream` asks the exchange for both tokens of a market when the trades are wanted: a message about prices names both tokens and comes once, but a trade comes only under the token that the taker traded.
  Measured on the server with 1 341 and 6 857 markets in play, one connection with one token a market and one with two: 122 869 and 122 771 price messages, 147 and 354 trades, delay 10 / 15 ms (median / 90 %) and processor time (10 % of a core) the same.
- The first books of the second tokens are not read (`Stream.known`): a list of 700 books takes 80 ms.
- Old and new process side by side on the live stream (eight minutes, 1 333 markets): falls told 6 140 and 6 221 (the new ones are those with a trade), processor time 69.0 and 70.0 s, the median difference of the
  moment they were told -0.2 ms.
