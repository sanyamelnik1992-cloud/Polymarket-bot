import sys, json, math, datetime as dt, collections
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
from common import *
from zoneinfo import ZoneInfo
ET = ZoneInfo('America/New_York'); UTC = dt.timezone.utc
EV = {}
for i in (208170,261184,364599,364618,477999,477898,580294,703573,703588,838710,838709,1005013,1005014,1189074,670689,703599,1005015,111039,164580): EV[i]='cpi'
for i in (339954,660461,811515,562383,964993,1120075,1357780,462423,208207): EV[i]='unemp'
for i in (1309104,1104032,950440,798413,656017): EV[i]='jolts'
for i in (287482,481717,606422,287395,101772): EV[i]='fed'
for i in (340398,): EV[i]='fedpress'
TOD = {'cpi':(8,30),'unemp':(8,30),'jolts':(10,0),'fed':(14,0),'fedpress':(14,30)}
def jl(x): return json.loads(x) if isinstance(x,str) else x
def hist(tok, a, b, fid):
    d = get(C+'/prices-history', {'market':tok,'startTs':int(a),'endTs':int(b),'fidelity':fid})
    if not d: return []
    return [(h['t'],h['p']) for h in d.get('history',[])]
def parse_end(s):
    s = s.replace('Z','+00:00'); 
    try: return dt.datetime.fromisoformat(s).astimezone(UTC)
    except Exception: return dt.datetime.fromisoformat(s[:19]).replace(tzinfo=UTC)
def at(series, t, side='before'):
    # last price at or before t (forward-fill); None if no earlier point
    last=None
    for tt,p in series:
        if tt<=t: last=p
        else: break
    return last
rows=[]
for eid,kind in EV.items():
    ev = get(G+f'/events/{eid}')
    if not ev or not ev.get('markets'): print(eid,'no event'); continue
    mk=[]
    for m in ev['markets']:
        try:
            toks=jl(m['clobTokenIds']); op=jl(m['outcomePrices']); outs=jl(m['outcomes'])
        except Exception: continue
        if not toks or outs[0]!='Yes': continue
        mk.append(dict(q=m.get('groupItemTitle') or m.get('question'), tok=toks[0], final=float(op[0]), vol=float(m.get('volumeNum') or 0), cid=m.get('conditionId')))
    if not mk: print(eid,'no yes markets'); continue
    end=parse_end(ev['endDate'])
    w0=int((end-dt.timedelta(hours=60)).timestamp()); w1=int((end+dt.timedelta(hours=36)).timestamp())
    coarse={}
    for m in mk:
        coarse[m['tok']]=hist(m['tok'],w0,w1,10)
    # find bucket with max total |dp|
    tot=collections.defaultdict(float)
    for tok,s in coarse.items():
        for (t1,p1),(t2,p2) in zip(s,s[1:]):
            tot[t2]+=abs(p2-p1)
    if not tot: print(eid,kind,ev['title'][:50],'NO COARSE DATA'); continue
    Tstar=max(tot,key=tot.get)
    # expected time of day: choose the ET date of Tstar; t0 = that date at TOD
    dts=dt.datetime.fromtimestamp(Tstar,UTC).astimezone(ET)
    h,mi=TOD[kind]
    t0dt=dts.replace(hour=h,minute=mi,second=0,microsecond=0)
    off=(dts-t0dt).total_seconds()/60
    flag='' if abs(off)<=20 else ' <<MISALIGNED'
    t0=int(t0dt.timestamp())
    # fine series for all markets around t0
    fine={}
    for m in mk:
        fine[m['tok']]=hist(m['tok'],t0-1800,t0+3600,1)
    nfine=sum(len(s) for s in fine.values())
    wins=[m for m in mk if m['final']>=0.99]
    if not wins: print(eid,kind,ev['title'][:50],'no winner (unresolved?)'); continue
    w=max(wins,key=lambda m:m['vol']) if len(wins)>0 else None
    sw=fine[w['tok']]
    offs=[-5,-2,-1,0,1,2,3,5,10,20]
    pv=[at(sw,t0+60*k) for k in offs]
    # total variation across all markets: sum |p(t0+60k)-p(t0-60)|/2 as fraction of final
    def tv(k):
        s=0.0
        for m in mk:
            a=at(fine[m['tok']],t0-60); b=at(fine[m['tok']],t0+60*k)
            if a is None or b is None: continue
            s+=abs(b-a)
        return s/2
    tvf=tv(30)
    fr=[(tv(k)/tvf if tvf>0 else float('nan')) for k in (0,1,2,3,5,10)]
    # first minute where winner >=0.9
    first=None
    for tt,p in sw:
        if tt>=t0-120 and p>=0.9: first=(tt-t0)/60; break
    vol_tot=sum(m['vol'] for m in mk)
    print(f"{eid:>8} {kind:8s} {ev['title'][:44]:44s} t0={t0dt.strftime('%m-%d %H:%M')}ET off={off:+.0f}m nfine={nfine:5d} vol={vol_tot:>10,.0f} win='{str(w['q'])[:14]}' wvol={w['vol']:>9,.0f}{flag}")
    print('          winner p at', dict(zip(offs,[None if x is None else round(x,3) for x in pv])))
    print('          TV frac done at min 0,1,2,3,5,10:', [round(x,2) for x in fr], ' TVfinal(sum|dp|/2)=%.2f'%tvf, ' first>=0.9 at min', first)
    rows.append(dict(eid=eid,kind=kind,off=off,fr=fr,tvf=tvf,pv=pv,offs=offs,wvol=w['vol']))
json.dump(rows,open(BASE+'/macro_rows.json','w'))
# probe /v2/trades
print('\n--- probing data-api v2 trades ---')
ev=get(G+'/events/1357780')
if ev:
    m=[x for x in ev['markets'] if float(jl(x['outcomePrices'])[0])>=0.99]
    cid=(m[0] if m else ev['markets'][0])['conditionId']
    for path,params in (('/v2/trades',{'condition':cid,'limit':5}),('/v2/trades',{'market':cid,'limit':5}),('/trades',{'market':cid,'limit':5})):
        d=get(D+path,params,nocache=True)
        print(path,params.keys(),'->',(json.dumps(d)[:600] if d is not None else None))
