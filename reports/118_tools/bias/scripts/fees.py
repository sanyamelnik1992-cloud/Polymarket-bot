import sys, json, time
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import *
for name, params in [("sports-open", {"closed": "false", "limit": 20, "tag_slug": "sports", "order": "volume24hr", "ascending": "false"}),
                     ("politics-open", {"closed": "false", "limit": 20, "tag_slug": "politics", "order": "volume24hr", "ascending": "false"}),
                     ("crypto-open", {"closed": "false", "limit": 20, "tag_slug": "crypto", "order": "volume24hr", "ascending": "false"})]:
    time.sleep(0.6)
    ev = get_json(GAMMA + "/events", params)
    if not isinstance(ev, list): print(name, ev); continue
    seen = set()
    for e in ev:
        for m in e.get("markets", [])[:2]:
            key = (m.get("feesEnabled"), m.get("feeType"), json.dumps(m.get("feeSchedule"))[:200], m.get("takerBaseFee"), m.get("makerBaseFee"))
            if key in seen: continue
            seen.add(key); print(name, "|", e.get("slug"), "|", key)
