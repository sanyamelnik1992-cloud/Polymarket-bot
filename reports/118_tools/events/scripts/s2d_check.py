import sys, json, collections, statistics as st
sys.path.insert(0, '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts')
src=open('/private/tmp/claude-501/s/439239089489/scratchpad/research5/events/scripts/s2c_main.py').read().split('groups=collections.OrderedDict()')[0]
exec(src)
# 1) multiplicity check + conservative variants
res=[]
mult=collections.Counter(); sidepairs=collections.Counter()
for eid,kind in MAIN:
    r=proc(eid,kind)
    if not r or r['score']<0.3 or kind=='fed': continue
    t0=r['t0']; fin=r['finals']; rows=[x for x in r['rows'] if 0<=x['timestamp']-t0<=120]
    byk=collections.defaultdict(list)
    for x in rows: byk[(x['timestamp'],x['condition_id'],round(x['price'],4),round(x['size'],2),x.get('token_id'))].append(x)
    for k,v in byk.items():
        mult[len(v)]+=1
        if len(v)>1: sidepairs[tuple(sorted((y.get('side') or '?') for y in v))]+=1
    dedup=[v[0] for v in byk.values()]
    A=cap(rows,fin,t0,2,354)[0]
    B=cap(dedup,fin,t0,2,354)[0]
    Cc=cap(dedup,fin,t0,2,354,side='BUY')[0]
    # winner-token-only, buy side
    win=[x for x in dedup if fin.get(x['condition_id'])==1.0 and x.get('outcome')=='Yes']
    Dd=cap(win,fin,t0,2,354,side='BUY')[0]
    res.append((r['d0'].strftime('%m-%d'),kind,A,B,Cc,Dd))
    print(f"{r['d0'].strftime('%m-%d')} {kind:6s} rows={len(rows):4d} all={A:7.1f} dedup={B:7.1f} dedup+BUY={Cc:7.1f} winnerYES+BUY={Dd:7.1f}",flush=True)
print('multiplicity of identical (ts,cond,price,size,token) rows:',dict(mult),' side combos when >1:',dict(sidepairs))
for i,nm in ((2,'all rows'),(3,'dedup'),(4,'dedup+BUY only'),(5,'winner-YES BUY only')):
    v=[x[i] for x in res]; print(f"  {nm:22s} mean ${st.mean(v):6.1f} median ${st.median(v):6.1f} n={len(v)}")
# 2) GPU rental family: what is the resolution source?
for q in ('B200 average rental price in December','B200 average rental price in November'):
    d=get(G+'/public-search',{'q':q,'limit_per_type':3},sleep=0.4)
    for e in (d or {}).get('events',[])[:2]:
        print('\nEVENT',e['title'],'| end',str(e.get('endDate'))[:16],'| vol',e.get('volume'),'| closed',e.get('closed'),'| resolutionSource',e.get('resolutionSource'))
        print('DESC:',(e.get('description') or '')[:900].replace('\n',' '))
        break
print('DONE4')
