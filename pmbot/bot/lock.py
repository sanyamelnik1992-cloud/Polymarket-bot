"""TWAP-lock bot ("L"): in the last minute of each 5m (or 15m) Up/Down window buy the side whose closing Chainlink
TWAP is already (almost) decided while the book still sells it below our probability (reports/44_twap_lock.md).
15m windows use the same rule (Gamma twapLookbackSeconds = 60; 30/30 windows checked on 9 Nov): strike = mean of the
prints in [T-62, T-3], close = mean over [end-62, end-3]. One duration per process (lock.duration); times inside the
closing minute are measured from the anchor Tc = end - 300, so the 5m model and its limits apply unchanged.

Rule (all must hold at the decision moment, window second rel in [rel_lo, rel_hi]):
  * empirical lock probability with the Binance nowcast  p >= theta (0.99) for the side
  * the same model on received Chainlink prints only     p_cl >= agree (0.90)   (no trading on a Binance glitch)
  * expected TWAP - strike in our favour >= dmin_bp (0.5 bp) and the nowcast spot on our side of the strike
  * Binance did not move against us by > adv1_bp in 1 s / adv3_bp in 3 s, and |1 s move| <= jump_bp
  * best ask of the side in [a_min, a_max] and <= p - min_edge - taker fee
Then one FAK buy of `shares` with that limit (paper: matched against the book paper_exec_ms later). One entry per
window, held to resolution. Risk: $ per entry, $ open across windows, daily loss stop, kill file STOP.

lock.zone = "early" (reports/80-81, paper): the same bot decides 1-5 minutes BEFORE the closing TWAP with decide_early():
the leader by z = ln(S / K) / (sigma_1h * sqrt(tau0 + 19.5)) (HourSigma, one hour of 1 s Chainlink returns), bought only
at an ask of 0.985-0.99.

lock.stop_price (zone "early", PAPER only, reports/114 section 8): instead of always holding to resolution, the position is sold
when the best ask of its side falls to stop_price (a reversal): one FAK sale against the bids (PaperTaker.sell), recorded as a
negative entry (shares < 0, cost < 0 = the proceeds), so settle / provisional / open risk need no other change; at the settle
`lock_stop_result` compares the window with what holding would have paid.
"""
import asyncio
import gc
import json
import logging
import math
import os
import time
import tomllib
from collections import deque
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime, timedelta
from statistics import NormalDist
from zoneinfo import ZoneInfo

from ..config import BINANCE_REST, BINANCE_SYMBOL
from ..fees import fee_per_share
from ..gamma import fetch_event, fetch_strike, parse_event, slug_for, window_start
from ..http import get_json
from ..lockmodel import (EARLY_AVG_VAR, TW_LO, BlockSigma, ClSigma, HourSigma, Tables, close_from_prints, early_z, expected_dist_bp,
                         lock_state, minute_sigma, prob_up, second_opinion, strike_from_prints)
from ..pythref import BN_MS as PYTH_BN_MS, PythRef
from . import day_budget
from .feeds import (ClobFeed, binance_feed, binance_futures_feed, chainlink_key, polybolt_feed, pyth_feed, pyth_rebase,
                    rtds_feed)
from .live import BuyPreparationFailed, OrderNotSent
from .paper import PaperBroker
from .state import State, Window, now_ms
from . import quote_trace

log = logging.getLogger("pmbot.lock")


# ------------------------------------------------------------------------------------------------ config
DURATIONS = {300: "5m", 900: "15m", 3600: "1h",     # window length -> slug tag (btc-updown-15m-<start>); 1h = paper only (reports/108)
             14400: "4h",                           # 4h Up/Down "<coin>-updown-4h-<start>": paper only (reports/113)
             86400: "1d"}                           # 1d: the daily Up/Down markets "<coin>-updown-1d-<start>" (zone "early", paper, reports/113)
                                                    # and the daily "<coin> above K" markets of AboveBot (zone "above", reports/109; their
                                                    # own slugs "bitcoin-above-on-december-3-2026")
ET_ANCHORED = (14400, 86400)            # window lengths whose windows start at New York hours, not at multiples of the length (updown_start)
LIVE_DURATIONS = (300, 900)             # the window lengths real money trades freely: the hourly markets were a paper test (reports/107-108)
LIVE_LONG_SHARES = 10                   # reports/139: a live 1h / 4h / 1d unit (early zone) began as a measurement at the exchange
                                        # minimum (5); reports/154 (19 Dec, REAL MONEY, owner: "сделай 2 пункта по красоте и запусти"):
                                        # 10 = the paper twins (1h / 4h / 1d paper 358 windows, live 30, none lost)
ABOVE_ASSETS = ("btc", "eth", "sol", "xrp")   # coins with daily "above K" events (pmbot/bot/above.py; SOL / XRP trade little)
PAPER_ASSETS = ("doge", "bnb", "hype")  # 15m / 5m Up/Down markets exist for them too; no model tables of their own yet
                                        # (Tables.surv falls back to the first asset's tails): paper until measured (reports/73)
_ET = ZoneInfo("America/New_York")


