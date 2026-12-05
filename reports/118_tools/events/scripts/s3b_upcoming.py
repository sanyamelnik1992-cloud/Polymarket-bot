import sys, json, datetime as dt
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
from zoneinfo import ZoneInfo
ET=ZoneInfo('America/New_York')
now=dt.datetime.now(dt.timezone.utc)
seen={}
for tag in ('inflation','cpi','jobs','unemployment','economy','fed','gdp','pce','economic-data','economic-policy'):
    for off in (0,50):
        d=get(G+'/events',{'tag_slug':tag,'active':'true','closed':'false','limit':50,'offset':off,'order':'endDate','ascending':'true'},sleep=0.4)
        if not d: break
        for e in d: seen[e['id']]=e
        if len(d)<50: break
rows=[]
for e in seen.values():
    try: end=dt.datetime.fromisoformat(e['endDate'].replace('Z','+00:00'))
    except Exception: continue
    days=(end-now).total_seconds()/86400
    if -1<days<45: rows.append((end,e))
rows.sort(key=lambda x:x[0])
print('UPCOMING ECONOMY/MACRO EVENTS (next 45 days), end in UTC / ET')
for end,e in rows[:60]:
    m=(e.get('markets') or [{}])[0]; fs=m.get('feeSchedule') or {}
    print(f"{str(end)[:16]}Z {end.astimezone(ET).strftime('%m-%d %H:%M')}ET {e['title'][:58]:60s} v24={float(e.get('volume24hr') or 0):>9,.0f} vol={float(e.get('volume') or 0):>10,.0f} liq={float(e.get('liquidity') or 0):>9,.0f} nm={len(e['markets']):2d} fee={fs.get('rate')}")
