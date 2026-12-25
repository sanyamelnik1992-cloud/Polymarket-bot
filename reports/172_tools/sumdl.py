"""key events with the wall clock of the matched games.  sumdl.py MATCH.pkl OUT.pkl THREADS"""
import gzip,io,json,pickle,sys,time,urllib.request,datetime,os
from concurrent.futures import ThreadPoolExecutor
mf,out,thr=sys.argv[1:4]
UA={"User-Agent":"Mozilla/5.0 (compatible; research-script)","Accept-Encoding":"gzip"}
err=[0]
def get(u):
    for k in range(5):
        try:
            b=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read()
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2]==b"\x1f\x8b" else b)
        except Exception:
            err[0]+=1; time.sleep(1.0*2**k)
    return {}
def ts(s):
    try: return datetime.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
    except Exception: return None
def one(i):
    x=get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/summary?event={i}")
    r=[]
    for k in x.get("keyEvents") or []:
        r.append(((k.get("type") or {}).get("type") or (k.get("type") or {}).get("text"),(k.get("clock") or {}).get("value"),(k.get("clock") or {}).get("displayValue"),(k.get("period") or {}).get("number"),ts(k.get("wallclock") or ""),(k.get("team") or {}).get("id"),bool(k.get("scoringPlay")),bool(k.get("shootout"))))
    return i,r,x.get("wallclockAvailable")
ids=[v[0] for v in pickle.load(open(mf,"rb")).values()]
R=pickle.load(open(out,"rb")) if os.path.exists(out) else {}
ids=[i for i in ids if i not in R]; t0=time.time()
with ThreadPoolExecutor(int(thr)) as ex:
    for n,(i,r,w) in enumerate(ex.map(one,ids)):
        R[i]=(r,w)
        if n%500==0: print(n,len(ids),round(time.time()-t0),"s errors",err[0],flush=True); pickle.dump(R,open(out+".tmp","wb")); os.replace(out+".tmp",out)
pickle.dump(R,open(out+".tmp","wb")); os.replace(out+".tmp",out); print("DONE",len(R),round(time.time()-t0),"s errors",err[0])
