# NBA only on sides that one basket cannot end. Written 26 Dec 2026, 09:47 UTC, before any NBA trade of the season 2025-26 was loaded.
Found on 5 Oct - 24 Dec 2026 (75 days with NBA games): every late sale of the second counted, held to the result, all caught.
Sides nobody can end at once: cheap $329 -> +$4 090 (t 2.7, without the five best +$2 170), middle $595 -> +$1 287 (t 3.9, +$1 007). Sides one basket ends (Under / No of a count): +$421 / +$257, without the five best below zero.

Rule: NBA games (slug nba-...), from the start of the game to 14 h after it. A side is "open" unless it is the second outcome (Under / No) of a market of counts (slug with total, points, rebounds, assists, threes, steals, blocks,
double, first-, to-score, anytime). Bids only on open sides:
- cheap: $10 at 6 c, $8 at 3 c, $6 at 2 c, best price of the side before the order 40 - 98.5 c, markets under 1 M shares;
- middle: $5 at 20 c (side from 50 c) and $5 at 12 c (side from 42 c), markets under 100 k shares.
A purchase = shares sold a cent or more under our price by one order; the reference price is the highest first price of the orders of the same second (so late sales of a second count); one purchase a price, side and market
until the market closes; held to the result.

Sample: NBA games that ended 5 Jan - 1 Mar 2026 (8 weeks). One look.
Passed when both ladders together: (1) income > 0 with t >= 2 by game; (2) > 0 without the five best purchases; (3) at least 5 of the 8 weeks in plus.
Reported beside it, no condition: the sides one basket ends; each ladder alone.
# The second question on the NBA: what is sold to our bid only because it still stands. Written 26 Dec 2026, 09:58 UTC, before the games of 26 Dec (first start 18:00 UTC).
Public trades cannot answer it (the exchange does not hold a taker's order in the NBA). So: the recording of best prices and trades with milliseconds (rec_play.py), rule of `nba_ms.py nba 120`:
a bid stands after 3 s above its line, leaves 120 ms after the best bid fell under the pull line; every order that sells at our price or lower meanwhile meets it.

Sample: every NBA game recorded from 26 Dec 18:00 UTC to 28 Dec 08:00 UTC, open sides only (no Under / No of a count), cheap + middle ladder.
The tapes promise +$6 (last winter) to +$10 (this autumn) a game with everything caught.
Passed for a proposal of real money (a quarter of the dollars, as before 26 Dec) when: at least 10 games were recorded and the late purchases (after the line broke) cost less than $3 a game in all.
Failed: $3 a game or more. Fewer than 10 games: go on recording.
# Bids during fights. Written 26 Dec 2026, 09:49 UTC, before any fight before 1 Sep 2026 was loaded.
Found on 1 Sep - 24 Dec 2026 (18 - 19 evenings of UFC, boxing, Zuffa), every late sale of the second counted, held to the result, all caught:
cheap $320 -> +$1 930 (t by evening 2.4, without the five best +$962), middle $389 -> +$1 027 (t 2.8, +$746). The live bots leave fights out since 25 Dec without a test of their own.

Rule: events of Gamma's tag "ufc" whose slug starts with ufc- , from the listed start (the first fight of the evening) to 14 h after it, every market and both sides:
- cheap: $10 at 6 c, $8 at 3 c, $6 at 2 c, best price of the side before the order 40 - 98.5 c, markets under 1 M shares;
- middle: $5 at 20 c (side from 50 c) and $5 at 12 c (side from 42 c), markets under 100 k shares.
A purchase as in RULE_NBA.md (same second, a cent through our price, one a price, side and market until it closes, held to the result).

Sample: fights that ended 1 Feb - 31 Aug 2026. One look.
Passed when both ladders together: (1) income > 0 with t >= 2 by evening; (2) > 0 without the five best purchases; (3) more than half of the evenings with a purchase in plus.
# "Верхние" in the smaller soccer markets. Written 26 Dec 2026, 09:56 UTC, before any trade of these markets from August 2026 was loaded by this session.
Found on 1 Sep - 24 Dec 2026 (16 weeks), every late sale of the same second counted, held to the result, all caught: $35.5 a day -> +$10.5 a day (+30 %, t 6.5, 14 of 16 weeks).
The three big kinds of soccer markets (winner, total, both teams to score) lose at 40 - 60 cents and stay out. (Another session looked at soccer as a whole on August data for its report 197; this split by kind was not looked at there.)

Rule: games of soccer, kinds first_half_totals, soccer_exact_score, soccer_halftime_result, spreads, soccer_team_totals, both_teams_to_score_first_half, total_corners; from the start of the game to 14 h after it; both sides;
five shares at 60 c (best price of the side before the order from 80 c), 50 c (70 c), 40 c (60 c), 30 c (50 c), never above 98.5 c; markets under 100 k shares.
A purchase = shares sold a cent or more under our price by one order; the reference price is the highest first price of the orders of the same second; one purchase a price, side and market until it closes; held to the result.

Sample: games that ended 3 - 30 August 2026. One look.
Passed when: (1) income > 0 with t >= 2 by game; (2) at least +10 % of the money; (3) at least 3 of the 4 weeks in plus.
# Twice the dollars in esports. Written 26 Dec 2026, 10:09 UTC, before any esports trade of August 2026 was loaded by this session.
Found on 1 Sep - 24 Dec 2026 (109 days), every order of the same second counted, volume as known at the moment, held to the result, all caught; esports is the only sport where late sales earn at every price:
 - 20 c and 12 c at $5 each (live "Средние"): $27.9 a day -> +$39.6 (each price alone); at $10 each: $45.8 -> +$57.7.
 - 60 / 50 / 40 / 30 c, five shares (live "Верхние"): $29.2 -> +$9.9 (t 8.1); ten shares: $53.3 -> +$16.6 (t 7.4).

Rule: games of esports (tag esports), both sides, from the start of the game to 14 h after it, markets under 100 k shares traded so far, lines as live (20 c from 50 c, 12 c from 42 c, 60 / 50 / 40 / 30 c from 80 / 70 / 60 / 50 c; never above 98.5 c).
Doubled: $10 at 20 c, $10 at 12 c, ten shares at 60, 50, 40 and 30 c. A purchase as in the other rules of this file set (a cent through our price, highest first price of the second as the reference, one a price, side and market).

Sample: esports games that ended 3 - 30 August 2026. One look.
Passed when, at the doubled stake: (1) "middle" and "top" each earn > 0 with t >= 2 by series; (2) the SECOND half of the dollars (doubled minus live stake) earns at least +20 % of itself in both; (3) at least 3 of the 4 weeks in plus for the two together.
Note (before the data): markets that ended above 1 M shares (they pass 100 k before or right after the start) are not loaded.
