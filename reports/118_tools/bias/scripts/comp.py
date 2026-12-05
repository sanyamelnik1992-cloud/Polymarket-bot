import sys, json, collections
sys.path.insert(0, "/private/tmp/claude-501/s/439239089489/scratchpad/research5/bias/scripts")
from analysis import cat_of, BASE
evs = []
for l in open(BASE + "/data/events.jsonl"):
    try: evs.append(json.loads(l))
    except Exception: pass
print("events", len(evs))
c = collections.Counter(cat_of(e["tags"]) for e in evs); print(c.most_common())
tc = collections.Counter(t for e in evs for t in e["tags"]); print(tc.most_common(70))
vol = collections.defaultdict(float)
for e in evs: vol[cat_of(e["tags"])] += float(e.get("volume") or 0)
print({k: round(v/1e6, 1) for k, v in vol.items()}, "($M total event volume)")
print("nmk distribution by cat:")
for k in c:
    xs = sorted(e["nmk"] for e in evs if cat_of(e["tags"]) == k); print(k, "median nmk", xs[len(xs)//2], "max", xs[-1])
