"""Pyth prices on the Chainlink scale (reports/159): the price source of the lock bots while there is no Chainlink API key.

Since 21 Dec 2026 PolyBolt sends Chainlink prices only with a Chainlink API key (reports/158). Pyth stays keyless on the same socket: one
print a second per coin, stamped on the whole second, ~0.17 s late. The markets still resolve by Chainlink, so nothing here pretends to BE
Chainlink; a Pyth print is moved onto its scale and carries the size of its own error:

  value(s) = ((1 - w) * pyth(s) + w * pyth(s - 1)) / exp(offset)

- w = SHIFT_S: Chainlink's print of second s is the Pyth price ~0.75 s earlier (24 h, the residual's slope on the price change of the
  averaged minute: BTC 0.65, ETH 0.63, SOL 0.97, XRP 1.16 s, pooled 0.75 +- 0.07).
- offset = median gap of the last N_GAPS five-minute windows, gap = ln(mean Pyth of [T-62, T-3] / priceToBeat). priceToBeat is the exact
  Chainlink mean of the same seconds and Gamma publishes it without a key during the window, so the offset is re-measured every 5 minutes.
- noise = what the offset still gets wrong: max(the coin's NOISE_BP, NOISE_K * rms of the last errors). The model adds it to the price
  noise (lockmodel.prob_up, early_z): a lead that Pyth could have invented is no lead. After a jump of the gap (XRP 21 Dec 23:05 UTC:
  4 bp) the noise grows at once and the coin gets careful by itself.

A Pyth price that repeats itself while Binance moves is a source that stands still (`watch`): Chainlink standing still would be right by
definition, the markets resolve on it; Pyth standing still is simply wrong. That coin is not traded for FREEZE_HOLD_S.

The strike is never computed from Pyth: the bots take the published one (LockBot.strike). No offset (a cold start needs MIN_GAPS windows,
~15 minutes; Gamma silent for GAP_MAX_AGE_S) = no price = no entry, the same as a dead Chainlink feed."""
import math
from collections import deque

from .lockmodel import OPEN_LO, mean_prints

SLOT = 300                  # the 5-minute windows whose published strike measures the gap
SHIFT_S = 0.75
BN_MS = 200                 # a print stamped s is the market at s + 0.1..0.3 s of our Binance clock: the nowcast starts there
N_GAPS = 6
MIN_GAPS = 3
GAP_MAX_AGE_S = 2700        # an offset from older gaps is not used
MAX_GAP_BP = 25.0           # a larger gap is a gross error (another coin, a broken print), not a basis: 24 h of 21-22 Dec had 5.1 at most
NOISE_BP = {"btc": 0.23, "eth": 0.20, "sol": 0.26, "xrp": 0.50}     # the rms error of 21-22 Dec (XRP 0.58 with its three jumps, which the
                            # live part catches). With these numbers 24 / 3.4 / 0.27 % of 1100 errors were above 1 / 2 / 3 claimed ones (a
                            # normal law: 32 / 4.6 / 0.27 %). A larger number is not "safer": it delays every entry of the 15m steps
NOISE_OTHER_BP = 0.80       # a coin without its own measurement (DOGE, BNB)
NOISE_K = 1.0
NOISE_START_BP = 1.25       # until MIN_GAPS errors are known
FREEZE_S = 2                # the same price for this long AND Binance moved by more than FREEZE_BP since it appeared = frozen. The 45 pauses of
FREEZE_BP = 2.0             # 3-15 s in the first raw prints (22 Dec, mostly SOL) were all calm markets: Binance did not move 1 bp in any
FREEZE_HOLD_S = 65          # the wrong prints stay in a closing average for a minute
KEEP_S = 1200               # seconds of raw prints kept
PYTH_COINS = ("btc", "eth", "sol", "xrp", "doge", "bnb")     # on hypeusd / zecusd a Pyth pin falls back to Chainlink (PolyBolt docs)


