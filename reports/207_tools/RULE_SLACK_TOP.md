# May the bids of the middle and the upper ladder stay when the price sinks a little? Written 26 Dec 2026, 14:51 UTC, before this question was computed for June, July or August (those months were opened before for other questions).
Live now: a bid of the upper ladder (30 / 40 / 50 / 60 c, five shares, gap 20 c) and of the middle ladder (12 / 20 c, $5, gap 30 c) is pulled as soon as the best price of its side is more than 2 cents under the line p + gap. Idea: 6 cents
(`slack = 0.06`). Why: quotes of thin markets flicker, every flicker costs a new order, and the exchange takes 40 a second from the wallet. On this morning's recording 6 cents need 20 % (soccer, upper), 32 % (soccer, middle) and
27 - 30 % (esports) fewer orders.
Found on 31 Aug - 24 Dec (109 days). ADDED purchases = the lowest price of the side since it was on the line lies 2 - 6 cents under the line; one purchase a price and side, held to the result, every order of the second counted; the upper
ladder in soccer only until 90 minutes after the start (first-half markets 35), no exact scores; the middle one without the kinds of markets that one goal ends for good:
  upper:  soccer $6.9 a day -> +$1.4 (+20 %, t 3.2), esports $11.3 -> +$3.1 (+28 %, t 5.7), other sports $4.2 -> +$0.4 (+9 %, t 1.1)
  middle: soccer $2.4 -> +$3.1 (+129 %, t 3.0), esports $5.2 -> +$4.8 (+92 %, t 3.3), other sports $1.4 -> +$0.7 (+49 %, t 1.1)
Known before: the middle ladder with 12 cents failed on August (reports/198). So for the middle one August is no fresh question.
Test: soccer and esports, 1 June - 2 August (9 weeks) and 3 - 30 August (4 weeks). One look.
Upper ladder passed: added purchases, every order counted, June - July >= +10 % of the money with t >= 2 by game and at least 6 of 9 weeks in plus, and August above zero.
Middle ladder passed: June - July >= +30 % with t >= 2 and at least 6 of 9 weeks in plus, and August not below zero.

Result (one look, 26 Dec 14:52 UTC): PASSED for both ladders.
  upper:  June - July $26.6 a day -> +$5.52 (+21 %, t 4.9, 9 of 9 weeks); August $30.5 -> +$1.89 (+6 %, t 1.1)
  middle: June - July $10.98 -> +$12.36 (+113 %, t 4.4, 9 of 9 weeks); August $10.4 -> +$4.48 (+43 %, t 1.4)
With the real purses it adds nothing (slack_purse.py): kept in reserve for the day when orders, not dollars, are short.
