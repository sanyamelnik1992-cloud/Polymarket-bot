import urllib.request, json, sys
def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent":"research-client","Content-Type":"application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))
ev = get("https://gamma-api.polymarket.com/events?active=true&closed=false&limit=200&order=volume24hr&ascending=false")
print("n events", len(ev))
e0 = ev[0]
print("EVENT KEYS", sorted(e0.keys()))
m0 = e0["markets"][0]
print("MARKET KEYS", sorted(m0.keys()))
# a negRisk event sample
nr = [e for e in ev if e.get("negRisk") and len(e["markets"])>=4]
print("negRisk events in top200:", len([e for e in ev if e.get("negRisk")]), "multi:", len(nr))
e = nr[0]
print("NR EVENT", e["slug"], {k:e.get(k) for k in ["negRisk","enableNegRisk","negRiskAugmented","negRiskMarketID","showAllOutcomes"]})
for m in e["markets"][:3]:
    print({k:m.get(k) for k in ["question","conditionId","outcomes","outcomePrices","bestBid","bestAsk","negRisk","negRiskOther","rewardsMinSize","rewardsMaxSpread","clobRewards","holdingRewardsEnabled","feesEnabled","feeSchedule","orderMinSize","orderPriceMinTickSize","endDate","liquidityClob","volume24hr","acceptingOrders"]})
cid = e["markets"][0]["conditionId"]
try:
    print("CLOB-MARKETS", json.dumps(get(f"https://clob.polymarket.com/clob-markets/{cid}"))[:1500])
except Exception as ex:
    print("clob-markets err", ex)
tok = json.loads(e["markets"][0]["clobTokenIds"])
b = get(f"https://clob.polymarket.com/book?token_id={tok[0]}")
print("BOOK keys", sorted(b.keys()), "bids", b["bids"][:2], "asks", b["asks"][:2])
bb = get("https://clob.polymarket.com/books", data=json.dumps([{"token_id":tok[0]},{"token_id":tok[1]}]).encode())
print("POST /books ok", type(bb), len(bb))
