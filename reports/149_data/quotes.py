"""Offline only. Read a JSON array or JSONL with a unit per row, not a broker."""
import collections
import json
import statistics
import sys
from decimal import Decimal as D
from pathlib import Path


def summarize(events):
    rows = sorted((e for e in events if e['type'] in ('lock_entry', 'lock_miss')),
                  key=lambda e: e['t'])
    groups = collections.defaultdict(list)
    totals = collections.Counter()
    costs = collections.defaultdict(D)
    times = collections.defaultdict(list)
    for e in rows:
        k = (e['unit'], e['key'])
        groups[k].append(e)
        kind = 'fill' if e['type'] == 'lock_entry' else 'miss'
        totals[kind] += 1
        if e.get('verified_ask') is not None:
            totals['rechecked'] += 1
            totals['quote_changed'] += e['ask'] != e['verified_ask']
            for field in ('queue_ms', 'post_ms', 'book_age_ms'):
                if e.get(field) is not None:
                    times[kind + '_' + field].append(e[field])
        if kind == 'miss':
            continue
        price, qty = D(str(e['price'])), D(str(e['shares']))
        if not (0 < price <= 1 and qty > 0):
            raise ValueError('invalid fill')
        costs['shares'] += qty
        if e.get('verified_ask') is None:
            totals['unverified_fill'] += 1
            continue
        difference = price - D(str(e['verified_ask']))
        totals['above' if difference > 0 else 'below' if difference < 0 else 'equal'] += 1
        costs['above_quote_usd'] += max(D(0), difference) * qty
        costs['below_quote_usd'] += max(D(0), -difference) * qty
    totals['unit_markets'] = len(groups)
    for group in groups.values():
        if any(r['type'] == 'lock_miss' for r in group):
            totals['markets_with_miss'] += 1
            missed = min(r['t'] for r in group if r['type'] == 'lock_miss')
            later = [r for r in group if r['type'] == 'lock_entry' and r['t'] > missed]
            if later:
                totals['markets_filled_later'] += 1
                times['first_miss_to_fill_s'].append(round(later[0]['t'] - missed, 3))
    return dict(counts=dict(totals), amounts={k: str(v) for k, v in costs.items()},
                medians={k: statistics.median(v) for k, v in times.items()})


if __name__ == '__main__':
    s = Path(sys.argv[1]).read_text()
    data = json.loads(s) if s.lstrip().startswith('[') else [json.loads(r) for r in s.splitlines() if r.strip()]
    print(json.dumps(summarize(data), indent=2, sort_keys=True))
