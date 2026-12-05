import sys, json, urllib.request
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
def jl(x): return json.loads(x) if isinstance(x,str) else x
ev=get(G+'/events/1357780')
ms=[x for x in ev['markets'] if float(jl(x['outcomePrices'])[0])>=0.99]
m=ms[0] if ms else ev['markets'][0]
cid=m['conditionId']; tok=jl(m['clobTokenIds'])[0]
print('event',ev['title'],'end',ev['endDate'],'winner',m.get('groupItemTitle'),'cid',cid[:12],'closedTime',m.get('closedTime'),'umaEnd',m.get('umaEndDate'))
for path,params in (('/v2/trades',{'condition':cid,'limit':5}),('/v2/trades',{'market':cid,'limit':5}),('/trades',{'market':cid,'limit':5})):
    d=get(D+path,params,nocache=True)
    print(path,list(params.keys()),'->',(json.dumps(d)[:700] if d is not None else None))
q={'query':'{ orderFilledEvents(first:3, orderBy: timestamp, orderDirection: desc, where:{makerAssetId:"%s"}) { timestamp makerAssetId takerAssetId makerAmountFilled takerAmountFilled } }'%tok}
for url in ('https://api.goldsky.com/api/public/project_cl6mb8i9h0003e201j6li0diw/subgraphs/orderbook-subgraph/0.0.1/gn',):
    try:
        req=urllib.request.Request(url,data=json.dumps(q).encode(),headers={'User-Agent':'research-client','Content-Type':'application/json'})
        r=urllib.request.urlopen(req,timeout=30).read().decode()
        print('goldsky ->',r[:500])
    except Exception as e: print('goldsky ERR',repr(e)[:200])
# fine-fidelity probe: does fidelity=1 work for a CLOSED market over 2 hours, and can we ask for finer?
import time
end=int(time.time())-86400*2
for fid in (1,):
    d=get(C+'/prices-history',{'market':tok,'startTs':end-7200,'endTs':end,'fidelity':fid},nocache=True)
    print('prices-history fid',fid,'->',(len(d.get('history',[])) if d else None), (d['history'][:2] if d and d.get('history') else None))
