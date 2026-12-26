Written 25 Dec 2026, 23:32 UTC, before any day older than 19 Dec was opened (seen so far: markets that ended 19 - 24 Dec).
Rule W: the daily temperature markets (Gamma tag "weather", series "...-daily-weather" and "...-lowest-temperature"), bids of $10 at 12, 6 and 3 cents on both sides, resting while the best bid of the side is >= 20 c
above (placed after 1 s), pulled at once when it is nearer than 18 c; sold when somebody sells at >= 90 % of the old price again, else held.  `sim.run(strict=True, sett=1, gap=.2)`.
Clean test: markets that ended 20 Nov - 18 Dec 2026 (29 days), looked at once.
Passed: >= +50 % of the money, t (by quarter hour) >= 2.5, t by event >= 2.0, >= $10 a day, plus without the 5 best purchases, no single day more than a third of the profit.

Result of the clean test (23:36 UTC, looked at once): 10.0 purchases a day, $76 -> -$1.2 a day, t -0.1. FAILED. The six first days had been luck (one purchase of $13 -> +$265).

Written 25 Dec 2026, 23:37 UTC, before the books and trades of last winter's weather markets were opened (only the number of rows and the volume were seen):
Rule W2: as W, but only on the side "No" (somebody runs through the asks of a bucket of the Yes side). Seen so far, both chosen after looking: 19 - 24 Dec 16 purchases / $46 -> +$126, 20 Nov - 18 Dec 55 / $252 -> +$397 (t 3.5).
Clean test: the 5 590 weather markets of Oct 2025 - Mar 2026 with real books (`wxbk.py`, purchases proven by the book, gone after 0.15 s, fee on a sale 0.05).
Passed: >= +50 % of the money, t by event >= 2.0, plus without the 5 best, at least 30 purchases. If it passes: only a proposal for a paper run, never money at once.

Result of W2 (23:41 UTC, looked at once): winter, side "No", gone after 0.15 s: 197 purchases, $867 -> +$4 075 (+470 %, t by event 5.0), without the 5 best +$3 140. PASSED (Yes side there +212 %, t 3.6; but -22 % on 20 Nov - 18 Dec 2026).

Written 25 Dec 2026, 23:43 UTC, before any trade of 1 Apr - 19 Nov 2026 was opened:
Rule W3 = W2 ("No" side, 12 / 6 / 3 c at $10, gap 20 c, gone at once, sold at 90 % of the old price) on the public trades of the daily temperature markets that ended 1 Apr - 19 Nov 2026 (`sim.run(strict=True)`).
Passed: >= +50 % of the money, t by event >= 2.5, >= $5 a day, plus in at least 6 of the 8 months, no single day more than a fifth of the profit. If it passes: a paper run, then a proposal.

Result of W3 (26 Dec, 04:25 UTC, looked at once): 233 days, 137 099 markets, side "No", gone at once: 3.3 purchases a day, $20.8 in -> +$53.8 a day (+259 %), t by event 9.8, by day 9.6; without the 5 best +$45.8; plus in all 8 months
(Apr 3 774, May 1 668, Jun 791, Jul 1 150, Aug 2 011, Sep 1 273, Oct 1 578, 1 - 19 Nov 297), best day $715 = 5.7 % of the profit. PASSED.
Beside it (not part of the rule): side "Yes" +38 % of the money, in the red in October (-20 %) and 20 Nov - 18 Dec (-22 %); "No" pulled after 1 s 15.5 a day, $62.5 -> +$75.5, but that is the tape: what is sold only because our bid still
stands does not show (reports/188). The level has come down: 20 Nov - 24 Dec about +$14 a day on $8.5.
