# Cricket: "almost decided match", written BEFORE any look at prices against the model
Model: chance of the chasing side by (runs needed, legal balls left, wickets in hand, men / women), gradient-boosted trees on the Cricsheet archive, matches before Oct 2025 (own20.npz, own50.npz);
checked on 2 030 later T20 matches: first ball in 0.98-0.985: 0.87 % lost (1.78 % promised), 0.985-0.99: 0.73 % (1.29), 0.99-0.995: 0.45 % (0.80). The 50-over model is overconfident for the defending side
on the 345 later matches (0.98-0.99: 10 % lost when the defending side is the favourite), so 50 overs are reported apart and are not part of the test.
Rule: exactly the basketball rule: chance >= 0.98 and ask in 0.90..0.985 at least 1 c under the chance after the fee 0.05 p (1 - p); chance >= 0.99: ask 0.95..0.995, 0.5 c. One bet a match (the first public purchase).
Chance = the state after the last ball whose ESPN time is at least LAG seconds before the trade. LAG 60 s = the test; 120 s and 30 s reported.
Test sample: 20-over matches (men + women). A = Oct 2025 - May 2026, B = Jun - Dec 2026. PASS = both positive and the pooled t >= 2 (and B alone > 0 after fees).
Thu Dec 24 16:47:52 UTC 2026

## Result (24 Dec 21:24 UTC, one look): FAIL
920 of 1 935 matched games have ball times. 20 overs, LAG 60: Oct 2025 - May 2026 85 bets / 0 lost, Jun - Dec 2026 95 / 6 lost, about -2.4 c a share after the fee. 50 overs 38 / 4 lost. The six are real
comebacks (89 needed from 48 balls, 80 from 33), not data errors: runs, balls and wickets alone are too sure of the defending side. Closed.
