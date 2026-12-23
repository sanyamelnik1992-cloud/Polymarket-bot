"""Check the published aggregates offline, no wallet or broker."""
import csv
from pathlib import Path
from collections import defaultdict


def read(name):
    with Path(__file__).with_name(name+'151.csv').open() as f:
        return list(csv.DictReader(f))


real=read('real')
assert sum(int(x['n']) for x in real)==256 and sum(int(x['lost']) for x in real)==15
groups=defaultdict(list)
for r in read('calibration'):
    if r['period'] in ('A','B') and float(r['limit'])==.98:
        groups[r['age'],r['lag'],r['price_type']].append(r)
assert len(groups)==12
for g in groups.values():
    assert len(g)==2 and sum(int(x['losses']) for x in g)>2*sum(float(x['expected_losses']) for x in g)
g=groups['1','4','trade']
assert sum(int(x['n']) for x in g)==727 and sum(int(x['losses']) for x in g)==24
for name,cut,start,stop in [('caps',.96,'2026-10-16','2026-12-06'),('gap',.02,'2026-12-06','2026-12-17')]:
    groups=defaultdict(dict)
    for r in read(name):
        groups[r['start'],r['stop'],r['age'],r['lag'],r['price']][float(r['cap'])]=float(r['net'])
    assert len(groups)==48 and all(len(g)==4 for g in groups.values())
    delta=[g[cut]-g[.98] for k,g in groups.items() if k[:2]==(start,stop)]
    assert len(delta)==12 and max(delta)<0
    print(name, 'delta USD', round(min(delta),2), round(max(delta),2))
print('OK')
