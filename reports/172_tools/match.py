"""games of the exchange <-> ESPN by kick-off time and names.  match.py EV.pkl ES.pkl OUT.pkl"""
import sys,pickle,re,datetime,unicodedata,difflib
from collections import Counter,defaultdict
ev,es,out=sys.argv[1:4]
ts=lambda s: datetime.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
DROP={"fc","cf","sc","ac","afc","cd","ca","ud","sv","fk","sk","bk","if","club","de","the","of","football","futbol","calcio","1","04","05","09","1899","1900","as","ss","us","ssc","rc","cs","sd","ec","se","cr","aa","real"}
def norm(s):
    s=unicodedata.normalize("NFKD",(s or "").lower()).encode("ascii","ignore").decode()
    return re.sub(r"\s+"," ",re.sub(r"[^a-z0-9 ]"," ",s)).strip()
def toks(*n):
    w=set()
    for x in n: w|=set(norm(x).split())
    return (w-DROP) or w
def sim(A,B):
    a,b=toks(*A),toks(*B); 
    if not a or not b: return 0
    j=len(a&b)/min(len(a),len(b))
    r=max(difflib.SequenceMatcher(None,norm(x),norm(y)).ratio() for x in A if x for y in B if y)
    return max(j if len(max(a&b,key=len,default=""))>=4 else j*.6,r)
P=[e for e in pickle.load(open(ev,"rb")) if e["kind"]=="" and len(e["teams"])==2 and e["start"]]
E=[e for e in pickle.load(open(es,"rb")) if e["done"]]
by=defaultdict(list)
for e in E: e["t"]=ts(e["start"]); by[int(e["t"]//900)].append(e)
res={}; c=Counter(); amb=[]; used={}
for p in P:
    t=ts(p["start"]); T=sorted(p["teams"],key=lambda x:x[3]!="home")
    cand=[]
    for k in range(int(t//900)-2,int(t//900)+3):
        for e in by.get(k,()):
            if abs(e["t"]-t)>1900: continue
            h=(e["h"],e["hsh"],e["hloc"]); a=(e["a"],e["ash"],e["aloc"])
            s1=min(sim(T[0][:2],h),sim(T[1][:2],a)); m1=(sim(T[0][:2],h)+sim(T[1][:2],a))/2
            s2=min(sim(T[1][:2],h),sim(T[0][:2],a)); m2=(sim(T[1][:2],h)+sim(T[0][:2],a))/2
            cand.append(max((m1,s1,0),(m2,s2,1))+(e,))
    if not cand: c["no game at the time"]+=1; continue
    cand.sort(key=lambda x:-x[0]); b=cand[0]
    if b[0]<.62 or b[1]<.42 or (len(cand)>1 and cand[1][0]>b[0]-.08): c["weak"]+=1; amb.append((p["slug"],T[0][0],T[1][0],round(b[0],2),b[3]["h"],b[3]["a"])); continue
    e=b[3]
    if e["id"] in used: c["twice"]+=1; continue
    used[e["id"]]=1
    m=re.match(r"^(\d+)-(\d+)$",p["score"] or "")
    # the exchange's score is home-away in its own order
    if m and e["st"]=="STATUS_FULL_TIME":
        s=(int(m.group(1)),int(m.group(2))); z=(int(e["hs"] or 0),int(e["as_"] or 0)); z=z if not b[2] else z[::-1]
        if s!=z and s!=z[::-1]: c["score differs"]+=1; continue
    c["ok"]+=1; res[p["base"]]=(e["id"],b[2],round(b[0],2))
pickle.dump(res,open(out,"wb")); print(c); 
for x in amb[::max(1,len(amb)//12)][:12]: print("  ",x)
