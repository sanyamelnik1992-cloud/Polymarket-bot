"""taker trades of the second halves (no wallets, only running numbers).  trs.py EV.pkl MATCH.pkl DIR KINDS SEED FROMFRAC TOFRAC"""
import sys,pickle,os,gzip,json,time,random,datetime,numpy as np
sys.path.insert(0,"../171_tools")
import tapes as T
from concurrent.futures import ThreadPoolExecutor
ev,mf,out,kinds,seed,f0,f1=sys.argv[1:8]; kinds=kinds.split(",")
ts=lambda s: datetime.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
M=pickle.load(open(mf,"rb")); os.makedirs(out,exist_ok=True)
E=[e for e in pickle.load(open(ev,"rb")) if e["base"] in M and (e["kind"] or "main") in kinds]
b=sorted(M); random.Random(int(seed)).shuffle(b); rk={x:i/len(b) for i,x in enumerate(b)}
E=[e for e in E if float(f0)<=rk[e["base"]]<float(f1) and e["vol"]>0]; E.sort(key=lambda e:rk[e["base"]])
def one(e):
    p=os.path.join(out,e["slug"]+".npy")
    if os.path.exists(p): return 0
    idx={m[0]:i for i,m in enumerate(e["mk"])}; lo=ts(e["start"])+float(os.environ.get("LO","3300")); rows=[]; cur=None; who={}
    for _ in range(300):
        j=T.get(T.TRADES,{"event_id":e["id"],"limit":1000,"taker_only":"true",**({"cursor":cur} if cur else {})},rps=RPS)
        d=j.get("data") or []
        for r in d:
            if r["timestamp"]>=lo and r["condition_id"] in idx:
                rows.append((r["timestamp"],idx[r["condition_id"]],r["outcome_index"],1 if r["side"]=="BUY" else 0,r["price"],r["size"],who.setdefault(r["proxy_wallet"],len(who))))
        p_=j.get("pagination") or {}; cur=p_.get("next_cursor")
        if not d or not p_.get("has_more") or not cur or d[-1]["timestamp"]<lo: break
    np.save(p+".tmp.npy",np.array(rows,dtype=float).reshape(-1,7)); os.replace(p+".tmp.npy",p); return len(rows)
RPS=float(os.environ.get("RPS","12")); t0=time.time(); tot=0
with ThreadPoolExecutor(8) as ex:
    for n,k in enumerate(ex.map(one,E)):
        tot+=k
        if n%500==0: print(n,len(E),tot,"trades",round(time.time()-t0),"s",flush=True)
print("DONE",len(E),tot,"trades",round(time.time()-t0),"s")
