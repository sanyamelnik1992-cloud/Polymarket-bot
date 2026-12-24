"""How long do cheap prices last?  Minute prices of the last week's games against the chance (own and ESPN's, 60 s old).  python -I minutes2.py own.npz FROMDAY EV.json R.pkl [EV R ...]"""
import gzip, io, json, pickle, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import importlib.util
from scipy.special import ndtri
sp = importlib.util.spec_from_file_location("own_fit", __file__.replace("minutes2.py", "own_fit.py")); of = importlib.util.module_from_spec(sp); sp.loader.exec_module(of)
M = dict(np.load(sys.argv[1])); UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)", "Accept-Encoding": "gzip"}
def get(u):
    for k in range(4):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15).read(); return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2] == b"\x1f\x8b" else b)
        except Exception:
            time.sleep(.5 + k)
    return {}
def one(a):
    m, r = a; g = get(f"https://gamma-api.polymarket.com/markets?condition_ids={m['cond']}&closed=true")
    if not g:
        return None
    tok = json.loads(g[0]["clobTokenIds"]); h = get(f"https://data-api.polymarket.com/v2/prices-history?token_id={tok[0]}&start={int(r['w'][0])}&end={int(r['w'][-1])}&bucket_seconds=60").get("data") or []
    return r, np.array([(x["timestamp"], x["price"]) for x in h], float).reshape(-1, 2)
for q in range(3, len(sys.argv), 2):
    ev = {m["slug"]: m for m in json.load(open(sys.argv[q])).values()}; rows = [r for r in pickle.load(open(sys.argv[q + 1], "rb")) if r["day"] >= sys.argv[2]]; t0 = time.time(); T = []; n = 0; runs = []; first = []
    with ThreadPoolExecutor(16) as ex:
        for z in ex.map(one, [(ev[r["slug"]], r) for r in rows]):
            if z is None or len(z[1]) < 5:
                continue
            r, h = z; n += 1; sgn = 1 if r["home0"] else -1; p0 = float(np.clip(r["ph"][0] if r["home0"] else 1 - r["ph"][0], .003, .997)); x = of.chance(M, sgn * r["mar"], r["left"], ndtri(p0)); po = x if r["home0"] else 1 - x
            g = np.arange(r["w"][0] + 60, r["w"][-1], 60.); i = np.searchsorted(h[:, 0], g, side="right") - 1; ok = (i >= 0); g, i = g[ok], i[ok]; ok = g - h[i, 0] < 600; g, i = g[ok], i[ok]
            if not len(g):
                continue
            j = np.maximum(np.searchsorted(r["w"], g - 60, side="right") - 1, 0); up = po[j] > .5; f = np.where(up, np.minimum(po[j], r["ph"][j]), np.minimum(1 - po[j], 1 - r["ph"][j])); p = np.where(up, h[i, 1], 1 - h[i, 1]); won = up == (r["win"] == 0)
            net = f - p - .05 * p * (1 - p); k = ((f >= .98) & (p <= .985) & (p >= .90) & (net >= .01)) | ((f >= .99) & (p >= .95) & (p <= .995) & (net >= .005))
            T.append(np.column_stack([np.full(len(g), n), f, p, won, k, np.full(len(g), r["vol"])]))
            if k.any():
                s = 0; best = 0
                for a in k:
                    s = s + 1 if a else 0; best = max(best, s)
                runs.append((k.sum(), best, r["vol"], won[np.argmax(k)], p[np.argmax(k)]))
    T = np.concatenate(T); print("####", sys.argv[q], "games since", sys.argv[2], len(rows), "with minute prices", n, "| %.0f s" % (time.time() - t0))
    for a, b in ((.98, .99), (.99, .999), (.999, 1.01)):
        k = (T[:, 1] >= a) & (T[:, 1] < b); z = T[k]; print(f"  chance {a}-{b}: minutes {k.sum()}, price 10/25/50/75/90 %:", np.round(np.quantile(z[:, 2], [.1, .25, .5, .75, .9]), 3), "| <= .975: %.0f%%, <= .985: %.0f%% of the minutes" % (100 * (z[:, 2] <= .975).mean(), 100 * (z[:, 2] <= .985).mean()), "| won %.4f" % z[:, 3].mean())
    R = np.array(runs, float)
    if len(R):
        pn = R[:, 3] - R[:, 4] - .05 * R[:, 4] * (1 - R[:, 4]); print(f"  games where the rule holds at the minute price: {len(R)} of {n} ({100*len(R)/n:.0f} %), lost {int((R[:,3]==0).sum())}, first minute's price {R[:,4].mean():.3f} -> {100*pn.mean():+.2f} c; minutes a game: median {np.median(R[:,0]):.0f}, mean {R[:,0].mean():.1f}; longest run median {np.median(R[:,1]):.0f}, share with a run >= 3 min {100*(R[:,1]>=3).mean():.0f} %, >= 5 min {100*(R[:,1]>=5).mean():.0f} %; volume median ${np.median(R[:,2]):,.0f}")
