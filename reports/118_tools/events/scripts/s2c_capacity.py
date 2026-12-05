import sys, json, math, datetime as dt, collections, statistics as st, traceback
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
from zoneinfo import ZoneInfo
ET=ZoneInfo('America/New_York'); UTC=dt.timezone.utc
MAIN=[(208170,'cpi'),(364599,'cpi'),(477999,'cpi'),(580294,'cpi'),(703573,'cpi'),(838710,'cpi'),(1005013,'cpi'),(1189074,'cpi'),
      (1357780,'unemp'),(1120075,'unemp'),(964993,'unemp'),(811515,'unemp'),(1309104,'jolts'),(1104032,'jolts'),(606422,'fed'),(481717,'fed'),(287482,'fed')]
EXTRA=[(261184,'cpi'),(364618,'cpi'),(477898,'cpi'),(703588,'cpi'),(838709,'cpi'),(1005014,'cpi'),(670689,'cpi'),(703599,'cpi'),(1005015,'cpi'),
       (660461,'unemp'),(562383,'unemp'),(339954,'unemp'),(950440,'jolts'),(798413,'jolts'),(656017,'jolts')]
TOD={'cpi':(8,30),'unemp':(8,30),'jolts':(10,0),'fed':(14,0)}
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
def trades_back(cids,t_stop,maxpages=40,limit=500):
    out=[];cursor=None
    for pg in range(maxpages):
        params={'condition':','.join(cids),'limit':limit}
        if cursor: params['cursor']=cursor
        d=get(D+'/v2/trades',params,sleep=0.4)
        if d is None and limit>100:
            limit=100; params['limit']=100; d=get(D+'/v2/trades',params,sleep=0.4)
        if not d or not d.get('data'): break
        rows=d['data']; out+=rows
        mn=min(r['timestamp'] for r in rows)
        cursor=(d.get('pagination') or {}).get('next_cursor')
        if mn<t_stop or not cursor: break
    return out
def proc(eid,kind):
    ev=get(G+f'/events/{eid}',sleep=0.4)
    mk=[]
    for m in ev['markets']:
        try: toks=jl(m['clobTokenIds']); op=jl(m['outcomePrices']); outs=jl(m['outcomes'])
        except Exception: continue
        if not toks or outs[0]!='Yes': continue
        mk.append(dict(q=m.get('groupItemTitle') or m.get('question'),tok=toks[0],final=float(op[0]),vol=float(m.get('volumeNum') or 0),cid=m['conditionId']))
    wins=[m for m in mk if m['final']>=0.99]
    if not wins: return None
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
    rows=trades_back([m['cid'] for m in mk][:20],t0-900)
    return dict(eid=eid,kind=kind,title=ev['title'],t0=t0,d0=d0,score=sc,rows=rows,finals={m['cid']:m['final'] for m in mk},mk=mk)
def cap(rows,finals,t0,dbot,budget,side=None,fee=0.01,tmax=120):
    c=[]
    for r in rows:
        dtv=r['timestamp']-t0
        if dtv<dbot or dtv>tmax: continue
        f=finals.get(r['condition_id'])
        if f is None: continue
        pay=f if r.get('outcome')=='Yes' else 1-f
        p=r['price']; g=pay-p-fee*p*(1-p)
        if g<=0.01 or p<=0.001 or p>=0.995: continue
        if side and r.get('side')!=side: continue
        c.append((g/p,g,p,r['size']))
    c.sort(reverse=True)
    left=budget;prof=0.0;spent=0.0
    for ratio,g,p,sz in c:
        x=min(sz,left/p)
        if x<=0: break
        prof+=g*x;spent+=p*x;left-=p*x
        if left<=1e-9: break
    return prof,spent
