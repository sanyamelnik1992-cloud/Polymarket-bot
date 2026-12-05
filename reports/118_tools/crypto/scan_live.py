"""Stage 1: list active crypto events on Gamma, group by slug family, save to cache."""
import json, re, sys, time, urllib.request, urllib.parse, collections, os
D = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/crypto/"
UA = {"User-Agent": "research-client"}
import subprocess
def get(url, tries=4):
    for k in range(tries):
        r = subprocess.run(["curl", "-sS", "--compressed", "-m", "90", "-A", "research-client", url], capture_output=True, text=True).stdout
        try:
            return json.loads(r)
        except Exception:
            time.sleep(1 + k)
    return None
evs = {}
for tag in ["crypto"]:
    off = 0
    while True:
        u = f"https://gamma-api.polymarket.com/events?active=true&closed=false&limit=50&offset={off}&order=volume24hr&ascending=false&tag_slug={tag}"
        r = get(u); time.sleep(0.25)
        if not isinstance(r, list) or not r: break
        for e in r: evs[e["id"]] = e
        if len(r) < 50 or off > 3000: break
        off += 50
    print(tag, "->", len(evs), flush=True)
json.dump(list(evs.values()), open(D + "cache/live_events.json", "w"))
def fam(slug):
    s = re.sub(r"\d+", "N", slug)
    s = re.sub(r"(january|february|march|april|may|june|july|august|september|october|november|december)", "MON", s)
    return s
F = collections.defaultdict(list)
for e in evs.values():
    F[fam(e.get("slug", ""))].append(e)
rows = []
for f, L in F.items():
    nm = sum(len(e.get("markets") or []) for e in L)
    liq = sum(float(e.get("liquidity") or 0) for e in L)
    v24 = sum(float(e.get("volume24hr") or 0) for e in L)
    rows.append((v24, f, len(L), nm, liq, L[0].get("title"), min(e.get("endDate") or "" for e in L)[:10], max(e.get("endDate") or "" for e in L)[:10]))
rows.sort(reverse=True)
for r in rows[:70]:
    print(f"v24={r[0]:10.0f} liq={r[4]:10.0f} ev={r[2]:3d} mk={r[3]:4d} {r[1][:60]:60s} | {r[5][:50]} | {r[6]}..{r[7]}")
