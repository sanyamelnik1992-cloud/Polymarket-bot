# 196. What was bought during a game is offered at once, and a third ladder at 60 - 30 cents, "Ловушки: верхние" (26 Dec 2026)

The owner, 26 Dec, after a night of losses: "как ты так что не проверил это? и прсорал, давай наверстуй опущение и заработай", "я же етбя просил сделай как те коешльки которые зарабатывают но лучше что бы мы их обгоняли",
"брат ты пока не заработаешь 100$ и не отобьешь не закрываешся а работаешь, так что думай давай"; and before: "если ты уверен и все проверил я даю тебе разрешение запускать все на деньги, делай, запускай больше акций".

## The mistake in the earlier reports

All simulations of the ladders (reports 177 - 195) counted one kind of purchase only: **one** order that starts above our line and runs through the book down to our bid ("S"). The first purchase of "Ловушки: средние" was of the other
kind ("W"): 26 Dec 08:02:33, NAVI Junior: a first order took the best bid from 51 to 21 cents, **44 milliseconds** later the next one hit our bid at 20; a cancel needs 40 - 130. After news many fast sellers race, the exchange holds
them all for a second and lets them go together. S comes back most of the time, W mostly does not. How many of the W orders reach us nobody can tell from the public tape (whole seconds); the truth lies between "none" (the old
numbers) and "all in the same second" (the numbers below).

Every order of the second counted, everything caught, dollars a day:

| | purchases' cost | income | of the money | days in plus | worst day |
|---|---|---|---|---|---|
| "Во время игры" 6 / 3 / 2 c, 84 days | 35.8 | +228.5 | +639 % (S +903, W +24) | 75 of 84 | -72 |
| the same, September / August | 32 / 46 | +236 / +234 | +733 / +504 % | 25 / 26 of 28 | -13 / -11 |
| "Средние" 20 / 12 c, 84 days | 105.7 | +99.9 | +95 % (S +197, W -26) | 79 of 84 | -70 |
| the same, September / August | 98 / 121 | +110 / +104 | +112 / +86 % | 28 / 27 of 28 | +7 / -12 |

Both stay: they are in plus in months nobody had looked at, also with every bad purchase counted. Report 195 said +196 % for September and a worst day of +17: too good. Half of the purchases of "Средние" lose now (it said a
quarter), and with 30 % caught and every gain halved the -$15 of the test are reached within two weeks in 19 - 34 % of the cases: a stop would not prove the ladder wrong.

## 1. The new sale of "Средние" (`offer`)

Until now the shares were sold when the best **bid** came back to 90 % of the old price, else held. A purchase of the W kind never comes back and went to zero. Now the shares stand in the book as an **offer** from the third second on
(so long a purchase settles), a cent under the cheapest five shares of the other sellers, never under 30 % of the price before the fall (nobody shall lure it down). It goes down at once, up after five seconds, and pays no fee.
After a thin book was emptied the next buyer takes it in a minute or two at about the old price; after a goal it goes at the new price before that has fallen on.

Chosen on 84 days (floors of 0 / 30 / 50 / 70 % gave +131.4 / +131.6 / +130.2 / +129.9 a day, so the floor is there for safety, not for its number), rule and five conditions written down before (`RULE_MIDEXIT.md`, `RULE_AUG.md`),
then one look each:

| $ a day | 90 % rule | offer | worst day | chance of the stop in 14 days (30 % caught, wins halved) |
|---|---|---|---|---|
| 84 days (chosen here) | +100 | +132 | -70 -> -35 | 34 -> 23 % |
| September | +109.8 | +129.3 | +7 -> +13 | 25 -> 19 % |
| August | +104.0 | +113.9 | -11.9 -> -5.5 | 42 -> 34 % |

**Not for "Во время игры".** The same sale looked better for the cheap ladder on the 84 days (+229 -> +281) and failed in both months (September +236 -> +231, worst day -13 -> -27; August +234 -> +170): it keeps the 90 % rule.
At 2 - 6 cents the few very big winners pay for everything, and those come back to the old price.

