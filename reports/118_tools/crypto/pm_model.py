"""Shared helpers: Polymarket market table from Gamma events, Deribit smile -> digital / touch model, Binance klines."""
import json, re, math, time, subprocess, datetime as dt
import numpy as np
from scipy.stats import norm
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"

def curl_json(url, tries=4, gz=True):
    for k in range(tries):
        cmd = ["curl", "-sS", "-m", "90", "-A", "research-client"] + (["--compressed"] if gz else []) + [url]
        r = subprocess.run(cmd, capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:
            time.sleep(1 + k)
    return None

def parse_iso(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

def parse_strike(m):
    t = (m.get("groupItemTitle") or "")
    q = m.get("question") or ""
    mm = re.search(r"([\d][\d,\.]*)\s*([kKmM]?)", t.replace("$", ""))
    if not mm:
        return None
    v = float(mm.group(1).replace(",", ""))
    if mm.group(2).lower() == "k": v *= 1e3
    if mm.group(2).lower() == "m": v *= 1e6
    return v

def fam_of(slug):
    for coin in ["bitcoin", "ethereum", "solana", "xrp"]:
        if slug.startswith(f"{coin}-above-on-"): return coin, "above_d"
        if slug.startswith(f"{coin}-price-on-"): return coin, "bins_d"
        if slug.startswith(f"what-price-will-{coin}-hit-before-"): return coin, "hit_y"
        if slug.startswith(f"what-price-will-{coin}-hit-in-"): return coin, "hit_m"
        if slug.startswith(f"what-price-will-{coin}-hit-on-"): return coin, "hit_d"
        if slug.startswith(f"what-price-will-{coin}-hit-"): return coin, "hit_w"
    return None, None

def market_rows(events):
    rows = []
    for e in events:
        coin, fam = fam_of(e.get("slug", ""))
        if not fam: continue
        for m in e.get("markets") or []:
            try:
                op = json.loads(m.get("outcomePrices") or "[]")
            except Exception:
                op = []
            q = m.get("question") or ""
            direction = "dn" if re.search(r"\bdip\b|\bfall\b|\bbelow\b|↓", q + (m.get("groupItemTitle") or ""), re.I) else "up"
            rows.append(dict(coin=coin, fam=fam, ev=e["slug"], slug=m.get("slug"), q=q, git=m.get("groupItemTitle"),
                             K=parse_strike(m), dir=direction, bid=m.get("bestBid"), ask=m.get("bestAsk"),
                             last=m.get("lastTradePrice"), op=op, v24=m.get("volume24hr"), liq=m.get("liquidityClob") or m.get("liquidityNum"),
                             end=parse_iso(m["endDate"]) if m.get("endDate") else None,
                             start=parse_iso(m["startDate"]) if m.get("startDate") else None, cid=m.get("conditionId"),
                             toks=m.get("clobTokenIds"), closed=m.get("closed"), active=m.get("active"),
                             mintick=m.get("orderPriceMinTickSize"), minsize=m.get("orderMinSize"), fee=m.get("feeSchedule") or m.get("fee")))
    return rows

# ---------------- Deribit ----------------
MON = {m: i + 1 for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}
def inst_parse(name):
    m = re.match(r"([A-Z_]+)-(\d+)([A-Z]{3})(\d\d)-(\d+(?:d\d+)?)-([CP])", name)
    if not m: return None
    d, mo, y = int(m.group(2)), MON[m.group(3)], 2000 + int(m.group(4))
    exp = dt.datetime(y, mo, d, 8, 0, tzinfo=dt.timezone.utc).timestamp()
    return exp, float(m.group(5).replace("d", ".")), m.group(6)

class Smile:
    def __init__(self, summ, now):
        self.now = now
        by = {}
        for r in summ:
            p = inst_parse(r["instrument_name"])
            if not p or r.get("mark_iv") in (None, 0): continue
            exp, K, cp = p
            if exp <= now + 3600: continue
            by.setdefault(exp, []).append(dict(K=K, cp=cp, iv=r["mark_iv"] / 100, F=r["underlying_price"], oi=r.get("open_interest") or 0, bid=r.get("bid_price"), ask=r.get("ask_price"), name=r["instrument_name"]))
        self.exps = {}
        for exp, L in sorted(by.items()):
            F = float(np.median([x["F"] for x in L]))
            T = (exp - now) / (365.25 * 86400)
            # OTM mark IV: calls above forward, puts below
            pts = {}
            for x in L:
                if (x["cp"] == "C" and x["K"] >= F) or (x["cp"] == "P" and x["K"] < F):
                    pts[x["K"]] = x["iv"]
            if len(pts) < 5: continue
            Ks = np.array(sorted(pts)); iv = np.array([pts[k] for k in Ks])
            ks = np.log(Ks / F)
            atm = float(np.interp(0.0, ks, iv))
            band = 4.0 * atm * math.sqrt(T) + 0.05
            sel = np.abs(ks) <= band
            if sel.sum() < 5: sel = np.ones_like(ks, bool)
            deg = 3 if sel.sum() >= 8 else 2
            co = np.polyfit(ks[sel], iv[sel], deg)
            self.exps[exp] = dict(F=F, T=T, co=co, kmin=ks[sel].min(), kmax=ks[sel].max(), atm=atm, n=len(Ks))
    def w(self, exp, k):
        e = self.exps[exp]
        kk = min(max(k, e["kmin"] - 0.05), e["kmax"] + 0.05)   # flat extrapolation of IV beyond the fitted range
        s = float(np.polyval(e["co"], kk))
        s = max(s, 0.05)
        return s * s * e["T"]
    def total_var(self, t_end, k):
        ex = sorted(self.exps)
        T = (t_end - self.now) / (365.25 * 86400)
        lo = [e for e in ex if e <= t_end]; hi = [e for e in ex if e >= t_end]
        if lo and hi:
            e1, e2 = lo[-1], hi[0]
            if e1 == e2: return self.w(e1, k), self.exps[e1]["F"]
            w1, w2 = self.w(e1, k), self.w(e2, k)
            a = (t_end - e1) / (e2 - e1)
            # interpolate total variance linearly in time (between a possible 'now' variance of ~0)
            return w1 + a * (w2 - w1), self.exps[e1]["F"] + a * (self.exps[e2]["F"] - self.exps[e1]["F"])
        if hi:   # t_end before first expiry: scale first expiry's variance by time
            e2 = hi[0]; w2 = self.w(e2, k)
            return w2 * T / self.exps[e2]["T"], self.exps[e2]["F"]
        e1 = lo[-1]; w1 = self.w(e1, k)
        return w1 * T / self.exps[e1]["T"], self.exps[e1]["F"]
    def digital_above(self, t_end, K, S=None):
        """P(S_T > K) from the smile: N(d2) - F phi(d1)/K * ds/dk."""
        F0 = None
        k = 0.0
        w0, F = self.total_var(t_end, 0.0)
        F = F if S is None else S
        k = math.log(K / F)
        w, _ = self.total_var(t_end, k)
        s = math.sqrt(w)
        h = 0.002
        wp, _ = self.total_var(t_end, k + h); wm, _ = self.total_var(t_end, k - h)
        dsdk = (math.sqrt(wp) - math.sqrt(wm)) / (2 * h)
        d1 = (-k + w / 2) / s; d2 = d1 - s
        p = norm.cdf(d2) - F * norm.pdf(d1) / K * dsdk
        return min(max(p, 0.0), 1.0), s, norm.cdf(d2)
    def touch_up(self, t_end, K, S, M=None):
        """P(max >= K) with running max M so far; lognormal martingale, total vol = smile vol at K (s at k=ln(K/S))."""
        if M is not None and M >= K: return 1.0, None
        k = math.log(K / S); w, _ = self.total_var(t_end, k); s = math.sqrt(w); b = k
        p = norm.cdf((-b - s * s / 2) / s) + (S / K) * norm.cdf((-b + s * s / 2) / s)
        return p, s
    def touch_dn(self, t_end, K, S, m=None):
        if m is not None and m <= K: return 1.0, None
        k = math.log(K / S); w, _ = self.total_var(t_end, k); s = math.sqrt(w); b = -k   # distance down
        p = norm.cdf((-b - s * s / 2) / s) + (S / K) * norm.cdf((-b + s * s / 2) / s) if False else None
        # dip: P(min <= K) = N((k + s^2/2)/s) + (S/K)... derive via X=-ln(S_t/S0) with drift +s^2/2 per unit total var
        # P(min<=ln K) = N((k + s^2/2)/s) + exp(-k)... use symmetric formula for martingale: 
        p = norm.cdf((k + s * s / 2) / s) + (S / K) * norm.cdf((k - s * s / 2) / s) * (K / S) ** 2 * 0 + math.exp(-k) * 0
        # exact: for X = ln(S_t/S0) with mu=-s^2/2 (per total var), P(min <= k) = N((k - mu)/s) + exp(2 mu k / s^2) N((k + mu)/s), k<0
        mu = -s * s / 2
        p = norm.cdf((k - mu) / s) + math.exp(2 * mu * k / (s * s)) * norm.cdf((k + mu) / s)
        return p, s

def binance_extremes(symbol, start_ts, end_ts=None, interval="1h"):
    """max high / min low and last close from klines between start_ts and now."""
    out_hi, out_lo, last = -1e18, 1e18, None
    t = int(start_ts * 1000)
    step = {"1m": 60000, "1h": 3600000, "1d": 86400000}[interval]
    endms = int((end_ts or time.time()) * 1000)
    while t < endms:
        u = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&startTime={t}&limit=1000"
        r = curl_json(u, gz=False)
        time.sleep(0.25)
        if not isinstance(r, list) or not r:
            u = f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval={interval}&startTime={t}&limit=1000"
            r = curl_json(u, gz=False)
            if not isinstance(r, list) or not r: break
        for k in r:
            out_hi = max(out_hi, float(k[2])); out_lo = min(out_lo, float(k[3])); last = float(k[4])
        t = r[-1][0] + step
        if len(r) < 1000: break
    return out_hi, out_lo, last
