# 200. Idle orders for the ladders during games, a quicker way out of the coin markets (26 Dec 2026, 11:00 UTC)

Owner: "ты пока не заработаешь 100$ и не отобьешь не закрываешся а работаешь, так что думай давай"; before that "сделай как те коешльки которые зарабатывают но лучше что бы мы их обгоняли".
Real money, no limit of money raised: the dollars of a bid, the open purchases and the loss stops of every bot are what they were.

## 1. New bids: the share nobody uses goes to the bots during games

The exchange takes 40 new orders a second from the wallet (60 at once), all bots together. Until now each bot had a fixed share (`pace`): during games 14, middle 15, upper 2, before games 3.3, quiet 3.3, coins 2.
Three hours of our own order files (07:46 - 10:46 UTC, ten minutes at a time): quiet 0.02 - 0.3 a second (1.3 - 3.5 after a restart and while old bids are renewed), before games 0.5 - 4.6, coins 0.4 - 0.6. Today at 15:00 UTC 71 football
games start; the cheap ladder then wants about 28 and the middle one about 53 new bids a second (reports/198), so 5 - 7 idle ones matter.

The exchange says with every answer to an order how many more might go at once (`Poly-RateLimit-Remaining`, one count for all bots, 60 at rest). `Traps.gap_s`:

| left in the exchange's count | bots during games, coins | the two that wait for days |
|---|---|---|
| 45 and more | 3.3 times their pace | 3.3 times their pace |
| 25 - 44 | 3.3 times their pace | their pace |
| 10 - 24 | their pace | their pace |
| under 10 | a third of it | a third of it |

An answer older than a second, or an answer without the number, means: the old pace. The last line keeps room for the one order that must not be refused ("Ступени"). `max_orders_hour` (a guard against a loop gone wrong) went
up to 120 000 for the two big ladders and 24 000 for the upper one and the coins. `status` tells the lowest number of the ten minutes as `orders_left`.

After a restart the ladders that wait for days fill in about a quarter of an hour instead of 45 minutes (then `ramp_per_min` = 600 is the limit).

## 2. A stopping bot leaves the others room to pull

120 cancels at once, 80 a second after that, one count for the wallet. A bot that stopped took 100 of the 120 in the first moment; the others then had to wait with bids that have to go within a tenth of a second.
Now 50 at a time, every 1.4 s, from the first one on.

## 3. "Вверх/вниз": the stream is read by a process of its own

Measured on the exchange's own clock (fall of the best price under the line -> our shares gone from the level), books of `rec-coinbooks`, our order files:

| | pulls | 50 % | 75 % | 90 % | 95 % | max |
|---|---|---|---|---|---|---|
| the first minutes | 32 | 37 ms | 72 | 87 | 99 | 129 |
| 10:32 - 10:43 UTC | 123 | 46 ms | 88 | 194 | 231 | 358 |

The slow ones all belong to moments when 500 - 1 400 messages came within 0.3 s, that is when a price jumps, and that is when it counts: what other bots sell into a fallen book comes after 0.1 - 0.2 s (reports/183).
The bot read the stream with the usual library in the same loop that sends the cancels. The connection of `watch.py`, read for four minutes on the same server (43 markets, 91 982 messages), had the messages 12 ms after the
exchange's stamp (90 % 30, 95 % 44, 99 % 91); my recorder with the library 16 (90 % 83, 95 % 159, 99 % 381).

So the coin bot now works like the ones during games: `watch = true`, a process of its own reads the stream and tells the falls; the prices for new bids are asked four times a second (`poll_s = 0.25`). `patience_s = 0`: the
50 ms the other bots wait to see whether a fall is only a flicker are not waited here, because nobody holds a taker's order back in these markets.

To check: the same table for the first 100 pulls of the new way. Worse than 90 ms at 75 % or 190 ms at 90 % -> back to `poll_s = 0.0`, `watch = false`.

**Checked (11:00:48 - 11:10:40 UTC, 127 pulls): 37 ms in the median, 47 at 75 %, 78 at 90 %, 139 at 95 %, at most 238; 93 % within 86 ms, the quickest a sale has ever come after a fall there (before: 72 %). It stays.**
The nine slow ones: the exchange's own messages were late by 0.1 - 0.3 s in six of them.

The shared pace at the same restart: the cheap ladder during games had its 1 290 bids after 45 seconds (30 a second), the middle one its 860 after 30, the quiet one goes at ten a second (its ramp).

## 4. The rule of 29 December

From 29 Dec 2026 the exchange refuses orders of wallets whose approval of the money is not the largest possible one (docs.polymarket.com/changelog). Read on 26 Dec: all four contracts have the largest one. Nothing to do.
