# 195. "Ловушки: средние": a second ladder during games, bids at 20 and 12 cents with their own money (26 Dec 2026)

The owner, 25 Dec, before going to sleep: "возможно надйешь еще что то новое и еще запустишь, что бы зарабатывали как можно больше брат!", "я даю тебе все возможности так что думай и делай и зарабтывай!"; the evening before:
"мы можем свести так что бы это была не удача а стабильность ... нужно что бы постоянно".

**What it is.** A new live unit, REAL MONEY: `pmbot-traps-mid-live` = `config/traps_mid_live.toml` (`pmbot/bot/traps.py`, `what = "ingame"`, `role = "mid"`). During games (every sport but fights, MLB and the NBA) it keeps
two bids of five dollars on a side of a market, at 20 and at 12 cents, while the best bid of that side is 30 cents or more above the bid (from 50 and from 42 cents on; two cents nearer it goes). One order that runs through
the whole book fills them; the shares are sold when the best bid is back at 90 % of the old price, else held to the end. At most $40 bought at once, the test ends at -$15 for good. These are the $40 and the -$15 of
"Пары" (report 194), which was never started: no more money is at stake than was planned for the day.

It stands beside "Ловушки: во время игры" (6, 3 and 2 cents, $60, -$30), in the same markets.

## Why it was not found before

Dearer bids had been tried twice **inside** the common $60 of the first ladder (report 181 and the night of 26 Dec: "rungs at 25 - 60 cents add nothing"). There they take the money of the cheap bids, which earn more on a
dollar. With money of their own both earn. The idea came from the wallet of report 194: what it buys more than three cents down inside one big order was in plus on 27 of 27 days.

## The test

A sweep = one order of the public trades that starts at least 28 cents above the bid (measured from the lowest best bid of the two minutes before it, not from a stray high one; not in the seconds of a fall) and runs a
cent or more past it. Sports with the exchange's second of hold, markets that traded $100 - 100 000.

- **Chosen** on 84 days (2 Oct - 24 Dec) out of 384 combinations of prices, gaps, dollars and purses, for steadiness first.
- **Written down before September was opened** (`research RULE_MID.md`, 26 Dec 06:33 UTC): in plus with t by game >= 5 and every week in plus; >= +80 % of the money; >= 60 % of the purchases in plus; >= $45 a day; with 30 % of
  the sweeps caught and half of every gain a fortnight ends at -$15 in at most 15 % of the cases.
- **One look at 1 - 28 September** (2 210 games, 4 919 sweeps): all five passed.

| if every sweep is caught, a day | purchases | $ bought | income | purchases in plus | days in plus | worst day |
|---|---|---|---|---|---|---|
| 2 Oct - 24 Dec, middle ladder alone | 10.8 | 58 | **+113** | 73 % | 83 of 84 | -10 |
| **September, untouched**, middle ladder alone | 10.6 | 56 | **+110** | 75 % | 28 of 28 | +17 |
| 2 Oct - 24 Dec, cheap ladder alone | 4.5 | 24 | +209 | 76 % | 76 of 84 | -59 |
| 2 Oct - 24 Dec, both | 13.0 | 75 | +268 | 73 % | 83 of 84 | -67 |
| September, cheap ladder alone | 4.4 | 24 | +206 | 73 % | 25 of 28 | -6 |
| September, both | 12.7 | 74 | +268 | 74 % | 27 of 28 | -2 |

September: +196 % of the money, t by game 10.4 (design +194 %, 20.2); a fortnight ends at -$15 in 5.8 % of the cases. Esports, 42 days nobody had used for this: +140 %, t 5.9, 30 of 42 days in plus.

**What to expect.** The bids in the middle are met first, so the cheap ladder loses a part: together about +$60 a day more than the cheap one alone, if everything is caught. The gain is steadiness: with 30 % of the sweeps
caught the cheap ladder has 51 of 84 days in plus, both together 71 of 84 (+$74 a day; with half of every gain +$35). Last night our bids were hit by every sweep there was (audit 00:00 - 06:35 UTC: 2 of 2), but a night of
American football is no Saturday of soccer. Real purchases come out worse than the tape: a bid can be hit in the 0.1 s it needs to leave.

## How the two live together

- An order belongs to the bot of its price: 20 and 12 here, 6, 3 and 2 there (`TrapBroker.rungs`, `Traps.is_mine`); each reads the other's shares (`neighbours`, both ways, also in "Ловушки: спорт" and "Пары"), so nobody
  takes the other's purchase for its own or sells it. `tests/test_traps_mid.py` runs both on one wallet.
- Orders a second from the wallet: 24 + 4.7 + 4.7 + 5.9 = 39 of the 40 allowed (`Traps.PACE`). "Ловушки: вверх/вниз" and "остальные рынки" are off since the night and have no room beside it any more.
- Prices are asked once a second (the first bot twice; 50 requests a second are allowed), a fall is told by the stream (`watch`).
- Places: 3 000 beside the 25 000 the others share. Money: it stops placing when the wallet has less than $100 (`reserve_usd`; the first bot goes on down to 60).
- The deploy installs it, a human starts it.

## Review

After 40 closed purchases (four to ten days): >= +40 % of the money with t >= 2 -> $10 a bid, the owner told; below zero -> off. If `pull_ms` (95 of 100) of "Ловушки: во время игры" is worse than 500 ms on a Saturday
afternoon, this one goes first.