def updown_start(ts, dur):
    """Start (unix s) of the Up/Down window of length `dur` that holds `ts`. The 5m / 15m / 1h windows start at multiples of their length;
    the 4h ones at 00 / 04 / 08 / 12 / 16 / 20 New York time (01 / 05 / ... UTC in winter) and the daily ones at 12:00 New York time
    (17:00 UTC in winter): Gamma, 3 Dec: btc-updown-4h-1796331600 = 3 Dec 21:00 UTC (end 4 Dec 01:00), btc-updown-1d-1796317200 = 3 Dec
    17:00 UTC (end 4 Dec 17:00). On a daylight-saving day such a window is an hour shorter or longer: discover_loop skips it (its end is
    checked against start + dur)."""
    if dur not in ET_ANCHORED:
        return window_start(ts, dur)
    lt = datetime.fromtimestamp(int(ts), _ET)
    if dur == 14400:
        st = lt.replace(hour=lt.hour - lt.hour % 4, minute=0, second=0, microsecond=0)
    else:
        st = lt.replace(hour=12, minute=0, second=0, microsecond=0)
        if st > lt:
            st = (lt - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    return int(st.timestamp())


def next_updown_start(start, dur):
    """Start of the window after the one that starts at `start`. Asked half a window past its end, so a daylight-saving day (a 23 h /
    25 h "1d", a 3 h / 5 h "4h") cannot fold it back onto `start`: on 1 Nov 2026 updown_start(start + 86400) is `start` itself."""
    return updown_start(start + dur + (dur // 2 if dur in ET_ANCHORED else 0), dur)


def _iso_ts(s):
    """Gamma's ISO time ("2026-12-04T01:00:00Z") -> unix s, or None."""
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


PROV_MIN_BP = 0.5        # provisional result with forward-filled prints: |TWAP / strike - 1| must be at least this (bp)
CL_BLIND_S = 120         # reports/158: a unit with execution.cl_blind_alert tells Telegram once when no new Chainlink print came for this
                         # long (cl_blind: the fleet cannot trade, e.g. 21 Dec 2026 from ~17:00 UTC, when PolyBolt began to want a Chainlink
                         # API key) and once when prints are back (cl_back)

SIGMA_GAP_S = 300        # reports/159: a longer hole in the prints starts the one-second volatility over (then min_sigma_prints, 15 min, without an
                         # entry), like HourSigma after an hour: the move of a whole outage is not a return of one second. 23 Dec: two blind
                         # days came back as one jump, sigma 11.6 bp instead of ~0.6, the model would have been too unsure to buy for 2-3 h
PYTH_WARM_S = 960        # reports/159: a cold start on Pyth has no offset, so no price, until three 5-minute strikes are published (13-16 min): by
                         # design, not an outage. allow extra time only while raw Pyth prints arrive


def cl_blind_step(outage_from, newest_ms, now, limit_s=CL_BLIND_S):
    """(outage start or None, event or None). outage_from = the time of the last print before a reported outage, None while prints
    come; newest_ms = the newest Chainlink print time of any coin (or the process start), now = ms."""
    age_s = (now - newest_ms) / 1000
    if outage_from is None:
        return (newest_ms, ("cl_blind", {"age_s": round(age_s)})) if age_s >= limit_s else (None, None)
    if age_s < 10:
        return None, ("cl_back", {"after_s": round((newest_ms - outage_from) / 1000)})
    return outage_from, None


def resolve_cl_feed(feed, env):
    """execution.cl_feed "auto" (reports/159): Chainlink itself as soon as the server has the key, Pyth until then."""
    return feed if feed != "auto" else ("polybolt" if chainlink_key(env) else "pyth")


PUBLISHED_MAX_DEV = 0.2  # lock.strike_published: |ln(priceToBeat / last Chainlink print)| above this is a gross error (another coin, a
                         # unit change), not a price move: such a value is not used (journal `strike_published_bad`)
MIN_BUY_USD = 1.05       # the exchange refuses a marketable BUY under $1 ("invalid amount ... min size: 1"): the insurance of 12 Nov 07:24
                         # (5 shares at 0.11 = $0.55) was refused and the window lost -$4.68 instead of ~0 (reports/69)
STOP_LAST_S = 2.0        # lock.stop_price: no sale in the last seconds of a window (the market closes at its end)
STOP_MIN_SHARES = 0.01   # lock.stop_price: a smaller remainder of a sold position is not sold again
# execution.excess_sell (reports/133): the live FAK BUY is a dollar budget, so a fill far below the cap buys more shares than the bot
# asked for (12 Dec BTC 158 instead of 40 at 0.23 after a reversal, -$38.36 instead of -$9.70; reports/131). Such an excess is sold.
EXCESS_MIN_SHARES = 5    # a smaller excess is kept: the exchange's minimum order is 5 shares
MIN_SELL_USD = 1.05      # and a marketable order under $1 is refused (reports/69: "min size: 1")
EXCESS_SLIP = 0.10       # the sale takes bids down to min(our fill, the best bid we see) - 0.10, never below 0.01
PEER_FUSE = True         # reports/137: the shared day fuse reads the peers' state files; the test suite switches it off (tests/conftest.py),
                         # or a test run on the server would read the REAL files of the day (a losing day failed the deploy gate)
CLOSE_MIN_GAP_S = 0.005  # reports/157: close_react passes at most every 5 ms (a burst of Binance ticks is one pass, the CPU stays bounded)
EXCESS_RETRY_MS = 500    # the bought shares become sellable once the purchase settles on chain (seconds): retry while it is refused
EXCESS_MAX_S = 30.0      # for that reason; give up after this many seconds (and always STOP_LAST_S before the window ends)


@dataclass
class LockCfg:
    assets: list = field(default_factory=lambda: ["btc", "eth", "sol", "xrp"])
    theta: float = 0.99
    agree: float = 0.90
    bn_agree: float = 0.0                # zone "close", taker (reports/167): the SECOND OPINION. > 0: a signal is bought only when Binance alone
                                         # - its own mids of the closing seconds against its own mean of the opening minute, the same model -
                                         # gives the side at least this p. Real 15m buys of 11 Nov - 21 Dec: >= 0.90 156 / 4 lost / +5.7 c a share,
                                         # below 105 / 11 / -0.4 c (on the 5m bot's buys it did not separate). No Binance strike = no entry.
                                         # 0 = off; the value (`p_bn`) is journalled with every signal either way
    dmin_bp: float = 0.5
    adv1_bp: float = 1.0
    adv3_bp: float = 2.0
    jump_bp: float = 5.0
    a_min: float = 0.50
    a_max: float = 0.98
    min_edge: float = 0.005
    rel_lo: float = 240.0
    rel_hi: float = 299.5
    shares: float = 5.0
    max_entries_per_window: int = 1
    retry_ms: int = 1000
    cl_max_age_ms: int = 2600
    bn_max_age_ms: int = 1500
    bn_reference_ms: int = 999         # offset from Chainlink timestamp. 0 = timestamp, 999 = legacy end of second
    book_max_age_ms: int = 4000
    min_sigma_prints: int = 900          # 15 min of Chainlink prints before sigma is trusted (restored after restarts)
    strike_tol_bp: float = 0.3           # maximum deviation for strike_block and 15m with strike_published
    strike_block: bool = False           # block excessive strike deviation on longer markets too
    strike_published: bool = False       # accept a plausible priceToBeat when local opening prints are missing.
                                         # On 15m compare before entry, reject mismatches above tolerance, and require
                                         # agreement on direction and price when both estimates are available.
    tables: str = "config/lock_tables.npz"
    tick_ms: int = 50
    close_react: bool = False            # reports/157 (zone "close", taker): decide at once, not up to tick_ms later, when a coin with an
                                         # enterable closing minute gets a new Binance mid or a new Chainlink print, or its favoured side
                                         # gets an ask at or under the tier price (the windows of the races lost since 16 Nov won 103 of 106).
                                         # Only the moment of the decision changes, never the decision; tick_ms stays the fallback
    duration: int = 300                  # window length in s: 300 (5m markets), 900 (15m), 3600 (1h; paper only, reports/108), 14400 (4h) or
                                         # 86400 (1d; both paper only, reports/113). The decision times stay "seconds after end - 300": a 1h
                                         # window is decided from rel_lo = -600 (900 s before the end), the 4h / 1d units from -6900 (2 h before)
    entry: str = "taker"                 # "taker": FAK at the ask (L); "maker": resting bid for the decided side (LM)
    tiers: list = field(default_factory=list)   # [[p_min, ask_max], ...]: the lower the model probability, the cheaper the ask must
                                         # be (L3, reports/47). Empty = the plain rule (p >= theta, ask <= min(a_max, p - edge - fee))
    sigma_floor_bp: float = 0.0          # the model never uses a 1 s sigma below this (bp). The EWMA sigma of a calm market
                                         # (0.1-0.3 bp) makes a 1-2 bp lead look decided. Replay 7-10 Nov with the live limits and
                                         # Gamma outcomes: 0.5 bp -> 110 entries, 3 lost, +$32 (plain L3: 262, 13 lost, +$46); with
                                         # fills 0.5 s late +$27 vs +$23 (reports/52). 0 = off
    floor_free_p: float = 0.0            # with a sigma floor: a side the UNFLOORED model gives >= this (0.99) is judged by the
                                         # unfloored model, i.e. the original L rule. The floor moved those states into the
                                         # cheaper tiers and lost them: 57 entries, 0 lost on 7-10 Nov (reports/55). 0 = off
    shock_bp: float = 0.0                # no entry while a 3 s Binance move larger than this (bp, either way) ended within the
    shock_s: float = 10.0                # last shock_s seconds: after a jump the 15-minute sigma is stale and the price often
                                         # snaps back (live loss 10 Nov 10:25: -2.9 bp in 3 s, entry 3 s later). 0 = off
    shock_sigmas: float = 0.0            # > 0: the pause threshold grows with volatility, max(shock_bp, shock_sigmas * sigma * sqrt(3))
                                         # with the model's 1 s sigma. A fixed 2.5 bp is a shock at sigma 0.5 bp but an ordinary 3 s
                                         # move at sigma 2 bp: on 10 Nov from 13:00 UTC the pause was on 50-95 % of the time and
                                         # live made no entry for hours (reports/58). 0 = the fixed threshold
    late_tier_rel: float = 0.0           # > 0: tiers with a probability below late_tier_p count only from this window second on.
    late_tier_p: float = 0.95            # With 40-57 closing prints still unknown a 0.90-0.95 model is wrong too often: tapes 1-9 Nov,
                                         # the bottom tier entered before second 260: 189 entries, 14 lost, +1.5 c a share; from 260 on:
                                         # 75 entries, 2 lost, +6 c; live 9-10 Nov: 4 of the 5 losses were such early entries (reports/60). 0 = off, and it is off in every config
    hedge_p: float = 0.0                 # > 0: insurance on a reversal (reports/64). After an entry, when the same model (without the entry
                                         # filters) favours the OTHER side with p >= hedge_p and that side sells at <= p - hedge_margin, buy as
                                         # many whole shares of it as the position holds (FAK, once per window). Both sides held pay `shares` at
                                         # the end: the window ends at about shares * (1 - entry - insurance) instead of -$4.7. 0 = off
    hedge_margin: float = 0.20           # right after a reversal the model is over-sure (p 0.80 on average, the other side won 63 % of 70
                                         # purchases on 7-11 Nov): insure only at a fair price
    hedge_slip: float = 0.02             # the order's cap is at most the seen ask + this: a live FAK is a dollar budget, so a cap far above
                                         # the ask would buy more shares than the position holds (a bet, not insurance)
    hedge_min_shares: float = 0.0        # > 0: no insurance for a position smaller than this (reports/74). The exchange minimum of a
                                         # marketable BUY ($1) turns the insurance of a 2-share entry ($1.86) into 4-6 shares of the other
                                         # side: a counter-bet 2-3x the position. Live 14-15 Nov: both fills were such bets on entries
                                         # that WON (-$1.27, -$1.41); a 2-share loss is -$1.87 at worst, the size is its insurance
    big_shares: float = 0.0              # > 0: an entry whose model p >= big_shares_p buys this many shares instead of `shares` (reports/67:
                                         # where the bot buys, the 0.97 / 0.99 tiers earned +3.7 / +2.9 c a share in both halves of 7-11 Nov
                                         # and lost ~1 in 60; with the insurance their rare loss is the one most often cut). 0 = off
    big_shares_p: float = 0.97
    big_calm_s: float = 0.0              # > 0: big_shares only when no Binance guard (GUARD_WHYS) blocked this window in the last
                                         # big_calm_s seconds, else `shares` (reports/71: both 10-share losses, 10 Nov 23:49 and 13 Nov
                                         # 20:49, were bought 1.2-1.3 s after a binance_against block, the move still 1.2-1.7 bp / 3 s
                                         # against; live + twins 10-13 Nov, p >= 0.97: 12 such windows, 2 lost, vs 29 / 0). 0 = off
    big_late_rel: float = 0.0            # > 0: an entry at window second >= this buys big_shares whatever its tier (reports/73: late
                                         # entries are the cleanest group in every sample: 15m live + twin 16 / 0 lost, 5m 59 / 1,
                                         # tapes of 1-9 Nov 61 / 0, at ~0.90 where break-even is ~9 % lost). 0 = off
    asset_shares: dict = field(default_factory=dict)   # coin -> its FULL size when smaller than the rule's (reports/124, owner 8 Dec:
                                         # "подними лимиты рабочим стратегиям по максимуму": the sizes went up only on the coins with
                                         # a proven edge; the others keep the size they had). Every size of the rule scales by the same
                                         # fraction, in whole shares: {xrp = 10} with big_shares 40 / shares 20 = 10 / 5. {} = off
    asset_band: dict = field(default_factory=dict)     # zone "early" (reports/126): coin -> [ask_lo, a_max], the coin's own price band
                                         # in place of [ask_lo, a_max]. Live: ETH / SOL / XRP take the 0.98 floor (96 days: 42 more
                                         # windows, 0 lost, and cheaper first fills), BTC and the paper coins DOGE / BNB / HYPE keep
                                         # 0.985-0.99 (BTC at a 0.98 floor: 4 of 105 new windows lost; BNB 2 of 43). The night check
                                         # found BTC 0.991-0.995 (first pass) weak: the gap is Sep-Oct only, it gives ~$1 a day back
                                         # in Nov-Dec, chosen among many splits. A cap off the 0.01 grid goes out with 3 decimals only
                                         # when the market's tick is 0.001 (prices above 0.96), else on the 0.01 grid. {} = off
    asset_entries: dict = field(default_factory=dict)  # zone "early" (reports/126): coin -> its own max entries a window, below
                                         # max_entries_per_window. BTC 1: its top-ups at 0.985-0.99 (77 % at exactly 0.990) lost money
                                         # in both halves of 96 days (364 fills, 4 lost, -0.30 c a share); ETH / SOL / XRP top-ups
                                         # earned (+0.6-0.7 c). {} = every coin takes max_entries_per_window
    asset_bn_z: dict = field(default_factory=dict)     # zone "early" (reports/141): coin -> the Binance confirmation it needs: the
                                         # same lead measured on Binance alone, z_bn = ln(S_bn / K_bn) / (sigma_m * sqrt(tau0 + 19.5))
                                         # with K_bn = mean of the Binance mids of the strike seconds and sigma_m from the 60 s returns
                                         # of the last hour (1-minute closes), must be >= this on the side bought, on top of the
                                         # Chainlink z. The Chainlink 1 s sigma moves less per second than the price per minute, so
                                         # Chainlink z 4 let in signals as weak as Binance z_bn 2.0 (today's SOL loss; live 30 Nov -
                                         # 14 Dec: 63 of 161 ETH / SOL / XRP entries under 2.7, both losses among them). Public
                                         # purchases at 0.98-0.99, 16 Oct - 13 Dec, live limits: under 2.7 loses 1-1.5 %, from 2.7
                                         # 0.24-0.55 % (break-even ~1 %); money peaks at 2.6-2.9 in both months. Checked after
                                         # everything else, so a 'bn_z' record = a signal with a seller in the band that this blocked.
                                         # Inputs come from a side loop (REST 1-minute klines, the strike from the bot's own Binance
                                         # seconds or 1 s klines), never from the decision path; missing inputs block a listed coin
                                         # ('bn_z_na'). {} = off (no REST calls, decide_early unchanged)
    zone: str = "close"                 # "close": the closing-minute model above (rel_lo..rel_hi inside the closing TWAP).
                                         # "early" (reports/80-81, the competitor's timing): decide BEFORE the closing TWAP, 1-5 min
                                         # before the end, when sellers at 0.99 still stand (in the last minute they are gone: 0.995+).
                                         # Signal: the leader by z = ln(S / K) / (sigma_1h * sqrt(tau0 + 19.5)) >= z_min, the same z on
                                         # received Chainlink prints only >= z_agree, the Binance guards; bought only at an ask in
                                         # [ask_lo, a_max] = 0.985-0.99. One FAK at a_max, held to resolution
    z_min: float = 3.0
    z_agree: float = 2.5
    ask_lo: float = 0.985                # early: a cheaper seller is skipped, he knows more (5m z >= 3: 0.99 -> 2151 / 7 lost, 0.98 ->
                                         # 223 / 5, 0.97 -> 77 / 5, reports/80)
    sigma_window_s: float = 3600.0       # early: sigma = rms of the 1 s Chainlink returns of the last hour (HourSigma)
    min_sigma_s: float = 1800.0          # early: seconds of returns before that sigma is trusted (restored from the state file)
    # "fair" (reports/83, paper): the book lags Binance. Fair value of a side = Phi(z) with z = ln(S_bn / K_bn) / (sigma_bn *
    # sqrt(tau0 + 19.5)), S_bn = Binance mid now, K_bn = mean of the Binance mids of [T-62, T-3], sigma_bn = rms of 10 s Binance
    # returns over the last hour per 1 s (BlockSigma); buy the side whose ask is >= fair_edge below its fair value, FAK capped at
    # fair - fair_edge, held to resolution. All taker buys of 9-16 Nov (5m, Binance taken 2 s BEFORE the trade): the book >= 15 c
    # below fair -> +36 % of the money at resolution, 8 of 8 days positive, 4 409 different wallets took those asks.
    fair_edge: float = 0.15
    fair_pmin: float = 0.05
    fair_pmax: float = 0.95
    fair_sigma_s: float = 3600.0
    fair_min_sigma_s: float = 1800.0
    fair_feed: str = "spot"              # "spot": Binance spot bookTicker; "futures": Binance USD-M perpetuals (the A/B of reports/83
                                         # section 8: perpetuals are where price discovery happens first; strike and sigma then come from
                                         # the futures mids too, so the spot / perp basis cancels)
    fair_react_bp: float = 0.0           # > 0: decide at once when the signal mid of a coin moved this many bp since that coin's last
                                         # decision (Binance tick -> decision without waiting up to tick_ms); 0 = only every tick_ms
    fair_max_sig_age_ms: int = 0         # > 0: act only when the last Binance move is at most this old at the decision (a fresh lag;
                                         # paper at the live delay 22 Nov: decided < 0.1 s after the tick +$23 on 58, older -$9 on 41)
    fair_gap_s: float = 0.0              # seconds after a fill before the next entry of the same window (max_entries_per_window > 1):
                                         # a new lag, not the rest of the same stale ask (reports/83 section 12: on 18-21 Nov the 2nd and
                                         # 3rd entries 15 s apart earned like the first, +34 % / +43 % of the money). Zone "above": the
                                         # seconds between the entries of one strike (60 in the replay of reports/109). Zone "early"
                                         # (reports/126, top-ups): the seconds after a fill before the next entry of the window, which
                                         # asks only what is missing to the coin's full size (96 days: 2nd entries 2 lost of 941)
    day_z: dict = field(default_factory=dict)          # zone "daily" (reports/162, pmbot/bot/daily.py): market family ("above" / "range") -> z_min;
                                         # a family that is not listed is not traded
    day_edge: float = 0.005              # zone "daily": the ask must be this much below the chance by history, after the fee
    day_p_min: float = 0.0               # zone "daily": and the chance by history itself must be at least this (reports/163), 0 = off
    day_fav_min: float = 0.0             # > 0, zone "daily", PAPER only (reports/163): also buy favourites offered in [day_fav_min, ask_lo) when
    day_fav_edge: float = 0.08           # ... the ask is at least this much below the chance by history after the fee (no z rule there)
    day_table: str = "config/daily_tables.npz"         # zone "daily": P(move until 12:00 ET <= z) by minutes left (reports/162_tools/build_table.py)
    day_sigma: str = ""                  # zone "daily": the sigma day_table was built with. "" = the larger of the 6 h and 0.87 x the 1 h minute
                                         # returns (the last 2 h); "geo", PAPER only (reports/166) = the geometric mean of 1 h, 6 h, 24 h and 7 days,
                                         # for the bets 2-8 h before the end (config/daily_long_tables.npz)
    slow_sigma_h: float = 6.0            # zone "above" (reports/109): sigma = max(the 60 s Binance returns of the last slow_sigma_h hours,
                                         # the 1 s ones of sigma_window_s); the daily markets look up to 2 h ahead, 1 s returns understate that
    stop_price: float = 0.0              # > 0, zone "early", PAPER only (reports/114 section 8, owner 4 Dec: "Делай"): sell a held position
                                         # when the market has turned against it = the best ask of our side is at or below this price (a seller
                                         # of our side at <= 0.80 no longer believes in it; the bid alone can flicker when makers pull). One FAK
                                         # sale of all held shares against the bids (paper: paper_exec_ms later), retried every retry_ms while it
                                         # holds, until the end of the window. Public tape 9 Nov - 1 Dec, the early rule, stop at 0.80: 16 sales, 12
                                         # of them winners, +$64 -> +$83 at 24 shares, worst window -$24 -> -$9.5; on 5m BOOKS (reports/81) the same
                                         # exit was worse than holding: paper on live 15m books decides. 0 = off (held to resolution)
    stop_slip: float = 0.15              # the sale's floor = the best ask at the decision - stop_slip: the bids are hit down to 15 c under the
                                         # asks, never into a bid side that makers pulled far below the price (that is a book without buyers)
    # zone "touch" (reports/120, PAPER, pmbot/bot/touch.py TouchBot): the "What price will <coin> hit" ladders. A Binance trade at or beyond
    # a strike decides YES while the market stays open ~12 min: buy YES at the asks <= a_max at once (a race: no taker delay there)
    touch_near_bp: float = 150.0         # the books of the untouched strikes within this distance of the last Binance trade are followed
    touch_kinds: list = field(default_factory=lambda: ["d", "w", "m"])    # the ladders: daily, weekly, monthly


@dataclass
class LockRisk:
    max_usd_per_entry: float = 5.0
    max_open_usd: float = 10.0           # cost of entries in windows not resolved yet (all assets end together)
    daily_loss_limit: float = 5.0        # realized + provisional losses of the UTC day
    max_open_entries: int = 0            # > 0: at most this many windows with an open position or an order in flight (reports/67: live stays
                                         # "one entry at a time" now that max_open_usd fits a 10-share entry). 0 = the $ limit only
    kill_file: str = "STOP"
    state_file: str = ""
    resume_next_day: bool = True         # idle after the day stop and trade again from 00:00 UTC (paper; the live lock units since 13 Dec,
                                         # reports/134); False: the process exits and a human starts it (/restart) on another day
    hold_streak: int = 0                 # > 0: the stop of the hold_streak-th UTC day in a row does not lift by itself (the process exits,
                                         # /restart); live with resume_next_day needs it (2: the second stop day in a row waits for a human)
    peer_state_files: list = field(default_factory=list)   # reports/137: the state files of the OTHER real-money lock units (same wallet)
    peer_loss_limit: float = 0.0         # > 0: no new entry while this unit's day PnL + the peers' day PnL <= -peer_loss_limit (the shared
                                         # day fuse: one big loss anywhere pauses every unit until 00:00 UTC). It only blocks entries: no
                                         # kill, no stop streak, open positions settle as usual. 0 = off
    peer_budget: str = "off"            # observe or enforce the same limit before sending a live buy
    max_request_shares: int = 0         # live FAK size ceiling even after a profit. The actual fill can have more shares.
    capital_since: str = ""            # beginning of the shared capital history, never advanced on restart
    capital_limit: float = 0.0         # from the best combined UTC close, zero preserves the initial peer_loss_limit basis
    peer_open_limit: float = 0.0       # simultaneous open and unknown risk across all settlement dates
    profit_only: bool = False          # require settled group profits to cover the entire risk of this new order
    min_signal_p: float = 0.0          # additional live close-tier floor, applied to the weaker of the two strikes


@dataclass
class LockExec:
    mode: str = "paper"
    paper_exec_ms: int = 300             # our ~60-90 ms to the exchange + its 150 ms taker delay, rounded up
    paper_place_ms: int = 60             # maker: bid goes live (live 8 Nov: place median 52-62 ms)
    paper_cancel_ms: int = 50            # maker: cancel takes effect (cancel median 40-49 ms)
    paper_honest: bool = False           # Мейкер (FairMaker) only, reports/110: the paper broker behaves like the live exchange did in the
                                         # live maker tests (pmbot/bot/paper.py HonestPaperBroker: answer times by the Binance move, the bot
                                         # waits for each answer, a cleared level takes our bid, fills known 0.5-1.9 s late, post-only
                                         # refusals); paper_place_ms / paper_cancel_ms are not used then
    paper_latency: str = "old"           # reports/155: the honest broker's answer-time tables, "old" (the live tests of 26 Nov - 2 Dec)
                                         # or "nex" (the NEX engine, latency probe of 19 Dec); only with paper_honest
    cl_feed: str = "rtds"                # Chainlink prints: "rtds" (legacy socket), "polybolt" (new, ~0.25 s earlier, needs the
                                         # CLOB credentials) or "both" (first arrival wins, RTDS is the fallback; reports/57).
                                         # reports/159: "pyth" = Pyth prints of the same socket (no Chainlink API key) moved onto the
                                         # Chainlink scale with the published strikes (pmbot/pythref.py), the strike only as published;
                                         # "auto" = polybolt when PMBOT_CHAINLINK_API_KEY is set, else pyth (read once at the start)
    pyth_max_shares: int = 0             # reports/159: > 0 = the most shares of one entry while the unit runs on Pyth prices (it only makes
                                         # an entry smaller; on Chainlink's own prices the sizes of [lock] apply unchanged). 0 = no cap
    pyth_journal: bool = False           # reports/160, PAPER: journal the raw Pyth prints minute by minute (`pyth_prints`), so that
                                         # scripts/pyth_check.py can repeat the check of reports/159 on the unit's own journal (one unit)
    cl_blind_alert: bool = False         # reports/158: journal cl_blind / cl_back (Telegram in live) when Chainlink prints stop for
                                         # CL_BLIND_S and when they are back; on in ONE live unit (lock15_live) so a fleet outage is one message
    excess_sell: bool = False            # reports/133, LIVE taker entries: the shares a dollar-budget FAK bought beyond the planned count
                                         # (a fill far below the cap, i.e. the market turned while the order flew) are sold at once
                                         # (EXCESS_*); paper fills never exceed the order, so a paper twin is unaffected


@dataclass
class LockConfig:
    lock: LockCfg = field(default_factory=LockCfg)
    risk: LockRisk = field(default_factory=LockRisk)
    execution: LockExec = field(default_factory=LockExec)
    journal_dir: str = "data/journal-lock"


def _apply(obj, data, path=""):
    names = {f.name for f in fields(obj)}
    for k, v in data.items():
        if k not in names:
            raise ValueError(f"unknown config key: {path}{k}")
        cur = getattr(obj, k)
        if hasattr(cur, "__dataclass_fields__"):
            _apply(cur, v, f"{path}{k}.")
        elif isinstance(cur, bool):
            if not isinstance(v, bool):
                raise ValueError(f"{path}{k} must be true/false")
            setattr(obj, k, v)
        elif isinstance(cur, (int, float)):
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise ValueError(f"{path}{k} must be a number")
            if isinstance(cur, int) and isinstance(v, float) and not v.is_integer():
                raise ValueError(f"{path}{k} must be an integer")
            setattr(obj, k, type(cur)(v))
        else:
            setattr(obj, k, v)


DAILY_LIVE_SHARES = 10      # reports/162: the live daily bot is a test of the method on real fills; anything bigger is the owner's decision
DAILY_LIVE_OPEN = 60.0       # ... at most this much in the market at once (the simulated stage was $40)
DAILY_LIVE_LOSS = 40.0       # ... and never more than this below the best day close since risk.capital_since


def _check_daily(c, r, e):
    """lock.zone = "daily" (pmbot/bot/daily.py DailyBot, reports/161-162): the 12:00 ET "above K" and range markets priced by history."""
    if c.duration != 86400:
        raise ValueError("lock.zone = 'daily': lock.duration must be 86400 (one window per market and day)")
    if c.day_sigma not in ("", "geo") or (c.day_sigma and (e.mode != "paper" or c.day_fav_min)):
        raise ValueError("lock.zone = 'daily': day_sigma is \"\" or \"geo\" (paper only, without day_fav_min; reports/166)")
    first, last = (-28500, -6900) if c.day_sigma else (-6900, 240)
    if not first <= c.rel_lo < c.rel_hi <= last:
        raise ValueError(f"lock.zone = 'daily': {first} <= rel_lo < rel_hi <= {last} (the hours its table covers; the replays left out the last minute)")
    if not isinstance(c.day_z, dict) or not c.day_z or any(
            m not in ("above", "range") or isinstance(z, bool) or not isinstance(z, (int, float)) or not 2 <= z <= 10
            for m, z in c.day_z.items()):
        raise ValueError("lock.zone = 'daily': day_z = {above = z, range = z}, 2 <= z <= 10, at least one family")
    if not (0.9 <= c.a_min <= c.ask_lo <= c.a_max <= 0.99 and 0 <= c.day_edge <= 0.05 and c.day_table):
        raise ValueError("lock.zone = 'daily': 0.9 <= a_min <= ask_lo <= a_max <= 0.99, 0 <= day_edge <= 0.05 and a day_table")
    if not 0 <= c.day_p_min <= 0.999:
        raise ValueError("lock.zone = 'daily': 0 <= day_p_min <= 0.999")
    if c.day_fav_min and (e.mode != "paper" or not (0.5 <= c.day_fav_min < c.ask_lo and 0.01 <= c.day_fav_edge <= 0.2)):
        raise ValueError("lock.day_fav_min (the cheaper favourites, reports/163) is paper only: 0.5 <= day_fav_min < ask_lo, 0.01 <= day_fav_edge <= 0.2")
    if not (600 <= c.sigma_window_s <= 7200 and 60 <= c.min_sigma_s <= c.sigma_window_s and c.slow_sigma_h == 6):
        raise ValueError("lock.zone = 'daily': 600 <= sigma_window_s <= 7200, 60 <= min_sigma_s <= sigma_window_s, slow_sigma_h = 6 "
                         "(the sigma the table was built with)")
    if c.tiers or c.hedge_p or c.big_shares or c.asset_shares or c.entry != "taker" or c.max_entries_per_window != 1 or c.stop_price \
            or e.excess_sell:
        raise ValueError("lock.zone = 'daily': one taker entry a market, held to the end: no tiers / insurance / big_shares / asset_shares / sales")
    if any(a not in ABOVE_ASSETS for a in c.assets):
        raise ValueError(f"lock.zone = 'daily': assets must be in {list(ABOVE_ASSETS)}")
    if c.shares < 5 or not float(c.shares).is_integer():
        raise ValueError("lock.zone = 'daily': whole shares, at least the exchange's minimum of 5")
    if e.mode != "live":
        return
    if not (c.shares <= DAILY_LIVE_SHARES and r.max_request_shares and r.max_request_shares <= DAILY_LIVE_SHARES
            and r.max_usd_per_entry <= DAILY_LIVE_SHARES and r.max_open_usd <= DAILY_LIVE_OPEN and c.day_edge >= 0.005 and c.day_p_min >= 0.99
            and all(z >= 2.5 for z in c.day_z.values()) and c.a_min >= 0.95):
        raise ValueError(f"lock.zone = 'daily' live: <= {DAILY_LIVE_SHARES} shares (max_request_shares too), max_usd_per_entry <= "
                         f"{DAILY_LIVE_SHARES}, max_open_usd <= {DAILY_LIVE_OPEN:g}, day_z >= 2.5, day_edge >= 0.005, day_p_min >= 0.99, asks >= 0.95 (reports/162, 163)")
    if not (r.peer_budget == "enforce" and not r.peer_state_files and r.capital_since and 0 < r.capital_limit <= DAILY_LIVE_LOSS
            and 0 < r.peer_open_limit <= DAILY_LIVE_OPEN and 0 < r.peer_loss_limit <= DAILY_LIVE_LOSS
            and r.daily_loss_limit <= DAILY_LIVE_LOSS):
        raise ValueError("lock.zone = 'daily' live: its own enforced budget: peer_budget = 'enforce', no peer_state_files, capital_since, "
                         f"capital_limit / peer_loss_limit / daily_loss_limit <= {DAILY_LIVE_LOSS:g}, 0 < peer_open_limit <= {DAILY_LIVE_OPEN:g}")
    if os.path.dirname(os.path.normpath(r.state_file)) in ("", ".", os.path.join("data", "state")):
        raise ValueError("lock.zone = 'daily' live: risk.state_file needs its own directory (day_budget locks per directory: this bot must "
                         "never make the 15m bots wait)")


HOUR_LIVE_SHARES = 5         # reports/164 section 7: the first live stage of the hourly ladders is a measurement on the exchange's smallest order
HOUR_LIVE_OPEN = 20.0        # ... at most this much in the market at once (the simulated stage: $12)
HOUR_LIVE_LOSS = 40.0        # ... and the whole test never costs more than this


def _check_hour(c, r, e):
    """lock.zone = "hour" (pmbot/bot/hours.py HourBot, reports/164): the hourly "above K" ladders of BTC and ETH priced by history. Real money only
    inside the caps of the first stage; starting it is the owner's decision."""
    if c.duration != 3600 or not -3300 <= c.rel_lo < c.rel_hi <= 180:
        raise ValueError("lock.zone = 'hour': duration 3600, -3300 <= rel_lo < rel_hi <= 180 (the table covers 60 .. 2 min before the end)")
    if not (0.02 <= c.a_min < c.a_max <= 0.99 and 0.01 <= c.fair_edge <= 0.2 and c.day_table and c.slow_sigma_h == 6):
        raise ValueError("lock.zone = 'hour': 0.02 <= a_min < a_max <= 0.99 (asks), 0.01 <= fair_edge <= 0.2, a day_table, slow_sigma_h = 6")
    if any(a not in ("btc", "eth") for a in c.assets):
        raise ValueError("lock.zone = 'hour': only btc and eth have hourly ladders")
    if c.shares < 5 or not float(c.shares).is_integer():
        raise ValueError("lock.zone = 'hour': whole shares, at least the exchange's minimum of 5")
    if c.tiers or c.hedge_p or c.big_shares or c.asset_shares or c.entry != "taker" or c.stop_price or e.excess_sell or \
            not 1 <= c.max_entries_per_window <= 5 or not 5 <= c.fair_gap_s <= 600:
        raise ValueError("lock.zone = 'hour': 1-5 taker orders a market at least 5 s apart, held to the end")
    if e.mode != "live":
        return
    if not (c.shares <= HOUR_LIVE_SHARES and r.max_request_shares == HOUR_LIVE_SHARES and c.max_entries_per_window == 1
            and r.max_usd_per_entry <= HOUR_LIVE_SHARES and r.max_open_usd <= HOUR_LIVE_OPEN and c.fair_edge >= 0.03
            and c.a_min * c.shares >= MIN_BUY_USD - 1e-9 and c.a_min >= 0.2 and c.a_max <= 0.8):
        raise ValueError(f"lock.zone = 'hour' live: {HOUR_LIVE_SHARES} shares (max_request_shares too), one order a market, max_usd_per_entry <= "
                         f"{HOUR_LIVE_SHARES}, max_open_usd <= {HOUR_LIVE_OPEN:g}, fair_edge >= 0.03, asks 0.20-0.80 and a_min x shares >= "
                         f"{MIN_BUY_USD} (the exchange refuses a BUY under $1)")
    if not (r.peer_budget == "enforce" and not r.peer_state_files and r.capital_since and 0 < r.peer_loss_limit <= HOUR_LIVE_LOSS
            and 0 <= r.capital_limit <= HOUR_LIVE_LOSS and 0 < r.peer_open_limit <= HOUR_LIVE_OPEN and r.daily_loss_limit <= HOUR_LIVE_LOSS):
        raise ValueError("lock.zone = 'hour' live: its own enforced budget: peer_budget = 'enforce', no peer_state_files, capital_since, "
                         f"peer_loss_limit (from the start of the test) / capital_limit / daily_loss_limit <= {HOUR_LIVE_LOSS:g}, "
                         f"0 < peer_open_limit <= {HOUR_LIVE_OPEN:g}")
    if os.path.dirname(os.path.normpath(r.state_file)) in ("", ".", os.path.join("data", "state")):
        raise ValueError("lock.zone = 'hour' live: risk.state_file needs its own directory (day_budget locks per directory: this bot must "
                         "never make the 15m bots wait)")


OWN_BUDGET_ZONES = ("daily", "hour")     # live units with their own test money instead of the fleet's shared budget (reports/162, 164)


def load_lock_config(path=None, overrides=None):
    cfg = LockConfig()
    if path:
        with open(path, "rb") as f:
            _apply(cfg, tomllib.load(f))
    if overrides:
        _apply(cfg, overrides)
    c, r, e = cfg.lock, cfg.risk, cfg.execution
    if e.mode not in ("paper", "live"):
        raise ValueError("execution.mode must be 'paper' or 'live'")
    if e.cl_feed not in ("rtds", "polybolt", "both", "pyth", "auto"):
        raise ValueError("execution.cl_feed must be 'rtds', 'polybolt', 'both', 'pyth' or 'auto'")
    if e.pyth_max_shares and e.pyth_max_shares < 5:
        raise ValueError("execution.pyth_max_shares: 0 (off) or >= 5 (the exchange's minimum)")
    if e.pyth_journal and e.mode != "paper":
        raise ValueError("execution.pyth_journal is for paper units")
    if e.paper_latency not in ("old", "nex") or (e.paper_latency != "old" and (not e.paper_honest or e.mode != "paper")):
        raise ValueError("execution.paper_latency: 'old' or 'nex', and 'nex' only on the honest paper broker (reports/155)")
    if c.bn_reference_ms not in (0, 999):
        raise ValueError("lock.bn_reference_ms must be 0 or 999")
    if not 0.5 < c.agree <= c.theta < 1:
        raise ValueError("lock: 0.5 < agree <= theta < 1")
    if not 0 < c.a_min < c.a_max < 1:
        raise ValueError("lock: 0 < a_min < a_max < 1")
    if c.zone not in ("close", "early", "fair", "above", "range", "touch", "daily", "hour"):
        raise ValueError("lock.zone must be 'close', 'early', 'fair', 'above', 'range', 'touch', 'daily' or 'hour'")
    if c.day_z and c.zone != "daily":
        raise ValueError("lock.day_z is for lock.zone = 'daily'")
    if c.zone == "touch":
        # reports/120: the touch ladders (pmbot/bot/touch.py TouchBot, scripts/run_lock.py), PAPER only
        if e.mode != "paper":
            raise ValueError("lock.zone = 'touch' is paper only (reports/120)")
        if c.duration != 86400:
            raise ValueError("lock.zone = 'touch': lock.duration must be 86400 (not used: every ladder has its own period)")
        if not (0.5 < c.a_max <= 0.995 and 10 <= c.touch_near_bp <= 2000):
            raise ValueError("lock.zone = 'touch': 0.5 < a_max <= 0.995 and 10 <= touch_near_bp <= 2000")
        if not c.touch_kinds or any(k not in ("d", "w", "m") for k in c.touch_kinds):
            raise ValueError("lock.zone = 'touch': touch_kinds from 'd', 'w', 'm'")
        if c.tiers or c.hedge_p or c.big_shares or c.entry != "taker" or c.max_entries_per_window != 1 or c.stop_price:
            raise ValueError("lock.zone = 'touch': one taker entry per strike, no tiers / insurance / big_shares / sale")
        if any(a not in ABOVE_ASSETS for a in c.assets):
            raise ValueError(f"lock.zone = 'touch': assets must be in {list(ABOVE_ASSETS)}")
    elif c.zone in ("above", "range"):
        # reports/109: the daily "<coin> above K on <date>" markets (pmbot/bot/above.py AboveBot, scripts/run_lock.py), PAPER only;
        # reports/121: zone "range" = the 12:00 ET range buckets of the same candle (pmbot/bot/buckets.py RangeBot), the same checks
        if e.mode != "paper":
            raise ValueError(f"lock.zone = '{c.zone}' is paper only (reports/109, reports/121)")
        if c.duration != 86400:
            raise ValueError("lock.zone = 'above': lock.duration must be 86400 (one window per strike and day)")
        if not -21300 <= c.rel_lo < c.rel_hi <= 295:
            raise ValueError("lock.zone = 'above': -21300 <= rel_lo < rel_hi <= 295 (seconds after end - 300: at most 6 h before the end)")
        if not (2 <= c.z_min <= 10 and c.a_min <= c.ask_lo <= c.a_max):
            raise ValueError("lock.zone = 'above': 2 <= z_min <= 10 and a_min <= ask_lo <= a_max")
        if not (600 <= c.sigma_window_s <= 7200 and 60 <= c.min_sigma_s <= c.sigma_window_s and 1 <= c.slow_sigma_h <= 24):
            raise ValueError("lock.zone = 'above': 600 <= sigma_window_s <= 7200, 60 <= min_sigma_s <= sigma_window_s, "
                             "1 <= slow_sigma_h <= 24")
        if c.tiers or c.hedge_p or c.big_shares or c.entry != "taker" or not 1 <= c.max_entries_per_window <= 10:
            raise ValueError("lock.zone = 'above': taker entries (1-10 per strike and day), no tiers / insurance / big_shares")
        if not 0 <= c.fair_gap_s <= 3600 or (c.max_entries_per_window > 1 and c.fair_gap_s < 5):
            raise ValueError("lock.zone = 'above': 0 <= fair_gap_s <= 3600, and >= 5 when max_entries_per_window > 1")
        if any(a not in ABOVE_ASSETS for a in c.assets):
            raise ValueError(f"lock.zone = 'above': assets must be in {list(ABOVE_ASSETS)}")
    elif c.zone == "daily":
        _check_daily(c, r, e)
    elif c.zone == "hour":
        _check_hour(c, r, e)
    elif c.duration == 86400 and c.zone != "early":
        raise ValueError("lock.duration = 86400 is for the daily 'above' markets (lock.zone = 'above') or the daily Up/Down markets "
                         "(lock.zone = 'early', paper, reports/113)")
    if c.zone == "fair":
        if not -600 <= c.rel_lo < c.rel_hi <= 238:
            raise ValueError("lock.zone = 'fair': -600 <= rel_lo < rel_hi <= 238 (decisions end when the closing TWAP starts)")
        if not (0.02 <= c.fair_edge <= 0.5 and 0 < c.fair_pmin < c.fair_pmax < 1
                and 600 <= c.fair_min_sigma_s <= c.fair_sigma_s <= 7200):
            raise ValueError("lock.zone = 'fair': 0.02 <= fair_edge <= 0.5, 0 < fair_pmin < fair_pmax < 1, "
                             "600 <= fair_min_sigma_s <= fair_sigma_s <= 7200")
        if c.tiers or c.hedge_p or c.big_shares or c.entry != "taker" or not 1 <= c.max_entries_per_window <= 3:
            raise ValueError("lock.zone = 'fair': taker entries (1-3 per window), no tiers / insurance / big_shares")
        if not 0 <= c.fair_max_sig_age_ms <= 2000:
            raise ValueError("lock.fair_max_sig_age_ms must be in [0, 2000] (0 = off)")
        if not 0 <= c.fair_gap_s <= 120 or (c.max_entries_per_window > 1 and c.fair_gap_s < 5):
            # without a gap a second order a moment later takes the rest of the same stale ask (a bigger size, not a new signal),
            # and paper, which does not take its own fills out of the book, would buy that ask twice
            raise ValueError("lock.zone = 'fair': 0 <= fair_gap_s <= 120, and >= 5 when max_entries_per_window > 1")
        if e.mode == "live" and (c.fair_feed != "spot" or c.duration != 300 or c.fair_edge < 0.15 - 1e-9 or c.shares > 10
                                 or not r.max_open_entries):
            # real money only with the rule the paper bot pmbot-lock-fair tested (reports/83 sections 10-12): Binance spot signal,
            # 5m windows, an edge of 15 c or more, <= 10 shares, a cap on open windows (and max_open_usd on the money). The
            # futures signal and the 15m bot are paper only; growing any of this is the owner's decision
            raise ValueError("lock.zone = 'fair' live: spot signal, 5m windows, fair_edge >= 0.15, shares <= 10 and "
                             "risk.max_open_entries > 0 only (reports/83 section 10)")
        if c.fair_feed not in ("spot", "futures") or not 0 <= c.fair_react_bp <= 5:
            raise ValueError("lock.fair_feed must be 'spot' or 'futures', 0 <= fair_react_bp <= 5")
    if c.bn_agree and (c.zone != "close" or c.entry != "taker" or not 0.5 < c.bn_agree < 1):
        raise ValueError("lock.bn_agree must be 0 (off) or in (0.5, 1), zone 'close' taker entries only (reports/167)")
    if c.close_react and (c.zone != "close" or c.entry != "taker"):
        raise ValueError("lock.close_react: zone 'close' taker entries only (reports/157)")
    if c.zone == "close" and not 238 <= c.rel_lo < c.rel_hi < 300:
        raise ValueError("lock: 238 <= rel_lo < rel_hi < 300 (the model is valid inside the closing TWAP window only)")
    if c.zone == "early":
        lo = min(-600.0, 300.0 - c.duration)     # 5m / 15m: at most 900 s before the end; 1h / 4h / 1d (reports/113): from the window start
        if not lo <= c.rel_lo < c.rel_hi <= 238:
            raise ValueError(f"lock.zone = 'early': {lo:g} <= rel_lo < rel_hi <= 238 (decisions end when the closing TWAP starts)")
        if not (2 <= c.z_min <= 10 and 0 <= c.z_agree <= c.z_min):
            raise ValueError("lock.zone = 'early': 2 <= z_min <= 10 and 0 <= z_agree <= z_min")
        if not c.a_min <= c.ask_lo <= c.a_max:
            raise ValueError("lock.zone = 'early': a_min <= ask_lo <= a_max")
        if not 600 <= c.sigma_window_s <= 7200 or not 60 <= c.min_sigma_s <= c.sigma_window_s:
            raise ValueError("lock.zone = 'early': 600 <= sigma_window_s <= 7200 and 60 <= min_sigma_s <= sigma_window_s")
        if c.tiers or c.hedge_p or c.big_shares or c.entry != "taker" or not 1 <= c.max_entries_per_window <= 3:
            raise ValueError("lock.zone = 'early': taker entries (the first and up to 2 top-ups a window), no tiers / insurance / "
                             "big_shares")
        if c.max_entries_per_window > 1 and not 5 <= c.fair_gap_s <= 120:
            # reports/126 (the 7 Dec top-up study): 2 s and 5 s gaps gave the same, 10 s a fifth less; under 5 s the replay cannot
            # tell whether a fresh ask would be ours
            raise ValueError("lock.zone = 'early': top-ups (max_entries_per_window > 1) need 5 <= fair_gap_s <= 120")
    if c.asset_band:
        coins = ("btc", "eth", "sol", "xrp") + PAPER_ASSETS
        bad = c.zone != "early" or not isinstance(c.asset_band, dict)
        for a, b in ({} if bad else c.asset_band).items():
            if a not in coins or not isinstance(b, (list, tuple)) or len(b) != 2 or any(
                    isinstance(x, bool) or not isinstance(x, (int, float)) for x in b) or not c.a_min <= b[0] <= b[1] <= 0.999:
                bad = True
        if bad:
            raise ValueError("lock.asset_band: {coin = [ask_lo, a_max]} with a_min <= ask_lo <= a_max <= 0.999, zone 'early' only")
    if c.asset_entries:
        coins = ("btc", "eth", "sol", "xrp") + PAPER_ASSETS
        if c.zone != "early" or not isinstance(c.asset_entries, dict) or any(
                a not in coins or isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= c.max_entries_per_window
                for a, n in c.asset_entries.items()):
            raise ValueError("lock.asset_entries: {coin = whole entries, 1 <= n <= max_entries_per_window}, zone 'early' only")
    if c.asset_bn_z:
        coins = ("btc", "eth", "sol", "xrp") + PAPER_ASSETS
        if c.zone != "early" or not isinstance(c.asset_bn_z, dict) or any(
                a not in coins or isinstance(z, bool) or not isinstance(z, (int, float)) or not 0 < z <= 10
                for a, z in c.asset_bn_z.items()):
            raise ValueError("lock.asset_bn_z: {coin = Binance z, 0 < z <= 10}, zone 'early' only")
    if c.stop_price:
        # reports/114 section 8: the sale on a reversal is measured on paper first; the live taker has no sale code
        if e.mode != "paper":
            raise ValueError("lock.stop_price is paper only (reports/114 section 8: no live sale code, money only on the owner's word)")
        if c.zone != "early" or not (0.3 <= c.stop_price < c.ask_lo - 0.05 and 0 < c.stop_slip <= 0.5):
            raise ValueError("lock.stop_price: zone 'early' only, 0.3 <= stop_price < ask_lo - 0.05, 0 < stop_slip <= 0.5")
    if c.shares < 1:
        raise ValueError("lock.shares must be >= 1")
    if c.duration not in DURATIONS:
        raise ValueError(f"lock.duration must be one of {sorted(DURATIONS)}")
    if e.mode == "live" and c.duration not in LIVE_DURATIONS and c.zone not in OWN_BUDGET_ZONES:     # those have their own live caps (_check_daily, _check_hour)
        # reports/107-108, 113: the 1h / 4h / 1d markets were measured on paper first. reports/139 (owner 14 Dec: "запускай все их тогда
        # на реальные деньги"): real money trades them as a MEASUREMENT - the early rule only, one entry a window, at most
        # LIVE_LONG_SHARES shares and two open windows (10 since reports/154). Anything bigger is the owner's decision
        if not (c.zone == "early" and max(c.shares, c.big_shares) <= LIVE_LONG_SHARES and c.max_entries_per_window == 1
                and not c.asset_shares and 0 < r.max_open_entries <= 2
                and 0 < r.max_usd_per_entry <= LIVE_LONG_SHARES and 0 < r.daily_loss_limit <= LIVE_LONG_SHARES):
            raise ValueError(f"live: lock.duration outside {list(LIVE_DURATIONS)} (the 1h / 4h / 1d markets) is a measurement: zone "
                             f"'early', <= {LIVE_LONG_SHARES} shares, one entry a window, <= 2 open windows, max_usd_per_entry and "
                             f"daily_loss_limit <= {LIVE_LONG_SHARES} (reports/139; reports/108, reports/113)")
    if not 0 <= c.sigma_floor_bp <= 5:
        raise ValueError("lock.sigma_floor_bp must be in [0, 5] (bp of a 1 s return)")
    if c.floor_free_p and not 0.9 <= c.floor_free_p < 1:
        raise ValueError("lock.floor_free_p must be 0 (off) or in [0.9, 1)")
    if c.shock_bp < 0 or not 1 <= c.shock_s <= 60:
        raise ValueError("lock: shock_bp >= 0 and 1 <= shock_s <= 60")
    if c.shock_sigmas and not 2 <= c.shock_sigmas <= 10:
        raise ValueError("lock.shock_sigmas must be 0 (off) or in [2, 10]")
    if c.late_tier_rel and not (c.rel_lo <= c.late_tier_rel <= c.rel_hi and 0.5 < c.late_tier_p <= 1):
        raise ValueError("lock.late_tier_rel must be 0 (off) or in [rel_lo, rel_hi], late_tier_p in (0.5, 1]")
    if c.entry not in ("taker", "maker"):
        raise ValueError("lock.entry must be 'taker' or 'maker'")
    if c.hedge_p and not (0.5 < c.hedge_p < 1 and 0 <= c.hedge_margin < 0.5 and 0 <= c.hedge_slip <= 0.1):
        raise ValueError("lock.hedge_p must be 0 (off) or in (0.5, 1), hedge_margin in [0, 0.5), hedge_slip in [0, 0.1]")
    if c.hedge_min_shares < 0 or (c.hedge_min_shares and not c.hedge_p):
        raise ValueError("lock.hedge_min_shares must be >= 0 and needs lock.hedge_p")
    if c.hedge_p and (c.entry != "taker" or c.max_entries_per_window != 1):
        raise ValueError("lock.hedge_p: the insurance is for the taker entry with one entry per window")
    if c.big_shares and not (c.big_shares >= c.shares and 0.5 < c.big_shares_p < 1 and float(c.big_shares).is_integer()):
        raise ValueError("lock.big_shares must be 0 (off) or a whole number >= lock.shares, big_shares_p in (0.5, 1)")
    if c.big_late_rel and not (c.big_shares and c.rel_lo <= c.big_late_rel <= c.rel_hi):
        raise ValueError("lock.big_late_rel must be 0 (off) or in [rel_lo, rel_hi], and needs lock.big_shares")
    if c.big_calm_s < 0 or (c.big_calm_s and not c.big_shares):
        raise ValueError("lock.big_calm_s must be >= 0 and needs lock.big_shares")
    if c.big_shares and r.max_usd_per_entry < c.big_shares * c.a_max:
        raise ValueError("risk.max_usd_per_entry must fit lock.big_shares at lock.a_max (whole shares on every live FAK)")
    if c.asset_shares:
        # reports/124: a coin's own (smaller) size. Coins of the twins that do not trade it are allowed (the paper twins keep [lock]
        # equal to the live bot's), sizes are whole shares, at least 1 and below the rule's full size (this map never raises a size)
        full = max(c.shares, c.big_shares or 0.0)
        coins = ("btc", "eth", "sol", "xrp") + PAPER_ASSETS
        if c.zone not in ("close", "early") or c.entry != "taker" or not isinstance(c.asset_shares, dict) or any(
                a not in coins or isinstance(n, bool) or not isinstance(n, (int, float)) or not float(n).is_integer()
                or not 1 <= n < full for a, n in c.asset_shares.items()):
            raise ValueError("lock.asset_shares: {coin = whole shares >= 1 and below max(shares, big_shares)}, zones close / early, "
                             "taker entries")
    if r.max_open_entries < 0:
        raise ValueError("risk.max_open_entries must be >= 0")
    if c.tiers:
        ts = sorted((float(t[0]), float(t[1])) for t in c.tiers)
        if any(len(t) != 2 for t in c.tiers) or any(not (0.5 < pm < 1 and c.a_min <= am <= c.a_max) for pm, am in ts):
            raise ValueError("lock.tiers: [[p_min in (0.5,1), ask_max in [a_min, a_max]], ...]")
        if any(b[1] < a[1] for a, b in zip(ts, ts[1:])):
            raise ValueError("lock.tiers: a higher probability must not allow a cheaper ask")
        if ts[0][0] < c.theta - 1e-12:
            raise ValueError("lock.tiers: theta must be <= the lowest tier probability (the state filter runs first)")
    if c.entry == "maker" and e.mode != "paper":
        raise ValueError("lock.entry = 'maker' is paper-only for now (no live maker broker for the lock bot yet)")
    for name in ("max_usd_per_entry", "max_open_usd", "daily_loss_limit"):
        if getattr(r, name) <= 0:
            raise ValueError(f"risk.{name} must be > 0")
    if r.max_usd_per_entry > r.max_open_usd:
        raise ValueError("risk.max_usd_per_entry cannot exceed risk.max_open_usd")
    if e.mode == "live" and not r.state_file:
        raise ValueError("live: risk.state_file is required")
    if r.hold_streak < 0:
        raise ValueError("risk.hold_streak must be >= 0")
    if not math.isfinite(r.peer_loss_limit) or r.peer_loss_limit < 0 or (
            r.peer_loss_limit > 0 and not r.peer_state_files and c.zone not in OWN_BUDGET_ZONES):       # their own budget, no peers (reports/162)
        raise ValueError("risk.peer_loss_limit must be >= 0 and needs risk.peer_state_files")
    if r.peer_budget not in ("off", "observe", "enforce"):
        raise ValueError("risk.peer_budget must be off, observe or enforce")
    if r.peer_budget != "off" and e.mode == "live" and r.peer_loss_limit <= 0:
        raise ValueError("live peer_budget requires a positive peer_loss_limit")
    if type(r.max_request_shares) is not int or (r.max_request_shares and r.max_request_shares < 5):
        raise ValueError("risk.max_request_shares must be 0 or an integer >= 5")
    if e.mode == "live" and r.max_request_shares and (r.peer_budget != "enforce" or c.hedge_p):
        raise ValueError("max_request_shares requires an enforced budget and no unbudgeted hedges")
    if not isinstance(r.capital_since, str) or (r.capital_since and
            (len(r.capital_since) != 10 or date.fromisoformat(r.capital_since).isoformat() != r.capital_since)):
        raise ValueError("risk.capital_since requires YYYY-MM-DD")
    if r.profit_only and not r.capital_since:
        raise ValueError("risk.profit_only requires capital_since")
    for name in ("capital_limit", "peer_open_limit"):
        value = getattr(r, name)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (value and not r.capital_since):
            raise ValueError(f"risk.{name} requires a nonnegative amount and capital_since when enabled")
    if e.mode == "live" and r.capital_since and (r.peer_budget != "enforce" or c.hedge_p):
        raise ValueError("capital_since requires enforced risk accounting for all buys")
    if r.min_signal_p and (not 0.5 < r.min_signal_p < 1.0 or c.zone != "close" or not c.tiers or c.hedge_p):
        raise ValueError("risk.min_signal_p requires a close-tier model without hedges and a threshold between .5 and 1")
    if r.state_file and r.state_file in r.peer_state_files:
        raise ValueError("risk.peer_state_files must not list the unit's own state file")
    if e.mode == "live" and r.resume_next_day and r.hold_streak < 1:   # reports/134: a live unit resumes by itself only up to a limit
        raise ValueError("live: risk.resume_next_day needs risk.hold_streak >= 1 (stop days in a row after which a human starts it)")
    ok = ("btc", "eth", "sol", "xrp") if e.mode == "live" else ("btc", "eth", "sol", "xrp") + PAPER_ASSETS
    bad = [a for a in c.assets if a not in ok]
    if bad:
        raise ValueError(f"unsupported assets: {bad} (doge / bnb / hype are paper-only: reports/73)")
    return cfg


# ------------------------------------------------------------------------------------------------ decision
def tick_floor(x, tick):
    return math.floor(x / tick + 1e-9) * tick


TOPUP_MIN_SHARES = 2.0     # reports/126: an early top-up smaller than this is not sent (2 shares at >= 0.98 = the $1 minimum and more)
BN_Z_MINUTES = 61          # reports/141 (lock.asset_bn_z): the minute sigma from the last 61 closed 1-minute closes (60 returns)
BN_Z_MIN_RETURNS = 50      # fewer returns than this (a gap in the klines) = no sigma
BN_Z_REFRESH_S = 60        # the side loop fetches the minute closes again this often
BN_Z_MAX_AGE_S = 300       # an older sigma is not used: a listed coin does not enter while the REST side is down
BN_Z_RETRY_S = 20          # after a failed request (or for a strike the bot's own Binance seconds miss) the next try comes this late
BN_Z_LOOP_S = 5.0          # the side loop's pause between passes


def fetch_minute_closes(asset, n):
    """The last n CLOSED 1-minute Binance closes of the coin, oldest first."""
    rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1m", "limit": n + 1}, 2, 10)
    t = now_ms()
    return [float(r[4]) for r in rows or [] if int(r[6]) < t]


def fetch_second_closes(asset, t0, n):
    """{unix s: close} of the CLOSED 1-second Binance klines from t0 (unix s), at most n (seconds without trades are absent)."""
    rows = get_json(f"{BINANCE_REST}/klines", {"symbol": BINANCE_SYMBOL[asset], "interval": "1s", "startTime": int(t0) * 1000,
                                               "limit": int(n)}, 2, 10)
    t = now_ms()
    return {int(r[0]) // 1000: float(r[4]) for r in rows or [] if int(r[6]) < t}


def strike_from_seconds(by_sec, T):
    """The Binance strike of a window starting at T from {second: price}: the mean of [T-62, T-3] forward-filled from the
    seconds back to T-70 (as LockBot.bn_strike); None while fewer than 50 of the 60 seconds are known."""
    xs, last, seen = [], None, 0
    for s in range(T - 70, T - 2):
        v = by_sec.get(s)
        if v is not None:
            last = v
            if s >= T - 62:
                seen += 1
        if s >= T - 62 and last is not None:
            xs.append(last)
    if seen >= 50 and len(xs) == 60:
        return sum(xs) / 60.0
    return None


def fine_tick_ok(ask, tick):
    """reports/126: may a cap with 3 decimals go out? Only when the market's tick is 0.001 now: the exchange uses 0.001 above 0.96
    (tick_size_change; Window.tick keeps the smallest seen) or the best ask itself is off the 0.01 grid. Otherwise the cap goes on
    the 0.01 grid: at worst a miss, never an order the client refuses."""
    if ask is None or ask <= 0.96:
        return False
    return tick <= 0.001 + 1e-12 or abs(ask * 100 - round(ask * 100)) > 1e-6


def shock_from_samples(mids, look_s):
    """Largest |3 s move| (bp) that ended in the last look_s seconds. mids[j] = Binance mid 0.5 * j seconds ago
    (None = unknown); needs 2 * look_s + 7 samples."""
    worst = 0.0
    for k in range(0, int(look_s * 2) + 1):
        a0, a3 = mids[k] if k < len(mids) else None, mids[k + 6] if k + 6 < len(mids) else None
        if a0 and a3:
            worst = max(worst, abs(math.log(a0 / a3)) * 1e4)
    return worst


def bn_shock_bp(bn_at, now_ms_, look_s):
    """shock_from_samples for a lookup function bn_at(ms) -> mid (replay, tests)."""
    return shock_from_samples([bn_at(now_ms_ - k * 500) for k in range(0, int(look_s * 2) + 7)], look_s)


def hist_samples(hist, now_ms_, n, step_ms=500):
    """Mids as of now - j * step for j = 0..n-1 from (rx_ms, mid) ticks in time order, in one backward pass.
    Like AssetPrices.bn_mid_at: the last tick at or before the time; older than the history = its oldest tick."""
    out, j, oldest = [None] * n, 0, None
    for rx, mid in reversed(hist):
        oldest = mid
        while j < n and rx <= now_ms_ - j * step_ms:
            out[j] = mid
            j += 1
        if j >= n:
            break
    return [oldest if x is None else x for x in out]


GUARD_WHYS = ("binance_against", "binance_jump", "shock")     # Binance moving: an otherwise valid state is not bought


BN_REF_MAX_MS = 60_000      # far above cl_max_age_ms: such a print is stale for every rule, its Binance reference is not needed


def bn_reference(c, bn_at, cl, now):
    """Anchor the Binance return to the latest received oracle print, using information available now."""
    if not cl or cl[1] > now or now - cl[1] > BN_REF_MAX_MS:
        return None                                # reports/159: a blind bot searched its whole tick history for a day-old print on every pass
    if c.bn_reference_ms == 0:
        return bn_at(cl[1], max_age_ms=c.bn_max_age_ms)
    return bn_at(min(now, cl[1] + c.bn_reference_ms))


def _cl_stale(c, now, cl):
    # A print labels one second. An old backlog can have a very recent socket receive time.
    return (cl is None or not 0 <= now - cl[2] <= c.cl_max_age_ms or
            not 0 <= now - cl[1] <= c.cl_max_age_ms + 1000)


def decide_state(c: LockCfg, tables, asset, T, K, now_ms_, cl_by_sec, cl_last, sigma, bn_now, bn_at_last, bn_1s,
                 bn_3s, shock=None, basis_bp=0.0):
    """The book-independent part of the rule (time, strike, model, agreement, distance, spot, Binance guards).
    basis_bp = the error of the prints against Chainlink (reports/159: Pyth), 0 for Chainlink's own prints.
    Returns (side "U"/"D" or None, p, context dict); None = no trade, the reason is ctx["why"]."""
    now_s = now_ms_ / 1000.0
    rel = now_s - T
    ctx = {"rel": round(rel, 2)}
    if not (c.rel_lo <= rel <= c.rel_hi):
        return None, 0.0, {**ctx, "why": "time"}
    if K is None:
        return None, 0.0, {**ctx, "why": "no_strike"}
    if sigma is None:
        return None, 0.0, {**ctx, "why": "no_sigma"}
    if _cl_stale(c, now_ms_, cl_last):
        return None, 0.0, {**ctx, "why": "cl_stale"}
    if not bn_now or not bn_at_last or not bn_1s or not bn_3s:
        return None, 0.0, {**ctx, "why": "no_binance"}
    sigma_raw = sigma
    sigma = max(sigma, c.sigma_floor_bp * 1e-4)
    st = lock_state(cl_by_sec, cl_last[1] // 1000, cl_last[0], T, K, now_s, bn_now, bn_at_last)
    basis = basis_bp * 1e-4
    p_nc = prob_up(tables, asset, st["A_nc"], st["m_nc"], st["S_nc"], K, sigma, basis)
    p_cl = prob_up(tables, asset, st["A"], st["m_cl"], st["S_cl"], K, sigma, basis)
    up = p_nc >= 0.5
    sgn = 1.0 if up else -1.0
    p = p_nc if up else 1 - p_nc
    pc = p_cl if up else 1 - p_cl
    if c.floor_free_p and sigma > sigma_raw:
        # the top tier is the original L rule: when the unfloored model is that sure, it decides (reports/55)
        q = prob_up(tables, asset, st["A_nc"], st["m_nc"], st["S_nc"], K, sigma_raw, basis)
        q = q if up else 1 - q
        if q >= c.floor_free_p:
            qc = prob_up(tables, asset, st["A"], st["m_cl"], st["S_cl"], K, sigma_raw, basis)
            p, pc, sigma = q, (qc if up else 1 - qc), sigma_raw
    dist = sgn * expected_dist_bp(st["A_nc"], st["m_nc"], st["S_nc"], K)
    spot = sgn * (st["S_nc"] / K - 1) * 1e4
    mv1 = math.log(bn_now / bn_1s) * 1e4
    mv3 = math.log(bn_now / bn_3s) * 1e4
    ctx.update(side="U" if up else "D", p=round(p, 6), p_cl=round(pc, 6), dist_bp=round(dist, 3),
               spot_bp=round(spot, 3), mv1=round(mv1, 3), mv3=round(mv3, 3), n=st["n"], m=st["m_nc"],
               sigma_bp=round(sigma * 1e4, 4), sigma_raw_bp=round(sigma_raw * 1e4, 4))
    if basis_bp:
        ctx["basis_bp"] = round(basis_bp, 3)
    if p < c.theta:
        return None, 0.0, {**ctx, "why": "p"}
    if pc < c.agree:
        return None, 0.0, {**ctx, "why": "agree"}
    if dist < c.dmin_bp:
        return None, 0.0, {**ctx, "why": "dist"}
    if spot < 0:
        return None, 0.0, {**ctx, "why": "spot_side"}
    if -sgn * mv1 > c.adv1_bp or -sgn * mv3 > c.adv3_bp:
        return None, 0.0, {**ctx, "why": "binance_against"}
    if abs(mv1) > c.jump_bp:
        return None, 0.0, {**ctx, "why": "binance_jump"}
    if c.shock_bp > 0 and shock is not None:           # last and lazy: computed only when everything else passes
        sh = shock() if callable(shock) else shock
        ctx["shock_bp"] = round(sh, 3)
        lim = c.shock_bp
        if c.shock_sigmas > 0:                         # a 3 s move of a random walk has std sigma * sqrt(3)
            lim = max(lim, c.shock_sigmas * sigma * 1e4 * math.sqrt(3))
            ctx["shock_lim"] = round(lim, 3)
        if sh > lim:
            return None, 0.0, {**ctx, "why": "shock"}
    return ("U" if up else "D"), p, ctx


def tier_limit(c: LockCfg, p, rel=None):
    """Highest ask accepted at model probability p: the cheapest-tier rule of c.tiers that p reaches, None if p reaches none.
    With lock.late_tier_rel and a window second rel before it, the tiers below late_tier_p do not count (reports/60)."""
    best = None
    early = bool(c.late_tier_rel) and rel is not None and rel < c.late_tier_rel
    for pm, am in c.tiers:
        if early and pm < c.late_tier_p - 1e-12:
            continue
        if p >= pm - 1e-12 and (best is None or am > best):
            best = am
    return best


def close_wake_cap(c: LockCfg, ctx):
    """reports/157 (close_react): the highest NEW ask of the favoured side that can be an entry at the model probability of the last
    pass: the tier price (or p - min_edge without tiers, a little above decide()'s cap that also takes the fee off). None when no
    ask can be. A book event at or under it wakes the decision loop; decide() still makes the decision."""
    side, p = ctx.get("side"), ctx.get("p")
    if side not in ("U", "D") or type(p) not in (int, float):
        return None
    if c.tiers:
        tl = tier_limit(c, p, ctx.get("rel"))
        return None if tl is None else min(c.a_max, tl)
    return min(c.a_max, p - c.min_edge)


def decide(c: LockCfg, tables, asset, T, K, now_ms_, cl_by_sec, cl_last, sigma, bn_now, bn_at_last, bn_1s, bn_3s,
           ask_up, ask_dn, shock=None, basis_bp=0.0):
    """Pure taker decision. cl_last = (value, ts_ms, rx_ms); ask_* = (price, size) or None.
    Returns (signal or None, context dict). signal = dict(side, limit, ask, p, ...)."""
    side, p, ctx = decide_state(c, tables, asset, T, K, now_ms_, cl_by_sec, cl_last, sigma, bn_now, bn_at_last, bn_1s,
                                bn_3s, shock, basis_bp)
    if side is None:
        return None, ctx
    ask = ask_up if side == "U" else ask_dn
    if not ask:
        return None, {**ctx, "why": "no_ask"}
    a = ask[0]
    limit = min(c.a_max, p - c.min_edge - fee_per_share(a))
    if c.tiers:                                 # L3: the margin is in the tier (a lower p must come cheaper), not in p - edge - fee
        tl = tier_limit(c, p, ctx["rel"])
        limit = min(c.a_max, tl) if tl is not None else 0.0
        if tl is None and tier_limit(c, p) is not None:
            return None, {**ctx, "ask": a, "ask_sz": ask[1], "limit": 0.0, "why": "tier_early"}
    ctx.update(ask=a, ask_sz=ask[1], limit=round(limit, 4))
    if a < c.a_min:
        return None, {**ctx, "why": "ask_too_low"}
    if a > limit + 1e-9:
        return None, {**ctx, "why": "ask_too_high"}
    return {"side": side, "limit": limit, "ask": a, "p": p}, ctx


def decide_early(c: LockCfg, T, K, now_ms_, cl_last, sigma, bn_now, bn_at_last, bn_1s, bn_3s, ask_up, ask_dn, shock=None,
                 band=None, basis_bp=0.0, bn_k=None, bn_sigma=None, bn_zmin=0.0):
    """lock.zone = "early" (reports/80-81): the leader 1-5 minutes before the end, bought only at 0.985-0.99.
    T = the anchor (end - 300, as in decide), K = strike, cl_last = (value, ts_ms, rx_ms), sigma = HourSigma (1 s returns),
    ask_* = (price, size) or None, band = the coin's own [ask_lo, a_max] (lock.asset_band, reports/126) or None,
    basis_bp = the error of the prints against Chainlink (reports/159: Pyth; 0 for Chainlink's own prints).
    bn_k / bn_sigma / bn_zmin (reports/141, lock.asset_bn_z): the Binance strike, the minute sigma (per second, log) and the
    Binance z the coin needs; z_bn goes into ctx whenever bn_k and bn_sigma are known, and with bn_zmin > 0 a signal is
    dropped when z_bn < bn_zmin ('bn_z') or unknown ('bn_z_na'). Checked last: ctx then holds the ask in the band.
    Returns (signal or None, ctx); signal = dict(side, limit, ask, p, z[, fine]): fine = the cap is off the 0.01 grid."""
    ask_lo, a_max = (float(band[0]), float(band[1])) if band else (c.ask_lo, c.a_max)
    now_s = now_ms_ / 1000.0
    rel = now_s - T
    ctx = {"rel": round(rel, 2)}
    if not (c.rel_lo <= rel <= c.rel_hi):
        return None, {**ctx, "why": "time"}
    if K is None:
        return None, {**ctx, "why": "no_strike"}
    if sigma is None:
        return None, {**ctx, "why": "no_sigma"}
    if _cl_stale(c, now_ms_, cl_last):
        return None, {**ctx, "why": "cl_stale"}
    if not bn_now or not bn_at_last or not bn_1s or not bn_3s:
        return None, {**ctx, "why": "no_binance"}
    S = cl_last[0] * bn_now / bn_at_last          # nowcast: the last received print moved with Binance since
    tau0 = (T + TW_LO) - now_s                    # seconds to the first closing print
    z = early_z(S, K, sigma, tau0, basis_bp * 1e-4)
    zc = early_z(cl_last[0], K, sigma, tau0, basis_bp * 1e-4)      # received prints only
    up = z >= 0
    sgn = 1.0 if up else -1.0
    mv1 = math.log(bn_now / bn_1s) * 1e4
    mv3 = math.log(bn_now / bn_3s) * 1e4
    ctx.update(side="U" if up else "D", z=round(z, 3), z_cl=round(zc, 3), lead_bp=round(math.log(S / K) * 1e4, 3),
               tau0=round(tau0, 1), sigma_bp=round(sigma * 1e4, 4), mv1=round(mv1, 3), mv3=round(mv3, 3))
    if basis_bp:
        ctx["basis_bp"] = round(basis_bp, 3)
    if sgn * z < c.z_min:
        return None, {**ctx, "why": "z"}
    if sgn * zc < c.z_agree:
        return None, {**ctx, "why": "agree"}
    if -sgn * mv1 > c.adv1_bp or -sgn * mv3 > c.adv3_bp:
        return None, {**ctx, "why": "binance_against"}
    if abs(mv1) > c.jump_bp:
        return None, {**ctx, "why": "binance_jump"}
    if c.shock_bp > 0 and shock is not None:
        sh = shock() if callable(shock) else shock
        ctx["shock_bp"] = round(sh, 3)
        lim = c.shock_bp
        if c.shock_sigmas > 0:                         # same rule as decide_state (reports/58): a 3 s move of a random walk has std sigma * sqrt(3)
            lim = max(lim, c.shock_sigmas * sigma * 1e4 * math.sqrt(3))
            ctx["shock_lim"] = round(lim, 3)
        if sh > lim:
            return None, {**ctx, "why": "shock"}
    ask = ask_up if up else ask_dn
    if not ask:
        return None, {**ctx, "why": "no_ask"}
    a = ask[0]
    ctx.update(ask=a, ask_sz=ask[1], limit=a_max)
    if band:
        ctx["band"] = [ask_lo, a_max]
    if a < ask_lo - 1e-9:
        return None, {**ctx, "why": "ask_too_low"}
    if a > a_max + 1e-9:
        return None, {**ctx, "why": "ask_too_high"}
    if bn_zmin or (bn_k and bn_sigma):
        zb = None
        if bn_k and bn_sigma and bn_k > 0 and bn_sigma > 0:
            zb = sgn * early_z(bn_now, bn_k, bn_sigma, tau0)
            ctx.update(z_bn=round(zb, 3), lead_bn_bp=round(math.log(bn_now / bn_k) * 1e4, 3), sigma_m_bp=round(bn_sigma * 1e4, 4))
        if bn_zmin:
            ctx["bn_zmin"] = bn_zmin
            if zb is None:
                return None, {**ctx, "why": "bn_z_na"}
            if zb < bn_zmin - 1e-12:
                return None, {**ctx, "why": "bn_z"}
    p = 0.5 * math.erfc(-sgn * z / math.sqrt(2))       # Gaussian reading of z, for the journal only (the tails are fatter)
    sig = {"side": "U" if up else "D", "limit": a_max, "ask": a, "p": round(p, 6), "z": round(sgn * z, 3)}
    if abs(a_max * 100 - round(a_max * 100)) > 1e-6:
        sig["fine"] = True             # reports/126: e.g. BTC 0.995; _execute sends 3 decimals only at the market's 0.001 tick
    return sig, ctx


def decide_fair(c: LockCfg, T, K_bn, now_ms_, bn_now, sigma, ask_up, ask_dn):
    """lock.zone = "fair" (reports/83): buy the side whose best ask is >= fair_edge below its Binance fair value.
    T = the anchor (end - 300), K_bn = Binance strike (mean of the mids of [T0-62, T0-3]), sigma = BlockSigma (1 s, log units),
    ask_* = (price, size) or None. Returns (signal or None, ctx); signal = dict(side, limit, ask, p, edge)."""
    now_s = now_ms_ / 1000.0
    rel = now_s - T
    ctx = {"rel": round(rel, 2), "fair": True}
    if not (c.rel_lo <= rel <= c.rel_hi):
        return None, {**ctx, "why": "time"}
    if not K_bn:
        return None, {**ctx, "why": "no_strike"}
    if not sigma:
        return None, {**ctx, "why": "no_sigma"}
    if not bn_now:
        return None, {**ctx, "why": "no_binance"}
    tau0 = (T + TW_LO) - now_s
    z = early_z(bn_now, K_bn, sigma, tau0)
    pu = 0.5 * math.erfc(-z / math.sqrt(2))
    best = None
    for side, p, ask in (("U", pu, ask_up), ("D", 1.0 - pu, ask_dn)):
        if ask and (best is None or p - ask[0] > best[1] - best[2][0]):
            best = (side, p, ask)
    ctx.update(z=round(z, 3), lead_bp=round(math.log(bn_now / K_bn) * 1e4, 3), tau0=round(tau0, 1), sigma_bp=round(sigma * 1e4, 4),
               p_up=round(pu, 4))
    if best is None:
        return None, {**ctx, "why": "no_ask"}
    side, p, ask = best
    edge = p - ask[0]
    limit = math.floor((p - c.fair_edge) * 100 + 1e-9) / 100          # never pay more than fair - fair_edge (0.01 grid)
    ctx.update(side=side, p=round(p, 4), ask=ask[0], ask_sz=ask[1], edge=round(edge, 4), limit=limit)
    if edge < c.fair_edge:
        return None, {**ctx, "why": "edge"}
    if not c.fair_pmin <= ask[0] <= c.fair_pmax:
        return None, {**ctx, "why": "price"}
    if limit < ask[0] - 1e-9:
        return None, {**ctx, "why": "edge"}
    return {"side": side, "limit": limit, "ask": ask[0], "p": round(p, 6), "edge": round(edge, 4)}, ctx


_ND = NormalDist()
RACE_MS = (0, 50, 100, 150, 200, 250, 300, 400, 500, 750, 1000)   # lock_race: book samples after a fair decision, ms


def fair_wake_levels(c: LockCfg, T, K_bn, now_ms_, bn_now, sigma, ask_up, ask_dn):
    """lock.zone = "fair" (reports/83 section 17): when the rule would buy before the next timer pass, so the decision loop
    wakes at that moment instead of up to tick_ms later. Same inputs as decide_fair. Returns (caps, mids, due_ms):
      caps  = {side: the highest ask of that side that is an entry at the current fair value} -> a NEW ask at or under it in the
              book wakes the loop (State.on_book);
      mids  = (up, dn): signal mids at / above `up` make the resting Up ask an entry, at / below `dn` the Down ask -> a Binance
              tick past one wakes the loop (whatever its size; fair_react_bp only wakes on moves of >= 0.3 bp);
      due_ms = when time alone (tau shrinking under a steady lead) turns the leading side's resting ask into an entry, if
              that happens in the zone; None otherwise.
    A wake is only a hint: the full decide_fair runs and may still skip (an early wake costs one pass)."""
    if not K_bn or not sigma or not bn_now or sigma <= 0 or K_bn <= 0 or bn_now <= 0:
        return {}, (None, None), None
    now_s = now_ms_ / 1000.0
    tau0 = (T + TW_LO) - now_s
    sd = sigma * math.sqrt(max(tau0, 0.0) + EARLY_AVG_VAR)          # early_z's denominator
    lead = math.log(bn_now / K_bn)
    pu = 0.5 * math.erfc(-(lead / sd) / math.sqrt(2))
    caps = {}
    for side, p in (("U", pu), ("D", 1.0 - pu)):
        cap = min(math.floor((p - c.fair_edge) * 100 + 1e-9) / 100, c.fair_pmax)
        if cap >= c.fair_pmin - 1e-9:
            caps[side] = round(cap, 2)
    mids, due = [None, None], None
    for i, ask in enumerate((ask_up, ask_dn)):
        if not ask or not c.fair_pmin - 1e-9 <= ask[0] <= c.fair_pmax + 1e-9:
            continue
        need = math.ceil(ask[0] * 100 - 1e-9) / 100 + c.fair_edge        # decide_fair: p - fair_edge >= the ask, on the cent grid
        if not 0.0 < need < 1.0:
            continue
        q = _ND.inv_cdf(need)                                            # z (Up) or -z (Down) at which this side is an entry
        mids[i] = K_bn * math.exp(q * sd) if i == 0 else K_bn * math.exp(-q * sd)
        lead_side = lead if i == 0 else -lead
        if q > 0 and lead_side > 0:                                      # the leading side: its p rises as tau shrinks
            tau_star = (lead_side / (sigma * q)) ** 2 - EARLY_AVG_VAR    # tau0 at which lead / sd(tau) = q
            t_star = (T + TW_LO - tau_star) * 1000.0
            if now_ms_ < t_star <= (T + c.rel_hi) * 1000.0 and (due is None or t_star < due):
                due = t_star
    return caps, tuple(mids), (int(math.ceil(due)) if due is not None else None)


def maker_bid(c: LockCfg, p, best_ask):
    """Maker price for the decided side: p - min_edge (a maker pays no taker fee), capped at a_max and one cent under
    the best ask (post-only), on the 0.01 grid (valid at tick 0.01 and 0.001). None below a_min.
    With lock.tiers (LM3, reports/52) the price is the tier limit of p instead: the bid a taker of L3 would pay."""
    top = p - c.min_edge
    if c.tiers:
        top = tier_limit(c, p)
        if top is None:
            return None
    b = tick_floor(min(c.a_max, top), 0.01)
    if best_ask is not None:
        b = min(b, tick_floor(best_ask - 0.01, 0.01))
    b = round(b, 2)
    return b if b >= c.a_min - 1e-9 else None


# ------------------------------------------------------------------------------------------------ brokers
class PaperTaker:
    mode = "paper"

    def __init__(self, st: State, exec_ms=300):
        self.st, self.exec_ms = st, exec_ms
        self.sold = {}             # token -> {bid price: shares our paper sales took there}: the public book still shows the bids
                                   # a paper sale hit (nobody really traded), so a later sale of the same window must not take them again

    async def start(self):
        return True

    async def stop(self):
        return None

    async def buy(self, token, key, side, limit, shares):
        """FAK against the book `exec_ms` later: every ask level <= limit, up to `shares`. Returns (avg px, shares, fee)."""
        await asyncio.sleep(self.exec_ms / 1000)
        b = self.st.books.get(token)
        if not b:
            return 0.0, 0.0, 0.0
        got = cost = fee = 0.0
        for px in sorted(b.asks):
            if px > limit + 1e-9 or got >= shares - 1e-9:
                break
            q = min(b.asks[px], shares - got)
            got += q
            cost += q * px
            fee += q * fee_per_share(px)
        return (cost / got if got else 0.0), got, fee

    async def sell(self, token, key, side, floor, shares):
        """FAK sale against the book `exec_ms` later (lock.stop_price, reports/114 section 8): every bid level >= floor, the highest
        first, up to `shares`. Returns (avg px, shares, fee); the taker fee is the same p (1 - p) rate as a purchase."""
        await asyncio.sleep(self.exec_ms / 1000)
        b = self.st.books.get(token)
        if not b:
            return 0.0, 0.0, 0.0
        taken = self.sold.setdefault(token, {})
        got = gross = fee = 0.0
        for px in sorted(b.bids, reverse=True):
            if px < floor - 1e-9 or got >= shares - 1e-9:
                break
            q = min(max(0.0, b.bids[px] - taken.get(px, 0.0)), shares - got)
            if q <= 1e-9:
                continue
            taken[px] = taken.get(px, 0.0) + q
            got += q
            gross += q * px
            fee += q * fee_per_share(px)
        while len(self.sold) > 40:                  # the tokens of old windows
            self.sold.pop(next(iter(self.sold)))
        return (gross / got if got else 0.0), got, fee


def asset_size(c, asset, want):
    """reports/124: the size of an entry on `asset` when lock.asset_shares gives the coin a smaller full size than the rule's
    max(shares, big_shares): every size scales by the same fraction, rounded down to whole shares, at least 1. Returns (size, cap)
    with cap None when the coin is not limited."""
    cap = (c.asset_shares or {}).get(asset)
    full = max(c.shares, c.big_shares or 0.0)
    if not cap or cap >= full - 1e-9:
        return want, None
    return max(1.0, float(math.floor(want * cap / full + 1e-9))), cap


def max_entries(c, asset):
    """reports/126: the most entries a window of `asset` may take: the coin's own lock.asset_entries (BTC 1 on the live early
    sniper: its top-ups lost money) or the rule's max_entries_per_window."""
    return int((c.asset_entries or {}).get(asset, c.max_entries_per_window))


def min_order_shares(shares, limit, max_usd):
    """Whole shares for a marketable BUY of at least MIN_BUY_USD: the exchange refuses a smaller one (reports/69). A cheap
    entry of the fair rule (5 shares below 0.21) buys ceil(1.05 / limit) shares instead, never above max_usd.
    Returns (shares, raised)."""
    if limit <= 0 or shares * limit >= MIN_BUY_USD - 1e-9:
        return shares, False
    need = math.ceil(MIN_BUY_USD / limit - 1e-9)
    if need * limit > max_usd + 1e-9:
        return shares, False
    return need, True


def fak_budget(shares, limit):
    """All-in budget for a FAK BUY of `shares` capped at `limit`: the notional plus the taker fee at the cap, plus a cent.

    With the budget equal to the notional the SDK takes the fee out of the notional, and 5 shares at 0.95 become an
    order for 4.9789 shares: below the exchange minimum of 5 shares, and with 5 decimals (4.97894) once the market's tick
    is 0.001 (it switches when the price passes 0.96). That is the likely cause of the two "invalid amounts" rejections
    of 9-10 Nov (caps 0.94-0.95): the exchange has long refused market BUYs with more than 4 decimals of shares
    ("taker amount a max of 4 decimals"). Not confirmed on the server; with the fee on top the order is for exactly
    `shares`, valid at any tick. Cost per entry: 5 x 0.91 + $0.03 fee = $4.58 (was $4.55 for 4.97 shares)."""
    return math.ceil((shares * limit + shares * fee_per_share(limit)) * 100 - 1e-9) / 100 + 0.01


class LiveTaker:
    mode = "live"

    def __init__(self, max_usd, journal):
        from .live import TakerLiveBroker
        self.b = TakerLiveBroker(max_usd, journal=journal)

    async def start(self):
        return await self.b.start()

    async def stop(self):
        return None

    async def prewarm(self, token):
        return await self.b.prewarm(token)

    async def ping(self, token):
        return await self.b.ping(token)

    async def buy(self, token, key, side, limit, shares, *, before_post=None):
        from .live import NO_MATCH_CODES
        usd = round(shares * limit, 2)
        r = await self.b.place_fak(token, key, "BUY", limit, usd, max_spend=fak_budget(shares, limit),
                                   before_post=before_post)
        if not r:
            why = self.b.last_reject
            if why not in NO_MATCH_CODES:
                # refused for another reason (balance, market state) or accepted and still pending: a second order
                # could double the position or repeat the same error every second -> the caller blocks the window
                raise RuntimeError(f"order not filled, not safe to repeat: {why or 'no reason given'}")
            return 0.0, 0.0, 0.0      # clean miss: the ask was gone when the order matched, nothing was bought
        # counted on top of the spend like pmbot/arb_live.py (conservative if the exchange already included it);
        # the wallet balance (pmbot-wallet.timer) is the final check of live PnL
        return r["price"], r["size"], r["size"] * fee_per_share(r["price"])

    @property
    def last_reject(self):
        return self.b.last_reject

    async def sell(self, token, key, side, floor, shares, *, before_post=None):
        """reports/133: FAK sale of whole `shares` at >= floor (the excess of a dollar-budget purchase). Returns (avg px, shares,
        fee); (0, 0, 0) when nothing was sold, the reason in self.last_reject. Raises when the outcome is unknown."""
        r = await self.b.place_fak_sell(token, key, side, floor, shares, before_post=before_post)
        if not r:
            return 0.0, 0.0, 0.0
        return r["price"], r["size"], r["size"] * fee_per_share(r["price"])

    async def balance_of(self, token):
        return await self.b.balance_of(token)


# ------------------------------------------------------------------------------------------------ bot
GC_PAUSE = {"t0": None, "max_ms": 0.0, "gen2": 0}     # the longest garbage-collector pause of the status interval (reports/83 s. 14)


def _gc_timer(phase, info):
    """gc.callbacks hook: a collection stops the whole event loop (feeds, decisions and order replies wait), so the longest one
    of every 30 s status goes to stats.gc_max_ms; the live interceptor's orders took 2.5-3 s for every tenth (22 Nov)."""
    if phase == "start":
        GC_PAUSE["t0"] = time.perf_counter()
    elif GC_PAUSE["t0"] is not None:
        ms = (time.perf_counter() - GC_PAUSE["t0"]) * 1000
        GC_PAUSE["t0"] = None
        GC_PAUSE["max_ms"] = max(GC_PAUSE["max_ms"], ms)
        if info.get("generation") == 2:
            GC_PAUSE["gen2"] += 1


def freeze_gc():
    """Move every object alive now (modules, the exchange SDK, config, tables) out of the collector's reach: a full collection
    of the ~110 000 objects of a live lock bot stopped its event loop for ~43 ms on a fast desktop, more on the 2-vCPU server
    with 15-25 % steal; afterwards the bot's own data (mostly untracked tuples and dicts of numbers) takes ~0 ms
    (reports/83 section 14). Objects frozen here and dropped later are never freed: a few KB of the start-up windows."""
    gc.collect()
    gc.freeze()
    return gc.get_freeze_count()


class LockBot:
    def __init__(self, cfg: LockConfig, journal, broker=None, tables=None):
        self.cfg = cfg
        c = cfg.lock
        self.j = journal
        self.st = State(c.assets)
        self.tables = tables or Tables(c.tables)
        self.sig = {a: ClSigma() for a in c.assets}
        self.early = c.zone == "early"
        self.fair = c.zone == "fair"
        self.bsig = {a: BlockSigma(c.fair_sigma_s) for a in c.assets} if self.fair else {}   # fair: Binance sigma (reports/83)
        self.bn_strikes = {}       # fair, close (reports/167), early with lock.asset_bn_z: window key -> Binance strike (mean of the mids of [T-62, T-3])
        self.bn_sig = {a: ClSigma() for a in c.assets} if c.zone == "close" and c.entry == "taker" else {}   # Binance's own 1 s sigma
        self.bn_z_on = self.early and bool(c.asset_bn_z)    # reports/141: the Binance confirmation of the early rule
        self.bn_msig = {}          # bn_z_on: asset -> (minute sigma per second, unix s of the fetch)
        self._bn_try = {}          # bn_z_on: window key -> unix s of the last 1 s klines request for its strike
        self._bn_sig_try = {}      # bn_z_on: asset -> unix s of the last minute klines request
        self.fut = self.fair and c.fair_feed == "futures"
        self.close_react = c.zone == "close" and c.close_react and c.entry == "taker"     # reports/157
        self._wake = (asyncio.Event() if (self.fair and c.fair_react_bp > 0) or self.close_react
                      else None)       # fair: a Binance move wakes the loop; close_react: a new mid / print / cheap ask (reports/157)
        self._hot = {}             # close_react: asset -> its Binance mid at the last pass, only while a window of it can still enter
        self._react_mid = {}       # fair: asset -> signal mid at that coin's last decision
        self._caps = {}            # fair: token -> a new ask at or under this wakes the loop (fair_wake_levels, reports/83 s. 17)
        self._trig = {}            # fair: asset -> [(mid_up, mid_dn)]: a Binance tick past one of these wakes the loop
        self._due = None           # fair: ms at which time alone makes a resting ask an entry (the loop sleeps no longer)
        self._wake_cause = None    # fair: what set the wake event: move (>= fair_react_bp) / level / book
        self._cause = "timer"      # fair: why the current decision pass runs (timer / due / move / level / book): "wake" field
        self._trades = {}          # fair: token -> deque of public trades (rx ms, exchange ms, side, price, size) for lock_race
        self._race_res = {}        # fair: (window key, decision ms) -> the order's answer, read by _race
        if self._wake is not None:
            self.st.on_tick = self._on_tick
            self.st.on_book = self._on_book
            if self.close_react:
                self.st.on_cl = self._on_cl
        self.hsig = {a: HourSigma(c.sigma_window_s) for a in c.assets}     # early: one-hour sigma (reports/81)
        self.maker = c.entry == "maker"
        # reports/64: the insurance reads the same model as the entries, without the entry filters (any p from hedge_p)
        self.hedge_cfg = replace(c, theta=c.hedge_p, agree=0.0, dmin_bp=-1e9, adv1_bp=1e9, adv3_bp=1e9, jump_bp=1e9,
                                 shock_bp=0.0) if c.hedge_p else None
        self.bids = {}             # maker: window key -> {"oid", "side", "price", "size", "token", "p"}
        if broker is not None:
            self.broker = broker
        elif self.maker:           # paper only (load_lock_config): queue model of the paper maker bots
            self.broker = PaperBroker(cfg.execution.paper_place_ms, cfg.execution.paper_cancel_ms,
                                      on_fill=self._on_maker_fill, queue=True)
        elif cfg.execution.mode == "live":
            self.broker = LiveTaker(cfg.risk.max_usd_per_entry, journal)
        else:
            self.broker = PaperTaker(self.st, cfg.execution.paper_exec_ms)
        self.feeds = {a: ClobFeed(self.st, a, alive=self.alive,
                                  on_trade=self._on_public_trade if self.maker else (self._on_trade_fair if self.fair else None))
                      for a in c.assets}
        self.meta = {}             # window key -> parsed market (from Gamma, fetched ahead)
        self.strikes = {}          # window key -> K
        self.strike_bad = set()    # window keys whose published priceToBeat disagreed with our strike, with lock.strike_block (never traded; reports/108)
        self.published = {}        # window key -> the exchange's priceToBeat, for windows whose strike prints we missed (lock.strike_published)
        self._pub_try = {}         # window key -> unix s before which priceToBeat is not asked again
        self.skip_keys = set()     # 4h / 1d windows whose end is not start + duration (a daylight-saving day): never traded
        self.entries = {}          # window key -> list of entry dicts (open until settled)
        self.busy = set()          # window keys with an order in flight
        self.pending = {}          # window key -> $ of an order in flight (counted in the open-risk limit)
        self._unconfirmed = {}     # never age out an unknown reply inside the cumulative risk period
        self.warmed = set()        # window keys whose market metadata the live client already has (prewarm)
        self._bg = set()           # background tasks (prewarm): keep a reference until they finish
        self.next_try = {}         # window key -> ms
        self.guard_t = {}          # window key -> ms of the last tick a Binance guard blocked an otherwise valid state (big_calm_s)
        self.stop_next = {}        # lock.stop_price: window key -> ms before which no new sale is tried (after a sale that found no bid)
        self.stop_seen = {}        # lock.stop_price: window key -> the book when the sale signal was first seen (journal)
        self._shock_cache = {}     # asset -> (ms, bp)
        self._cl_seen, self._cl_lags = {}, []      # print delay samples of the status interval (stats.cl_lag_ms = median)
        self._cl_blind, self._cl_t0 = None, now_ms()  # reports/158: start of a reported Chainlink outage; process start (no print yet)
        self.last_why = {}
        self._compared = set()     # first model opportunity on a paper 15m window, before any risk or execution
        self.stats = {"signals": 0, "orders": 0, "filled": 0, "missed": 0, "skipped_risk": 0,
                      "lag_max_ms": 0, "lag_over_100ms": 0, "decide_max_ms": 0}   # lag/decide: per 30 s status
        if _gc_timer not in gc.callbacks:
            gc.callbacks.append(_gc_timer)
        self.dur = c.duration
        self.tag = DURATIONS[c.duration]
        self.feed = resolve_cl_feed(cfg.execution.cl_feed, os.environ)
        self.ref = PythRef(c.assets) if self.feed == "pyth" else None      # reports/159: Pyth on the Chainlink scale and its error
        self.feed_cap = cfg.execution.pyth_max_shares if self.ref is not None else 0      # the most shares of one entry, 0 = the sizes of [lock]
        self._prints_m = None      # execution.pyth_journal: the first minute whose prints are not in the journal yet
        self._stop = False
        self.risk = {"peer_stop_day": None, "realized_by_day": {}, "provisional": {}, "killed_day": None, "kill_reason": "", "settled": [],
                     "kill_streak": 0, "kill_hold": False}        # reports/134: stop days in a row, and whether the last stop waits for a human
        self._load_state()
        self._cl_cold = self.ref is not None and all(self.ref.offset_bp(a, time.time()) is None for a in self.ref.assets)   # no saved offset

    # ---------------------------------------------------------------- state
    def _state_path(self):
        return self.cfg.risk.state_file

    def _load_state(self):
        p = self._state_path()
        if not p or not os.path.exists(p):
            return
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            if self.cfg.execution.mode == "live":
                raise RuntimeError("unreadable live risk state; refusing to start")
            return
        if self.broker.mode == "live":
            if self.cfg.execution.mode == "live" and self.cfg.risk.peer_budget == "enforce":
                try:
                    state = {"duration": self.dur, **d}
                    if state["duration"] != self.dur:
                        raise ValueError("unexpected window length")
                    self._budget(state, [], self.today())
                except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError, OSError) as ex:
                    raise RuntimeError("invalid live risk state; refusing to start") from ex
            for k, amount in (d.get("unconfirmed") or {}).items():
                if self._keep_reserve(k):
                    self._unconfirmed[k] = float(amount)
                if self.end_of(k) > time.time():
                    self.next_try[k] = float("inf")
                    self.pending[k] = float(amount)
        self.risk.update({k: d.get(k, v) for k, v in self.risk.items()})
        self.entries = {k: v for k, v in (d.get("open") or {}).items()}
        if (self.early or self.fair) and self.cfg.lock.fair_gap_s > 0:
            # Preserve the minimum delay between fills through a restart. An
            # unresolved order still overrides the delay and blocks all retries.
            for k, fills in self.entries.items():
                if k not in self.pending and fills:
                    last = max(float(fill.get("t") or 0) for fill in fills)
                    if last and last + self.cfg.lock.fair_gap_s > time.time():
                        self.next_try[k] = math.ceil((last + self.cfg.lock.fair_gap_s) * 1000)
        sg = d.get("sigma") or {}
        for a, s in sg.items():
            if a in self.sig and time.time() - s.get("saved", 0) < 300 and s.get("gap_s"):      # no gap_s = saved by the code before 23 Dec:
                o = self.sig[a]                                                                # it may hold such a jump (SIGMA_GAP_S)
                o.num, o.den, o.n, o.last_sec, o.last_v = s["num"], s["den"], s["n"], s["last_sec"], s["last_v"]
        if self.bn_sig:                                    # reports/167
            self.bn_strikes.update({k: float(v) for k, v in (d.get("bn_strikes") or {}).items() if self.end_of(k) > time.time()})
            for a, s in (d.get("bn_sig") or {}).items():
                if a in self.bn_sig and time.time() - s.get("saved", 0) < 300:
                    o = self.bn_sig[a]
                    o.num, o.den, o.n, o.last_sec, o.last_v = s["num"], s["den"], s["n"], s["last_sec"], s["last_v"]
        if self.ref is not None:                           # reports/159: the offsets of the last 45 min survive a restart
            self.ref.load(d.get("pyth"), time.time())
        for a, s in (d.get("hsigma") or {}).items():       # early: the hour of returns survives a restart (autoupdate)
            if a in self.hsig and time.time() - s.get("saved", 0) < 300:
                self.hsig[a].load(s)
        if self.bn_z_on:                                   # reports/141: a restart inside a window keeps its Binance strike
            for k, v in (d.get("bn_strikes") or {}).items():
                try:
                    if self.end_of(k) > time.time() and v:
                        self.bn_strikes[k] = float(v)
                except (TypeError, ValueError):
                    continue
        for a, s in (d.get("bsigma") or {}).items():       # fair: the Binance hour and the last seconds survive a restart
            if a in self.bsig and s.get("feed") == self.cfg.lock.fair_feed and time.time() - s.get("saved", 0) < 300:
                self.bsig[a].load(s)                         # (each restart cost 30 min without entries: 21 Nov 21:13 -> 21:40)
                mids = self.sig_px(a).bn_sec_mid
                for k, v in (s.get("mids") or {}).items():   # the seconds of the current window's Binance strike
                    mids.setdefault(int(k), float(v))

    def _risk_snapshot(self):
        d = dict(self.risk)
        d["duration"] = self.dur
        if self.broker.mode == "live" and self._unconfirmed:
            d["unconfirmed"] = self._unconfirmed
        d["open"] = self.entries
        d["settled"] = d["settled"][-500:]
        return d

    def _save_state(self):
        p = self._state_path()
        if not p:
            return
        d = self._risk_snapshot()
        d["sigma"] = {a: {"num": o.num, "den": o.den, "n": o.n, "last_sec": o.last_sec, "last_v": o.last_v,
                          "saved": time.time(), "gap_s": SIGMA_GAP_S} for a, o in self.sig.items() if o.last_sec is not None}
        if self.ref is not None:
            d["pyth"] = self.ref.to_dict()
        if self.bn_sig:            # reports/167: a restart inside a window keeps its Binance strike and Binance's sigma
            d["bn_strikes"] = {k: v for k, v in self.bn_strikes.items() if self.end_of(k) > time.time()}
            d["bn_sig"] = {a: {"num": o.num, "den": o.den, "n": o.n, "last_sec": o.last_sec, "last_v": o.last_v, "saved": time.time()}
                           for a, o in self.bn_sig.items() if o.last_sec is not None}
        if self.early:
            d["hsigma"] = {a: {**o.to_dict(), "saved": time.time()} for a, o in self.hsig.items() if o.last_sec is not None}
        if self.bn_z_on:
            d["bn_strikes"] = {k: v for k, v in self.bn_strikes.items() if k in self.st.windows}
        if self.fair:
            cut = int(time.time()) - 130
            d["bsigma"] = {a: {**o.to_dict(), "saved": time.time(), "feed": self.cfg.lock.fair_feed,
                               "mids": {str(k): v for k, v in self.sig_px(a).bn_sec_mid.items() if k >= cut}}
                           for a, o in self.bsig.items() if o.last_sec is not None}
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            # A single encode/write shortens the shared reservation lock.
            f.write(json.dumps(d))
        os.replace(tmp, p)

    def anchor(self, start):
        """Tc = end - 300: the closing TWAP is [Tc+238, Tc+297] and decision times are Tc+rel_lo..Tc+rel_hi."""
        return int(start) + self.dur - 300

    def end_of(self, key):
        return int(key.rsplit("-", 1)[1]) + self.dur

    def _keep_reserve(self, key, now=None):
        day = self.today(self.end_of(key))
        since = self.cfg.risk.capital_since
        return bool(self.cfg.risk.peer_open_limit) or day >= self.today(now) or bool(since and day >= since)

    def _budget(self, state, peers, day):
        r = self.cfg.risk
        return day_budget.available(state, peers, day, self.today(), r.peer_loss_limit,
                                    since=r.capital_since, profit_only=r.profit_only,
                                    capital_limit=r.capital_limit, open_limit=r.peer_open_limit)

    def _weak_signal(self, sig):
        floor = self.cfg.risk.min_signal_p
        if not floor or self.cfg.execution.mode != "live":
            return False
        p = sig.get("p")
        return type(p) not in (int, float) or not floor <= p <= 1

    def _settle_wait(self, now=None):
        """Seconds a stop waits for the open windows to settle: 900 (a 5m / 15m window ends within it), 0 for a 1h / 4h / 1d unit whose
        open windows all end later than that (paper; the state file keeps them and the next start settles them, reports/113)."""
        now = time.time() if now is None else now
        if self.dur > 900 and self.entries and min(self.end_of(k) for k in self.entries) - now > 840:
            return 0
        return 900

    @staticmethod
    def today(ts=None):
        return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))

    def day_pnl(self):
        d = self.today()
        return self.risk["realized_by_day"].get(d, 0.0) + sum(
            v for k, v in self.risk["provisional"].items() if k not in self.risk["settled"]
            and self.today(self.end_of(k)) == d)

    def open_cost(self):
        """Cost still at risk: entries whose window outcome is not known yet. An entry stops counting once its
        provisional result (Chainlink TWAP rule, seconds after the window end) is in day_pnl, not only at the Gamma
        settle (median 5.4 min after the end on 9 Nov: with max_open_usd = 5 that blocked every next window)."""
        prov = self.risk["provisional"]
        return sum(e["cost"] + e["fee"] for k, es in self.entries.items() if k not in prov for e in es)

    def open_windows(self):
        """Windows with a position whose outcome is not known yet (the count behind risk.max_open_entries)."""
        prov = self.risk["provisional"]
        return sum(1 for k, es in self.entries.items() if k not in prov and es)

    def filled(self, key):
        return sum(e["shares"] for e in self.entries.get(key, []))

    def alive(self):
        return not self._stop

    def can_enter(self):
        r = self.cfg.risk
        if os.path.exists(r.kill_file):
            return False, "kill_file"
        if self.risk.get("killed_day") == self.today() or self._manual_hold():
            return False, "killed"
        if self.day_pnl() <= -r.daily_loss_limit:
            self._kill(f"daily loss limit {r.daily_loss_limit} reached")
            return False, "killed"
        if r.peer_loss_limit > 0:
            day = self.today()
            if self.risk.get("peer_stop_day") == day:
                return False, "peer_stop"
            total = self.wallet_day_pnl()
            if total <= -r.peer_loss_limit or getattr(self, "_peer_latched", None) == day:
                # One-way until midnight, including across a process restart and a later
                # change to a provisional result. This is not a reservation of open risk.
                self.risk["peer_stop_day"] = day
                self._save_state()
                self.j.log("peer_stop", pnl_day=round(self.day_pnl(), 4), wallet_day=round(total, 4), limit=r.peer_loss_limit)
                log.error("shared day fuse: %.2f today (limit -%.2f): no entries until 00:00 UTC", total, r.peer_loss_limit)
                return False, "peer_stop"
        return True, ""

    def peers_day_pnl(self):
        """Today's PnL (realized + provisional) of the other units in risk.peer_state_files, read from their state files at most every
        2 s. A missing or unreadable file counts as the last value read (0 at first): the fuse must never break this unit's trading."""
        if not PEER_FUSE:
            return 0.0
        now = time.time()
        c = getattr(self, "_peer_cache", None)
        if c and now - c[0] < 2.0 and c[1] == self.today():
            return c[2]
        d, tot = self.today(), 0.0
        last = getattr(self, "_peer_last", {})
        for p in self.cfg.risk.peer_state_files:
            try:
                with open(p) as f:
                    st = json.load(f)
                if st.get("peer_stop_day") == d:
                    self._peer_latched = d
                settled = set(st.get("settled") or [])
                duration = st.get("duration")
                # Old state files have no duration. Preserve their previous behavior
                # until that unit saves its first new snapshot.
                def counts(k):
                    if k in settled:
                        return False
                    if duration not in DURATIONS:
                        return True
                    return self.today(int(k.rsplit("-", 1)[1]) + duration) == d
                v = float((st.get("realized_by_day") or {}).get(d, 0.0)) + sum(
                    float(x) for k, x in (st.get("provisional") or {}).items() if counts(k))
                if math.isfinite(v):
                    last[p] = (d, v)
            except (OSError, ValueError, TypeError, AttributeError, OverflowError, IndexError):
                pass
            if p in last and last[p][0] == d:
                tot += last[p][1]
        self._peer_last = last
        self._peer_cache = (now, d, tot)
        return tot

    def wallet_day_pnl(self):
        return self.day_pnl() + self.peers_day_pnl()

    def _manual_hold(self):
        # A systemd boot is not the owner's /restart. Only a matching acknowledgement
        # for this stop day can release a two-day hold; never release a same-day stop.
        return (self.cfg.execution.mode == "live" and self.cfg.risk.hold_streak > 0
                and bool(self.risk.get("kill_hold")))

    def _accept_restart(self):
        if not self._manual_hold() or self.risk.get("killed_day") == self.today():
            return
        path = self._state_path() + ".restart"
        try:
            with open(path) as f:
                day = f.read().strip()
            os.remove(path)
        except OSError:
            return
        if day and day == self.risk.get("killed_day"):
            self.risk["kill_hold"] = False
            self._save_state()

    def killed_for_good(self):
        """True for a bot whose day stop does not lift by itself when it is STARTED again on the UTC day of that stop: risk.resume_next_day =
        false, or the stop was the risk.hold_streak-th stop day in a row (kill_hold). reports/105 section 10: on 2 Dec 12:30 an update
        restarted the live maker while it was stopping after its -$20 day stop; the new process loaded killed_day = today, idled alive and
        would have quoted again at 00:00 UTC (killed_day != today), against the owner's order not to run it. Such a start stops instead; a
        human starts the unit on another day (/restart). A stop that lifts by itself (reports/134: the live lock units since 13 Dec) idles to
        00:00 UTC after a restart as well."""
        if self.risk.get("killed_day") != self.today():
            return self._manual_hold()
        return not self.cfg.risk.resume_next_day or bool(self.risk.get("kill_hold"))

    def _kill(self, reason):
        """The day stop. With risk.resume_next_day the process idles and trades again from 00:00 UTC (paper; the live lock units since 13
        Dec, owner: "Сделай так что бы они сами включались", reports/134), unless this is the risk.hold_streak-th UTC day IN A ROW that
        ended in a stop: then, as without resume_next_day, the process exits and a human starts it (/restart) on another day."""
        if self.risk.get("killed_day") == self.today():
            return
        r = self.cfg.risk
        in_row = self.risk.get("killed_day") == self.today(time.time() - 86400)
        streak = int(self.risk.get("kill_streak") or 1) + 1 if in_row else 1     # a state file of before 13 Dec has no streak: 1
        hold = not r.resume_next_day or (r.hold_streak > 0 and streak >= r.hold_streak)
        self.risk.update(killed_day=self.today(), kill_reason=reason, kill_streak=streak, kill_hold=hold)
        self._save_state()
        self.j.log("kill", reason=reason, pnl_day=round(self.day_pnl(), 4), resume=not hold, streak=streak)
        log.error("KILL: %s (%s)", reason, "a human starts it" if hold else "trades again from 00:00 UTC")
        if hold:
            self._stop = True

    # ---------------------------------------------------------------- discovery
    async def discover_loop(self):
        while self.alive():
            now = time.time()
            ws0 = updown_start(now, self.dur)
            for start in (ws0, next_updown_start(ws0, self.dur)):
                for a in self.cfg.lock.assets:
                    key = f"{a}-{start}"
                    if key in self.meta or key in self.skip_keys:
                        continue
                    try:
                        e = await asyncio.to_thread(fetch_event, slug_for(a, start, self.tag))
                    except Exception as ex:  # noqa: BLE001
                        log.warning("discover %s: %s", key, ex)
                        continue
                    if e:
                        m = parse_event(e)
                        if self.dur in ET_ANCHORED:
                            end = _iso_ts(m.get("end"))
                            if end is None or abs(end - (start + self.dur)) > 60:
                                # a daylight-saving day (a 3 h or 5 h "4h" window): every time of the bot counts from start + dur
                                self.skip_keys.add(key)
                                self.j.log("window_skip", key=key, end=m.get("end"), why="end")
                                continue
                        mk = e["markets"][0]
                        m["tick"] = float(mk.get("orderPriceMinTickSize") or 0.01)
                        self.meta[key] = m
            # books only around the decisions (light feed): from 100 s before the end (early zone: 20 s before its start),
            # dropped after the end
            lead = max(100.0, 300.0 - self.cfg.lock.rel_lo + 20.0)
            for key, m in list(self.meta.items()):
                a, start = key.rsplit("-", 1)
                start = int(start)
                rel = now - start
                if self.dur >= 3600 and 10 <= rel < self.dur and self.strikes.get(key) is None and key not in self.strike_bad \
                        and a in self.st.prices:
                    # 1h / 4h / 1d (paper): the strike from the prints of [T-62, T-3] as soon as they are in. State keeps ~1 h of prints
                    # (AssetPrices.on_chainlink), so a 4h / 1d window decided in its last 2 h would find them gone (reports/113)
                    self.strike(key, a, start)
                if self.bn_sig and 10 <= rel < self.dur and key not in self.bn_strikes and a in self.st.prices:
                    self.bn_strike(key, a, start)       # reports/167: while the opening minute is in memory (an hourly window outlives it)
                if self.dur - lead <= rel < self.dur + 5 and key not in self.st.windows:
                    self.st.add_window(Window(asset=a, start=start, slug=m["slug"], condition_id=m["condition_id"],
                                              token_up=m["token_up"], token_down=m["token_down"], tick=m["tick"],
                                              end=start + self.dur))
                    self._prewarm(key, m["token_up"])
                if rel >= self.dur + 5 and key in self.st.windows:
                    self.st.drop_window(key)
                if rel > self.dur + 600 and key not in self.entries:
                    self.meta.pop(key, None)
                    self.strikes.pop(key, None)
                    self.bn_strikes.pop(key, None)
                    self.published.pop(key, None)
                    self._pub_try.pop(key, None)
                    self.strike_bad.discard(key)
                    self.warmed.discard(key)
                    self.next_try.pop(key, None)
                    self.guard_t.pop(key, None)
                    self.last_why.pop(key, None)
                    self._compared.discard(key)
                    self.stop_next.pop(key, None)
                    self.stop_seen.pop(key, None)
            for f in self.feeds.values():
                await f.sync()
            await asyncio.sleep(2)

    def _prewarm(self, key, token):
        """Live: ~40 s before the closing minute let the exchange client look up the market (tick size, fees) so the
        first order of the window does not wait for two extra HTTP round trips. One token warms both sides."""
        fn = getattr(self.broker, "prewarm", None)
        if fn is None or key in self.warmed:
            return
        self.warmed.add(key)

        async def run():
            for _ in range(3):
                ms = await fn(token)
                if ms is not None:
                    self.j.log("prewarm", key=key, ms=ms)
                    return
                await asyncio.sleep(2)

        t = asyncio.get_running_loop().create_task(run())
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def warm_loop(self, period_s=8.0):
        """Live: keep the exchange connection open through the closing minute (TakerLiveBroker.ping). From 15 s before
        the first decision to the window end, one cheap request every 8 s; the best time of the status interval is
        reported as stats["ping_ms"] (the round trip to the exchange on a warm connection)."""
        fn = getattr(self.broker, "ping", None)
        if fn is None:
            return
        while self.alive():
            try:
                now = time.time()
                w = next((w for w in self.st.windows.values()
                          if self.cfg.lock.rel_lo - 15 <= now - self.anchor(w.start) <= self.cfg.lock.rel_hi), None)
                if w is not None:
                    ms = await fn(w.token_up)
                    if ms is not None and (not self.stats.get("ping_ms") or ms < self.stats["ping_ms"]):
                        self.stats["ping_ms"] = ms
            except Exception as e:  # noqa: BLE001
                log.warning("warm ping: %s", e)
            await asyncio.sleep(period_s)

    def sig_px(self, asset):
        """fair: the price store the rule reads (spot or futures mids)."""
        return self.st.fut_prices[asset] if self.fut else self.st.prices[asset]

    def _on_tick(self, asset):
        """fair (fair_react_bp > 0): wake the decision loop when the signal mid moved enough since the coin's last decision, or
        when it changed and is past a level at which a resting ask becomes an entry (fair_wake_levels, reports/83 section 17).
        close_react (reports/157): any new Binance mid of a coin whose closing minute can still enter (the nowcast moved).
        Runs inside the Binance feed on every update: cheap, and it never raises."""
        try:
            if self.close_react:
                ref = self._hot.get(asset)
                if ref is not None:
                    mid = self.st.prices[asset].bn_mid()
                    if mid and mid != ref:                 # an unchanged mid (a size update) changes nothing in the model
                        self._set_wake("move")
                return
            mid = self.sig_px(asset).bn_mid()
            if not mid:
                return
            ref = self._react_mid.get(asset)
            if ref is None or abs(math.log(mid / ref)) * 1e4 >= self.cfg.lock.fair_react_bp:
                self._set_wake("move")
            elif mid != ref:               # an unchanged mid (a size update) cannot turn an ask into an entry
                for up, dn in self._trig.get(asset, ()):
                    if (up is not None and mid >= up) or (dn is not None and mid <= dn):
                        self._set_wake("level")
                        break
        except Exception as e:  # noqa: BLE001
            log.warning("on_tick %s: %s", asset, e)

    def _on_cl(self, asset):
        """close_react (reports/157): a new Chainlink print of a coin whose closing minute can still enter (each print is 1/60 of
        the closing TWAP) wakes the decision loop at once. Inside the price feed: never raises."""
        try:
            if asset in self._hot:
                self._set_wake("cl")
        except Exception as e:  # noqa: BLE001
            log.warning("on_cl %s: %s", asset, e)

    def _on_book(self, token, price):
        """fair: a book event added or grew an ask at or under the price we would pay for that token now (and under the best ask
        of the last pass): wake the decision loop at once instead of up to tick_ms later. Inside the book feed: never raises."""
        try:
            cap = self._caps.get(token)
            if cap is not None and price <= cap + 1e-9:
                self._set_wake("book")
        except Exception as e:  # noqa: BLE001
            log.warning("on_book %s: %s", token, e)

    def _set_wake(self, why):
        if self._wake_cause is None:
            self._wake_cause = why
        self._wake.set()

    def _on_trade_fair(self, token, side, price, size, ts, rx):
        """fair: public trades of the subscribed tokens, kept for a few seconds for lock_race (inside the book feed)."""
        try:
            q = self._trades.get(token)
            if q is None:
                q = self._trades[token] = deque(maxlen=100)
            q.append((rx, ts, side, price, size))
        except Exception:  # noqa: BLE001
            pass

    async def _race(self, key, token, other, side, limit, t_dec):
        """fair (reports/83 section 17): the race for the ask we went for. Our view of the book of `token` at RACE_MS after the
        decision (shares at or under `limit`), the order's answer, and the public trades around it: on `token` at or under the
        limit ("m") and on the other outcome at or over 1 - limit ("o", the same liquidity seen from the other book). Paper:
        what fill rate a faster or slower order would get; live: was a miss taken by another taker (a trade before our answer)
        or pulled by its maker (no trade). Journal lock_race; it never touches the exchange."""
        try:
            avail = []
            for off in RACE_MS:
                dt = t_dec + off - now_ms()
                if dt > 0:
                    await asyncio.sleep(min(dt, 1500) / 1000)
                b = self.st.books.get(token)
                avail.append(round(sum(q for p, q in b.asks.items() if p <= limit + 1e-9), 2) if b is not None else 0.0)
            for _ in range(20):            # the answer of a slow order; late trades of the last samples (~20 ms behind)
                if (key, t_dec) in self._race_res:
                    break
                await asyncio.sleep(0.1)
            res = self._race_res.pop((key, t_dec), {})
            tr = []
            for tok, mark in ((token, "m"), (other, "o")):
                for rx, ex, sd, px, sz in list(self._trades.get(tok, ())):
                    if t_dec - 1000 <= rx <= t_dec + 2000 and (px <= limit + 1e-9 if mark == "m" else px >= 1.0 - limit - 1e-9):
                        tr.append([ex - t_dec, rx - t_dec, mark, sd, px, sz])
            tr.sort()
            self.j.log("lock_race", key=key, side=side, limit=limit, offs=list(RACE_MS), avail=avail, trades=tr[:30], **res)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("race %s: %s", key, e)

    def bn_strike(self, key, asset, T):
        """fair (reports/83), close (reports/167): the Binance strike of a window = mean of the per-second Binance mids of [T-62, T-3]
        (the same seconds as the Chainlink strike), forward-filled; None while fewer than 50 of the 60 seconds were seen. Zone "close": a
        second without a tick of this coin counts as seen when another coin of the same connection ticked in it (its price stood still)."""
        K = self.bn_strikes.get(key)
        if K is None:
            mids = self.sig_px(asset).bn_sec_mid
            feed = [self.st.prices[a].bn_sec_mid for a in self.bn_sig] or [mids]
            xs, last, seen = [], None, 0
            for s in range(T - (92 if self.bn_sig else 70), T - 2):
                last = mids.get(s, last)
                if s >= T - 62 and last is not None:
                    xs.append(last)
                    seen += any(s in m for m in feed)
            if seen >= 50 and len(xs) == 60:
                K = self.bn_strikes[key] = sum(xs) / 60.0
                self.j.log("bn_strike", key=key, K=K)
        return K

    def bn_msigma(self, asset, now_s=None):
        """reports/141: the minute sigma of the coin (per second, log) if fetched within BN_Z_MAX_AGE_S, else None."""
        s = self.bn_msig.get(asset)
        now_s = time.time() if now_s is None else now_s
        if not s or now_s - s[1] > BN_Z_MAX_AGE_S:
            return None
        return s[0]

    async def bn_confirm_loop(self):
        """reports/141 (lock.asset_bn_z): the inputs of the Binance confirmation, away from the decision path. Every few seconds:
        the minute sigma of every coin of the unit (REST 1-minute closes, refreshed every BN_Z_REFRESH_S; every coin, so the journal
        has z_bn for the unlisted ones too) and the Binance strike of each running window of a listed coin that the bot's own
        Binance seconds cannot give (an update restart inside the window): the 1 s klines of its strike seconds. A failure only
        leaves an input missing (the coin does not enter); the loop never raises."""
        c = self.cfg.lock
        while self.alive():
            now_s = time.time()
            for a in c.assets:
                last, got = self._bn_sig_try.get(a, 0.0), self.bn_msig.get(a)
                if now_s - last < (BN_Z_REFRESH_S if got and got[1] >= last else BN_Z_RETRY_S):
                    continue                                    # fresh enough, or a failed request less than BN_Z_RETRY_S ago
                self._bn_sig_try[a] = now_s
                try:
                    sg = minute_sigma(await asyncio.to_thread(fetch_minute_closes, a, BN_Z_MINUTES), BN_Z_MIN_RETURNS)
                    if sg:
                        self.bn_msig[a] = (sg, time.time())
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    log.warning("bn_z minute klines %s: %s", a, e)
            for key, w in list(self.st.windows.items()):
                if w.asset not in c.asset_bn_z or key in self.bn_strikes:
                    continue
                now_s = time.time()
                end = w.start + self.dur
                if now_s < w.start + 5 or now_s > end - 62:
                    continue
                try:
                    if self.bn_strike(key, w.asset, w.start) is not None:
                        continue
                    if now_s - self._bn_try.get(key, 0) < BN_Z_RETRY_S:
                        continue
                    self._bn_try[key] = now_s
                    K = strike_from_seconds(await asyncio.to_thread(fetch_second_closes, w.asset, w.start - 70, 68), w.start)
                    if K is not None and key not in self.bn_strikes:
                        self.bn_strikes[key] = K
                        self.j.log("bn_strike", key=key, K=K, src="klines")
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    log.warning("bn_z strike %s: %s", key, e)
            cut = time.time() - 3600
            for k in [k for k in self.bn_strikes if k not in self.st.windows and self.end_of(k) < cut]:
                self.bn_strikes.pop(k, None)
                self._bn_try.pop(k, None)
            await asyncio.sleep(BN_Z_LOOP_S)

    def strike(self, key, asset, T):
        if key in self.strike_bad or (self.ref is not None and (asset, int(T)) in self.ref.bad):
            return None
        K = self.strikes.get(key)
        if K is None and self.ref is not None:
            # reports/159: never from Pyth prints. The 5m window that starts in the same second has the same strike (208 of 208 windows
            # of 15m / 1h / 4h / 1d on 19-22 Dec, to the last digit), and PythRef has asked it; else the window's own published value
            K = self.ref.strikes.get((asset, int(T))) or self.published.get(key)
            if K is not None:
                self.strikes[key] = self.published[key] = K
                m = self.meta.get(key)
                if m is not None:
                    m["_checked"] = True
                self.j.log("strike", key=key, K=K, src="published")
            return K
        if K is None:
            K = strike_from_prints(self.st.prices[asset].cl_by_sec, T)
            if K is not None:
                self.strikes[key] = K
                self.j.log("strike", key=key, K=K)
            elif self.cfg.lock.strike_published and self.published.get(key):
                # reports/113: the prints of [T-62, T-3] were not seen (a restart): the exchange's own strike instead of skipping the window
                K = self.strikes[key] = self.published[key]
                m = self.meta.get(key)
                if m is not None:
                    m["_checked"] = True           # nothing to compare: the published value is the strike
                self.j.log("strike", key=key, K=K, src="published")
        return K

    async def fetch_published(self, now=None):
        """lock.strike_published: ask Gamma for the priceToBeat of the running windows whose strike prints this process did not see (it
        started after T - 62, or the feed had a gap there). Once a window has its own strike nothing is asked; a window is asked at most
        every 30 s, always afresh (the discovery may have read the event before the window started). Only until the closing TWAP starts
        (end - 62): a process that starts later has missed closing prints as well, and the last-minute model (lock_state) would count
        them as random future prints, so such a window is skipped as before. A value further than PUBLISHED_MAX_DEV from the last
        Chainlink print is not used (journal `strike_published_bad`)."""
        now = time.time() if now is None else now
        for key, m in list(self.meta.items()):
            if key in self.published or self.strikes.get(key) is not None or key in self.strike_bad:
                continue
            a, T = key.rsplit("-", 1)
            T = int(T)
            if not T + 5 <= now < T + self.dur - 62 or now < self._pub_try.get(key, 0):
                continue
            px = self.st.prices.get(a)
            if px is None or not (px.cl_last and px.cl_last[0] > 0):
                continue
            if self.ref is None and strike_from_prints(px.cl_by_sec, T) is not None:
                continue
            if self.ref is not None and (a, T) in self.ref.strikes:
                continue                                       # reports/159: strike() takes it from there
            self._pub_try[key] = now + 30
            try:
                e = await asyncio.to_thread(fetch_event, m["slug"])
                v = ((e or {}).get("eventMetadata") or {}).get("priceToBeat")
            except Exception:  # noqa: BLE001
                v = None
            try:
                v = float(v) if v else None
            except (TypeError, ValueError):
                v = None
            if v and math.isfinite(v) and v > 0:
                if abs(math.log(v / px.cl_last[0])) > PUBLISHED_MAX_DEV:
                    self.j.log("strike_published_bad", key=key, K=v, last=px.cl_last[0])
                    continue
                self.published[key] = v
                self.j.log("strike_published", key=key, K=v)

    def _check_strike(self, key, K, value):
        """Validate a Gamma reading. A 15m entry must also work at the published strike.
        Keep the local estimate for comparison and never expand the allowed order."""
        try:
            v = float(value)
        except (ValueError, TypeError, OverflowError):
            return
        m = self.meta.get(key)
        if not m or not math.isfinite(v) or v <= 0 or not K or K <= 0:
            return
        diff = abs(v / K - 1) * 1e4
        self.j.log("strike_check", key=key, ours=K, published=v, diff_bp=round(diff, 4))
        m["_checked"] = True
        dual = self.dur == 900 and self.cfg.lock.strike_published
        if diff > self.cfg.lock.strike_tol_bp:
            self.strikes[key] = None
            if self.cfg.lock.strike_block or dual:
                self.strike_bad.add(key)
            self.j.log("strike_mismatch", key=key, diff_bp=round(diff, 4))
        elif dual:
            self.published[key] = v

    async def pyth_strike_loop(self):
        """reports/159: ask Gamma for the strike of every new 5-minute window of our coins: the exact Chainlink mean of [T-62, T-3] next
        to our own Pyth prints of the same seconds = the offset and the error of Pyth (PythRef), and the strike of our windows."""
        while self.alive():
            now = time.time()
            for a, T in self.ref.wants(now):
                if now < self._pub_try.get(("pyth", a), 0):
                    continue
                age = now - T
                self._pub_try[("pyth", a)] = now + (5 if age < 60 else 15)
                try:
                    v = await asyncio.to_thread(fetch_strike, slug_for(a, T, "5m"), int(age // 5))
                except Exception as ex:  # noqa: BLE001
                    log.warning("pyth strike %s-%s: %s", a, T, type(ex).__name__)
                    continue
                if v is None:
                    continue
                self._pub_try.pop(("pyth", a), None)
                rec = self.ref.on_strike(a, T, v)
                pyth_rebase(self.st, self.ref, a, int(time.time()))
                if rec is not None:
                    self.j.log("pyth_gap", asset=a, T=T, K=v, age_s=round(time.time() - T, 1), **rec)
            await asyncio.sleep(1)

    def bn_ref(self, c, px, cl, now):
        """The Binance mid at the moment of the newest print, where the nowcast starts: bn_reference for Chainlink; a Pyth print
        stamped s is the market at about s + 0.2 s of our clock (reports/159), whatever lock.bn_reference_ms says."""
        if self.ref is None:
            return bn_reference(c, px.bn_mid_at, cl, now)
        return px.bn_mid_at(min(now, cl[1] + PYTH_BN_MS), max_age_ms=c.bn_max_age_ms) if cl and cl[1] <= now else None

    def basis_bp(self, asset):
        """The error of the price source for the model: 0 for Chainlink's own prints, PythRef's measured noise for Pyth."""
        return self.ref.noise_bp(asset) if self.ref is not None else 0.0

    async def strike_check_loop(self):
        """Published priceToBeat (when Gamma has it) must agree with our estimate; otherwise skip the window. With
        lock.strike_published also fetch it for the windows whose own strike prints were missed (fetch_published)."""
        while self.alive():
            if self.cfg.lock.strike_published or self.ref is not None:
                try:
                    await self.fetch_published()
                except Exception as ex:  # noqa: BLE001
                    log.warning("fetch_published: %s", ex)
            if self.dur == 900 and self.cfg.lock.strike_published:
                # Start comparison before the order zone opens, not on the first trading tick.
                now = time.time()
                for key in list(self.meta):
                    a, t = key.rsplit("-", 1)
                    if 30 <= int(t) + self.dur - now <= 360 and a in self.st.prices:
                        self.strike(key, a, int(t))
            for key, K in list(self.strikes.items()):
                m = self.meta.get(key)
                if not m or m.get("_checked") or K is None:
                    continue
                a, T = key.rsplit("-", 1)
                if time.time() - int(T) > self.dur:
                    continue
                try:
                    e = await asyncio.to_thread(fetch_event, m["slug"])
                    v = ((e or {}).get("eventMetadata") or {}).get("priceToBeat")
                except Exception:  # noqa: BLE001
                    v = None
                self._check_strike(key, K, v)
            await asyncio.sleep(10)

    # ---------------------------------------------------------------- decisions
    def _update_sigma(self):
        if self.bsig:                                   # fair: one Binance mid per completed second
            now_sec = now_ms() // 1000
            for a, o in self.bsig.items():
                px = self.sig_px(a)
                s0 = o.last_sec + 1 if o.last_sec is not None else now_sec - 5
                for s in range(max(s0, now_sec - 4000), now_sec - 1):
                    v = px.bn_sec_mid.get(s)
                    if v is not None:
                        o.on_second(s, v)
        for a, o in self.bn_sig.items():                # reports/167: the second opinion's sigma, one Binance mid per completed second
            mids = self.st.prices[a].bn_sec_mid         # (its last key is the newest completed second: nothing to walk while Binance is silent)
            last = next(reversed(mids), None)
            if last is None or (o.last_sec is not None and last <= o.last_sec):
                continue
            if o.last_sec is not None and last - o.last_sec > SIGMA_GAP_S:      # an outage: its whole move is not a one-second return
                o = self.bn_sig[a] = ClSigma()
            for s in range(o.last_sec + 1 if o.last_sec is not None else last - 5, last + 1):
                if s in mids:
                    o.on_print(s, mids[s])
        for a in self.cfg.lock.assets:
            px = self.st.prices[a]
            if px.cl_last and px.cl_last[1] != self._cl_seen.get(a):          # a new print: how late it arrived (arrival - print time)
                self._cl_seen[a] = px.cl_last[1]
                self._cl_lags.append(px.cl_last[2] - px.cl_last[1])
            if self.ref is not None:       # reports/159: the volatility of Pyth's own prints: a return does not depend on the offset, and
                last = self.ref.last.get(a)                                   # its 15 minutes of warm-up do not wait for it
                if last is None:
                    continue
                secs, first = self.ref.raw[a], self.ref.raw[a][last]
            elif px.cl_last:
                secs, last, first = px.cl_by_sec, px.cl_last[1] // 1000, px.cl_last[0]
            else:
                continue
            o = self.sig[a]
            if o.last_sec is not None and last - o.last_sec > SIGMA_GAP_S:
                o = self.sig[a] = ClSigma()
            if o.last_sec is None:
                o.on_print(last, first)
            else:
                for s in range(o.last_sec + 1, last + 1):
                    v = secs.get(s, o.last_v)
                    o.on_print(s, v)
            if self.early:
                h = self.hsig[a]
                if h.last_sec is not None and last - h.last_sec > 3600:      # an hour without prints: start over
                    h = self.hsig[a] = HourSigma(self.cfg.lock.sigma_window_s)
                if h.last_sec is None:
                    h.on_print(last, first)
                else:
                    for s in range(h.last_sec + 1, last + 1):
                        h.on_print(s, secs.get(s, h.last_v))

    def _shock(self, asset, now, *, cache=True):
        """Largest 3 s Binance move of the last shock_s seconds (bp), cached for 200 ms per asset."""
        c = self._shock_cache.get(asset)
        if cache and c and now - c[0] < 200:
            return c[1]
        look = self.cfg.lock.shock_s
        v = shock_from_samples(hist_samples(self.st.prices[asset].bn_hist, now, int(look * 2) + 7), look)
        if cache:
            self._shock_cache[asset] = (now, v)
        return v

    def _book_ask(self, token):
        b = self.st.books.get(token)
        if not b or not b.asks:
            return None
        if now_ms() - self.st.feed_alive["clob"].get(self._asset_of_token(token), 0) > self.cfg.lock.book_max_age_ms:
            return None
        a = min(b.asks)
        return a, b.asks[a]

    def _asset_of_token(self, token):
        w = self.st.token_window.get(token)
        return w.asset if w else ""

    async def decide_loop(self):
        c = self.cfg.lock
        while self.alive():
            t0 = time.time()
            try:
                self._update_sigma()
                await self.decide_once(now_ms())
            except Exception as e:  # noqa: BLE001
                log.exception("decide error: %s", e)
                self.j.log("error", where="decide", error=str(e)[:300])
            took = int((time.time() - t0) * 1000)
            if took > self.stats["decide_max_ms"]:
                self.stats["decide_max_ms"] = took
            delay = max(0.0, c.tick_ms / 1000 - (time.time() - t0))
            if self._wake is None:
                await asyncio.sleep(delay)
            else:                          # fair: a Binance move wakes the loop at once (reports/83 section 8)
                due = self._due            # ... and so do the levels of section 17 (book, tick past a level, time)
                if due is not None:
                    delay = min(delay, max(0.0, (due - now_ms()) / 1000))
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=delay)
                    self.stats["woken"] = self.stats.get("woken", 0) + 1
                    cause = self._wake_cause or "move"
                    if self.close_react:   # reports/157: at most one woken pass every CLOSE_MIN_GAP_S (a burst of ticks = one pass)
                        gap = CLOSE_MIN_GAP_S - (time.time() - t0)
                        if gap > 0:
                            await asyncio.sleep(gap)
                except asyncio.TimeoutError:
                    cause = "due" if due is not None and now_ms() >= due - 1 else "timer"
                self._wake.clear()
                self._wake_cause = None
                self._cause = cause
                if cause in ("level", "book", "due") or (self.close_react and cause in ("move", "cl")):
                    self.stats["wake_" + cause] = self.stats.get("wake_" + cause, 0) + 1

    async def lag_loop(self, period_s=0.05):
        """Event-loop lag (a busy or starved process sees the market late): max per status interval, and how many
        wake-ups came > 100 ms late. On 9 Nov the VPS lost 12-32 % of its CPU time to the hypervisor (steal)."""
        while self.alive():
            t = time.perf_counter()
            await asyncio.sleep(period_s)
            lag = int((time.perf_counter() - t - period_s) * 1000)
            if lag > self.stats["lag_max_ms"]:
                self.stats["lag_max_ms"] = lag
            if lag > 100:
                self.stats["lag_over_100ms"] += 1

    def _size(self, asset, want):
        """asset_size, and on Pyth prices never more than execution.pyth_max_shares. The cap comes last: it lowers a size and raises none
        (reports/160: capping the numbers of [lock] first dropped XRP's own size and turned its 2 shares near a guard into 5)."""
        want, cap = asset_size(self.cfg.lock, asset, want)
        return (min(want, float(self.feed_cap)) if self.feed_cap else want), cap

    def _second_opinion(self, w, Tc, now, px, bn_now, side):
        """reports/167: the p of `side` by Binance alone (lockmodel.second_opinion), None while its strike or sigma is unknown."""
        c, o = self.cfg.lock, self.bn_sig[w.asset]
        s2 = o.sigma() if o.n >= c.min_sigma_prints else None                   # the same warm-up as the first opinion's sigma
        up = second_opinion(self.tables, w.asset, Tc, self.bn_strike(w.key, w.asset, w.start), now / 1000, px.bn_sec_mid, bn_now,
                            max(s2, c.sigma_floor_bp * 1e-4) if s2 else None)
        return up if up is None or side == "U" else 1 - up

    def _directional_signal(self, w, Tc, K, now, px, cl, bn_now, bn_at_last, *, compare=False, recheck=False):
        c = self.cfg.lock
        if px.bn_last_rx and now - px.bn_last_rx > c.bn_max_age_ms:
            return None, {"why": "bn_stale", "bn_age_ms": now - px.bn_last_rx}
        if self.ref is not None and self.ref.is_frozen(w.asset, now / 1000):
            return None, {"why": "pyth_frozen"}                              # reports/159: Pyth stands still, the market does not
        bn1, bn3 = px.bn_mid_at(now - 1000), px.bn_mid_at(now - 3000)
        up, dn = self._book_ask(w.token_up), self._book_ask(w.token_down)
        a = w.asset

        def evaluate(strike):
            if self.early:
                bz = {}
                if self.bn_z_on:           # reports/141: the Binance confirmation (inputs from bn_confirm_loop / the bot's seconds)
                    bz = {"bn_k": self.bn_strike(w.key, a, w.start), "bn_sigma": self.bn_msigma(a, now / 1000.0),
                          "bn_zmin": float(c.asset_bn_z.get(a, 0.0))}
                return decide_early(c, Tc, strike, now, cl, self.hsig[a].sigma(c.min_sigma_s), bn_now, bn_at_last,
                                    bn1, bn3, up, dn, shock=lambda: self._shock(a, now, cache=not recheck),
                                    band=c.asset_band.get(a), basis_bp=self.basis_bp(a), **bz)
            return decide(c, self.tables, a, Tc, strike, now, px.cl_by_sec, cl,
                          self.sig[a].sigma() if self.sig[a].n >= c.min_sigma_prints else None,
                          bn_now, bn_at_last, bn1, bn3, up, dn,
                          shock=lambda: self._shock(a, now, cache=not (compare or recheck)), basis_bp=self.basis_bp(a))

        sig, ctx = evaluate(K)
        if not sig:
            return sig, ctx
        official = self.published.get(w.key) if self.dur == 900 and c.strike_published else None
        if official and official != K:
            other, check = evaluate(official)
            extra = {"local_K": K, "published_K": official, "local_p": sig["p"], "local_limit": sig["limit"]}
            if not other or other["side"] != sig["side"]:
                return None, {**check, **extra, "why": "published_guard", "reason": check.get("why", "side")}
            if other["p"] < sig["p"] or other["limit"] < sig["limit"]:
                sig = {**other, "p": min(sig["p"], other["p"]), "limit": min(sig["limit"], other["limit"])}
                ctx = check
            ctx.update(extra, published_p=other["p"])
        book = self.st.books.get(w.token_up if sig["side"] == "U" else w.token_down)
        ctx.update(bn_reference_ms=999 if compare else c.bn_reference_ms if self.ref is None else PYTH_BN_MS,
                   bn_move_bp=round(1e4 * math.log(bn_now / bn_at_last), 5) if bn_now and bn_at_last else None,
                   bn_age_ms=now - px.bn_last_rx if px.bn_last_rx else None,
                   cl_age_ms=now - cl[2] if cl else None, oracle_age_ms=now - cl[1] if cl else None,
                   book_age_ms=now - book.last_rx if book and book.last_rx else None)
        if self.bn_sig:
            p2 = self._second_opinion(w, Tc, now, px, bn_now, sig["side"])
            ctx["p_bn"] = None if p2 is None else round(p2, 4)
            if c.bn_agree and (p2 is None or p2 < c.bn_agree - 1e-12):
                return None, {**ctx, "why": "bn_agree_na" if p2 is None else "bn_agree"}
        return sig, ctx

    def _paper_reference(self, w, Tc, K, now, px, cl, bn_now, ref, sig, ctx):
        """One paired observation at the first 95% opportunity for either timestamp on paper.
        It has no broker, reservation or signal counter. A prior paper fill can truncate observation."""
        c = self.cfg.lock
        if (self.cfg.execution.mode != "paper" or c.zone != "close" or self.dur != 900 or c.bn_reference_ms != 0
                or w.key in self._compared or not ref or not K or _cl_stale(c, now, cl)):
            return
        old_ref = px.bn_mid_at(min(now, cl[1] + 999))
        old, info = sig, ctx
        if old_ref != ref:
            old, info = self._directional_signal(w, Tc, K, now, px, cl, bn_now, old_ref, compare=True)
        if not any(s and s["p"] >= .95 for s in (sig, old)):
            return

        def reading(signal, data):
            if not signal:
                return {"why": data.get("why"), "p": data.get("p")}
            return {k: signal[k] for k in ("side", "p", "ask", "limit")}

        self._compared.add(w.key)
        self.j.log("lock_reference", key=w.key, t_dec=now, cl_ts=cl[1], bn_now=bn_now,
                   bn_at_ts=ref, bn_at_end=old_ref, aligned=reading(sig, ctx), legacy=reading(old, info))

    async def decide_once(self, now):
        if self.maker:
            return await self.maker_once(now)
        c = self.cfg.lock
        if self.pending:
            for k in list(self.pending):
                if k not in self.busy and self.end_of(k) * 1000 <= now:
                    self.pending.pop(k, None)
        for k in tuple(self._unconfirmed):
            if k not in self.busy and not self._keep_reserve(k, now / 1000):
                self._unconfirmed.pop(k, None)
        ok, why_risk = self.can_enter()
        cands = []                 # signals of this tick: (margin p - ask, window, signal, shares, ctx)
        caps, trig, due = {}, {}, None      # fair: the wake levels of this pass (fair_wake_levels); close_react: caps too
        hot = {}                            # close_react: asset -> Binance mid of this pass, for the coins that can still enter
        for key, w in list(self.st.windows.items()):
            Tc = self.anchor(w.start)
            rel = now / 1000 - Tc
            if c.stop_price and key not in self.busy and self.entries.get(key):
                self._stop_once(key, w, now)          # reports/114 section 8: until the end of the window, not only in the entry zone
            if not (c.rel_lo <= rel <= c.rel_hi):
                continue
            if self.hedge_cfg and self.entries.get(key):
                if key not in self.busy and now >= self.next_try.get(key, 0):
                    self._hedge_once(key, w, Tc, now)
                continue
            if key in self.busy or len(self.entries.get(key, [])) >= max_entries(c, w.asset):
                continue                   # reports/126: a coin's own cap (lock.asset_entries: BTC 1 = no top-ups)
            if self.early and self.entries.get(key) and (any(e.get("sale") for e in self.entries[key]) or
                                                         self._size(w.asset, c.shares)[0] - self.filled(key)
                                                         < TOPUP_MIN_SHARES - 1e-9):
                continue                   # reports/126: the window holds the coin's full size (or was sold: never bought back)
            wait = self.next_try.get(key, 0)
            if now < wait and (wait == float("inf") or not c.big_calm_s):
                continue
            px = self.st.prices[w.asset]
            if now - self.st.feed_alive.get("binance", 0) > c.bn_max_age_ms:
                self._why(key, "bn_stale")
                continue
            K = self.strike(key, w.asset, w.start)
            cl = px.cl_last
            bn_now = px.bn_mid()
            bn_at_last = self.bn_ref(c, px, cl, now)
            if self.fair:                  # reports/83: the book lags Binance; buy an ask >= fair_edge below the Binance fair value
                spx = self.sig_px(w.asset)
                s_now = spx.bn_mid()
                if self.fut and now - self.st.feed_alive.get("binance_fut", 0) > c.bn_max_age_ms:
                    s_now = None                                   # a stale futures feed is no signal
                self._react_mid[w.asset] = s_now
                K_bn, sg = self.bn_strike(key, w.asset, w.start), self.bsig[w.asset].sigma(c.fair_min_sigma_s)
                a_up, a_dn = self._book_ask(w.token_up), self._book_ask(w.token_down)
                sig, ctx = decide_fair(c, Tc, K_bn, now, s_now, sg, a_up, a_dn)
                ctx["wake"] = self._cause                                  # what started this pass (reports/83 section 17)
                if spx.bn_hist:
                    ctx["sig_age_ms"] = now - spx.bn_hist[-1][0]          # how old the signal tick was at the decision
                    if sig and c.fair_max_sig_age_ms and ctx["sig_age_ms"] > c.fair_max_sig_age_ms:
                        sig, ctx = None, {**ctx, "why": "sig_age"}          # the lag is old: what is left of it is adverse
                if not sig and ok and self._wake is not None and ctx.get("why") != "time":
                    w_caps, w_mids, w_due = fair_wake_levels(c, Tc, K_bn, now, s_now, sg, a_up, a_dn)
                    for side_, cap in w_caps.items():
                        tok, ask = (w.token_up, a_up) if side_ == "U" else (w.token_down, a_dn)
                        if ask:                                            # only an ask below the present best one is new
                            cap = min(cap, round(ask[0] - 0.0005, 4))
                        caps[tok] = cap
                    if w_mids != (None, None):
                        trig.setdefault(w.asset, []).append(w_mids)
                    if w_due is not None and (due is None or w_due < due):
                        due = w_due
            else:
                sig, ctx = self._directional_signal(w, Tc, K, now, px, cl, bn_now, bn_at_last)
                if self.cfg.execution.mode == "paper":
                    self._paper_reference(w, Tc, K, now, px, cl, bn_now, bn_at_last, sig, ctx)
                if self.close_react:       # reports/157: what woke this pass, and what wakes the next one
                    ctx["wake"] = self._cause
                    if not sig and ok and now >= wait:
                        hot[w.asset] = bn_now
                        cap = close_wake_cap(c, ctx)
                        if cap is not None:
                            caps[w.token_up if ctx["side"] == "U" else w.token_down] = cap
            if not sig:
                if ctx.get("why") in GUARD_WHYS:
                    self.guard_t[key] = now
                self._why(key, ctx.get("why"), ctx)
                continue
            if now < wait:                 # the pause after a missed FAK: the guards above are still watched (big_calm_s)
                continue
            self.stats["signals"] += 1
            if self._weak_signal(sig):
                self._why(key, "risk:min_signal_p", ctx)
                continue
            if not ok:
                self._why(key, "risk:" + why_risk, ctx)
                continue
            big = c.big_shares and (sig["p"] >= c.big_shares_p - 1e-12                         # reports/67
                                    or (c.big_late_rel and ctx.get("rel", 0.0) >= c.big_late_rel))    # reports/73
            want = c.big_shares if big else c.shares
            if want > c.shares and c.big_calm_s and now - self.guard_t.get(key, -1e18) < c.big_calm_s * 1000:
                want, ctx = c.shares, {**ctx, "calm": False}       # reports/71: an alarm a moment ago = the small size
            want, cap = self._size(w.asset, want)                   # reports/124: a coin without a proven edge keeps its old size
            if cap:
                ctx = {**ctx, "asset_cap": cap}
            # Apply the standing live size before computing missing shares, slots
            # and in-flight exposure. Paper sizing is not a hypothetical live loss.
            if self.cfg.execution.mode == "live" and self.cfg.risk.max_request_shares:
                want = min(want, self.cfg.risk.max_request_shares)
            if self.early and self.entries.get(key):
                # reports/126: a top-up asks only what is missing to the coin's full size, on the side already held
                es = self.entries[key]
                if any(e["side"] != sig["side"] for e in es):
                    self._why(key, "topup_side", ctx)
                    continue
                held = self.filled(key)
                want = float(math.floor(want - held + 1e-9))
                ctx = {**ctx, "topup": len(es), "held": round(held, 4)}
                if want < TOPUP_MIN_SHARES:
                    continue
            shares = min(want, math.floor(self.cfg.risk.max_usd_per_entry / sig["limit"] * 100) / 100)
            shares, raised = min_order_shares(shares, sig["limit"], self.cfg.risk.max_usd_per_entry)
            if raised:                     # reports/83 section 10: a cheap fair entry is still a valid order ($1.05+)
                ctx = {**ctx, "min_order": True}
            cands.append((sig["p"] - sig["ask"], w, sig, shares, ctx))
        if self._wake is not None:
            self._caps, self._trig, self._due = caps, trig, due
            self._hot = hot
        # Open risk counts the orders still in flight: all coins become eligible in the same tick at rel_lo, and an
        # order takes ~0.3 s to come back, so without the reservation two or three coins went out together past
        # max_open_usd (the limit that makes live "one entry at a time"). The widest margin goes first.
        for _, w, sig, shares, ctx in sorted(cands, key=lambda x: -x[0]):
            need = shares * sig["limit"]
            n_max = self.cfg.risk.max_open_entries
            # reports/126: a top-up (or an order in flight for a window already held) adds shares, not a window
            prov = self.risk["provisional"]
            held_open = lambda k: bool(self.entries.get(k)) and k not in prov      # noqa: E731
            new_w = 0 if held_open(w.key) else 1
            inflight = sum(1 for k in self.pending if not held_open(k))
            if (n_max and self.open_windows() + inflight + new_w > n_max) or shares < 1 or \
                    self.open_cost() + sum(self.pending.values()) + need > self.cfg.risk.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                self._why(w.key, "risk:max_open", ctx)
                continue
            self.busy.add(w.key)
            self.pending[w.key] = need
            loop = asyncio.get_running_loop()
            if not self.fair and self.broker.mode == "live":
                ctx = {**ctx, "decision_ms": now}
                quote_trace.watch(self.st, self.j, w, sig["side"], now)
            loop.create_task(self._execute(w, sig, shares, {**ctx, "t_dec": now},
                                           verify_signal=not self.fair and self.broker.mode == "live"))
            if self.fair:                  # reports/83 section 17: the race for this ask, logged ~1-3 s later
                up = sig["side"] == "U"
                t = loop.create_task(self._race(w.key, w.token_up if up else w.token_down, w.token_down if up else w.token_up,
                                                sig["side"], round(tick_floor(sig["limit"], 0.01), 2), now))
                self._bg.add(t)
                t.add_done_callback(self._bg.discard)

    def _hedge_once(self, key, w, Tc, now):
        """reports/64: insurance on a reversal (LockCfg.hedge_p). Once per window, sent through _execute like an entry; it is not
        held back by max_open_usd or the day stop: it can only make the window's worst case smaller."""
        c = self.cfg.lock
        es = self.entries.get(key, [])
        if not es or any(e.get("hedge") for e in es) or (self.cfg.risk.kill_file and os.path.exists(self.cfg.risk.kill_file)):
            return
        held = {"U": 0.0, "D": 0.0}
        for e in es:
            held[e["side"]] += e["shares"]
        mine = "U" if held["U"] >= held["D"] else "D"
        other = "D" if mine == "U" else "U"
        need = math.floor(held[mine] - held[other] + 1e-6)       # whole shares, like every live FAK of this bot
        if need < 1 or held[mine] < c.hedge_min_shares - 1e-9:
            return
        if now - self.st.feed_alive.get("binance", 0) > c.bn_max_age_ms or (self.ref is not None and self.ref.is_frozen(w.asset, now / 1000)):
            return
        px = self.st.prices[w.asset]
        cl = px.cl_last
        side, p, ctx = decide_state(self.hedge_cfg, self.tables, w.asset, Tc, self.strike(key, w.asset, w.start), now,
                                    px.cl_by_sec, cl, self.sig[w.asset].sigma() if self.sig[w.asset].n >= c.min_sigma_prints
                                    else None, px.bn_mid(), self.bn_ref(self.hedge_cfg, px, cl, now),
                                    px.bn_mid_at(now - 1000), px.bn_mid_at(now - 3000), basis_bp=self.basis_bp(w.asset))
        if side != other:
            return
        ask = self._book_ask(w.token_up if other == "U" else w.token_down)
        cap = p - c.hedge_margin
        if not ask or ask[0] > cap + 1e-9:
            self._why(key, "hedge_wait", {**ctx, "ask": ask[0] if ask else None, "cap": round(cap, 4)})
            return
        limit = min(cap, ask[0] + c.hedge_slip)
        sent = tick_floor(limit, 0.01)                            # the cap _execute sends (0.01 grid)
        if sent < 0.01:
            return
        # a cheap insurance must still be a valid order: at least MIN_BUY_USD, in whole shares. The extra shares are bought at
        # <= model - margin, so they only add to the window when the reversal holds (12 Nov 07:24: Up at 0.09, Up won)
        need = max(need, math.ceil(MIN_BUY_USD / sent - 1e-9))
        self.busy.add(key)
        asyncio.get_running_loop().create_task(self._execute(
            w, {"side": other, "limit": limit, "ask": ask[0], "p": p}, need,
            {**ctx, "hedge": True, "ask": ask[0], "ask_sz": ask[1], "cap": round(cap, 4)}))

    # ---------------------------------------------------------------- sale on a reversal (lock.stop_price, paper)
    def _stop_once(self, key, w, now):
        """reports/114 section 8: sell the held shares of a window once the best ask of our side is at or below lock.stop_price, against
        the bids down to that ask - stop_slip. From the entry until STOP_LAST_S before the end; one sale in flight at a time, the next
        one (the rest of a partial sale, or after a sale that found no bid) retry_ms later."""
        c = self.cfg.lock
        if now < self.stop_next.get(key, 0) or now >= (w.end - STOP_LAST_S) * 1000:
            return
        if self.cfg.risk.kill_file and os.path.exists(self.cfg.risk.kill_file):
            return                                # the kill file STOP: no order at all (as the insurance of _hedge_once)
        es = self.entries.get(key) or []
        if not es:
            return
        side = es[0]["side"]                      # the bought side (one taker entry per window in the early zone)
        held = sum(e["shares"] for e in es if e["side"] == side)
        if held < STOP_MIN_SHARES:
            return
        if now - self.st.feed_alive["clob"].get(w.asset, 0) > c.book_max_age_ms:
            return
        token = w.token_up if side == "U" else w.token_down
        b = self.st.books.get(token)
        if not b or not b.asks:
            return
        ask = min(b.asks)
        if ask > c.stop_price + 1e-9:
            return
        bid = max(b.bids) if b.bids else None
        ctx = {"rel": round(now / 1000 - self.anchor(w.start), 2), "left_s": round(w.end - now / 1000, 1), "held": round(held, 4),
               "ask": ask, "ask_sz": b.asks[ask], "bid": bid, "bid_sz": b.bids.get(bid) if bid is not None else None}
        self.stop_seen.setdefault(key, {k: ctx[k] for k in ("left_s", "ask", "bid")})
        floor = round(max(0.01, ask - c.stop_slip), 4)
        self.busy.add(key)
        asyncio.get_running_loop().create_task(self._sell(w, side, token, held, floor, {**ctx, "t_dec": now}))

    async def _sell(self, w, side, token, shares, floor, ctx):
        key = w.key
        t_sent = now_ms()
        err = False
        try:
            px, got, fee = await self.broker.sell(token, key, side, floor, shares)
        except Exception as e:  # noqa: BLE001
            self.j.log("order_error", key=key, error=str(e)[:300], sale=True)
            px, got, fee, err = 0.0, 0.0, 0.0, True
        finally:
            self.busy.discard(key)
        self.stop_next[key] = now_ms() + self.cfg.lock.retry_ms
        rec = {**ctx, "key": key, "side": side, "floor": floor, "ms": now_ms() - t_sent}
        t_dec = rec.pop("t_dec", None)
        if t_dec is not None:
            rec["queue_ms"] = t_sent - t_dec
        es = self.entries.get(key)
        got = min(got, shares)
        if got <= 1e-9 or not es:
            self.j.log("lock_stop_miss", **{**rec, "error": err})
            return
        es.append({"side": side, "shares": -round(got, 4), "price": round(px, 4), "cost": -round(px * got, 6), "fee": round(fee, 6),
                   "t": time.time(), "limit": floor, "p": None, "sale": True})
        self._save_state()
        self.stats["stop_sales"] = self.stats.get("stop_sales", 0) + 1
        left = sum(e["shares"] for e in es if e["side"] == side)
        self.j.log("lock_stop", **{**rec, "price": round(px, 4), "shares": round(got, 4), "fee": round(fee, 6), "left": round(left, 4),
                                   "first": self.stop_seen.get(key)})
        log.info("STOP %s %s sold %.2f sh @ %.3f (ask %.3f, %.0f s before the end), %.2f left", key, side, got, px, ctx.get("ask", 0),
                 ctx.get("left_s", 0), left)

    # ---------------------------------------------------------------- maker entry (LM, paper)
    def _on_public_trade(self, token, side, price, size, ts_ms, rx):
        w = self.st.token_window.get(token)
        if w is not None:
            self.broker.on_public_trade(token, w.other, side, price, size, ts_ms)

    def _on_maker_fill(self, fill):
        key, q, px = fill["key"], float(fill["size"]), float(fill["price"])
        b = self.bids.get(key)
        e = {"side": fill["side"], "shares": round(q, 4), "price": round(px, 4), "cost": round(px * q, 6),
             "fee": 0.0, "t": time.time(), "limit": px, "p": b["p"] if b else None}
        self.entries.setdefault(key, []).append(e)
        if b and b["oid"] == fill["order_id"]:
            b["size"] -= q
            if b["size"] <= 1e-9:
                self.bids.pop(key, None)
        self.stats["filled"] += 1
        self._save_state()
        self.j.log("fill", key=key, side=fill["side"], price=round(px, 4), size=round(q, 4), ts=fill["ts"], fee=0.0,
                   order_id=fill["order_id"], mode=self.broker.mode)
        self.j.log("lock_entry", key=key, maker=True, price=round(px, 4), shares=round(q, 4))
        log.info("MAKER FILL %s %s %.2f sh @ %.2f", key, fill["side"], q, px)

    async def _cancel_bid(self, key, now, why):
        b = self.bids.pop(key, None)
        if b:
            await self.broker.cancel([b["oid"]], now)
            self.j.log("maker_cancel", key=key, why=why, price=b["price"], side=b["side"])

    def resting_cost(self, skip=None):
        return sum(b["price"] * b["size"] for k, b in self.bids.items() if k != skip)

    async def maker_once(self, now):
        """LM: while the rule holds, keep one bid for the decided side at maker_bid(); pull it the moment the rule (or a
        feed, or risk) fails. One lot of `shares` per window (partial fills count), held to resolution."""
        c = self.cfg.lock
        ok, why_risk = self.can_enter()
        for key, w in list(self.st.windows.items()):
            Tc = self.anchor(w.start)
            rel = now / 1000 - Tc
            have = self.filled(key)
            if not (c.rel_lo <= rel <= c.rel_hi) or have >= c.shares - 1e-9:
                await self._cancel_bid(key, now, "time" if have < c.shares - 1e-9 else "full")
                continue
            px = self.st.prices[w.asset]
            if now - self.st.feed_alive.get("binance", 0) > c.bn_max_age_ms:
                await self._cancel_bid(key, now, "bn_stale")
                self._why(key, "bn_stale")
                continue
            K = self.strike(key, w.asset, w.start)
            cl = px.cl_last
            side, p, ctx = decide_state(c, self.tables, w.asset, Tc, K, now, px.cl_by_sec, cl,
                                        self.sig[w.asset].sigma() if self.sig[w.asset].n >= c.min_sigma_prints
                                        else None, px.bn_mid(), self.bn_ref(c, px, cl, now),
                                        px.bn_mid_at(now - 1000), px.bn_mid_at(now - 3000),
                                        shock=lambda a=w.asset: self._shock(a, now), basis_bp=self.basis_bp(w.asset))
            if side is None or not ok:
                why = ctx.get("why") if side is None else "risk:" + why_risk
                await self._cancel_bid(key, now, why)
                self._why(key, why, ctx)
                continue
            cur = self.bids.get(key)
            if cur and cur["side"] != side:
                await self._cancel_bid(key, now, "side_flip")
                cur = None
            token = w.token_up if side == "U" else w.token_down
            ask = self._book_ask(token)
            b = maker_bid(c, p, ask[0] if ask else None)
            if b is None:
                await self._cancel_bid(key, now, "bid_too_low")
                self._why(key, "bid_too_low", ctx)
                continue
            if cur and abs(cur["price"] - b) < 1e-9:
                continue                                   # already resting at the right price
            size = min(c.shares, math.floor(self.cfg.risk.max_usd_per_entry / b * 100) / 100) - have
            if size < max(w.min_size, 5) - 1e-9:         # exchange minimum: a partly filled lot is not topped up
                await self._cancel_bid(key, now, "min_size")
                continue
            if self.open_cost() + self.resting_cost(skip=key) + size * b > self.cfg.risk.max_open_usd + 1e-9:
                self.stats["skipped_risk"] += 1
                await self._cancel_bid(key, now, "risk:max_open")
                self._why(key, "risk:max_open", ctx)
                continue
            if cur:
                await self._cancel_bid(key, now, "requote")
            book = self.st.books.get(token)
            q_ahead = book.bids.get(b, 0.0) if book else 0.0
            oid = await self.broker.place(token, key, side, b, size, now, queue_ahead=q_ahead)
            self.bids[key] = {"oid": oid, "side": side, "price": b, "size": size, "token": token, "p": p}
            self.stats["signals"] += 1
            self.stats["orders"] += 1
            self._why(key, "bid", ctx)
            self.j.log("maker_bid", key=key, side=side, price=b, size=size, q_ahead=q_ahead,
                       ask=ask[0] if ask else None, **{k: v for k, v in ctx.items() if k != "side"})
        for key in [k for k in self.bids if k not in self.st.windows]:
            await self._cancel_bid(key, now, "window_gone")
        gc = getattr(self.broker, "gc", None)
        if gc:
            gc(now)

    def _why(self, key, why, ctx=None):
        if self.last_why.get(key) != why:
            self.last_why[key] = why
            if ctx and why not in ("time",):
                self.j.log("lock_state", key=key, why=why, **{k: v for k, v in ctx.items() if k != "why"})

    def _reserve_buy(self, key, shares, limit, ctx):
        """Serialize the final read / resize / reservation across live processes.
        Never hold a filesystem lock while waiting for the exchange.
        """
        def commit(n):
            self.pending[key] = fak_budget(n, limit)
            self._unconfirmed[key] = day_budget.buy_reserve(n, limit)
            self._save_state()
            return n

        r = self.cfg.risk
        capped = min(shares, r.max_request_shares) if r.max_request_shares and self.cfg.execution.mode == "live" else shares
        if not PEER_FUSE or r.peer_budget == "off" or self.cfg.execution.mode != "live":
            return commit(capped)
        day = self.today(self.end_of(key))
        with day_budget.reservation_lock(r.state_file):
            try:
                paths = [os.path.realpath(f) for f in [r.state_file, *r.peer_state_files]]
                if len(set(paths)) != len(paths) or len({os.path.dirname(p) for p in paths}) != 1:
                    raise ValueError("budget members must have distinct files in one directory")
                budget = self._budget(self._risk_snapshot(), r.peer_state_files, day)
            except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError) as ex:
                self.j.log("budget_error", key=key, error=type(ex).__name__, action=r.peer_budget)
                return 0 if r.peer_budget == "enforce" else commit(capped)
            fit = day_budget.fit_buy(capped, limit, budget.room)
            ctx.update(budget_day=day, budget_room=round(budget.room, 6), budget_held=round(budget.reserved, 6),
                       budget_mode=r.peer_budget, budget_fit=fit, requested_shares=capped)
            if r.capital_since:
                ctx.update(capital_pnl=round(budget.capital_realized, 6), capital_held=round(budget.capital_reserved, 6),
                           capital_peak=round(budget.capital_peak, 6), capital_room=round(budget.capital_room, 6),
                           profit_only=r.profit_only)
                if r.capital_limit:
                    self._capital_alert(budget, limit)
            if r.peer_budget == "observe":
                return commit(capped)
            if not fit:
                self._why(key, "risk:day_budget", ctx)
                return 0
            return commit(fit)

    def _capital_alert(self, budget, limit):
        """reports/154 (19 Dec, owner: the -$40 stop must not be silent): risk.capital_limit stops every live unit for good once the
        combined realized result is that far below its best UTC close since capital_since (only /status "запас" showed it). When
        even with nothing open a 5-share order no longer fits, journal `capital_stop` ONCE for the whole fleet: the first unit to
        create the marker file next to the state files sends it (alerts.py -> Telegram), the others journal `capital_stop_seen`.
        Read only: it never blocks, resizes or delays a buy, and a fault here is only logged."""
        r = self.cfg.risk
        try:
            left = r.capital_limit + budget.capital_realized - budget.capital_peak
            if left >= day_budget.buy_reserve(5, limit) or getattr(self, "_capital_noted", False):
                return
            self._capital_noted = True
            mark = os.path.join(os.path.dirname(r.state_file) or ".", f".capital_stop-{r.capital_since}-{r.capital_limit:g}")
            first = True
            try:
                os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            except FileExistsError:
                first = False
            except OSError:
                pass                                   # no marker: a second message is better than none
            self.j.log("capital_stop" if first else "capital_stop_seen", limit=r.capital_limit, since=r.capital_since,
                       drawdown=round(budget.capital_peak - budget.capital_realized, 2), left=round(left, 2),
                       total=round(budget.capital_realized, 2), peak=round(budget.capital_peak, 2))
            if first:
                log.error("shared drawdown limit -%.2f reached: no live unit buys until the config changes", r.capital_limit)
        except Exception as ex:  # noqa: BLE001  (an alert must never break the buy path)
            log.warning("capital alert failed: %s", ex)

    def _stop_after_cut(self, key, entries, pnl):
        """Keep stops effective if residual room trims an already sized order. At the same
        fill fraction and price would this loss have tripped a stop? Only use
        that estimate to pause, never in the cash or PnL ledgers.
        """
        if pnl >= 0 or self.today(self.end_of(key)) != self.today():
            return
        extra = sum((e["cost"] + e["fee"]) * (e["budget_cut"]["requested"] / e["budget_cut"]["sent"] - 1)
                    for e in entries if e.get("budget_cut"))
        if extra <= 0:
            return
        r = self.cfg.risk
        self._peer_cache = None
        total = self.wallet_day_pnl()
        if r.peer_loss_limit > 0 and total - extra <= -r.peer_loss_limit and self.risk.get("peer_stop_day") != self.today():
            self.risk["peer_stop_day"] = self.today()
            self._save_state()
            self.j.log("peer_stop", pnl_day=round(self.day_pnl(), 4), wallet_day=round(total, 4),
                       limit=r.peer_loss_limit, budget_cut=True)
        if self.day_pnl() - extra <= -r.daily_loss_limit:
            self._kill("daily loss guard after size reduction")

    def _buy_block(self, w, ctx, *, after_prepare=False):
        """Call after reserving, and after SDK preparation when it may have awaited I/O."""
        if self._stop or os.path.exists(self.cfg.risk.kill_file):
            return "stopping"
        if ctx.get("hedge"):
            return None
        if w.key in self.strike_bad:
            return "strike"
        if after_prepare and ctx.get("budget_mode") == "enforce":
            # Our reservation is already included. A peer may have latched a
            # stop or its state may have become unreadable during SDK I/O.
            r = self.cfg.risk
            try:
                b = self._budget(self._risk_snapshot(), r.peer_state_files, ctx["budget_day"])
            except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError) as ex:
                self.j.log("budget_error", key=w.key, error=type(ex).__name__, action="enforce")
                return "budget_error"
            if b.stopped or b.overdrawn:
                return "peer_stop" if b.stopped else "day_budget"
        ok, reason = self.can_enter()
        if not ok:
            return reason
        if self.cfg.execution.mode == "live" and ctx.get("t_dec") is not None:
            now = now_ms()
            delay = now - ctx["t_dec"]
            c = self.cfg.lock
            if now > (self.anchor(w.start) + c.rel_hi) * 1000:
                return "entry_expired"
            if ((ctx.get("bn_age_ms") or 0) + delay > c.bn_max_age_ms or
                    (ctx.get("cl_age_ms") or 0) + delay > c.cl_max_age_ms or
                    (ctx.get("oracle_age_ms") or 0) + delay > c.cl_max_age_ms + 1000):
                return "stale_before_send"
        return None

    def _recheck_buy(self, w, sig, limit, ctx):
        """Recompute from the latest in-memory feeds after the SDK await. Never widen a signed cap."""
        if self.st.windows.get(w.key) is not w:
            return "signal:window_gone"
        now = now_ms()
        c, px = self.cfg.lock, self.st.prices[w.asset]
        if now - self.st.feed_alive.get("binance", 0) > c.bn_max_age_ms:
            return "signal:bn_stale"
        cl = px.cl_last
        ref = self.bn_ref(c, px, cl, now)
        strike = self.strike(w.key, w.asset, w.start)
        fresh, info = self._directional_signal(w, self.anchor(w.start), strike, now, px, cl,
                                                px.bn_mid(), ref, recheck=True)
        if not fresh:
            why = info.get("why", "invalid")
            if why in GUARD_WHYS:
                self.guard_t[w.key] = now
            return "signal:" + why
        ctx.update(verified_p=round(fresh["p"], 6), verified_ask=fresh["ask"],
                   verified_limit=fresh["limit"], verified_oracle_age_ms=info["oracle_age_ms"])
        if fresh["side"] != sig["side"]:
            return "signal:side"
        if self._weak_signal(fresh):
            return "signal:min_signal_p"
        if limit > fresh["limit"] + 1e-9 or fresh["ask"] > limit + 1e-9:
            return "signal:limit"
        return None

    def _cancel_unsent(self, key, reason, **details):
        """Only for an order known never to have been posted."""
        self.pending.pop(key, None)
        self._unconfirmed.pop(key, None)
        self.busy.discard(key)
        self._save_state()
        self.j.log("order_suppressed", key=key, reason=reason, **details)

    async def _execute(self, w, sig, shares, ctx, *, verify_signal=False):
        key = w.key
        token = w.token_up if sig["side"] == "U" else w.token_down
        # always on the 0.01 grid: valid whether the market tick is 0.01 or 0.001 (a 3-decimal cap on a 0.01 market
        # is rejected by the client); the limit is only a cap, fills happen at the resting asks
        limit = round(tick_floor(sig["limit"], 0.01), 2)
        if sig.get("fine") and fine_tick_ok(sig["ask"], getattr(w, "tick", 0.01)):
            limit = round(tick_floor(sig["limit"], 0.001), 3)     # reports/126: a band cap such as BTC 0.995
        reserve = self.broker.mode == "live" and not ctx.get("hedge")
        if reserve:
            # A decision is queued as a task. STOP or a state update can intervene.
            ok, reason = self.can_enter()
            if self.next_try.get(key) == float("inf"):
                self.busy.discard(key)
                return
            if self._weak_signal(sig):
                ok, reason = False, "min_signal_p"
            if not ok or self._stop or key in self.strike_bad:
                self.busy.discard(key)
                self.pending.pop(key, None)
                self.j.log("order_suppressed", key=key, reason=reason or ("stopping" if self._stop else "strike"))
                return
            # The exchange can match a buy even if we never receive the reply. Persist
            # its reservation before the call. A crash, cancellation or timeout must
            # never turn this window back into a retryable miss on restart.
            try:
                t_risk = now_ms()
                shares = self._reserve_buy(key, shares, limit, ctx)
                ctx["risk_ms"] = now_ms() - t_risk
            except BlockingIOError:
                # A sibling is writing a reservation. Let the next tick recheck
                # the signal and the remaining room with fresh market data.
                self._unconfirmed.pop(key, None)
                self.busy.discard(key)
                self.pending.pop(key, None)
                self.next_try[key] = now_ms() + self.cfg.lock.tick_ms
                self.stats["budget_contention"] = self.stats.get("budget_contention", 0) + 1
                return
            except OSError:
                self._unconfirmed.pop(key, None)
                self.pending.pop(key, None)
                self.busy.discard(key)
                self.next_try[key] = float("inf")
                self.j.log("window_blocked", key=key, reason="risk_state_write_failed")
                return
            if not shares:
                self.pending.pop(key, None)
                self.busy.discard(key)
                self.next_try[key] = now_ms() + 1000
                self.stats["skipped_risk"] += 1
                return
            abort = self._buy_block(w, ctx)
            if abort:
                self._cancel_unsent(key, abort)
                return
        t_sent = now_ms()
        self.stats["orders"] += 1
        err = True

        def before_post():
            reason = self._buy_block(w, ctx, after_prepare=True)
            if not reason and verify_signal:
                reason = self._recheck_buy(w, sig, limit, ctx)
            ctx["prepare_ms"] = now_ms() - t_sent
            return reason

        try:
            checks = {"before_post": before_post} if isinstance(self.broker, LiveTaker) else {}
            px, got, fee = await self.broker.buy(token, key, sig["side"], limit, shares, **checks)
            err = False
        except OrderNotSent as e:
            err = False
            self.stats["orders"] -= 1
            details = {"prepare_ms": now_ms() - t_sent}
            details.update({k: ctx[k] for k in ("risk_ms", "verified_p", "verified_ask", "verified_limit") if k in ctx})
            if isinstance(e, BuyPreparationFailed):
                # Keep a bad token or local signing failure from spinning every tick.
                self.next_try[key] = float("inf")
                details["err"] = type(e.__cause__).__name__
            self._cancel_unsent(key, str(e), **details)
            return
        except Exception as e:  # noqa: BLE001
            self.j.log("order_error", key=key, error=str(e)[:300])
            px, got, fee, err = 0.0, 0.0, 0.0, True
        finally:
            self.busy.discard(key)
            if reserve and err:
                self.next_try[key] = float("inf")
            else:
                self.pending.pop(key, None)
                if reserve:
                    self._unconfirmed.pop(key, None)
        # the decision context plus what was sent. One dict: ctx already has "side" and "limit" (the cap before the
        # 0.01 grid), and passing them again as keywords raised TypeError inside this task, so until 9 Nov no
        # lock_entry / lock_miss line was ever written (paper and live) and the miss rate was invisible
        rec = {**ctx, "key": key, "side": sig["side"], "limit": limit, "ms": now_ms() - t_sent}
        if "prepare_ms" in rec:
            rec["post_ms"] = rec["ms"] - rec["prepare_ms"]
        t_dec = rec.pop("t_dec", None)
        if t_dec is not None:      # decision -> the order task running: time lost in our own event loop (reports/83 section 14)
            rec["queue_ms"] = t_sent - t_dec
            if self.fair:          # the answer for lock_race (section 17)
                self._race_res[(key, t_dec)] = {"got": round(got, 4), "ans_ms": now_ms() - t_dec, "error": err}
                while len(self._race_res) > 50:
                    self._race_res.pop(next(iter(self._race_res)))
        hedge = bool(ctx.get("hedge"))
        if got <= 1e-9:
            self.stats["missed"] += 1
            if err and self.broker.mode == "live":
                # a timeout / dropped reply may hide a matched order: never send a second one in this window
                # (worst case one unknown entry <= max_usd_per_entry; the wallet balance shows it)
                self.next_try[key] = float("inf")
                self.j.log("window_blocked", key=key, reason="order_error")
            else:
                self.next_try[key] = now_ms() + self.cfg.lock.retry_ms
                if reserve:
                    self._save_state()
            self.j.log("lock_hedge_miss" if hedge else "lock_miss", **{**rec, "error": err})
            return
        self.stats["filled"] += 1
        if (self.fair or self.early) and self.cfg.lock.fair_gap_s > 0:
            # the next entry of this window only on a new lag (reports/83 s. 12); early: a top-up after the gap (reports/126)
            self.next_try[key] = now_ms() + int(self.cfg.lock.fair_gap_s * 1000)
        e = {"side": sig["side"], "shares": round(got, 4), "price": round(px, 4), "cost": round(px * got, 6),
             "fee": round(fee, 6), "t": time.time(), "limit": limit, "p": sig["p"]}
        if reserve and ctx.get("budget_mode") == "enforce" and ctx["requested_shares"] > shares:
            e["budget_cut"] = {"requested": ctx["requested_shares"], "sent": shares}
        if hedge:
            e["hedge"] = True
        self.entries.setdefault(key, []).append(e)
        try:
            self._save_state()
        except OSError:
            # The pre-send state still blocks a duplicate. Preserve fill evidence.
            log.exception("risk state write failed after fill %s", key)
            self.next_try[key] = float("inf")
            self._stop = True
        self.j.log("fill", key=key, side=sig["side"], price=round(px, 4), size=round(got, 4), ts=now_ms(),
                   fee=round(fee, 6), order_id="fak", mode=self.broker.mode)
        if hedge:
            es = self.entries[key]
            cost = sum(x["cost"] + x["fee"] for x in es)
            pay = [sum(x["shares"] for x in es if x["side"] == s_) for s_ in ("U", "D")]
            self.j.log("lock_hedge", **{**rec, "price": round(px, 4), "shares": round(got, 4),
                                        "worst": round(min(pay) - cost, 4), "best": round(max(pay) - cost, 4)})
            log.info("HEDGE %s %s %.2f sh @ %.3f (p=%.4f) window worst %+.2f", key, sig["side"], got, px, sig["p"],
                     min(pay) - cost)
            return
        self.j.log("lock_entry", **{**rec, "price": round(px, 4), "shares": round(got, 4)})
        log.info("ENTRY %s %s %.2f sh @ %.3f (p=%.4f ask=%.3f limit=%.3f rel=%.1f)", key, sig["side"], got, px,
                 sig["p"], sig["ask"], limit, ctx.get("rel", 0))
        self._excess_check(w, sig["side"], token, shares, got, px, limit)

    # ---------------------------------------------------------------- excess of a dollar-budget purchase (execution.excess_sell, live)
    def _excess_check(self, w, side, token, planned, got, px, limit):
        """reports/133: a live FAK BUY spends shares x limit dollars at the resting asks, so a fill far below the cap (the market turned
        against the side while the order flew: our model was already out of date, the market was not) brings more shares than the rule
        asked for. Those extra shares are priced fairly by the market at that moment (reports/131: 8 of 11 such fills won vs 7.15 priced),
        so holding them is no edge, only a bigger loss: they are sold at once. Whole shares, >= EXCESS_MIN_SHARES and >= MIN_SELL_USD."""
        if self.broker.mode != "live" or not self.cfg.execution.excess_sell:
            return
        extra = math.floor(got - planned + 1e-9)
        if extra < EXCESS_MIN_SHARES or extra * px < MIN_SELL_USD:
            return
        now = now_ms()
        self.j.log("lock_excess", key=w.key, side=side, planned=round(planned, 4), got=round(got, 4), price=round(px, 4), limit=limit,
                   extra=extra, left_s=round(w.end - now / 1000, 1))
        log.info("EXCESS %s %s bought %.2f sh @ %.3f instead of %.2f: selling %d", w.key, side, got, px, planned, extra)
        t = asyncio.get_running_loop().create_task(self._sell_excess(w, side, token, extra, px, now))
        self._bg.add(t)                           # a strong reference: the loop keeps only weak ones
        t.add_done_callback(self._bg.discard)

    def _excess_floor(self, token, px_buy):
        b = self.st.books.get(token)
        bid = max(b.bids) if b and b.bids else None
        ref = px_buy if bid is None else min(px_buy, bid)
        return max(0.01, round(tick_floor(ref - EXCESS_SLIP, 0.01), 2))

    def _excess_block(self, w, t_fill):
        now = now_ms()
        if self._stop or (self.cfg.risk.kill_file and os.path.exists(self.cfg.risk.kill_file)):
            return "kill_file"
        if now >= (w.end - STOP_LAST_S) * 1000:
            return "window_end"
        if now - t_fill > EXCESS_MAX_S * 1000:
            return "timeout"
        return None

    async def _sell_excess(self, w, side, token, extra, px_buy, t_fill):
        """Sell `extra` shares of `w` (EXCESS_*): while the exchange answers that the shares are not in the wallet yet (the purchase
        settles on chain) or that no bid was >= the floor, try again EXCESS_RETRY_MS later; a partial sale leaves the rest for the
        next try. Ends when sold, after EXCESS_MAX_S, STOP_LAST_S before the end, on the kill file, on any other refusal, or on an
        unknown outcome (never a second order then). A sale is a negative entry like lock.stop_price's (settle / provisional / open
        risk count it), so the window's journal and the hourly report show the real result."""
        key, left, tries, sold, usd, fee_all, why, checked, r = w.key, float(extra), 0, 0.0, 0.0, 0.0, "sold", False, ""
        while left >= EXCESS_MIN_SHARES - 1e-9:
            block = self._excess_block(w, t_fill)
            if block:
                why = block
                break
            floor = self._excess_floor(token, px_buy)
            tries += 1
            self.busy.add(key)
            try:
                checks = {"before_post": lambda: self._excess_block(w, t_fill)} if isinstance(self.broker, LiveTaker) else {}
                px, got, fee = await self.broker.sell(token, key, side, floor, left, **checks)
            except OrderNotSent as e:
                why = str(e)
                break
            except Exception as e:  # noqa: BLE001
                self.j.log("order_error", key=key, error=str(e)[:300], sale=True)
                why = "error"
                break
            finally:
                self.busy.discard(key)
            got = min(got, left)
            if got > 1e-9:
                es = self.entries.get(key)
                if es is None:                    # settled meanwhile (cannot happen before the end): keep the books straight anyway
                    self.j.log("lock_excess_orphan", key=key, side=side, price=round(px, 4), shares=round(got, 4))
                    why = "settled"
                    break
                es.append({"side": side, "shares": -round(got, 4), "price": round(px, 4), "cost": -round(px * got, 6), "fee": round(fee, 6),
                           "t": time.time(), "limit": floor, "p": None, "sale": True, "excess": True})
                self._save_state()
                sold += got
                usd += px * got
                fee_all += fee
                left = float(math.floor(left - got + 1e-9))
                self.j.log("lock_excess_sale", key=key, side=side, price=round(px, 4), shares=round(got, 4), fee=round(fee, 6), floor=floor,
                           left=left, tries=tries, ms=now_ms() - t_fill)
                continue
            r = getattr(self.broker, "last_reject", "") or ""
            if r == "not_enough_balance" and not checked and hasattr(self.broker, "balance_of"):
                checked = True                    # once, read-only: the shares not there yet (settling) or no approval of the wallet?
                try:                              # journal only: the exchange's own text decides (no_allowance stops the sale)
                    bal, approved = await self.broker.balance_of(token)
                    self.j.log("sale_balance", key=key, shares=round(bal, 4), approved=approved, ms=now_ms() - t_fill)
                except Exception as e:  # noqa: BLE001
                    self.j.log("sale_balance", key=key, error=str(e)[:200])
            if r not in ("not_enough_balance", "fak_not_filled"):
                why = r or "rejected"             # anything else (a pending sale too): no second order
                break
            await asyncio.sleep(EXCESS_RETRY_MS / 1000)
        # the loop ends by itself only when the rest is under the exchange minimum (why stays "sold"): that rest is kept
        self.stats["excess_sales"] = self.stats.get("excess_sales", 0) + (1 if sold > 0 else 0)
        self.j.log("lock_excess_done", key=key, side=side, extra=extra, sold=round(sold, 4), price=round(usd / sold, 4) if sold else None,
                   fee=round(fee_all, 6), left=left, tries=tries, why=why, last=r, buy_price=round(px_buy, 4), ms=now_ms() - t_fill)
        log.info("EXCESS %s sold %.2f of %d (%s, %d tries)", key, sold, extra, why, tries)

    # ---------------------------------------------------------------- settlement
    def _provisional(self, key):
        """Our own outcome once the closing prints are in (minutes before Gamma): count a loss at once and free the
        open-risk slot. Up to 3 dropped prints are forward-filled like the strike (RTDS drops ~1% of the seconds, so a
        third of the windows miss one: without the fill those windows had no provisional result and, with
        max_open_usd = 5, kept the next window blocked until Gamma settled). A filled TWAP closer than
        PROV_MIN_BP to the strike is too close to call: wait for Gamma."""
        if key in self.risk["provisional"] or key in self.risk["settled"] or key in self.strike_bad:
            return
        a, T = key.rsplit("-", 1)
        Tc = self.anchor(T)
        K = self.strikes.get(key)
        if K is None:
            return
        C, miss = close_from_prints(self.st.prices[a].cl_by_sec, Tc)
        dual = (self.dur == 900 and self.cfg.lock.strike_published) or self.ref is not None
        if dual:
            K = self.published.get(key, K)
        # In a photo finish even 60 received prints can disagree with the exchange.
        # Keep the full cost at risk until settlement when the margin is ambiguous.
        # On Pyth prints (reports/159) the margin is three errors of that source.
        if C is None or ((miss or dual) and abs(C / K - 1) * 1e4 < max(PROV_MIN_BP, 3 * self.basis_bp(a))):
            return
        up = C >= K
        pnl = 0.0
        for e in self.entries.get(key, []):
            won = (e["side"] == "U") == up
            pnl += (e["shares"] if won else 0.0) - e["cost"] - e["fee"]
        self.risk["provisional"][key] = round(pnl, 6)
        self.j.log("provisional", key=key, winner="Up" if up else "Down", pnl=round(pnl, 4), missing=miss)
        self._save_state()

    async def settle_loop(self):
        while self.alive() or self.entries:
            now = time.time()
            for key in list(self.entries):
                a, T = key.rsplit("-", 1)
                T = int(T)
                Tc = self.anchor(T)
                if now >= Tc + 302:
                    self._provisional(key)
                if now < Tc + 330:
                    continue
                m = self.meta.get(key)
                slug = m["slug"] if m else slug_for(a, T, self.tag)
                try:
                    e = await asyncio.to_thread(fetch_event, slug)
                    mm = parse_event(e) if e else None
                except Exception as ex:  # noqa: BLE001
                    log.warning("settle %s: %s", key, ex)
                    continue
                if not mm or not mm.get("winner"):
                    if now > Tc + 3600:
                        self.j.log("settle_timeout", key=key)
                    continue
                if self.broker.mode == "live" and not self.maker:
                    # Re-read fee metadata at resolution, including after a restart.
                    schedule = e["markets"][0].get("feeSchedule")
                    if isinstance(schedule, dict):
                        self.meta.setdefault(key, {"slug": slug})["_fee_schedule"] = schedule
                self._settle(key, mm["winner"])
            if not self.alive() and not self.entries:
                break
            await asyncio.sleep(10)

    def _market_estimate(self, key, entries, payoff):
        """Estimate separately at the published taker rate. Never change spending or stop calculations.
        A FAK VWAP can mix price levels, so the estimate is not a wallet statement."""
        schedule = self.meta.get(key, {}).get("_fee_schedule")
        if not schedule or self.broker.mode != "live" or self.maker:
            return {}
        try:
            rate = float(schedule["rate"])
            if isinstance(schedule["rate"], bool) or not 0 <= rate <= 1 or float(schedule["exponent"]) != 1:
                return {}
            principal = sum(e["cost"] for e in entries)
            fee = 0.0
            for entry in entries:
                n = abs(entry["shares"])
                price = abs(entry["cost"]) / n
                if not 0 <= price <= 1:
                    return {}
                fee += n * fee_per_share(price, rate)
            return {"market_rate": rate, "market_fee": round(fee, 6), "market_pnl": round(payoff - principal - fee, 6)}
        except (KeyError, ZeroDivisionError, TypeError, ValueError, OverflowError):
            return {}

    def _settle(self, key, winner):
        es = self.entries.pop(key, [])
        up = sum(e["shares"] for e in es if e["side"] == "U")
        dn = sum(e["shares"] for e in es if e["side"] == "D")
        cost = sum(e["cost"] + e["fee"] for e in es)
        payoff = up if winner == "Up" else dn
        pnl = payoff - cost
        day = self.today(self.end_of(key))
        self.risk["realized_by_day"][day] = round(self.risk["realized_by_day"].get(day, 0.0) + pnl, 6)
        self.risk["settled"].append(key)
        self.risk["provisional"].pop(key, None)
        self._stop_after_cut(key, es, pnl)
        self._save_state()
        cuts = [e["budget_cut"] for e in es if e.get("budget_cut")]
        self.j.log("settle", key=key, winner=winner, up=round(up, 4), down=round(dn, 4), cost=round(cost, 4),
                   **({"budget_cuts": cuts} if cuts else {}), settlement_day=day, duration=self.dur,
                   payoff=round(payoff, 4), rebate=0.0, pnl=round(pnl, 4), **self._market_estimate(key, es, payoff))
        sales = [e for e in es if e.get("sale")]
        if sales:                  # lock.stop_price (reports/114 section 8): the window as it was vs held to resolution
            buys = [e for e in es if not e.get("sale")]
            hold = sum(e["shares"] for e in buys if (e["side"] == "U") == (winner == "Up")) - sum(e["cost"] + e["fee"] for e in buys)
            sold = -sum(e["shares"] for e in sales)
            # execution.excess_sell (reports/133): the same comparison for the sold excess of a dollar-budget purchase
            kind = "lock_excess_result" if any(e.get("excess") for e in sales) else "lock_stop_result"
            self.j.log(kind, key=key, winner=winner, side=buys[0]["side"] if buys else None,
                       won=bool(buys) and (buys[0]["side"] == "U") == (winner == "Up"), bought=round(sum(e["shares"] for e in buys), 4),
                       sold=round(sold, 4), price=round(-sum(e["cost"] for e in sales) / sold, 4) if sold > 0 else None,
                       pnl=round(pnl, 4), hold_pnl=round(hold, 4), saved=round(pnl - hold, 4))
        log.info("SETTLE %s %s pnl=%+.3f day=%+.2f", key, winner, pnl, self.day_pnl())
        ok, _ = self.can_enter()

    # ---------------------------------------------------------------- status / run
    async def status_loop(self):
        while self.alive():
            await asyncio.sleep(30)
            sg = {a: round((o.sigma() or 0) * 1e4, 3) for a, o in self.sig.items()}
            if self.early:                 # the sigma the early rule uses (one hour), None until min_sigma_s of returns
                sg = {a: round((o.sigma(self.cfg.lock.min_sigma_s) or 0) * 1e4, 3) for a, o in self.hsig.items()}
            if self.fair:                  # the Binance sigma of the fair rule (10 s returns, one hour)
                sg = {a: round((o.sigma(self.cfg.lock.fair_min_sigma_s) or 0) * 1e4, 3) for a, o in self.bsig.items()}
            if self.fut:                   # is the futures feed alive (the server may not reach fstream)?
                self.stats["fut_age_ms"] = now_ms() - self.st.feed_alive.get("binance_fut", 0)
            if self._cl_lags:
                xs = sorted(self._cl_lags)
                self.stats["cl_lag_ms"] = xs[len(xs) // 2]
                self._cl_lags = []
            if self.ref is not None:       # reports/159: offset and error of Pyth against Chainlink, bp (None = no offset yet = no price)
                self.stats["pyth"] = {a: [None if self.ref.offset_bp(a, time.time()) is None else
                                          round(self.ref.offset_bp(a, time.time()), 2), round(self.ref.noise_bp(a), 2)]
                                      for a in self.ref.assets}
                self.stats["pyth_frozen"] = [a for a in self.ref.assets if self.ref.is_frozen(a, time.time())]
                if self.cfg.execution.pyth_journal:
                    self.journal_prints(time.time())
            if self.feed in ("polybolt", "both", "pyth"):
                stamp = now_ms()
                self.stats["cl_ages_ms"] = {a: stamp - px.cl_last[1] if px.cl_last else None
                                            for a, px in self.st.prices.items()}
                if self.cfg.execution.cl_blind_alert:
                    seen = [px.cl_last[1] for px in self.st.prices.values() if px.cl_last]
                    # A cold start needs time for calibration, but the raw stream should be live at once.
                    limit = CL_BLIND_S
                    if self.feed == "pyth":
                        raw_age = (stamp - self.st.feed_alive.get("pyth", self._cl_t0)) / 1000
                        if self._cl_cold and not seen and raw_age < CL_BLIND_S:
                            limit += PYTH_WARM_S
                    self._cl_blind, ev = cl_blind_step(self._cl_blind, max(seen or [self._cl_t0]), stamp, limit)
                    if ev:
                        kind, kw = ev
                        if kind == "cl_blind":
                            kw["key_set"] = chainlink_key(os.environ) is not None
                            if self.feed == "pyth":
                                kw["raw_stale"] = raw_age >= CL_BLIND_S
                        self.j.log(kind, **kw, feed=self.feed)
            self.stats["gc_max_ms"], GC_PAUSE["max_ms"] = round(GC_PAUSE["max_ms"], 1), 0.0     # longest GC pause of the 30 s
            for tok in [t for t in self._trades if t not in self.st.token_window]:
                del self._trades[tok]                                   # lock_race: trades of windows that are gone
            self.stats["gc_gen2"] = GC_PAUSE["gen2"]                                           # full collections so far
            msg = (f"day={self.day_pnl():+.2f} open=${self.open_cost():.2f} stats={self.stats} sigma_bp={sg} "
                   f"windows={sorted(self.st.windows)} killed={self.risk.get('killed_day') == self.today()}")
            log.info(msg)
            self.j.log("status", pnl=round(self.day_pnl(), 4), open_worst=round(self.open_cost(), 4),
                       stats=dict(self.stats), sigma_bp=sg)
            self.stats["lag_max_ms"] = self.stats["decide_max_ms"] = 0      # maxima per 30 s interval
            self.stats.pop("ping_ms", None)
            self.stats.pop("cl_lag_ms", None)
            self._save_state()

    def journal_prints(self, now):
        """reports/160: the raw Pyth prints of every whole minute that ended 5 s ago or more, one `pyth_prints` line per coin (v = the prices
        of the seconds s0 .. s0 + 59, null = no print). They stay in the server's journal: the prices are Pyth's and are not published."""
        end = int(now - 5) // 60 * 60
        for m in range(max(self._prints_m or 0, end - 600 if self._prints_m else end - 120), end, 60):
            for a in self.ref.assets:
                v = [self.ref.raw[a].get(s) for s in range(m, m + 60)]
                if any(v):
                    self.j.log("pyth_prints", asset=a, s0=m, v=v)
        self._prints_m = end

    async def _on_stopping(self):
        """Hook of run(): called once the bot stops, before it waits up to 15 min for its open windows to settle. The lock
        bots' taker orders never rest, so there is nothing to do; FairMaker pulls its bids."""
        return None

    def extra_loops(self):
        """Hook of run(): more coroutines to run next to the bot's own loops (they end with the bot). FairMaker adds its report."""
        return []

    def fut_lag_sink(self):
        """Hook of run(): a dict the futures feed fills with {asset: (rx ms, rx - exchange time ms, exchange time ms)}, or None (every
        bot but the v8 ladder: nothing is recorded and the feed is called exactly as before)."""
        return None

    def _fut_feed(self):
        sink = self.fut_lag_sink()
        return binance_futures_feed(self.st, self.alive) if sink is None else binance_futures_feed(self.st, self.alive, lag_sink=sink)

    async def _refreeze(self, after_s=120.0):
        """Freeze once more when the feeds, connections and SDK caches created at start-up exist (reports/83 section 14)."""
        await asyncio.sleep(after_s)
        if self.alive():
            self.j.log("gc_freeze", frozen=freeze_gc())

    async def run(self):
        if self.cfg.execution.mode == "live" and self.cfg.risk.capital_since and not os.path.isfile(self._state_path()):
            raise RuntimeError("missing live risk history; refusing to reset the cumulative allowance")
        await self.broker.start()
        self.j.log("start", mode=self.broker.mode, config=asdict(self.cfg), feed=self.feed, cold=self._cl_cold,
                   key_set=chainlink_key(os.environ) is not None)
        self._accept_restart()
        if self.killed_for_good():
            self.j.log("kill_restart", reason=self.risk.get("kill_reason"), pnl_day=round(self.day_pnl(), 4))
            log.error("day stop or manual hold (%s): stopping, requires /restart on a later day", self.risk.get("kill_reason"))
            self._save_state()
            await self.broker.stop()
            return
        self.j.log("gc_freeze", frozen=freeze_gc())       # the SDK and modules are loaded: no more full-GC pauses on them
        self._bg.add(asyncio.get_running_loop().create_task(self._refreeze()))
        feed = self.feed
        cl_feeds = ([rtds_feed(self.st, self.alive)] if feed in ("rtds", "both") else []) + (
            [polybolt_feed(self.st, self.alive)] if feed in ("polybolt", "both") else []) + (
            [pyth_feed(self.st, self.ref, self.alive), self.pyth_strike_loop()] if self.ref is not None else [])
        tasks = [asyncio.create_task(x) for x in (
            self.discover_loop(), *cl_feeds, binance_feed(self.st, self.alive),
            *([self._fut_feed()] if self.fut else []),
            self.decide_loop(), self.status_loop(), self.strike_check_loop(), self.lag_loop(),
            self.warm_loop(), *([self.bn_confirm_loop()] if self.bn_z_on else []), *self.extra_loops())]
        tasks += [asyncio.create_task(f.run()) for f in self.feeds.values()]
        settle = asyncio.create_task(self.settle_loop())
        try:
            while self.alive():
                await asyncio.sleep(1)
                if self.alive() and settle.done():
                    if not settle.cancelled() and settle.exception() is not None:
                        raise settle.exception()
                    raise RuntimeError("settlement loop exited while trading")
                dead = [t for t in tasks if t.done() and t.exception()]
                if dead:
                    raise dead[0].exception()
        finally:
            self._stop = True
            for t in tasks:
                t.cancel()
            try:
                await self._on_stopping()          # the live maker pulls its resting bids here, not after the settle wait
            except Exception as e:  # noqa: BLE001
                log.exception("stopping: %s", e)
                self.j.log("error", where="on_stopping", error=str(e)[:300])
            self._save_state()
            self.j.log("stopped", pnl=round(self.day_pnl(), 4), stats=dict(self.stats))
            try:
                await asyncio.wait_for(settle, timeout=self._settle_wait())
            except (asyncio.TimeoutError, asyncio.CancelledError):
                settle.cancel()
            finally:
                await self.broker.stop()
                self.j.log("final", pnl=round(self.day_pnl(), 4), open=len(self.entries))
