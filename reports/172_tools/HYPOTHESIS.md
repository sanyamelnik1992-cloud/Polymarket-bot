# Soccer in play: written 25 Dec 2026 02:40 UTC, before any soccer price was compared with a chance

Same two rules as the college basketball bot (reports/168), nothing tuned:
A chance >= 0.98, margin >= 1 c after the fee 0.05 p (1 - p), price 0.90-0.985; C chance >= 0.99, margin >= 0.5 c, price 0.95-0.995. The game is not over (no "End Regular Time" 60 s before the trade).
Chance: from goals of 2022-23 .. 2025-26 (all leagues of ESPN, goals with their minute), by minute of the second half, lead, red cards if they matter, and the strength before the game from the
market's own price before the kick-off. No prices are used for the fit. The state (score, minute) is the one 60 s before the trade (ESPN's wall clock of the goal), 30 and 120 s for information.
Families: 1 "Will X win" / "draw" (both sides), 2 totals (over = decided once the goals are there: apart), 3 both teams to score / spreads if the first two pass.
One bet a game and family (the first qualifying offer).
First look: games of October - 23 December 2026. Confirmation for whatever passes: August - September 2026 (and the season before if there are enough trades), looked at once.
Pass: >= +1 c a share, t >= 2 in both; losses <= 1.5 x what the chance promises.

## First look, 27 % of the games of October - December (25 Dec 03:05 UTC, LAG 60 s, first qualifying offer of a game)
winner markets A+C 556 / 21 lost (6.1 promised) / -0.79 c: FAIL. Totals A+C, not decided yet: 459 / 6 (4.7 promised) / +1.78 c, t 3.3: goes on. Spreads 266 / 6 (2.6) / +0.93, t 1.0. Team totals 69 / 3 / -1.2.
Totals already decided by a goal 60 s ago: 326 / 0 / +2.20 c, but the score data does not show goals that were cancelled later (VAR): measured apart, never counted as a pass by this table.

## Second step (written 25 Dec 02:55 UTC on 63 % of Q4, before any trade of August - September was downloaded)
What the losses of the first look are: in a third of the lost bets the next recorded goal came within 60 s after the trade (9 % of all bets have that, 3-4 % would be chance): the exchange sees a goal (or a penalty) before ESPN writes it.
So an offer must have been standing for a while: a goal would have been written by then.
Rule T2, frozen: totals of the whole match (Over / Under), not decided yet, state 10 s before the trade, rules A or C as above (>= 5 shares), AND another offer of the same side that fitted the rule 60 to 900 s earlier. One bet a game: the first such offer.
On 63 % of Q4: 548 / 5 lost (4.9 promised) / +1.70 c, t 4.2 (30 s: 579 / 5 / +1.78; 120 s: 485 / 6 / +1.28; without waiting 1 153 / 25 (12.0) / +0.71).
Beside it, not examined: spreads with the same wait (212 / 4 (2.1) / +1.34, t 1.4). Winner markets are closed: they lose in every variant.
Confirmation on August - September 2026, looked at once: >= +1 c a share, t >= 2, lost <= 1.5 x promised -> ESPN's live delay is measured and the paper bot is extended; else soccer is closed.

## Result (25 Dec 03:06 UTC)
Whole Q4 (first look): T2 917 / 9 lost (8.3 promised) / +1.64 c, t 5.1; the 37 % of the games that came after the rule was frozen: 369 / 4 / ~+1.55.
Confirmation, August - September, looked at once: T2 337 / 3 lost (3.0 promised) / +1.69 c a share, t 3.3 -> PASSED (>= +1, t >= 2, <= 1.5 x).
$300 at 5 % a bet: +$3.4 a day (Q4), +$1.4 (Aug - Sep); only what a second buyer still got: +$1.8 / +$1.2.
