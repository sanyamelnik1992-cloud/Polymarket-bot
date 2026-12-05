import sys, json, collections
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
evs = []
for off in range(0, 500, 50):
    d = get(G + '/events', {'active':'true','closed':'false','order':'volume24hr','ascending':'false','limit':50,'offset':off})
    if not d: break
    evs += d
print('active events fetched', len(evs))
e0 = evs[0]
print('EVENT KEYS', sorted(e0.keys()))
m0 = e0['markets'][0]
print('MARKET KEYS', sorted(m0.keys()))
for k in sorted(m0.keys()):
    if any(s in k.lower() for s in ('fee','reward','delay','sport','game','tick','neg','maker','taker')):
        print('  ', k, '=', str(m0[k])[:150])
# category distribution using tag slugs
cats = collections.defaultdict(lambda: [0,0.0,0.0])
fee_by_cat = collections.defaultdict(collections.Counter)
KEY = ['sports','esports','politics','crypto','economy','finance','geopolitics','weather','tech','culture','pop-culture','science','world','mentions','elections','earnings','business']
for e in evs:
    tags = [t.get('slug') for t in (e.get('tags') or [])]
    cat = next((k for k in KEY if k in tags), (tags[0] if tags else 'none'))
    v = float(e.get('volume24hr') or 0); liq = float(e.get('liquidity') or 0)
    cats[cat][0]+=1; cats[cat][1]+=v; cats[cat][2]+=liq
    for m in e['markets'][:1]:
        fee_by_cat[cat][str(m.get('feeSchedule') or m.get('feeType') or m.get('feesEnabled'))[:80]] += 1
print('\nCATEGORY  n  vol24h  liq')
for c,(n,v,l) in sorted(cats.items(), key=lambda x:-x[1][1]):
    print(f'{c:14s} {n:4d} {v:14,.0f} {l:14,.0f}  fee sample: {dict(fee_by_cat[c].most_common(2))}')
# macro-like active events
print('\nMACRO-LIKE ACTIVE EVENTS')
for e in evs:
    s = (e.get('slug','')+' '+e.get('title','')).lower()
    if any(w in s for w in ('cpi','inflation','fed ','fomc','jobs','nonfarm','unemployment','gdp','rate cut','interest rate','payroll','pce')):
        print(f"{e.get('title','')[:70]:72s} end={str(e.get('endDate'))[:16]} v24={float(e.get('volume24hr') or 0):>10,.0f} liq={float(e.get('liquidity') or 0):>10,.0f} n={len(e['markets'])}")
# closed economy events by volume
print('\nCLOSED ECONOMY EVENTS (tag economy / fed / cpi / jobs)')
seen=set()
for tag in ('economy','fed','fed-rates','economic-policy','inflation','cpi','jobs','unemployment','gdp','fomc','jobs-report'):
    d = get(G + '/events', {'tag_slug':tag,'closed':'true','order':'volume','ascending':'false','limit':40})
    if not d: print(tag,'-> none'); continue
    print('tag', tag, 'n=', len(d))
    for e in d[:40]:
        if e['id'] in seen: continue
        seen.add(e['id'])
        print(f"  {e['id']:>8} {e.get('title','')[:68]:70s} end={str(e.get('endDate'))[:16]} vol={float(e.get('volume') or 0):>11,.0f} nm={len(e['markets'])}")
