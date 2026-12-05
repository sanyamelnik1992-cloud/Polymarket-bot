# RESEARCH BRIEF - where can a small automated trader earn on Polymarket? (5 Dec 2026)

## Mission
The owner (small trader in Ukraine, wallet ~ $354 USDC, a server in Dublin running Python bots written with Claude) was told that the maker probably will not pay (the 4-5 Dec debate put its odds near 10 %, a free paper test of "v8" continues) and asks for NEW sources of income on Polymarket, urgently. Your job: honest, evidence-based candidates with numbers, ranked by expected dollars per day at his size, and what stake would be needed for $50 a day. No hype: community claims of "10x bots" are marketing until the data says otherwise. "There is no money in my lane" is a valid and useful answer; so is a candidate that needs more capital than he has.

## Constraints
- Capital $354 (he may add a few hundred after losses, no more). Here: research, backtests, paper designs only. Real money is the owner's decision later. Nothing that can lose more than the stake (no leverage, no short-selling beyond what a binary share costs).
- Infrastructure we already have: Python framework `pmbot` (Polymarket CLOB client, Gamma / Data API, Binance feeds, an honest paper broker, journals, Telegram control), a server in Dublin (ping to Polymarket ~28 ms; trading from the Irish IP works; the UK is close-only; Kalshi and other venues closed to Ukraine: NEVER suggest bypassing geo-blocks or terms of service, no VPN tricks, no insider information, no wash trading or manipulation).
- Speed: we cannot beat colocated professionals; taker orders in the 5m/15m crypto markets are held 250 ms by the exchange; taker fees exist on the short crypto markets (check the current schedule) and are 0 on most others (verify).
- PRIVACY: never put the owner's name, wallet address, repo or project details into any external request or web search; use generic queries and a generic User-Agent ("research-client").

## What we already know (grep before re-deriving; cite prior verdicts)
Repo clone with the code, CLAUDE.md (long, grep it) and 83 reports: /private/tmp/claude-501/s/439239089489/scratchpad/bot (read only; reports/*.md). Start with reports/91_plan_max_income.md, 114_money_or_markets.md, 99_decisions_1dec.md, 77_real_money_and_successful_wallets.md, 89_who_makes_money_5m.md, 109_more_entries_coins_limits_plan.md, 113_4h_1d_early_published_strike.md, 108_hourly_early_paper.md; whales data and README: /Users/maksym/Projects/Polymarket-strategy/research-2026-11-30 (whales/, results/, tools/); the maker debate: reports/116, 117 (do NOT redo the maker).
- Earning now (real money): the "snipers" on BTC 5m/15m crypto Up/Down (buy a near-certain side late in the window: 5m top tier, 15m tiers, early 15m sniper now 30 shares) = about +$40 in 14 days (~$3 a day). That is the benchmark every new idea must beat per dollar of risk.
- Closed or negative: the market maker (odds ~10 %), the fair-value taker "interceptor" (reports 83 / 86: paper +$560, live -$26), cross-venue arbitrage (report 79), liquidity rewards on 5m (reports 68 / 72: about $0.05), weather markets (77 / 78 / 84: market-wide prices calibrated, specialists earn on 6-24 h forecasts), "+5 c on 15m" competitor claims (wallet selection), lag leads.
- Paper units now: 4h / 1d early snipers, hourly-last, "above" markets, early 15m sniper with a stop.
- Whales study (30 Nov): 21 of 79 active wallets earn consistently; most are 5m makers, a few long-dated ladders and 2 late snipers.

## Tools and data
- Python: /private/tmp/claude-501/s/439239089489/scratchpad/venv312/bin/python (numpy, pandas, scipy, matplotlib). Public HTTP from this Mac (stdlib urllib is enough): Gamma https://gamma-api.polymarket.com (markets, events), CLOB https://clob.polymarket.com (prices-history, book), Data API https://data-api.polymarket.com (trades, positions, activity), Binance public klines, Deribit public API https://www.deribit.com/api/v2/public/..., plus WebSearch / WebFetch if your toolset has them. Be polite: <= 5 requests per second, cache to files, never hammer.
- Work ONLY in /private/tmp/claude-501/s/439239089489/scratchpad/research5/<your folder>/ ; do not edit bot/ ; no ssh, no server access, no orders, no pushes, no Telegram.

## Standards (the maker debate taught us these the hard way)
- Every number: n, SE clustered by EVENT (outcomes inside one event are correlated), and a walk-forward or holdout (choose the rule on the earlier half of time, test on the later half). Count the variants you tried. Beware survivorship (only resolved markets are visible), look-ahead (use only prices known at entry) and the "fair-marked vs market-marked" trap: judge by realised outcome and by prices you could really have traded.
- Realistic fills: buys at the ask (if only mid or last price exists, add >= 1-2 c slippage), fees, the 250 ms delay where relevant, and CAPACITY (dollars that were really available at those prices per day).
- For each candidate: dollars per day at $354 and at $2,000, worst day / drawdown, the stake needed for $50 a day, the CHEAPEST decisive test (a paper unit design or a <= $5 live probe) and a kill criterion.
- Two stages to save budget: STAGE 1 screening (<= 12 tool calls): is there plausibly an edge >= +2 % per trade or >= $5 a day at $354? If clearly not, stop and report "no" with the evidence. STAGE 2 only if yes: go deep, <= 40 tool calls in total. Be decisive.

## Output (TEXT, <= 600 words; the harness blocks report files; keep scripts and logs in your folder)
(1) Verdict in 3 lines: is there money in your lane (yes / no / maybe) and how sure. (2) Up to 3 ranked candidates: exact rule; evidence (n, return, t, holdout); $/day at $354 and $2,000; stake for $50/day; tail risk; cheapest test; kill criterion. (3) Dead ends found, with citations (report numbers or your data). (4) Paths of your scripts and logs.
