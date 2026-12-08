"""Read-only OKX event contracts probe (public endpoints only)."""
import json, urllib.request, time, sys

B = "https://www.okx.com/api/v5"


def get(u):
    r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    t0 = time.time()
    js = json.loads(urllib.request.urlopen(r, timeout=15).read())
    return js, (time.time() - t0) * 1000


s, ms = get(B + "/public/event-contract/series")
print("series:", len(s["data"]), "%.0f ms" % ms)
for x in s["data"]:
    print("  ", x["seriesId"], x["freq"], x["settlement"], x.get("title"))
only = sys.argv[1:] or [x["seriesId"] for x in s["data"] if "UPDOWN" in x["seriesId"]]
for sid in only:
    ins, _ = get(B + "/public/instruments?instType=EVENTS&seriesId=" + sid)
    d = ins["data"]
    now = time.time() * 1000
    print("\n", sid, "instruments", len(d), "states", sorted(set(i.get("state") for i in d)))
    if not d:
        continue
    d.sort(key=lambda i: int(i["expTime"]))
    i0 = d[0]
    print("   first:", {k: i0.get(k) for k in i0 if i0.get(k) not in ("", None, [], {})})
    for i in d[:2]:
        iid = i["instId"]
        bk, ms2 = get(B + "/market/books?instId=%s&sz=10" % iid)
        tk, _ = get(B + "/market/ticker?instId=" + iid)
        tr, _ = get(B + "/market/trades?instId=%s&limit=50" % iid)
        bd = bk["data"][0] if bk.get("data") else {}
        t = tk["data"][0] if tk.get("data") else {}
        left = (int(i["expTime"]) - now) / 60000
        print("   %s exp in %.1f min | book %.0f ms bids %s asks %s" % (iid, left, ms2, bd.get("bids", [])[:5], bd.get("asks", [])[:5]))
        trs = tr.get("data") or []
        print("      ticker last %s vol24h %s volCcy24h %s | trades %d first %s" % (t.get("last"), t.get("vol24h"), t.get("volCcy24h"), len(trs), trs[:1]))
