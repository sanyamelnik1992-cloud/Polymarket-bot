"""ESPN scoreboards of all soccer leagues by day -> goals with their minute.  sb.py FROM TO OUT.pkl THREADS"""
import datetime as dt, gzip, io, json, pickle, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
frm,to,out,thr=sys.argv[1:5]
UA={"User-Agent":"Mozilla/5.0 (compatible; research-script)","Accept-Encoding":"gzip"}
B="https://site.api.espn.com/apis/site/v2/sports/soccer/all"
nerr=[0]; nb=[0]
def get(u):
    for k in range(5):
        try:
            b=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60).read(); nb[0]+=len(b)
            return json.loads(gzip.GzipFile(fileobj=io.BytesIO(b)).read() if b[:2]==b"\x1f\x8b" else b)
        except Exception:
            nerr[0]+=1; time.sleep(1.0*2**k)
    return {}
def day(d):
    r=[]
    for e in get(f"{B}/scoreboard?dates={d}&limit=1000").get("events") or []:
        c=e["competitions"][0]; T={t["homeAway"]:t for t in c["competitors"]}
        if "home" not in T or "away" not in T: continue
        st=(e.get("status") or c.get("status") or {}); ty=st.get("type",{})
        g=[]
        for x in c.get("details") or []:
            ck=x.get("clock") or {}
            g.append(((x.get("type") or {}).get("text"),ck.get("value"),ck.get("displayValue"),(x.get("team") or {}).get("id"),x.get("scoreValue"),x.get("redCard"),x.get("ownGoal"),x.get("shootout")))
        od=(c.get("odds") or [None])[0]
        r.append(dict(id=e["id"],start=e["date"],lg=e.get("uid","").split("l:")[-1].split("~")[0],slug=(e.get("season") or {}).get("slug"),done=ty.get("completed"),st=ty.get("name"),dc=st.get("displayClock"),period=st.get("period"),
            hs=T["home"].get("score"),as_=T["away"].get("score"),hid=T["home"]["team"]["id"],aid=T["away"]["team"]["id"],h=T["home"]["team"].get("displayName"),a=T["away"]["team"].get("displayName"),
            hsh=T["home"]["team"].get("shortDisplayName"),ash=T["away"]["team"].get("shortDisplayName"),hab=T["home"]["team"].get("abbreviation"),aab=T["away"]["team"].get("abbreviation"),hloc=T["home"]["team"].get("location"),aloc=T["away"]["team"].get("location"),
            goals=g,wc=c.get("wallclockAvailable"),odds=(od or {}).get("details") if od else None))
    return r
t0=time.time(); a=dt.date.fromisoformat(frm); n=(dt.date.fromisoformat(to)-a).days+1
ds=[(a+dt.timedelta(i)).strftime("%Y%m%d") for i in range(n)]
with ThreadPoolExecutor(int(thr)) as ex: R=list(ex.map(day,ds))
seen={}; 
for r in R:
    for e in r: seen[e["id"]]=e
pickle.dump(list(seen.values()),open(out,"wb")); print("DONE",len(seen),"games",n,"days",round(time.time()-t0),"s errors",nerr[0],"MB",round(nb[0]/1e6,1))
