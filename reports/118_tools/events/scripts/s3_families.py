import sys, json, datetime as dt, collections, traceback
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
now=dt.datetime.now(dt.timezone.utc)
def evs(tag,closed=False,pages=2,order='volume24hr'):
    out=[]
    for off in range(0,pages*50,50):
        p={'tag_slug':tag,'limit':50,'offset':off,'order':order,'ascending':'false'}
        p.update({'closed':'true'} if closed else {'active':'true','closed':'false'})
        d=get(G+'/events',p,sleep=0.4)
        if not d: break
        out+=d
        if len(d)<50: break
    return out
def fee(e):
    try:
        m=e['markets'][0]; fs=m.get('feeSchedule'); return fs['rate'] if fs else 'none'
    except Exception: return '?'
for tag in ('finance','stocks','forex','commodities','indices','mentions','earnings','volatility','crypto-prices'):
    try:
        E=evs(tag,pages=2)
        print(f'\n##### ACTIVE tag={tag} n={len(E)}')
        for e in E[:14]:
            end=e.get('endDate'); 
            try: hrs=(dt.datetime.fromisoformat(end.replace('Z','+00:00'))-now).total_seconds()/3600
            except Exception: hrs=float('nan')
            m=(e.get('markets') or [{}])[0]
            print(f"  {e['title'][:62]:64s} end_in={hrs:8.1f}h v24={float(e.get('volume24hr') or 0):>10,.0f} liq={float(e.get('liquidity') or 0):>10,.0f} nm={len(e['markets']):3d} fee={fee(e)} rew={m.get('rewardsMaxSpread')}/{m.get('rewardsMinSize')}")
    except Exception as ex:
        print('ERR',tag,repr(ex)[:150])
# recent closed finance events: what families resolve daily
for tag in ('finance','mentions'):
    try:
        E=evs(tag,closed=True,pages=1,order='endDate')
        print(f'\n##### CLOSED (latest endDate first) tag={tag} n={len(E)}')
        for e in E[:25]:
            print(f"  {e['title'][:70]:72s} end={str(e.get('endDate'))[:16]} vol={float(e.get('volume') or 0):>10,.0f} nm={len(e['markets'])} fee={fee(e)}")
    except Exception as ex: print('ERR closed',tag,repr(ex)[:150])
try:
    d=get(G+'/public-search',{'q':'Volmex','limit_per_type':6},sleep=0.4)
    print('\n##### SEARCH Volmex')
    for e in (d or {}).get('events',[])[:8]:
        print('  ',e['title'][:80],'end',str(e.get('endDate'))[:16],'vol',e.get('volume'),'nm',len(e.get('markets') or []))
except Exception as ex: print('ERR search',repr(ex)[:150])
print('\nDONE3')
