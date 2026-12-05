import urllib.request, io, zipfile, numpy as np
H={'User-Agent':'research-client'}
req=urllib.request.Request('https://data.binance.vision/data/futures/um/daily/aggTrades/BTCUSDT/BTCUSDT-aggTrades-2026-12-03.zip',headers=H)
z=zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req,timeout=300).read()))
nm=z.namelist()[0]; T=[];P=[];Q=[];M=[]
for line in z.open(nm):
    s=line.decode().strip().split(',')
    if not s[0].isdigit(): continue
    T.append(int(s[5]));P.append(float(s[1]));Q.append(float(s[2]));M.append(1 if s[6]=='true' else 0)
np.savez('ticks/d3.npz',t=np.array(T),p=np.array(P),q=np.array(Q),m=np.array(M)); print('done d3',len(T),flush=True)
