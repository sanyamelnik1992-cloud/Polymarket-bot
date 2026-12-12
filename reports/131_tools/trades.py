"""All public trades of one market (Polymarket data-api v2, public): the taker-only view and the all-rows view.

    python trades.py CONDITION_ID OUT.json

OUT.json holds public wallet addresses: keep it outside the repo (find_ours.py / tape.py print only hash tags)."""
import json, subprocess, sys

def get(u):
    r = subprocess.run(["curl", "-sS", "-m", "40", u], capture_output=True, text=True)
    return json.loads(r.stdout)

def fetch(cid, taker_only):
    rows, cur = [], None
    for _ in range(200):
        u = f"https://data-api.polymarket.com/v2/trades?condition={cid}&limit=500&taker_only={'true' if taker_only else 'false'}" + (f"&cursor={cur}" if cur else "")
        j = get(u)
        d = j.get("data") or []
        rows += d
        pg = j.get("pagination") or {}
        cur = pg.get("next_cursor")
        if not d or not pg.get("has_more") or not cur:
            break
    return rows

if __name__ == "__main__":
    cid, out = sys.argv[1], sys.argv[2]
    res = {"taker": fetch(cid, True), "all": fetch(cid, False)}
    json.dump(res, open(out, "w"))
    print(out, len(res["taker"]), len(res["all"]))
