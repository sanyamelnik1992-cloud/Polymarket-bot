# Alarm of the match, second version. Written 26 Dec 2026, 12:00 UTC, before the afternoon's matches (first one 12:30) and before the look at June - July.
What was seen before: five small soccer matches of this morning (recording with milliseconds) and the public trades of 1 Sep - 24 Dec and of August.
- Morning: every late sale to the middle and the upper ladder (20 rungs, 5 moments, 14:47:54 Kyiv the live middle one lost $9.92 there) came 0.6 - 7 s after at least five other markets of the match had jumped within one
  second; the alarm rang about five times per match and hour; the one good purchase came without it.
- Autumn, public trades, every later order counted, soccer: purchases in the same second as a jump (>= 8 c) in another market of the match: middle ladder $43 -> +$5 a day (17 % won), upper ladder $80 -> -$28 a day; all
  the others: middle $40 -> +$91, upper $63 -> +$29 a day (over the whole match). The cheap ladder earns in both kinds (+498 %): it does not need the alarm. In the seconds AFTER a jump both earn: the pause must be short.

## Definition
A market jolts when the best bid of one of its sides is >= 8 cents under what it was one second before (and that was >= 12 cents). The alarm rings when FIVE different markets of one match have jolted within one second.
All bids of the middle and the upper ladder in this match go at once (counted as gone 120 ms after the ring) and come back when no five markets have jolted within a second for 3 s.

## Question 1: the recording of this afternoon (alarm_n.py 12:15 20:00 off=3 pull=120), soccer matches with at least 20 recorded markets
Passed when: at least 40 late sales (rungs) at 12 - 60 cents; the alarm keeps away >= 70 % of their dollars; the first orders keep >= 70 % of their income (if they have one); it rings <= 8 times per match and hour.
## Question 2: June - July 2026, public trades, every order counted, purchases WITHOUT a jump elsewhere in the same second (the rest is taken as kept away)
Passed when for the upper ladder over the whole match: >= +15 % of the dollars, t >= 3, more than 6 of 9 weeks in plus; and for the middle one the purchases with a jump in the same second earn < +25 % of their dollars.
Only if both pass the alarm is built into the bots and proposed.

## Result of question 2 (12:00 UTC, one look)
FAILED as a whole. Upper ladder: passed by far (2 623 purchases without a jump in the same second, $79.3 -> +$52.0 a day, +66 %, t 14.1, 10 of 10 weeks). Middle ladder: its purchases with a jump in the same second earned +38 %
(1 036, $55.7 -> +$21.1 a day), more than the +25 % written above: the alarm would take income away from it. So: no alarm for the middle ladder. For the upper one it would only add the later sales that come within ~100 ms after
our own line broke (all others the pull avoids by itself) and make the cut at 90 minutes unnecessary; worth building only if question 1 shows many of those.
By direction (autumn, looked at afterwards): at a jump the sides that a goal can only hurt earn -4 % in the middle ladder with every order counted, the winner's market +12 %, the others +92 %: nothing to win by a direction.
