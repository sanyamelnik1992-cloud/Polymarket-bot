import urllib.request, json, time, sys, numpy as np, datetime as dt
H={'User-Agent':'research-client'}
def get(url,tries=8):
    for i in range(tries):
        try:
            r=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=25)
            w=int(r.headers.get('X-MBX-USED-WEIGHT-1M','0') or 0)
            return json.loads(r.read()), w
        except Exception as e:
            code=getattr(e,'code',None)
            time.sleep(2+2*i if code not in (418,429) else 40)
    raise RuntimeError('fetch failed '+url)
t0,t1,name=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
T=[];P=[];Q=[];M=[];last=None;cur=t0
while True:
    if last is None: url=f'https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&startTime={cur}&endTime={min(cur+3500*1000,t1)}&limit=1000'
    else: url=f'https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&fromId={last+1}&limit=1000'
    rows,w=get(url)
    if not rows:
        if last is None:
            cur+=3500*1000
            if cur>=t1: break
            continue
        break
    stop=False
    for r in rows:
        if r['T']>=t1: stop=True; break
        T.append(r['T']);P.append(float(r['p']));Q.append(float(r['q']));M.append(1 if r['m'] else 0); last=r['a']
    if stop: break
    if w>1700: time.sleep(25)
np.savez(f'ticks/{name}.npz',t=np.array(T),p=np.array(P),q=np.array(Q),m=np.array(M))
print('done',name,len(T),flush=True)
