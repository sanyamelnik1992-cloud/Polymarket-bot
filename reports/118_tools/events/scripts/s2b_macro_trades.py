import sys, json, math, datetime as dt, collections, statistics as st
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
import common
from common import *
from zoneinfo import ZoneInfo
ET = ZoneInfo('America/New_York'); UTC = dt.timezone.utc
EV = [(208170,'cpi'),(364599,'cpi'),(477999,'cpi'),(580294,'cpi'),(703573,'cpi'),(838710,'cpi'),(1005013,'cpi'),(1189074,'cpi'),
      (1357780,'unemp'),(1120075,'unemp'),(964993,'unemp'),(811515,'unemp'),(1309104,'jolts'),(1104032,'jolts'),
      (606422,'fed'),(481717,'fed'),(287482,'fed')]
TOD = {'cpi':(8,30),'unemp':(8,30),'jolts':(10,0),'fed':(14,0)}
def jl(x): return json.loads(x) if isinstance(x,str) else x
def hist(tok,a,b,fid):
    d=get(C+'/prices-history',{'market':tok,'startTs':int(a),'endTs':int(b),'fidelity':fid},sleep=0.4)
    return [(h['t'],h['p']) for h in d.get('history',[])] if d else []
def parse_end(s):
    s=s.replace('Z','+00:00')
    try: return dt.datetime.fromisoformat(s).astimezone(UTC)
    except Exception: return dt.datetime.fromisoformat(s[:19]).replace(tzinfo=UTC)
def at(series,t):
    last=None
    for tt,p in series:
        if tt<=t: last=p
        else: break
    return last
def trades_back(cids, t_stop, maxpages=40, limit=500):
    out=[]; cursor=None
    for pg in range(maxpages):
        params={'condition':','.join(cids),'limit':limit}
        if cursor: params['cursor']=cursor
        d=get(D+'/v2/trades',params,sleep=0.4)
        if d is None and limit>100:
            limit=100; params['limit']=100; d=get(D+'/v2/trades',params,sleep=0.4)
        if not d or not d.get('data'): break
        rows=d['data']; out+=rows
        mn=min(r['timestamp'] for r in rows)
        pag=d.get('pagination') or {}
        cursor=pag.get('next_cursor')
        if mn<t_stop or not cursor: break
    return out, pg+1
summary=[]
for eid,kind in EV:
    ev=get(G+f'/events/{eid}',sleep=0.4)
    if not ev or not ev.get('markets'): print(eid,'no event'); continue
    mk=[]
    for m in ev['markets']:
        try: toks=jl(m['clobTokenIds']); op=jl(m['outcomePrices']); outs=jl(m['outcomes'])
        except Exception: continue
        if not toks or outs[0]!='Yes': continue
        mk.append(dict(q=m.get('groupItemTitle') or m.get('question'),tok=toks[0],final=float(op[0]),vol=float(m.get('volumeNum') or 0),cid=m['conditionId']))
    wins=[m for m in mk if m['final']>=0.99]
    if not wins: print(eid,'no winner'); continue
    sel={m['tok']:m for m in wins+sorted(mk,key=lambda m:-m['vol'])[:4]}
    end=parse_end(ev['endDate'])
    w0=int((end-dt.timedelta(days=5)).timestamp()); w1=int((end+dt.timedelta(days=2)).timestamp())
    coarse={tok:hist(tok,w0,w1,10) for tok in sel}
    h,mi=TOD[kind]; best=None
    for k in range(-5,3):
        d0=(end+dt.timedelta(days=k)).astimezone(ET).replace(hour=h,minute=mi,second=0,microsecond=0)
        t0=int(d0.timestamp()); sc=0.0
        for tok,s in coarse.items():
            a=at(s,t0-600); b=at(s,t0+1200)
            if a is not None and b is not None: sc+=abs(b-a)
        if best is None or sc>best[0]: best=(sc,t0,d0)
    sc,t0,d0=best
    w=max(wins,key=lambda m:m['vol'])
    cids=[m['cid'] for m in mk][:20]
    rows,npg=trades_back(cids,t0-900)
    # winner YES-equivalent trades
    seq=[]
    for r in rows:
        if r['condition_id']!=w['cid']: continue
        p=r['price'] if r.get('outcome')=='Yes' else 1-r['price']
        seq.append((r['timestamp']-t0,p,r['size'],r.get('side'),r.get('outcome')))
    seq.sort()
    pre=[x for x in seq if -900<=x[0]<0]
    post=[x for x in seq if 0<=x[0]<=1800]
    pre_p=pre[-1][1] if pre else None
    npre=len(pre); npost=len(post)
    line=f"{eid:>8} {kind:6s} {ev['title'][:40]:40s} t0={d0.strftime('%m-%d %H:%M')}ET move_score={sc:.2f} pages={npg} rows={len(rows)} winner='{str(w['q'])[:12]}' pre_p={None if pre_p is None else round(pre_p,3)} ntr pre15m={npre} post30m={npost}"
    print(line)
    if pre_p is None or not post:
        summary.append(dict(eid=eid,kind=kind,pre=pre_p,ok=False)); continue
    tot=1-pre_p
    def first_dt(frac):
        for dtv,p,sz,sd,oc in post:
            if p>=pre_p+frac*tot: return dtv
        return None
    f20,f50,f90,f98=first_dt(0.2),first_dt(0.5),first_dt(0.9),first_dt(0.98)
    first_any=post[0][0]
    # price available at delay d: first trade at/after d  (YES-equivalent price)
    res={}
    for d in (0,1,2,3,5,10,30,60,120):
        c=[x for x in post if x[0]>=d]
        res[d]=(round(c[0][1],3),round(c[0][0],1)) if c else None
    # dollars traded at <= pre+0.5*tot after 2s
    print(f"          move pre->1.00 = {tot:.3f}; first trade after t0 at {first_any:.1f}s; t(20%)={f20} t(50%)={f50} t(90%)={f90} t(98%)={f98}")
    print('          first-trade price at/after delay d (price, actual s):',res)
    big=[(round(x[0],1),round(x[1],3),round(x[2])) for x in post[:14]]
    print('          first 14 winner trades (s, yes-eq price, shares):',big)
    summary.append(dict(eid=eid,kind=kind,pre=pre_p,tot=tot,f20=f20,f50=f50,f90=f90,f98=f98,res=res,ok=True,npost=npost,wvol=w['vol']))
json.dump(summary,open(BASE+'/macro_trades_summary.json','w'))
print('\nDONE')