class PythRef:
    def __init__(self, assets):
        self.assets = [a for a in assets if a in PYTH_COINS]
        self.raw = {a: {} for a in self.assets}                      # second -> Pyth price
        self.last = {}                                               # coin -> its newest second in raw
        self.gaps = {a: deque(maxlen=N_GAPS) for a in self.assets}   # (T, gap bp), oldest first
        self.errs = {a: deque(maxlen=N_GAPS) for a in self.assets}   # (T, gap - the offset known before it, bp)
        self.strikes = {}                                            # (coin, T) -> the published strike of a 5-minute boundary
        self.bad = set()                                             # (coin, T) whose strike and prints contradict each other: not traded
        self.still = {}                                              # coin -> (price, the second it appeared, the Binance mid then)
        self.frozen = {}                                             # coin -> the newest second of a frozen price

    # ---- prints
    def on_print(self, a, sec, v):
        d = self.raw[a]
        d[sec] = v
        self.last[a] = max(sec, self.last.get(a, sec))
        if len(d) > KEEP_S + 200:
            for s in sorted(d)[:len(d) - KEEP_S]:
                del d[s]

    def watch(self, a, sec, v, bn):
        """A print and the Binance mid of the same moment, in time order: is the source frozen (FREEZE_S, FREEZE_BP)?"""
        s = self.still.get(a)
        if s is None or s[0] != v or not s[2] or not bn:
            self.still[a] = (v, sec, bn)
        elif sec - s[1] >= FREEZE_S and abs(math.log(bn / s[2])) * 1e4 > FREEZE_BP:
            self.frozen[a] = max(sec, self.frozen.get(a, sec))

    def is_frozen(self, a, now):
        return a in self.frozen and now - self.frozen[a] < FREEZE_HOLD_S

    def shifted(self, a, sec):
        """The Pyth price SHIFT_S before `sec` (between the prints of sec - 1 and sec), None without the print of `sec`."""
        d = self.raw[a]
        v = d.get(sec)
        if v is None:
            return None
        u = d.get(sec - 1)
        return v if u is None else (1 - SHIFT_S) * v + SHIFT_S * u

    def mean(self, a, T):
        """Mean of the shifted prints of [T-62, T-3], up to 3 missing seconds forward-filled (lockmodel.mean_prints), else None."""
        lo = T + OPEN_LO
        xs = {s: self.shifted(a, s) for s in range(lo - 10, lo + 60)}
        return mean_prints({s: v for s, v in xs.items() if v is not None}, lo)[0]

    # ---- the official strikes
    def wants(self, now):
        """(coin, T) of the running 5-minute window whose published strike is still to be asked: our own prints cover its opening minute."""
        T = int(now) // SLOT * SLOT
        return [(a, T) for a in self.assets if (a, T) not in self.strikes and self.mean(a, T) is not None]

    def on_strike(self, a, T, K):
        """The published strike K of the 5-minute boundary T. Returns the journal record: the gap, the offset known before it, the error.
        A strike further than MAX_GAP_BP from our own prints of the same minute is a wrong strike or a wrong price: `bad`, no entry."""
        self.strikes[(a, T)] = K
        for k in [k for k in self.strikes if k[1] < T - 2 * 86400]:
            del self.strikes[k]
        self.bad = {k for k in self.bad if k[1] >= T - 2 * 86400}
        m = self.mean(a, T)
        if m is None or not K or K <= 0:
            return None
        gap = math.log(m / K) * 1e4
        if abs(gap) > MAX_GAP_BP:
            self.bad.add((a, T))
            return {"gap_bp": round(gap, 3), "bad": True}
        before = self.offset_bp(a, T)
        rec = {"gap_bp": round(gap, 3), "offset_bp": None if before is None else round(before, 3)}
        if before is not None:
            self.errs[a].append((T, gap - before))
            rec["err_bp"] = round(gap - before, 3)
        if not self.gaps[a] or T > self.gaps[a][-1][0]:
            self.gaps[a].append((T, gap))
        rec["noise_bp"] = round(self.noise_bp(a), 3)
        return rec

    def offset_bp(self, a, now):
        xs = sorted(g for T, g in self.gaps.get(a, ()) if T >= now - GAP_MAX_AGE_S)
        n = len(xs)
        if n < MIN_GAPS:
            return None
        return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

    def noise_bp(self, a):
        es = [e for _, e in self.errs.get(a, ())]
        live = NOISE_K * math.sqrt(sum(e * e for e in es) / len(es)) if len(es) >= MIN_GAPS else NOISE_START_BP
        return max(NOISE_BP.get(a, NOISE_OTHER_BP), live)

    def factor(self, a, now):
        """Multiplier Pyth -> Chainlink scale, None while the offset is unknown."""
        off = self.offset_bp(a, now)
        return None if off is None else math.exp(-off * 1e-4)

    # ---- a restart
    def to_dict(self):
        return {a: {"gaps": [[T, round(g, 4)] for T, g in self.gaps[a]], "errs": [[T, round(e, 4)] for T, e in self.errs[a]]}
                for a in self.assets if self.gaps[a]}

    def load(self, d, now):
        for a, s in (d or {}).items():
            if a not in self.gaps:
                continue
            for name, dst in (("gaps", self.gaps[a]), ("errs", self.errs[a])):
                for T, x in s.get(name) or []:
                    if now - GAP_MAX_AGE_S <= T <= now and math.isfinite(x):
                        dst.append((int(T), float(x)))
