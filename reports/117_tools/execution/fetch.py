# public Binance USD-M BTCUSDT aggTrades (no account, no keys): 4 Dec 12:00 -> now, then 4 Dec 00:00 -> 12:00; 3 Dec from the daily zip
import urllib.request, json, time, sys, io, zipfile, numpy as np, datetime as dt
H={'User-Agent':'research-client'}
def get(url,tries=6):
    for i in range(tries):
        try:
            r=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=20)
            w=int(r.headers.get('X-MBX-USED-WEIGHT-1M','0') or 0)
            return json.loads(r.read()), w
        except Exception as e:
            code=getattr(e,'code',None)
            time.sleep(2+3*i if code not in (418,429) else 30)
    raise RuntimeError('fetch failed '+url)
def ms(y,mo,d,h,mi=0): return int(dt.datetime(y,mo,d,h,mi,tzinfo=dt.timezone.utc).timestamp()*1000)
def rest(t0,t1,name):
    T=[];P=[];Q=[];M=[]; cur=t0; last=None; n=0
    while True:
        if last is None: url=f'https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&startTime={cur}&endTime={min(cur+3500*1000,t1)}&limit=1000'
        else: url=f'https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&fromId={last+1}&limit=1000'
        rows,w=get(url); n+=1
        if not rows:
            if last is None:
                cur+=3500*1000
                if cur>=t1: break
                continue
            break
        for r in rows:
            if r['T']>=t1: rows=None; break
            T.append(r['T']);P.append(float(r['p']));Q.append(float(r['q']));M.append(1 if r['m'] else 0); last=r['a']
        if rows is None: break
        if len(rows)<1000 and last is not None and T and T[-1]>=t1-2000: break
        if w>1800: time.sleep(20)
        if n%50==0:
            print(name,n,dt.datetime.fromtimestamp(T[-1]/1000,dt.UTC),len(T),'w',w,flush=True)
            np.savez(f'ticks/{name}.npz',t=np.array(T),p=np.array(P),q=np.array(Q),m=np.array(M))
    np.savez(f'ticks/{name}.npz',t=np.array(T),p=np.array(P),q=np.array(Q),m=np.array(M))
    print('done',name,len(T),flush=True)
now=int(time.time()*1000)
rest(ms(2026,12,4,12,0),now,'d4_pm')
# 3 Dec daily zip
try:
    req=urllib.request.Request('https://data.binance.vision/data/futures/um/daily/aggTrades/BTCUSDT/BTCUSDT-aggTrades-2026-12-03.zip',headers=H)
    z=zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req,timeout=120).read()))
    nm=z.namelist()[0]; T=[];P=[];Q=[];M=[]
    for line in z.open(nm):
        s=line.decode().strip().split(',')
        if not s[0].isdigit(): continue
        T.append(int(s[5]));P.append(float(s[1]));Q.append(float(s[2]));M.append(1 if s[6]=='true' else 0)
    np.savez('ticks/d3.npz',t=np.array(T),p=np.array(P),q=np.array(Q),m=np.array(M)); print('done d3',len(T),flush=True)
except Exception as e:
    print('d3 zip failed',e,flush=True)
rest(ms(2026,12,4,0,0),ms(2026,12,4,12,0),'d4_am')
print('ALL DONE',flush=True)
