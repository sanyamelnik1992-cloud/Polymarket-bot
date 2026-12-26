# Why our bids go late on a Saturday, and a stop that looks at what is lost already (26 Dec 2026)

**Real money, same bids, same limits.** Three things from the first football of the Boxing Day.

## 1. "Средние" had lost its $15 and went on buying

Its stop counts closed trades: at 12:50 UTC -$4.97 was booked, but three open purchases ($19.84: "first half under 0.5" at Buriram and "draw at halftime" at Prachuap, "Leeds score first" at Aston Villa) were worth nothing after goals.
Their markets close minutes or hours later. Now a purchase nobody has bid more than 2 cents for during two minutes counts as lost at once: no new bid when booked plus dead reach the stop (`Traps.gone_for_good`).
It goes on selling and waiting for the results of what it holds, and starts again by itself if a dead one comes back.

## 2. The stream comes late when a goal falls

At the goal in Birmingham (12:46:01 UTC) both recorders of this server heard the prices 0.5 - 1.1 s after the exchange sent them; the bid of "Средние" was sold 1.18 s after the fall. A connection with that one game only was at most
0.06 s late at the same time. So it is our machine, not the exchange. Seven minutes, 1 333 markets, quarters of a second with a delay over 150 ms: 55 of 1 680 on the big connection, 4 on the small one; idle time in the late moments 0 - 16 %, taken
by other machines of the host 28 - 54 %.

| who takes the line (126 Mbit/s) | Mbit/s |
|---|---|
| four recorders of the research | 55 |
| the process beside "во время игры" / "средние" / "верхние" | 25 / 24 / 5 |
| all others | 17 |

Done without code: two recorders are off since 13:19 UTC, the others for the football from 15 to 17 UTC; the ladders get the processor first (`CPUWeight` 10 000 / 7 000 / 7 000 / 5 000 until the next start of the machine, the rest 20 - 500).
One connection split into eight: delays over 100 ms 1.7 % -> 0.8 % of the time, but half as much processor time again: not done.

## 3. The bot itself held its loop

| UTC | markets | a bid gone after the decision, ms: median / 95 % / 99 % / worst | the loop late, ms: 95 % / 99 % / worst |
|---|---|---|---|
| 11:51 | 330 | 46 / 85 / 171 / 231 | 11 / 30 / 352 |
| 12:31 | 1 339 | 55 / 202 / 309 / 512 | 27 / 80 / 492 |
| 13:11 | 1 496 | 119 / 376 / 805 / 833 | 75 / 164 / 627 |

(`status` of "Ловушки: во время игры".) Every five seconds it looked at all its places at one go, went through all orders of the last two hours, and told the process beside it the whole list every second. On Saturday at 15 UTC there are 5 200 markets.
Now:

- the round goes in twenty parts, a part every quarter of a second (`Traps.part`): 2 000 places at one go 9.1 ms, a part 0.4 ms (on a fast desktop; the server is four times slower);
- the old orders are looked through every ten minutes (`TrapBroker.gc`);
- the process beside the bot hears the whole list every five seconds and a new bid in a market it does not follow within a second, as before;
- the list of waiting places is looked through ten times a second, not after every order;
- a bot that its losses have stopped follows only the markets of its purchases: 24 Mbit/s and a seventh of a processor less.

## 4. No more recorders beside the bots

The process beside "Ловушки: во время игры" writes down what it hears anyway (`tape = "data/watch-ingame"`, `watch.Tape`): best prices and trades with the time of the exchange and ours, a file an hour, three days are kept. Fifty seconds beside
`rec-game2`, 1 397 markets: all 19 551 of its best prices and all 226 trades are in the tape, delay 14 / 35 / 109 ms (50 / 90 / 99 %). A line costs nothing on the wire; the recorder took 25 Mbit/s and a tenth of a processor.
