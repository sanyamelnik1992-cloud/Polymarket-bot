"""the bot's own functions (waited, allowed) on the offers of the study: do they pick the same bets as money.py / lagt2.py?"""
import sys,pickle,time
sys.path.insert(0,"../..")
from pmbot import soccer as S
c=S.load_cfg("../../config/soccer.toml")
R=pickle.load(open(sys.argv[1],"rb")); seen={}; got={}
R=[r for r in R if r[3]=="T" and r[17][0]==r[17][0]]; R.sort(key=lambda r:r[7])
for r in R:
    base,kind,i,_,line,_,side,t,p,n,_,win=r[:12]; ch,minute=r[17][:2]
    if base in got or n<c.min_shares or not ch<c.decided or not c.from_min-1<=minute<c.to_min: continue
    b=S.allowed(ch,c.rules,.05,tick=1e-4)
    if b is None or not b[0]-1e-9<=p<=b[1]+1e-9: continue
    s=seen.setdefault((base,i,side),[]); ok=S.waited(s,t,p,c)
    s.append((t,p))
    if ok: got[base]=(p,win,ch,n)
v=list(got.values()); x=[100*(w-p-.05*p*(1-p)) for p,w,_,_ in v]; print(sys.argv[1],len(v),"lost",sum(1-w for _,w,_,_ in v),"promised",round(sum(1-q for _,_,q,_ in v),1),round(sum(x)/len(x),2),"c")
