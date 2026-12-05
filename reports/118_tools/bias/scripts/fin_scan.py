import sys, json, collections, re
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from common import BASE
from crawl import parse_ts
import datetime as dt
n = 0; vol = []; hrs = collections.Counter(); names = collections.Counter(); ex = []; ft = collections.Counter(); wd = collections.Counter(); mths = collections.Counter(); win0 = 0
for l in open(BASE + "/data/markets.jsonl"):
    if '"finance-updown"' not in l and '"pyth-finance"' not in l: continue
    m = json.loads(l)
    outs = json.loads(m["outcomes"]) if isinstance(m["outcomes"], str) else m["outcomes"]
    if outs != ["Up", "Down"]: continue
    n += 1; vol.append(m.get("volumeNum") or 0)
    ts = parse_ts(m["endDate"]); d = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    hrs[d.hour] += 1; wd[d.weekday()] += 1; mths[d.strftime("%Y-%m")] += 1
    ft[(m.get("feesEnabled"), m.get("feeType"))] += 1
    names[re.sub(r"\(.*", "", m["question"]).strip()[:40]] += 1
    win0 += (m.get("win_idx") == 0)
    if len(ex) < 6: ex.append((m["question"], m["slug"], m["endDate"], m.get("startDate"), m.get("closedTime"), round(m.get("volumeNum") or 0)))
vol.sort()
print("finance Up/Down markets (vol>=5k):", n, "| median vol $%.0f, p90 $%.0f, total $%.1fM" % (vol[len(vol)//2], vol[int(.9*len(vol))], sum(vol)/1e6), "| Up won", win0)
print("end hour UTC:", sorted(hrs.items())); print("weekday:", sorted(wd.items())); print("by month:", sorted(mths.items())); print("fees:", ft.most_common(5))
print("top names:", names.most_common(25))
for e in ex: print(e)
