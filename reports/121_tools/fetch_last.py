"""Public tape of the LAST minutes of crypto Up/Down windows -> windows.json (Gamma outcomes) + trades.json (taker rows).

  python fetch_last.py FROM TO OUTDIR [assets=btc,eth,sol,xrp,bnb,doge,hype] [kind=1h] [last_s=300]

Like reports/107_tools/fetch_tape.py, but each window's trades are read only back to end - last_s (the data API returns the newest
first), so an hourly window costs one or two requests instead of the whole hour. trades.json: slug -> [[ts, side B/S, outcome, size,
price, wallet_hash]]; the wallet is kept only as a short hash (never an address in the repo or the reports). Resumable."""
import calendar, hashlib, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

FROM, TO, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
ASSETS = (sys.argv[4] if len(sys.argv) > 4 else "btc,eth,sol,xrp,bnb,doge,hype").split(",")
KIND = sys.argv[5] if len(sys.argv) > 5 else "1h"
LAST_S = int(sys.argv[6]) if len(sys.argv) > 6 else 300
DUR = {"5m": 300, "15m": 900, "1h": 3600}[KIND]
os.makedirs(OUT, exist_ok=True)


def day(s):
    y, m, d = map(int, s.split("-"))
    return calendar.timegm((y, m, d, 0, 0, 0))


def get(u, tries=5):
    for k in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "60", "-A", "pmbot-research/1.0", u], capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:
            time.sleep(1 + k)
    return {}


def outcomes():
    t_from, t_to = day(FROM), day(TO)
    W = [(f"{a}-updown-{KIND}-{st}", a, st, st + DUR) for a in ASSETS for st in range(t_from, t_to, DUR) if st + DUR < time.time() - 120]

    def batch(ws):
        q = "&".join(f"slug={w[0]}" for w in ws)
        res = {}
        for m in get(f"https://gamma-api.polymarket.com/markets?{q}&closed=true&limit=100") or []:
            op = json.loads(m.get("outcomePrices") or "[]")
            outs = json.loads(m.get("outcomes") or "[]")
            if "1" in op:
                res[m["slug"]] = dict(win=outs[op.index("1")], cid=m["conditionId"], outs=outs)
        return res

    O = {}
    with ThreadPoolExecutor(8) as ex:
        for r in ex.map(batch, [W[i:i + 40] for i in range(0, len(W), 40)]):
            O.update(r)
    out = [dict(slug=s, asset=a, kind=KIND, start=st, end=en, **O[s]) for s, a, st, en in W if s in O]
    json.dump(out, open(f"{OUT}/windows.json", "w"))
    print("windows", len(W), "with outcome", len(out), flush=True)
    return out


def h(w):
    return hashlib.sha1(w.encode()).hexdigest()[:10] if w else ""


def one(w):
    rows, cur, lo = [], None, w["end"] - LAST_S
    for _ in range(40):
        u = f"https://data-api.polymarket.com/v2/trades?condition={w['cid']}&limit=500&taker_only=true" + (f"&cursor={cur}" if cur else "")
        j = get(u)
        d = j.get("data") or []
        rows += [[int(x["timestamp"]), x["side"][0], x["outcome"], float(x["size"]), float(x["price"]), h(x.get("proxy_wallet"))] for x in d]
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur or int(d[-1]["timestamp"]) < lo:
            break
    return w["slug"], [r for r in rows if lo - 5 <= r[0] <= w["end"] + 10]


def save(obj, path):
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f)
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    W = outcomes()
    path = f"{OUT}/trades.json"
    have = json.load(open(path)) if os.path.exists(path) else {}
    todo = [w for w in W if w["slug"] not in have]
    print("todo", len(todo), flush=True)
    done = 0
    with ThreadPoolExecutor(12) as ex:
        for s, rows in ex.map(one, todo):
            have[s] = rows
            done += 1
            if done % 300 == 0:
                print("done", done, time.strftime("%H:%M:%S"), flush=True)
                save(have, path)
    save(have, path)
    print("windows", len(have), "trades", sum(len(v) for v in have.values()))
