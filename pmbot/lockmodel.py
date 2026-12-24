"""TWAP-lock model for the last minute of a 5m Up/Down window (reports/44_twap_lock.md).

Resolution: Up  <=>  C >= K, where C is the mean of the 60 Chainlink prints whose RTDS timestamps fall in
[T+238, T+297] and K (price to beat) is the same mean over [T-62, T-3] (checked on 600 windows against Gamma's
priceToBeat: median error 0.000 bp, outcome reproduced in 444/445 windows).

At a moment inside the closing window, n prints are known (sum A). Prints that already happened but did not reach us
(RTDS delivers ~1.4 s late) are nowcast with Binance; the remaining m future prints are random. With S the nowcast
spot, Up  <=>  X_m >= thr = (60 K - A') / (m S) - 1, where X_m is the mean return of the next m prints. The
probability comes from an EMPIRICAL table of Y_m = X_m / (sigma * sqrt(v_m)) built from 37 h of Chainlink prints
(tails are ~3x fatter than Gaussian: the 0.1% quantile is about -10 sigma), with sigma = EWMA (half-life 900 s) of
1 s Chainlink log returns and v_m = (m+1)(2m+1)/(6m) the random-walk variance factor of an m-print average.
"""
import math
import os
from collections import deque
from itertools import islice

import numpy as np

TW_LO, TW_HI = 238, 297           # closing TWAP: RTDS print timestamps (s) in [T+238, T+297]
OPEN_LO, OPEN_HI = -62, -3        # strike: [T-62, T-3]
M = 60
FLOOR = 1e-4                      # never claim more than 99.99% (overlapping samples, ~2 days of data)
DEFAULT_TABLES = os.path.join(os.path.dirname(__file__), "..", "config", "lock_tables.npz")


def vfac(m):
    m = max(int(m), 1)
    return (m + 1) * (2 * m + 1) / (6 * m)


class Tables:
    """Survival function P(Y_m >= y) per asset and m on a fixed y grid (built by scripts/build_lock_tables.py)."""

    def __init__(self, path=DEFAULT_TABLES):
        z = np.load(path, allow_pickle=False)
        self.y = z["y"]
        self.assets = [str(a) for a in z["assets"]]
        self.s = {a: z[f"s_{a}"] for a in self.assets}     # shape (60, len(y)); row m-1

    def surv(self, asset, m, y):
        if not math.isfinite(y):
            return FLOOR if y > 0 else 1 - FLOOR
        tab = self.s.get(asset)
        if tab is None:
            tab = self.s[self.assets[0]]
        m = min(max(int(m), 1), M)
        p = float(np.interp(y, self.y, tab[m - 1], left=1.0, right=0.0))
        return min(max(p, FLOOR), 1 - FLOOR)


def build_tables(series_by_asset, halflife=900, y_grid=None):
    """series_by_asset: asset -> 1 s price array (gaps forward-filled). Returns the npz payload dict."""
    y_grid = np.round(np.arange(-40, 40.0001, 0.05), 4) if y_grid is None else y_grid
    out = {"y": y_grid, "assets": np.array(sorted(series_by_asset))}
    for a, v in series_by_asset.items():
        v = np.asarray(v, dtype=float)
        lr = np.diff(np.log(v), prepend=np.nan)
        r2 = np.nan_to_num(lr ** 2, nan=0.0)
        # pandas ewm(halflife, adjust=True, min_periods=120) on squared returns
        alpha = 1 - 0.5 ** (1 / halflife)
        num = den = 0.0
        sig = np.full(len(v), np.nan)
        for i in range(len(v)):
            if i == 0:
                continue
            num = num * (1 - alpha) + r2[i]
            den = den * (1 - alpha) + 1.0
            if i >= 120:
                sig[i] = math.sqrt(num / den)
        cs = np.concatenate([[0.0], np.cumsum(v)])
        n = len(v)
        surv = np.zeros((M, len(y_grid)), dtype=np.float32)
        for m in range(1, M + 1):
            i = np.arange(0, n - m)
            fut = (cs[i + m + 1] - cs[i + 1]) / m
            Y = (fut / v[i] - 1.0) / (sig[i] * math.sqrt(vfac(m)))
            Y = np.sort(Y[np.isfinite(Y)])
            k = len(Y) - np.searchsorted(Y, y_grid, side="left")
            surv[m - 1] = k / len(Y)
        out[f"s_{a}"] = surv
    return out


