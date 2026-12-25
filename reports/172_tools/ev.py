"""closed soccer games of the exchange by day.  ev.py FROM TO OUT.pkl"""
import sys,os,json,time,calendar,pickle,re
sys.path.insert(0,"../171_tools")
import tapes as T
from concurrent.futures import ThreadPoolExecutor
a,b=(calendar.timegm(time.strptime(x,"%Y-%m-%d")) for x in sys.argv[1:3])
KEEP=("","more-markets","exact-score","second-half-result")
def day(d):
    out,cur=[],None
    while True:
        q={"limit":100,"closed":"true","tag_id":100350,"end_date_min":f"{d}T00:00:00Z","end_date_max":f"{d}T23:59:59Z"}
        j=T.get(T.GAMMA,{**q,**({"after_cursor":cur} if cur else {})},rps=10)
        for e in j.get("events") or []:
            m=re.match(r"^([a-z0-9]+)-([a-z0-9]+)-([a-z0-9]+)-(\d{4}-\d\d-\d\d)(?:-(.*))?$",e["slug"])
            if not m or (m.group(5) or "") not in KEEP: continue
            out.append(dict(id=str(e["id"]),slug=e["slug"],lg=m.group(1),day=m.group(4),kind=m.group(5) or "",base="-".join(m.groups()[:4]),start=e.get("startTime") or e.get("endDate"),fin=e.get("finishedTimestamp"),score=e.get("score"),per=e.get("period"),vol=float(e.get("volume") or 0),
                teams=[(t.get("name"),t.get("alias"),t.get("abbreviation"),t.get("ordering")) for t in e.get("teams") or []],
                mk=[(x.get("conditionId"),x.get("question"),x.get("sportsMarketType"),x.get("line"),x.get("groupItemTitle"),T.js(x.get("outcomes")),T.js(x.get("outcomePrices")),x.get("closedTime"),float(x.get("volumeNum") or 0),x.get("feeType")) for x in e.get("markets") or []]))
        cur=j.get("next_cursor")
        if not cur or not j.get("events"): return out
t0=time.time()
with ThreadPoolExecutor(6) as ex:
    R=[e for r in ex.map(day,[time.strftime("%Y-%m-%d",time.gmtime(t)) for t in range(a,b+1,86400)]) for e in r]
pickle.dump(R,open(sys.argv[3],"wb"))
from collections import Counter
print("DONE",len(R),"events",Counter(e["kind"] for e in R),"volume $M",{k:round(sum(e["vol"] for e in R if e["kind"]==k)/1e6,1) for k in KEEP},round(time.time()-t0),"s")
