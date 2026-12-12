# reports/129_tools

Calculations of the 10 Dec debate (report 129) that can be rerun without data. Their inputs are written inside the
scripts, each number next to its source. Run each one from this folder with `python3 -I`.

- `risklib.py` — the honest arithmetic of near-certain bets:
  - `ev`: EV per share and the break-even loss rate;
  - `bound`: exact interval of the loss rate and p against break-even;
  - `multi`: correction for many tried variants;
  - `need`: shares and capital needed for $X a day;
  - `streak`: chance of n entries in a row without a loss.
  - Fee convention as in the bot: 0.07·p·(1−p) on 5m / 15m, 0.01 on 1h / daily.
  - Example: `python3 -I risklib.py bound --k 6 --n 1877 --price 0.99`.
- `month_mc.py` — Monte Carlo of a month of the three live bots at the sizes of 8–10 Dec on a $400 wallet:
  - outputs: $ a day, sd of a day, negative days / weeks / months, the worst day, the chance of a −25 % run;
  - lanes:
    - the early sniper with correlated losses in a slot and the "first loss ends the day" stop;
    - Ступени with the −$36 stop;
    - the Sniper.
  - Example: `python3 -I month_mc.py --sims 20000 --scen all`.
  - Scenario names: central, steps_live_px, steps_hist, no_corr, full_corr, all_calm, all_volatile, bad_month, param_unc,
    no_btc_early, early_30sh, steps_20sh.
- `fifty.py` — the $50-a-day arithmetic. Per lane:
  - EV per share and our shares a day;
  - the shares a day that $50 needs;
  - the market's own flow in our zone and what all takers made there;
  - the wallet that size needs by the 5 % rule.
- `wx_risk.py` — the data risk of the weather race. It runs on raw METAR JSON from the public aviationweather.gov API, any
  file with `rawOb` fields. It reports:
  - the share of SPECI and COR reports;
  - the share of reports with a T group;
  - how often the body's whole °C gives another qualifying degree than the T group.

  Usage: `python3 -I wx_risk.py FILE.json ...`

Not here, kept local: the scripts that read public trades or wallet positions. Wallet addresses never go into the repository.
