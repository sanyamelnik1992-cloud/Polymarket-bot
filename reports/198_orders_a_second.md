# 198. Forty orders a second: what a Saturday afternoon really needs (26 Dec 2026)

The owner, 26 Dec: "брат ты пока не заработаешь 100$ и не отобьешь не закрываешся а работаешь, так что думай давай".

The exchange takes **40 new orders a second from one wallet**, all bots together. Until today the paces were set by feeling. The first three soccer games of our own recorder (`rec-books`, 26 Dec 08:30 - 09:00 UTC, whole books, 80 game minutes) show what the ladders
need when they follow their own rules (a bid goes 50 ms after its line broke, comes back after three seconds above it):

| ladder | bids standing in a game | placements a minute and game | 70 games at once, a second | it could send |
|---|---|---|---|---|
| "Во время игры" 6 / 3 / 2 c | 199 | 50 | 59 | 22.6 |
| "Средние" 20 / 12 c | 124 | 45 | 53 | 5.9 |
| "Верхние" 60 - 30 c (soccer, 30 c gap) | 131 | 84 | 99 | 3.9 |

The market makers of thin markets take their quotes off and put them back all the time, and every time our bids went with them. So today at 15:00 UTC, with 70 games, "Средние" would have held about 1 000 of their 3 000 bids: the 750 busiest markets, 40 - 45 % of a
Saturday's income (the 1 500 busiest hold 74 %, 2 500 hold 91 %; for the cheap ladder 42 / 87 / 98 %).

## The change

1. **`slack`: a cheap bid stays until the best bid is 12 cents under its line** (40 -> 28 cents) instead of 2: 24 placements a minute and game instead of 50, the same bids. Written down before (`RULE_SLACK.md`), then one look at the two months, every event between
   the two lines counted as if the bid had stood there:

   | $ a day | 84 days (chosen here) | September | August | worst day |
   |---|---|---|---|---|
   | cheap ladder, 2 c | +228.5 | +236.5 | +233.8 | -72 / -13 / -11 |
   | cheap ladder, 12 c | +233.4 | **+239.5** | **+240.6** | the same |
   | middle ladder, 2 c | +131.6 | +129.3 | +113.9 | -35 / +13 / -6 |
   | middle ladder, 12 c | +140.1 | +131.4 | +103.9 (**fail**, stop 34 -> 57 %) | -51 / +6 / -6 |

   So the cheap ladder has it, the middle and the upper one keep 2 cents (a live bot of these roles refuses more).
2. **`pace` is a setting now**: 14 a second for the cheap ladder (holds ~7 000 bids at the 24 it needs), **15 for the middle one** (~2 500 bids, about 85 % of its Saturday), 3 for the upper one, 3.3 each for the two ladders that wait for days: 38.6. A test adds up the
   settings of the five live bots; a change of settings alone restarts one bot (report 197).

No limit in dollars changes.

**The other limits of the same afternoon, measured before it (09:35 - 09:45 UTC):**

- *Prices asked (`PollFeed`)*: the exchange takes 50 `/prices` requests a second from one address. 5 400 markets in play: "Во время игры" twice a second 32, "Средние" 11, "Верхние" 3 = 47. So `poll_s` of the first goes from 0.5 to 1.0 (30 together). The falls come
  from the stream process, not from here.
- *The stream process (`watch.py`)*, a load test on the server with public data: 1 000 markets 2 700 messages a second = 10 % of a core; 3 000 markets 4 600 = 12 %; 8 000 markets 6 400 = 16 %, delay 10 ms (median) - 15 ms (95 %).
- *Network*: 50 Mbit/s now, the line gives more than 440.

"Верхние" in soccer (report 197) would need twice the orders of "Средние" for a sixth of their income: not on a Saturday afternoon, whatever the measurement says; on other days there is room.

Research: `research-2026-12-25/mm/` (`goalload2.py`, `flick.py`, `flick2.py`, `hyst.py`, `slackproof.py`, `places2.py`, `places3.py`).
