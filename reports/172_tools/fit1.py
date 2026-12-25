import pickle,re,numpy as np,sys
from collections import Counter,defaultdict
D="./"
def parse(E):
    out=[]; bad=Counter()
    for e in E:
        if not e["done"] or e["st"] not in("STATUS_FULL_TIME","STATUS_FINAL_AET","STATUS_FINAL_PEN"): bad[e["st"]]+=1; continue
        g=[]; ok=True; red=[]
        for ty,val,dis,tid,sv,rc,og,so in e["goals"]:
            if so: continue
            m=re.match(r"^(\d+)'(?:\+(\d+)')?$",dis or "")
            if not m: 
                if sv: ok=False
                continue
            mi,x=int(m.group(1)),int(m.group(2) or 0)
            if rc: 
                if mi<=90: red.append(((mi-45+x if mi>45 or (mi==45 and False) else -1) if mi>45 else -1,tid==e["hid"]))
            if not sv: continue
            if mi<=45: t=-1.0                     # first half (with its added time)
            elif mi<90 or (mi==90 and x==0): t=mi-45-0.5
            elif mi==90: t=45+x-0.5
            else: continue                        # extra time
            g.append((t,1 if tid==e["hid"] else 0))
        # check of the 90 minute score for games without extra time
        if e["st"]=="STATUS_FULL_TIME":
            h=sum(x for _,x in g); a=len(g)-h
            if not ok or (h,a)!=(int(e["hs"] or 0),int(e["as_"] or 0)): bad["score"]+=1; continue
        elif not ok: bad["clock"]+=1; continue
        m=re.match(r"^90'\+(\d+)'$",e["dc"] or ""); end=45+int(m.group(1))+0.5 if m and e["st"]=="STATUS_FULL_TIME" else np.nan
        out.append((e["id"],e["lg"],g,end,red,e["start"]))
    return out,bad
if __name__=="__main__":
    R=[]
    for y in ("s22","s23","s24","s25"):
        E=pickle.load(open(D+y+".pkl","rb")); r,b=parse(E); print(y,len(E),"->",len(r),b.most_common(6)); R+=r
    pickle.dump(R,open(D+"train.pkl","wb"))
    end=np.array([r[3] for r in R]); print("ends known",np.isfinite(end).mean(),"quantiles of the added time",np.nanpercentile(end-45,[1,5,25,50,75,95,99]))
    print("games with goals",np.mean([len(r[2])>0 for r in R]),"goals a game",np.mean([len(r[2]) for r in R]))
    # chance that the leader still wins / the lead at t
    for lead in (1,2,3):
        s=[]
        for t in (0,15,25,30,35,40,43,45,46,47,48,49,50):
            n=w=0
            for _,_,g,en,_,_ in R:
                if t>=45 and not(np.isfinite(en) and en>t): continue
                d=sum(1 if h else -1 for x,h in g if x<=t)
                if abs(d)!=lead: continue
                f=sum(1 if h else -1 for x,h in g); n+=1; w+=f*np.sign(d)>0
            s.append(f"{t}': {100*w/max(n,1):.2f}% ({n})")
        print("lead",lead," ".join(s))