class ClSigma:
    """EWMA of squared 1 s Chainlink log returns (half-life 900 s, like the tables), gaps forward-filled."""

    def __init__(self, halflife=900.0, min_n=120):
        self.alpha = 1 - 0.5 ** (1 / halflife)
        self.num = self.den = 0.0
        self.n = 0
        self.min_n = min_n
        self.last_sec = None
        self.last_v = None

    def on_print(self, sec, v):
        if v is None or v <= 0:
            return
        if self.last_sec is None:
            self.last_sec, self.last_v = sec, v
            return
        if sec <= self.last_sec:
            return
        for _ in range(min(sec - self.last_sec - 1, 120)):      # forward-filled seconds = zero returns
            self._add(0.0)
        self._add(math.log(v / self.last_v) ** 2)
        self.last_sec, self.last_v = sec, v

    def _add(self, r2):
        self.num = self.num * (1 - self.alpha) + r2
        self.den = self.den * (1 - self.alpha) + 1.0
        self.n += 1

    def sigma(self):
        if self.n < self.min_n or self.den <= 0:
            return None
        return math.sqrt(self.num / self.den)


class HourSigma:
    """Root mean square of the 1 s Chainlink log returns of the last `window_s` seconds (the early rule, reports/80-81).
    The EWMA of ClSigma (half-life 15 min) forgets a jump quickly: almost every "impossible" loss of a 3-sigma lead came
    after a calm stretch right before a sharp move, and a one-hour sigma removed them (15m, 180 s before the end, z >= 3:
    5-minute sigma 822 windows / 11 lost, one-hour sigma 715 / 0). Kept in per-minute buckets so the state file can
    carry it over a restart; forward-filled seconds are zero returns like in ClSigma."""

    def __init__(self, window_s=3600):
        self.window_s = int(window_s)
        self.buckets = {}          # minute (sec // 60) -> [sum of r^2, seconds]
        self.last_sec = None
        self.last_v = None

    def on_print(self, sec, v):
        if v is None or v <= 0:
            return
        if self.last_sec is None:
            self.last_sec, self.last_v = sec, v
            return
        if sec <= self.last_sec:
            return
        for s in range(self.last_sec + 1, min(sec, self.last_sec + 121)):
            self._add(s, 0.0)
        self._add(sec, math.log(v / self.last_v) ** 2)
        self.last_sec, self.last_v = sec, v

    def _add(self, sec, r2):
        m = sec // 60
        b = self.buckets.get(m)
        if b is None:
            b = self.buckets[m] = [0.0, 0]
            lo = (sec - self.window_s) // 60
            for old in [k for k in self.buckets if k <= lo]:
                del self.buckets[old]
        b[0] += r2
        b[1] += 1

    @property
    def n(self):
        return sum(b[1] for b in self.buckets.values())

    def sigma(self, min_n=1800):
        n = self.n
        if n < max(min_n, 1):
            return None
        return math.sqrt(sum(b[0] for b in self.buckets.values()) / n)

    def to_dict(self):
        return {"b": {str(k): [round(v[0], 16), v[1]] for k, v in self.buckets.items()},
                "last_sec": self.last_sec, "last_v": self.last_v}

    def load(self, d):
        self.buckets = {int(k): [float(v[0]), int(v[1])] for k, v in (d.get("b") or {}).items()}
        self.last_sec, self.last_v = d.get("last_sec"), d.get("last_v")


