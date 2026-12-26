# Soccer at 30 - 60 cents, only before the end game (written 26 Dec 2026, 11:10 UTC)

Seen before writing: 31 Aug - 24 Dec 2026 only (`late_soc.py`, `late_soc2.py`, `late_soc3.py`): every public order counted, also the late ones of the same second,
the four rungs earn +47 % of the money (t 10.4, 18 of 18 weeks) when bids stand only until minute 90 after the listed start (first-half markets: until minute 35),
and lose after that. The orders of June and July for soccer have not been downloaded at this moment; August was seen as a whole (`soc/RULE_SOCCER_30_40.md`), never by the minute.

RULE: soccer (family "soccer+rest" without fights and baseball), market with < 100 000 shares traded before the order, side sold at >= 50 / 60 / 70 / 80 c before the order for the bid at 30 / 40 / 50 / 60 c,
5 shares a rung, one purchase a rung and market side, held to the result. Bids stand from the listed start until minute 90 after it; in first-half markets
(`first_half_totals`, `soccer_halftime_result`, `both_teams_to_score_first_half`, `soccer_first_half_team_totals`) until minute 35.
WORST CASE: every public order of the running second is taken to hit us, late or not.

PASSED if both hold, one look each:
 A. 1 June - 2 August 2026: >= +25 % of the money, t by event >= 3, >= 7 of 9 weeks in plus, > 0 without the five best purchases.
 B. 3 - 30 August 2026: >= +20 % of the money, t by event >= 2, >= 3 of 4 weeks in plus.
Also printed, no condition: the same after the cut; first orders only; $5 a rung.
