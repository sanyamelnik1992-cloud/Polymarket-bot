p = "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts/crawl.py"
s = open(p).read()
a = s.index("    sel = []\n    for evid, lst in by.items():")
b = s.index("    sel = sel[:cap]\n") + len("    sel = sel[:cap]\n")
new = '''    CATS = [("weather", {"weather","daily-temperature","highest-temperature"}),
            ("finance_updown", {"finance-updown","pyth-finance"}),
            ("crypto_price", {"crypto-prices","crypto","bitcoin","ethereum","solana","xrp"}),
            ("sports", {"sports","games"}),
            ("politics_world", {"politics","elections","world","geopolitics","us-politics","global-elections","trump","middle-east","ukraine","russia","china","israel","iran","world-affairs","foreign-policy","us-elections","primaries","congress","immigration"}),
            ("economy_finance", {"finance","economy","fed","inflation","rates","stocks","equities","commodities","business","earnings","ipo","fed-rates","jobs","gdp","economics","indicies"})]
    def cat_of(m):
        tg = set(m["ev"]["tags"] or [])
        for name, ts in CATS:
            if tg & ts: return name
        return "culture_other"
    quotas = {"sports": 2800, "politics_world": 2200, "culture_other": 2200, "economy_finance": 900, "finance_updown": 400, "crypto_price": 700, "weather": 300}
    percat = collections.defaultdict(list)
    for evid, lst in by.items():
        c = cat_of(lst[0])
        lst.sort(key=lambda m: -(m.get("volumeNum") or 0))
        kt, kr = (2, 2) if c in ("sports", "weather", "crypto_price", "finance_updown") else (3, 3)
        top = lst[:kt]; rest = lst[kt:]
        random.Random(str(evid)).shuffle(rest)
        percat[c].extend(top + rest[:kr])
    sel = []
    for c, lst in percat.items():
        random.Random(c).shuffle(lst)
        log("PRICES category", c, "candidates", len(lst), "quota", quotas.get(c, 1000))
        sel += lst[:quotas.get(c, 1000)]
    random.Random(12345).shuffle(sel)
    sel = sel[:cap]
'''
s = s[:a] + new + s[b:]
open(p, "w").write(s)
print("patched")