class BlockSigma:
    """1 s sigma for a look minutes ahead (the fair-value rule, reports/83): RMS of `block`-second log returns over the last
    `lookback` seconds, divided by sqrt(block). Fed with one Binance mid per second; skipped seconds are forward-filled.
    1 s returns understate the minute-scale moves (Binance 9-16 Nov, bp per sqrt(s): BTC 0.85 from 1 s returns, 0.96 from
    10 s, 0.97 from 60 s; ETH 1.18 / 1.31 / 1.30), and the rule looks 1-14 minutes ahead (reports/80 section 8)."""

    def __init__(self, lookback=3600, block=10):
        self.block = int(block)
        self.r2 = deque(maxlen=max(1, int(lookback) // self.block))
        self.last_sec = None
        self.last_v = None
        self.block_v = None           # price at the end of the previous block

    def on_second(self, sec, v):
        if v is None or v <= 0:
            return
        if self.last_sec is not None:
            if sec <= self.last_sec:
                return
            if sec - self.last_sec > 600:     # a long outage: the old history describes another market
                self.r2.clear()
                self.block_v = None
            else:
                for s in range(self.last_sec + 1, sec):
                    self._close(s, self.last_v)
        self._close(sec, v)

    def _close(self, sec, v):
        self.last_sec, self.last_v = sec, v
        if sec % self.block == self.block - 1:          # the last second of a block
            if self.block_v:
                self.r2.append(math.log(v / self.block_v) ** 2)
            self.block_v = v

    def seconds(self):
        return len(self.r2) * self.block

    def sigma(self, min_s=0):
        if not self.r2 or self.seconds() < min_s:
            return None
        return math.sqrt(sum(self.r2) / len(self.r2) / self.block)

    def sigma_recent(self, n_blocks):
        """The same RMS over the last n_blocks blocks only (60 = the last 10 minutes): the regime of the moment against the hour
        (the maker's spread, reports/96). None until there are that many blocks."""
        if n_blocks <= 0 or len(self.r2) < n_blocks:
            return None
        tot = 0.0
        for x in islice(reversed(self.r2), n_blocks):
            tot += x
        return math.sqrt(tot / n_blocks / self.block)

    def to_dict(self):
        return {"block": self.block, "r2": [round(x, 16) for x in self.r2], "last_sec": self.last_sec,
                "last_v": self.last_v, "block_v": self.block_v}

    def load(self, d):
        """Restore a saved state (the bot's state file): a restart does not wait `min_s` again. False (nothing restored)
        when the block length differs or the state is empty."""
        if int(d.get("block") or 0) != self.block or d.get("last_sec") is None:
            return False
        self.r2.clear()
        self.r2.extend(float(x) for x in list(d.get("r2") or [])[-self.r2.maxlen:])
        self.last_sec, self.last_v, self.block_v = int(d["last_sec"]), d.get("last_v"), d.get("block_v")
        return True


EARLY_AVG_VAR = 19.5              # variance of the mean of 60 one-second prints after the first one, in seconds of sigma^2


def early_z(S, K, sigma, tau0, basis=0.0):
    """z of the lead before the closing TWAP: ln(S / K) / (sigma * sqrt(tau0 + 19.5)); tau0 = seconds to the first closing
    print. The 60 closing prints are all in the future: their mean moves like the price tau0 s ahead plus the average
    over the minute (sum of min(i, j) for i, j in 0..59 over 60^2 = 19.5). basis = the error of the price source against the
    resolution source (a fraction of the price, pmbot/pythref.py), independent noise on the lead; 0 = Chainlink itself."""
    if not S or not K or S <= 0 or K <= 0 or not sigma or sigma <= 0:
        return 0.0
    sd = sigma * math.sqrt(max(tau0, 0.0) + EARLY_AVG_VAR)
    return math.log(S / K) / (math.hypot(sd, basis) if basis > 0 else sd)


def minute_sigma(closes, min_returns=100):
    """Per-second sigma from 1-minute closes (oldest first): rms of the 60 s log returns / sqrt(60). None below min_returns.
    The daily "above" rule (reports/109) and the Binance confirmation of the early rule (reports/141): a minute-scale sigma
    carries no tick noise (SOL at ~$57 moves in 1.75 bp steps, which inflate a 1 s sigma) and no smoothing (Chainlink's 1 s
    prints move less per second than the price does per minute)."""
    r = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
    if len(r) < min_returns:
        return None
    return math.sqrt(sum(x * x for x in r) / len(r)) / math.sqrt(60.0)


def mean_prints(cl_by_sec, first_sec, max_missing=3):
    """Mean of the 60 prints of [first_sec, first_sec + 59] and the number of missing seconds. RTDS drops ~1% of the
    seconds (a third of the windows miss one): a missing second takes the previous print (checked against priceToBeat
    on 2 days: with 1-3 missing seconds the median error is 0.001-0.004 bp, max 0.24 bp). (None, missing) if more
    than `max_missing` are missing or there is no earlier print to fill from."""
    last = None
    for s in range(first_sec - 10, first_sec):
        last = cl_by_sec.get(s, last)
    xs, miss = [], 0
    for s in range(first_sec, first_sec + M):
        v = cl_by_sec.get(s)
        if v is None:
            miss += 1
            v = last
        if v is None:
            return None, miss
        xs.append(v)
        last = v
    if miss > max_missing:
        return None, miss
    return sum(xs) / len(xs), miss


def strike_from_prints(cl_by_sec, T, max_missing=3):
    """Price to beat from received prints: mean over [T-62, T-3], gaps forward-filled (see mean_prints).
    None if more than `max_missing` are missing."""
    return mean_prints(cl_by_sec, T + OPEN_LO, max_missing)[0]


def close_from_prints(cl_by_sec, T, max_missing=3):
    """Closing TWAP from received prints: (mean over [T+238, T+297] with gaps forward-filled, missing seconds)."""
    return mean_prints(cl_by_sec, T + TW_LO, max_missing)


def lock_state(cl_by_sec, last_ts_sec, cl_last_v, T, K, now_s, bn_now=None, bn_at_last=None):
    """Known part of the closing TWAP at `now_s`.

    Returns dict(A, n, A_nc, m_nc, S_nc, m_cl, S_cl): sums/counts without the nowcast (only received prints, the
    rest random from the last received print) and with the nowcast (prints already in the past are set to S_nc)."""
    secs = range(T + TW_LO, T + TW_HI + 1)
    known = [cl_by_sec[s] for s in secs if s in cl_by_sec]
    A, n = sum(known), len(known)
    S_cl = cl_last_v
    S_nc = cl_last_v * (bn_now / bn_at_last) if bn_now and bn_at_last else cl_last_v
    first_unrecv = max(last_ts_sec + 1, T + TW_LO)
    past_hi = min(int(math.floor(now_s)) - 1, T + TW_HI)
    p_past = max(0, min(past_hi - first_unrecv + 1, M - n))
    return {"A": A, "n": n, "S_cl": S_cl, "m_cl": M - n,
            "A_nc": A + p_past * S_nc, "m_nc": M - n - p_past, "S_nc": S_nc, "p_past": p_past}


def prob_up(tables, asset, A, m, S, K, sigma, basis=0.0):
    """P(C >= K) given the known sum A, m random future prints from S, empirical tails. basis = the error of the price source on the
    60-print mean (a fraction of the price: Pyth instead of Chainlink, pmbot/pythref.py), independent noise next to the future
    prints; with every print known it is the only noise left (the fat one-print tails). 0 = Chainlink itself, the plain model."""
    if m <= 0:
        if basis > 0:
            return tables.surv(asset, 1, (1.0 - A / (M * K)) / basis)
        return 1 - FLOOR if A >= M * K else FLOOR
    if not sigma or sigma <= 0 or not S or S <= 0:
        return 0.5
    thr = (M * K - A) / (m * S) - 1.0
    sd = sigma * math.sqrt(vfac(m))
    if basis > 0:
        sd = math.hypot(sd, basis * M / m)
    return tables.surv(asset, m, thr / sd)


def second_opinion(tables, asset, T, K, now_s, sec_mid, mid, sigma):
    """P(Up) of the closing average by BINANCE alone, on Binance's own scale (reports/167): the closing seconds already seen are its own
    mids, the strike K is its own mean of the opening minute, the random rest starts from its mid now. The bot's first opinion comes from
    another source (Pyth or Chainlink), so an error of either source does not fool both. sec_mid = {second: last mid of that second}; the
    price "at second s" is the last mid of second s - 1. None while an input is missing."""
    if not K or not mid or not sigma:
        return None
    lo, hi = T + TW_LO, min(int(math.floor(now_s)), T + TW_HI)
    A, last = 0.0, None
    for s in range(lo - 30, hi + 1):                          # 30 s back: a coin whose price stood still when the closing minute began
        v = sec_mid.get(s - 1, mid if s == hi else None)      # no tick yet in the running second: the mid now is the last one of s - 1
        if v is not None:
            last = v
        if s >= lo:
            if last is None:
                return None
            A += last
    return prob_up(tables, asset, A, M - max(0, hi - lo + 1), mid, K, sigma)


def expected_dist_bp(A, m, S, K):
    """Expected TWAP minus strike if the price stays at S, in bp of K."""
    return ((A + m * S) / M / K - 1) * 1e4