## 2. "Ловушки: верхние" (`pmbot-traps-top-live`, `config/traps_top_live.toml`, `role = "top"`), REAL MONEY

Five shares (the exchange's least) at 60, 50, 40 and 30 cents on a side whose best bid is 20 cents above the bid, sold by the same offer. The wallets of report 194 earn most on such purchases.

- By sport, every order counted, 84 days: tennis +68 % (t 8.4), basketball without the NBA +55 - 63, other hockey +60, cricket +85, college football +63, esports +42; **soccer +1, NHL -15**, NFL +28 with t 2. After a goal
  sellers come in crowds and the second one meets a bid on its way out. So: no soccer, NHL, NFL (`skip_fams`, a live bot of this role refuses to start without them), no NBA (no second of hold there).
- With $5 a bid it **failed** September: +47 % of the money, t 4.8, but a worst day of -38 and 24 % chance of the stop. Not used.
- With 5 shares ($1.50 - 3), purse $25, two looks at days nobody had used, all conditions written down before, both passed: **August** $18.9 -> **+$11.0 a day**, +58 %, t 6.8, 83 % of the purchases in plus, 23 of 27 days, worst
  -10.5, chance of the stop 0 %; **esports, 28 days** $24.0 -> **+$9.7 a day**, +41 %, t 6.5, 79 %, 25 of 28 days, worst -13.0, chance of the stop 1 %.
- At most $25 bought at once, the test ends for good at -$15. It is a steady small income, not a big one; the point is many small purchases of which four in five win.

## Three ladders on one wallet

- An order belongs to the bot of its price (60/50/40/30, 20/12, 6/3/2). **New: that is true of bids only.** An offer can stand at any price, also at a bid price of another ladder: an unknown SELL order is ours only when we have sent
  one at that price and got no answer, or when our last run wrote its id into the state file and died; its fill is ours only while such an answer is awaited. Before this change "Верхние" would have cancelled an offer of "Средние"
  at 60 cents as a stray, and booked its sale.
- The offers of the others are read from their state files, so two ladders stand side by side under the strangers' price and do not undercut each other; a late book that still shows our own old offer is recognised for ten seconds.
- An order call without an answer: only ours is swept (`resolve_suspect`), not every order of the wallet on the token.
- Shares in the wallet nobody told of are believed after a second look five seconds later: a sale leaves the books some seconds before it leaves the wallet.
- Orders a second: 24 + 4.1 + 4.1 + 5.9 + 2 = 40, all the exchange takes from one wallet. Places: 1 500.

## What did not work (do not repeat)

- No "Средние" in soccer from minute 90 on (`RULE_MID2.md`): the left-out part earned +40 % in September: FAIL.
- $5 a bid for "Верхние" (`RULE_TOP2.md`): FAIL. The 90 % exit for them: FAIL.
- The offer for "Во время игры": FAIL in both months.
- A lagging NBA line; the public recording of 14 Nov for milliseconds (whole seconds only).

## Review

- "Верхние": bigger bids only after 60 closed purchases with >= +20 % of the money and t >= 2; off when 60 closed are below zero.
- "Средние": $10 a bid only after 40 closed purchases with >= +40 % and t >= 2; off below zero. It goes first when the 95 % value of the first bot's `pull_ms` is over 500 ms on a Saturday afternoon.
- Next: do the other markets of a game move before the W orders arrive (the hold is a second long)? `rec-books` records today's soccer for that question.

Research: `research-2026-12-25/mm/` (`group.py`, `groupsim.py`, `midexit.py`, `midexitproof.py`, `augproof.py`, `top2proof.py`, `mid2proof.py`, `cheapexitproof.py`, `bysport.py`).
Tests: `tests/test_traps_top.py`, `tests/test_traps_mid.py`, `tests/test_traps_ingame.py`.
