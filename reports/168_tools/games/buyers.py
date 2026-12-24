"""Who takes the qualifying asks?  Wallets are only hashed in memory; numbers are printed.  python -I buyers.py own.npz EV.json R.pkl N SEED"""
import gzip, hashlib, io, json, pickle, sys, time, urllib.parse, urllib.request, collections, random
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import importlib.util
from scipy.special import ndtri
sp = importlib.util.spec_from_file_location("own_fit", __file__.replace("buyers.py", "own_fit.py")); of = importlib.util.module_from_spec(sp); sp.loader.exec_module(of)
M = dict(np.load(sys.argv[1])); ev = {m["slug"]: m for m in json.load(open(sys.argv[2])).values()}; rows = pickle.load(open(sys.argv[3], "rb")); N = int(sys.argv[4]); random.seed(int(sys.argv[5]))
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}; FEE = .05
R = {"A": (.98, .01, .90, .985), "C": (.99, .005, .95, .995)}
def get(u):
    for k in range(6):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read(); return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except Exception:
            time.sleep(1.2 * 2 ** k)
def qual(r, side, px, t, lag=60):
    sgn = 1 if r["home0"] else -1; p0 = float(np.clip(r["ph"][0] if r["home0"] else 1 - r["ph"][0], .003, .997)); x = of.chance(M, sgn * r["mar"], r["left"], ndtri(p0)); po = x if r["home0"] else 1 - x
    j = np.searchsorted(r["w"], t - lag, side="right") - 1; ok = (j >= 0) & (t < r["w"][-1]); j = np.maximum(j, 0); f = np.where(side == 0, np.minimum(r["ph"][j], po[j]), np.minimum(1 - r["ph"][j], 1 - po[j])); net = f - px - FEE * px * (1 - px); k = np.zeros(len(px), bool)
    for F, m, lo, hi in R.values():
        k |= ok & (f >= F) & (px >= lo) & (px <= hi) & (net >= m)
    return k
cand = []
for r in rows:
    k = qual(r, r["side"], r["px"], r["t"])
    if k.any():
        cand.append(r)
random.shuffle(cand); cand = cand[:N]
def one(r):
    m = ev[r["slug"]]; out = []; cur = None
    for _ in range(60):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={m['cond']}&limit=500&taker_only=false" + (f"&cursor={urllib.parse.quote(cur)}" if cur else "")) or {}
        d = j.get("data") or []
        out += [(int(q["timestamp"]), q["side"], int(q["outcome_index"]), float(q["size"]), float(q["price"]), hashlib.sha256(q["proxy_wallet"].encode()).hexdigest()[:8], q.get("transaction_hash") or q.get("hash") or "") for q in d]
        pg = j.get("pagination") or {}; cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < r["start"]:
            break
    tk = []; cur = None
    for _ in range(60):
        j = get(f"https://data-api.polymarket.com/v2/trades?condition={m['cond']}&limit=500&taker_only=true" + (f"&cursor={urllib.parse.quote(cur)}" if cur else "")) or {}
        d = j.get("data") or []
        tk += [(int(q["timestamp"]), q["side"], int(q["outcome_index"]), float(q["size"]), float(q["price"]), hashlib.sha256(q["proxy_wallet"].encode()).hexdigest()[:8], q.get("transaction_hash") or q.get("hash") or "") for q in d]
        pg = j.get("pagination") or {}; cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < r["start"]:
            break
    return r, out, tk
buy = collections.Counter(); mk = collections.Counter(); firsts = collections.Counter(); nq = 0; sh = 0.; games = 0
with ThreadPoolExecutor(10) as ex:
    for r, al, tk in ex.map(one, cand):
        tk = [x for x in tk if x[0] >= r["start"]]; tk.sort()
        if not tk:
            continue
        side = np.array([x[2] if x[1] == "BUY" else 1 - x[2] for x in tk]); px = np.array([x[4] if x[1] == "BUY" else 1 - x[4] for x in tk]); t = np.array([x[0] for x in tk], float); k = qual(r, side, px, t)
        if not k.any():
            continue
        games += 1; tks = collections.Counter(tk); mak = [x for x in al if x not in tks]; byhash = collections.defaultdict(list)
        for x in mak:
            byhash[x[6]].append(x)
        f = 1
        for i in np.flatnonzero(k):
            x = tk[i]; buy[x[5]] += x[3]; nq += 1; sh += x[3]
            if f:
                firsts[x[5]] += 1; f = 0
            for y in byhash.get(x[6], []):
                mk[y[5]] += y[3]
def show(name, c):
    s = sum(c.values()); v = c.most_common(12); print(f"{name}: {len(c)} wallets, total {s:,.0f}; top shares:", " ".join(f"{100*b/s:.0f}%" for a, b in v)); return [a for a, b in v]
print("games", games, "qualifying taker prints", nq, "shares", round(sh)); tb = show("taker shares", buy); show("first qualifying print of a game (count)", firsts); tm = show("maker shares on the other side", mk); print("top takers that are top makers too:", len(set(tb) & set(tm)))
