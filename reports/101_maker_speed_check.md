# 101. Speed check of the server and of the live maker, 1 Dec 2026 (evening)

Owner (via the brother): "why did the time get worse, is it worth changing the server", "can you make the maker always win".
Everything here is read-only (server journals, journald, `/proc`); nothing on main or in the running bots was changed by this report.
Tool: `reports/101_tools/live_maker_split.py` (run from the repo root on the server).

## 1. The server is not slower

| what | value | trend |
|---|---|---|
| exchange ack of a FAK order (lock bots), median | 246-323 ms every day 20 Nov - 1 Dec | none (p95 swings 0.3-1.9 s on ~10 orders a day: noise) |
| round trip to the exchange on a warm connection (`ping_ms`) | 26-28 ms (p95 39) | flat |
| Chainlink feed lag, median | 1.15 s | flat since 22 Nov |
| loop lag of pmbot-lock-15-live, p95 | 107 ms at 14-16 UTC -> 26 ms after the 17:37 deploy (b40f7a8: no permessage-deflate, bookTicker gate, maker-v3 off) | better |
| CPU | 73-88 % idle, KVM steal ~4.6 % (11 % since boot), NTP offset 0.05 ms | fine |

The "1805 ms / 2899 ms" in the report are single maxima (the 17:37 restart hour has 953 ms), not a level.

## 2. What did get worse: the live maker's own order time

| | 26 Nov 14-16 UTC (test 1) | 1 Dec 18-20 UTC (test 2) |
|---|---|---|
| place, median / p90 | 134-154 / 365-390 ms | 221-332 / 718-1150 ms |
| cancel, median / p90 | 146-196 / 446-613 ms | 259-436 / 803-1422 ms |
| `ping` on the same connection | - | 28 ms |

The network part is 28 ms; 200-300 ms of a place/cancel is the exchange's own time (or signing/queueing on our side), and that part is
about +90 ms against 26 Nov while the lock bots' FAK ack did not move. The cause is NOT established. Candidates to test, none verified:
(a) our own queueing: heartbeat every 4 s, reconcile every 20 s, balance every 60 s and the new ping share the SDK client with place/cancel
(a place waits behind them); (b) exchange load at 18-20 UTC; (c) the signing time per order. A cheap test: time `place` alone in a quiet
minute, and log the SDK's per-call time apart from our `await` time. A better server cannot change this: the 28 ms is already the network.

## 3. Would a faster cancel make the maker win? Not much, from this sample

Numbers from `reports/101_tools/live_maker_split.py` at 20:20 UTC (the test keeps running, so they move a little).

| | test 1, 26 Nov (symmetric 1 c rule) | test 2, 1 Dec (rule v2) |
|---|---|---|
| fills / settled windows / PnL | 37 / 10 / -$5.25 | 46 / 15 / +$0.88 |
| model edge at fill (size-weighted) | +0.93 c | +2.26 c |
| markout 5 s / 30 s | -1.30 c / +0.69 c | -1.01 c / -3.33 c |
| fills within 5 s after a pull trigger | 2 of 37 | 3 of 46 (PnL -$1.40 on 3 of them) |
| fills at price 0.50-0.65 | 16, -$5.85 | 21, -$10.92 |
| fills at price 0.30-0.50 / >= 0.65 / < 0.30 | +2.30 / -2.75 / +1.05 | +8.10 / +3.55 / +0.15 |

- Only 3-7 % of the fills are ones a faster cancel could even touch (they arrive within 5 s of a pull); `cancel_late` is 20 of ~750 cancels.
  Making the cancel 100 ms faster would move the result by cents.
- The model sees +2 c of edge at the fill, and 30 s later the same model is 3 c lower: the price moves against our fills BEFORE the pull/gate triggers
  (Binance feed lag 160-200 ms, thresholds 0.5 / 1.5 bp). That is selection against us, which speed alone does not remove.
- The one pattern that repeats in BOTH tests: bids filled at a price of 0.50-0.65 lose (37 fills, -$16.77 together); the cheap side 0.30-0.50
  made money in both (+$10.40). 83 fills and 25 windows are far too few to be a rule, and the band is where the fair price sits near 0.5, so it may simply
  be the most traded zone. It is a hypothesis for the paper twin (a variant that does not bid at 0.50-0.65), not a change for main.
- No rebate for us (needs $200k of maker weighted volume in 30 days); the big public makers get a large part of their profit from it.
- "Always win" is not available: even the best public 5m makers lose 4 days in 30 (worst day about -$4k, see research-2026-11-30/whales).

## 4. A bug found on the way (fixed in this branch, not in main)

`pmbot-maker-live` logs `warm ping: MakerLiveBroker.ping() takes 1 positional argument but 2 were given` every 8 s since the 17:37 deploy (546 lines by 20:08):
`LockBot.warm_loop` calls `broker.ping(token)`, the maker's new `ping()` takes no argument. No money effect: the maker's own upkeep ping
(every 15 s, measured 28 ms) keeps the connection warm. The branch makes `ping(token=None)` use the given token, with a test. It is not on main on
purpose: merging restarts the four live bots (autoupdate) for a cosmetic fix.

## 5. Decisions for the owner / brother
1. Nothing here is critical; no change to main. Merge the ping fix with the next real change.
2. Test the order-time hypotheses in section 2 (and, on paper only, the 0.50-0.65 hypothesis of section 3) (paper-free: a 10 min timing probe of `place`/`cancel` with the live maker paused).
3. Maker v2 verdict stays due 3-4 Dec (t < 2 -> close); live test 2 has 14 windows only.
