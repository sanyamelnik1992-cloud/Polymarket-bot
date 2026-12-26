"""DMarket best bid/ask + counts for a fixed list of liquid titles, every PERIOD s (public endpoint, no key). Stores only changes."""
import requests,json,sys,time,gzip
GAME=sys.argv[6]; titles=json.load(open(sys.argv[1])); out=sys.argv[2]; PERIOD=float(sys.argv[3]); T=float(sys.argv[4])
S=requests.Session(); S.headers.update({"User-Agent":"Mozilla/5.0 (compatible; research-script)","Accept":"application/json","Accept-Encoding":"gzip, br"})
def chunk(l,n): return [l[i:i+n] for i in range(0,len(l),n)]
ch=chunk(titles,int(sys.argv[5])); last={}; t0=time.time(); F=open(out,"a",buffering=1); err=0; n=0
while time.time()-t0<T:
    st=time.time()
    for c in ch:
        try:
            r=S.post("https://api.dmarket.com/marketplace-api/v1/aggregated-prices",json={"filter":{"game":GAME,"titles":c,"includeP2p":False},"limit":"1000"},timeout=20)
            t=time.time()
            if r.status_code!=200:
                err+=1; print(time.strftime("%H:%M:%S",time.gmtime()),"HTTP",r.status_code,r.text[:150],flush=True); time.sleep(10); continue
            for x in r.json().get("aggregatedPrices",[]):
                b=x.get("orderBestPrice"); a=x.get("offerBestPrice")
                v=[int(b["Amount"]) if b and b.get("Amount") else 0,int(x["orderCount"]),int(a["Amount"]) if a and a.get("Amount") else 0,int(x["offerCount"])]
                if last.get(x["title"])!=v: last[x["title"]]=v; F.write(json.dumps([round(t,1),x["title"]]+v,ensure_ascii=False)+"\n")
        except Exception as e:
            err+=1; print("ERR",repr(e)[:150],flush=True); time.sleep(5)
        time.sleep(0.3)
    n+=1
    if n%30==1: print(time.strftime("%H:%M:%S",time.gmtime()),"polls",n,"titles",len(last),"err",err,"took",round(time.time()-st,2),flush=True)
    time.sleep(max(1,PERIOD-(time.time()-st)))
