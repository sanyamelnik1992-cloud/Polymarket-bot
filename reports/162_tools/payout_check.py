"""Do winners of the 12:00 ET range markets (neg-risk) and of the "above" markets get their money without a click? For one resolved day: buyers of the winning side from the
public trades, then each buyer's REDEEM rows for that market: minutes from the end of the market. No address is printed or saved."""
import json, sys, time, urllib.request, urllib.parse, statistics as st, random
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-script)"}
def get(u, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=25) as r: return json.load(r)
        except Exception as e:
            err = e; time.sleep(1 + 2 * i)
    return {"error": str(err)[:80] + " " + (err.read().decode()[:200] if hasattr(err, "read") else "")}
def main(slugs):
    for slug in slugs:
        ev = get("https://gamma-api.polymarket.com/events?slug=" + slug)
        if not isinstance(ev, list) or not ev: print(slug, "no event", str(ev)[:100]); continue
        ev = ev[0]; out = []; seen = 0; none = 0
        mk = sorted(ev["markets"], key=lambda m: -float(m.get("volumeNum") or 0))[:4]
        for m in mk:
            pr = json.loads(m.get("outcomePrices") or "[]")
            if sorted(pr) != ["0", "1"]: continue
            win = pr.index("1"); tok = json.loads(m["clobTokenIds"])[win]; end = m.get("closedTime") or m.get("endDate")
            t1 = time.mktime(time.strptime(end[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")) - time.timezone
            d = get("https://data-api.polymarket.com/v2/trades?" + urllib.parse.urlencode({"condition": m["conditionId"], "limit": 500, "taker_only": "true"}))
            rows = d.get("data") if isinstance(d, dict) else d
            if not rows: print("  no trades", str(d)[:120]); continue
            w = {}
            for r in rows:
                a = r.get("proxyWallet") or r.get("proxy_wallet") or r.get("wallet")
                if (r.get("asset") or r.get("token_id")) == tok and r.get("side") == "BUY" and a: w[a] = w.get(a, 0) + float(r["size"])
            ws = list(w); random.Random(1).shuffle(ws)
            for a in ws[:12]:
                q = get("https://data-api.polymarket.com/v2/activity?" + urllib.parse.urlencode({"user": a, "type": "REDEEM", "condition": m["conditionId"], "limit": 20}))
                rr = q.get("data") if isinstance(q, dict) else q
                if not isinstance(rr, list): print("  activity:", str(q)[:160]); return
                seen += 1
                ts = [float(x.get("timestamp") or 0) for x in rr]
                if ts: out.append((min(ts) - t1) / 60)
                else: none += 1
                time.sleep(0.12)
        out.sort()
        print(f"{slug}: negRisk {ev.get('negRisk')}, buyers of the winning side checked {seen}, no redeem row {none}, redeemed after min: " + (" ".join(f"{x:.0f}" for x in out) if out else "-"))
main(sys.argv[1:])
