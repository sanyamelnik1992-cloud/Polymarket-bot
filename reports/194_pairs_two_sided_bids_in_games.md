# 194. "Пары": two-sided bids in games being played, sold at the best ask (26 Dec 2026)

The owner, 25 Dec, before going to sleep: "ты говорил ты нашел кошельки которые делают похожее и зарабатывют номрально, так вот возьми и обойди их, что бы мы были лучше их", "возможно надйешь еще что то новое
и еще запустишь, что бы зарабатывали как можно больше брат!", "я даю тебе все возможности так что думай и делай и зарабтывай!".

**What it is.** A new live unit, REAL MONEY: `pmbot-pairs-live` = `config/pairs_live.toml` (`pmbot/bot/pairs.py`, `scripts/run_pairs.py`). In up to 100 markets of games being played it keeps a post-only bid of ten
shares on each of the two outcomes, one cent under the best bid and 1.5 cents or more under the middle. When one is filled the other goes, and the shares are offered at the best ask. One lot a market, at most $40 of
open purchases, the test ends at -$15 for good. It is not proven: the study below says why it could earn, the live test says whether ours does.

**Installed, NOT STARTED (26 Dec, 06:15 UTC).** A second look at the wallet's 4 591 round trips in soccer says that this place is the wrong one: where its bid stood 0 - 4 cents under the middle it earned 0.4 cents a
share (+$208 on 48 000 shares); the money came from purchases 15 cents and more under the middle (9 cents a share, +$1 214 on 13 140 shares: one big order that ran through a thin book) and from those above the middle
of the moment before (+$1 265). By the order that hit it: up to one cent into the book +0.6 cents a share, 3 - 8 cents +6.7, more than 20 cents +34. So the bids go deeper first, and the recording of the first soccer
games of this morning (`rec-books`) decides where. The unit is off until then; the config in the repository is still the old place.

## Where the idea comes from

One wallet (0x0a20f9) was followed through every purchase of 28 Nov - 26 Dec against the official results: +$4 343, 29 of 29 days in plus, usually $50 - 300 at work, 30 shares an order.

| its markets | shares there and back | $ | cents a share | t by market |
|---|---|---|---|---|
| soccer | 115 244 | +3 326 | 2.9 | 8.1 |
| basketball without the NBA | | +711 | 1.9 | 2.9 |
| cricket, American football, fights, hockey | | +268 | | |
| NBA | | -11 | | |
| tennis | | -291 | -1.3 | -4.3 |

- Its opening bids stood a median of 1 cent under the best bid; the price 5 s / 30 s / 120 s after the purchase was 0.9 / 1.4 / 2.6 cents better. The closing leg came a median of 90 s later. Half of the round trips
  earn (mean +10.7 cents), 39 % lose (mean -7.6): it follows the price out also at a loss.
- By kind of soccer market: first-half totals 9.1 cents a share, half-time result 16, team totals 13, totals 1.9, winner 1.0. Against all 125 650 soccer markets of 7 - 25 Dec: the income per market that existed is
  highest in first-half totals (28 cents a market) and lowest in exact scores (0.4). That is the ranking of `pairs.weights`.
- It buys the other outcome and lets the exchange change the pair into a dollar. We sell instead: the same trade, and no key for the exchange's relayer is needed.

## Why it can work, and where it cannot

- A bid one cent under the best one on public trades alone, 18 days, **without** a quick pull: -1.6 cents a minute later when the order that filled it went on past it. The place earns nothing by itself.
- In every sport but the NBA the exchange holds a taker's order for one second (report 185). When something happens on the field the others' bids leave within that second and ours leaves 0.05 s after them. With a pull
  of 0.15 s on our own recording of last night (American football): one cent under the best bid 412 fills, +1.2 / +1.4 / +3.0 cents after 5 / 60 / 300 s (t 5.7 / 3.0 / 3.2); with a pull of 1.2 s about nothing; in the
  NBA nothing or less.
- The whole trade (both legs, the queue, delays) simulated on 270 markets of that night: +2.1 to +2.3 cents a share if our order is the first at its price (t 1.4 - 2.5), nothing measurable with 500 shares before it.
- **No test on soccer.** The public recording of Saturday 14 Nov that was to be the test is full of holes: of 238 orders in a busy winner market 5 are in the recorded book. Whole books of today's games are recorded
  from 05:53 UTC (`rec-books`, `/home/pmbot/rec-books`), for a proper test afterwards.

## The rules of the live test (written before its first order)

- Skipped: NBA (no hold), tennis (the model loses), esports (the model does not trade it), the first minute after the listed start and everything after 105 minutes.
- Ends by itself at -$15. By hand: after 60 closed purchases with less than zero in all, or as soon as an order of another bot was touched.
- A bigger lot (20 shares, $80) only after 200 closed purchases with +1.5 cents a share or more and t by game of 2 or more, and with the owner told.
- The bids of "Ловушки: во время игры" come first: they get the money down to $60 in the wallet, this bot stops at $120, and its pace of six orders a second leaves the exchange's limit to them.

## Living beside the other bots

- No order of this bot stands at 6, 3 or 2 cents (`pairs.foreign`), so neither bot takes the other's orders for its own (`TrapBroker.rungs` is now set for the bot of the games too). Each reads the other's shares
  from its state file (`neighbours`); shares of a decided market stay in `over` until they are paid out.
- An order the bot does not know is adopted only after the first minute of the game: before that "Ловушки: спорт" has its bids there.
- The phone gets one summary an hour (`notify.QUIET_SETTLES`), not a message for each of some hundred trades a day.
- Stop: `/off pmbot-pairs-live`, start: `/restart pmbot-pairs-live`. A stop pulls every order; what was bought stays in the state file and is sold after the next start.