groups=collections.OrderedDict()
for lst in (MAIN,EXTRA):
    for eid,kind in lst:
        try:
            r=proc(eid,kind)
        except Exception as e:
            print('ERR',eid,repr(e)[:120]); traceback.print_exc(limit=1); continue
        if not r: print(eid,'skip (no winner)'); continue
        key=r['t0']
        g=groups.setdefault(key,dict(t0=key,d0=r['d0'],kind=kind,rows=[],finals={},titles=[],score=0))
        g['rows']+=r['rows']; g['finals'].update(r['finals']); g['titles'].append(r['title'][:34]); g['score']+=r['score']
        print('loaded',eid,kind,r['title'][:40],r['d0'].strftime('%m-%d %H:%M'),'rows',len(r['rows']),'score %.2f'%r['score'],flush=True)
print('\n=== PER RELEASE (events of the same release merged; oracle = trades that really happened, taken by a bot that is first at t0+d) ===')
print('release(ET)        kind  nEv  moveScore  first_trade_s  first_informed_s |  profit$ at B=354 for d=1,2,3,5,10 s   | B=2000 d=2  | pool(all informed gain$, d=1)')
out=[]
for key in sorted(groups):
    g=groups[key]; rows=g['rows']; t0=g['t0']; fin=g['finals']
    # dedupe rows
    seen=set(); R=[]
    for r in rows:
        k=(r['timestamp'],r['condition_id'],r['price'],r['size'],r.get('proxy_wallet'),r.get('side'),r.get('outcome'))
        if k in seen: continue
        seen.add(k); R.append(r)
    post=[r for r in R if 0<=r['timestamp']-t0<=120]
    ft=min((r['timestamp']-t0 for r in post),default=None)
    inf=[r for r in post if (fin.get(r['condition_id']) is not None) and ((fin[r['condition_id']] if r.get('outcome')=='Yes' else 1-fin[r['condition_id']])-r['price']>=0.2)]
    fi=min((r['timestamp']-t0 for r in inf),default=None)
    pr={d:cap(R,fin,t0,d,354)[0] for d in (1,2,3,5,10)}
    pr2=cap(R,fin,t0,2,2000)[0]
    pool=sum(((fin[r['condition_id']] if r.get('outcome')=='Yes' else 1-fin[r['condition_id']])-r['price'])*r['size'] for r in post if r['timestamp']-t0>=1 and fin.get(r['condition_id']) is not None and ((fin[r['condition_id']] if r.get('outcome')=='Yes' else 1-fin[r['condition_id']])-r['price'])>0.01 and 0.001<r['price']<0.995)
    print(f"{g['d0'].strftime('%Y-%m-%d %H:%M')} {g['kind']:6s} {len(g['titles']):3d}  {g['score']:6.2f}  {str(ft):>8s}  {str(fi):>8s}   | "+' '.join(f"{pr[d]:7.1f}" for d in (1,2,3,5,10))+f" | {pr2:8.1f} | {pool:9.1f}   {g['titles'][0]}")
    out.append(dict(t0=t0,kind=g['kind'],n=len(g['titles']),score=g['score'],ft=ft,fi=fi,pr=pr,pr2=pr2,pool=pool))
json.dump(out,open(BASE+'/macro_capacity.json','w'))
real=[o for o in out if o['score']>=0.3]
print('\nreleases with real information (moveScore>=0.3):',len(real),'of',len(out))
if real:
    for d in (1,2,3,5,10):
        v=[o['pr'][d] for o in real]
        print(f' d={d:>2}s  mean ${st.mean(v):7.1f}  median ${st.median(v):7.1f}  min ${min(v):6.1f}  max ${max(v):7.1f}  n={len(v)}')
    half=len(real)//2
    A=real[:half];B=real[half:]
    print(' holdout split by time: first half mean(d=2) $%.1f (n=%d) | second half mean(d=2) $%.1f (n=%d)'%(st.mean([o['pr'][2] for o in A]),len(A),st.mean([o['pr'][2] for o in B]),len(B)))
    fts=[o['fi'] for o in real if o['fi'] is not None]
    print(' first informed trade after release: median %.1fs  min %s  max %s  n=%d'%(st.median(fts),min(fts),max(fts),len(fts)))
print('\nDONE2')
