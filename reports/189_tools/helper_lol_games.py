"""LoL: one record per matched game with a timeline (exact wall clock from the game server's realTimestamp), win model, chance on a 5 s grid. out ../dl/lol_grid.pkl.   python lol_games.py [kills]  (kills = only kills + minute + price, what the exchange's own score stream shows)"""
import json, pickle, sys, re, time, calendar, collections, numpy as np
from model import hats,fit,prob,clock
F='/tmp/claude-0/s/591621585521/scratchpad/night/esp/lol'; D="../dl/"; ONLYK="kills" in sys.argv[1:]; STEP=5
mk=pickle.load(open(F+'.pkl','rb')); a=np.load(F+'.npz')['a']; a=a[np.lexsort((a[:,1],a[:,0]))]; j=a[:,0].astype(int); lo=np.searchsorted(j,np.arange(len(mk))); hi=np.searchsorted(j,np.arange(len(mk)),side="right")
mp={e:v for e,v in pickle.load(open(D+"lol_map.pkl","rb")).items() if v["good"]}
def offers(i):
    x=a[lo[i]:hi[i]]; b=x[:,5]==1; return np.c_[x[:,1],np.where(b,x[:,4],1-x[:,4]),np.where(b,x[:,2],1-x[:,2]),x[:,3],b]
KG=np.array([0,5,10,15,20,25,30,36,45.]); KB=np.array([0,15,25,35.])
TT={"OUTER_TURRET":0,"INNER_TURRET":1,"BASE_TURRET":2,"NEXUS_TURRET":3}
def state(g,s):
    """matrix at game seconds s (array): minute, gold lead, xp lead (of the last full minute), counts lost/killed by side"""
    k=np.clip((s//60).astype(int),0,len(g["g"])-1); M=np.zeros((len(s),16)); M[:,0]=s/60; M[:,1]=g["g"][k]; M[:,2]=g["x"][k]
    for t,kd,sd,x in g["evs"]:
        on=s>=t
        if kd=="B" and x in TT: M[on,3+TT[x]]+=1 if sd==1 else -1                       # + = red lost it
        elif kd=="B": on&=s<t+300; M[on,7]+=1 if sd==1 else -1                           # inhibitor down now
        elif kd=="M" and x=="DRAKE": M[on,8+sd]+=1
        elif kd=="M" and x=="ELDER": on&=s<t+150; M[on,10]+=1 if sd==0 else -1
        elif kd=="M" and x=="BARON": on&=s<t+180; M[on,11]+=1 if sd==0 else -1
        elif kd=="K": M[on,12+sd]+=1
    return M
def feats(M,L):
    m=M[:,0]; h=hats(m,KG); c=hats(m,KB); g=M[:,1]/1e4; x=M[:,2]/1e4; dr=M[:,8]-M[:,9]; soul=(M[:,8]>=4)*1.-(M[:,9]>=4)*1.; kd=(M[:,12]-M[:,13])/10
    if ONLYK: return np.concatenate([h*kd[:,None],c*(kd*np.abs(kd))[:,None],c*L[:,None],c],1)
    return np.concatenate([h*g[:,None],c*(g*np.abs(g))[:,None],c*x[:,None],c*L[:,None],c,c*M[:,[7]],M[:,3:7],c*dr[:,None],soul[:,None],M[:,[10]],M[:,[11]],kd[:,None]],1)
def prior(g):
    o=g["o"]; t0=g["W0"]; l=max(g["prev"] or 0,t0-6*3600); k=np.where((o[:,0]<t0)&(o[:,0]>l))[0]
    if len(k)<3: k=np.where(o[:,0]<t0)[0]
    if not len(k): return np.nan
    q=k[o[k,0]>t0-300]; k=q if len(q)>=5 else k[-20:]; p=np.where(o[k,1]==0,o[k,2],1-o[k,2]); w=np.minimum(o[k,3],500.); return float((p*w).sum()/w.sum())
if __name__=="__main__":
    TL={}
    for l in open(D+"lol_tl.jsonl"): d=json.loads(l); TL[d["rid"]]=d
    G=[]; why=collections.Counter()
    for ev,v in mp.items():
        prev=None; ml=v["ml"]; X=mk[ml]["outs"][0]
        for n,rid,xf,xw,t,ln,gid in sorted(v["games"],key=lambda z:z[0]):
            d=TL.get(rid)
            if d is None: why["no timeline"]+=1; prev=None; continue
            i=v["child"].get(n); dec=False
            if i is None and v["bo"] and v["bo"]>1 and n==v["bo"]: i=ml; dec=True
            if i is None: why["no market"]+=1; prev=None; continue
            ps=[e for e in d["ev"] if e[1]=="PAUSE_START"]; pe=[e for e in d["ev"] if e[1]=="PAUSE_END"]; ge=[e for e in d["ev"] if e[1]=="GAME_END"][-1]; W0=pe[0][2]/1000-pe[0][0]/1000; T=ge[2]/1000; pa=[]
            op=None
            for q in sorted([e for e in d["ev"] if e[1] in("PAUSE_START","PAUSE_END") and e[2]],key=lambda e:e[2]):
                if q[1]=="PAUSE_START": op=op or q
                elif op: pa.append((op[0]/1000,(q[2]-op[2])/1000)); op=None
            W1=W0; W0=T-ge[0]/1000-sum(q for _,q in pa)                                    # (a game restored after a crash is replayed fast: count back from the end)
            blue=ge[3]==100
            # which team is blue: the wiki's first team (checked below); xf = wiki's first team is the first name of the Polymarket series
            xblue=(xw==blue)                                                              # X won and blue won -> X is blue
            if xblue!=xf: why["first team of the wiki is not blue"]+=1
            m=mk[i]; same=m["outs"][0]==X; rad=0 if xblue==same else 1
            if m["px"][0] not in(0.,1.): why["not settled"]+=1; continue
            if (m["px"][rad]==1.)!=blue: why["result differs"]+=1; continue
            evs=[]
            for e in d["ev"]:
                if e[1]=="B": evs.append((e[0]/1000,"B",e[2],e[4] if e[3]=="TOWER_BUILDING" else "INH"))
                elif e[1]=="M" and e[3]=="DRAGON": evs.append((e[0]/1000,"M",e[2],"ELDER" if e[4]=="ELDER_DRAGON" else "DRAKE"))
                elif e[1]=="M" and e[3]=="BARON_NASHOR": evs.append((e[0]/1000,"M",e[2],"BARON"))
                elif e[1]=="K": evs.append((e[0]/1000,"K",e[2],None))
            gg=np.array(d["g"],float); xx=np.array(d["x"],float); drift=W1-W0
            g={"ev":ev,"n":n,"rid":rid,"i":i,"dec":dec,"lg":v["lg"],"bo":v["bo"],"rad":rad,"rw":int(blue),"win":int(m["px"][0]!=1.),"T":T,"W0":W0,"du":ge[0]/1000,"pa":pa,"drift":drift,"g":gg[:,0]-gg[:,1],"x":xx[:,0]-xx[:,1],"evs":evs,"o":offers(i),"prev":prev,"fee":float(m["fee"] or .05)}
            g["p0"]=prior(g); G.append(g); prev=T
    print(len(G),"games",dict(why)); print("clock left over (s): quantiles",np.quantile([g["drift"] for g in G],[0,.05,.5,.95,1]).round(1)); print("fees",collections.Counter(g["fee"] for g in G))
    for g in G: q=g["p0"] if g["rad"]==0 else 1-g["p0"]; q=np.clip(q if np.isfinite(q) else .5,.03,.97); g["L"]=float(np.log(q/(1-q)))
    ev=sorted({g["ev"] for g in G}); CUT=calendar.timegm((2026,10,1,0,0,0)); fold={e:k%5 for k,e in enumerate(ev)}; rowsM=[]; y=[]; gi=[]
    for k,g in enumerate(G): s=np.arange(60,g["du"],60.); M=state(g,s); rowsM.append(np.c_[M,np.full(len(s),g["L"])]); y+=[g["rw"]]*len(s); gi+=[k]*len(s)
    R=np.concatenate(rowsM); y=np.array(y,float); gi=np.array(gi); FX=feats(R[:,:16],R[:,16]); early=np.array([G[k]["W0"]<CUT for k in gi]); fo=np.array([fold[G[k]["ev"]] for k in gi]); B={"late":fit(FX[early],y[early],l2=5.)}
    for f in range(5): k=early&(fo!=f); B[f]=fit(FX[k],y[k],l2=5.)
    p=np.empty(len(y)); p[~early]=prob(FX[~early],B["late"])
    for f in range(5): k=early&(fo==f); p[k]=prob(FX[k],B[f])
    for nm,k in(("before October (cross-fitted)",early),("October on (fitted on earlier games only)",~early)):
        q=np.where(y==1,p,1-p); fav=np.maximum(p,1-p); w=(p>.5)==(y==1); print(nm,len(set(gi[k])),"games, log loss",round(-np.log(q[k]).mean(),4),"| said / won:",[(f"{lo}-{hi}",int((k&(fav>=lo)&(fav<hi)).sum()),round(fav[k&(fav>=lo)&(fav<hi)].mean(),4),round(w[k&(fav>=lo)&(fav<hi)].mean(),4)) for lo,hi in((.8,.9),(.9,.95),(.95,.98),(.98,.99),(.99,.995),(.995,1.01)) if (k&(fav>=lo)&(fav<hi)).any()])
        for th in(.98,.99):
            fst={}
            for r in np.where(k&(fav>=th))[0]: fst.setdefault(gi[r],r)
            r=np.array(list(fst.values()),int); 
            if len(r): print(f"   first time >= {th}: {len(r)} games = {100*len(r)/len(set(gi[k])):.0f} %, said {fav[r].mean():.4f}, lost {int((~w[r]).sum())}, median minute {np.median(R[r,0]):.0f}, minutes left {np.median([G[gi[x]]['du']/60-R[x,0] for x in r]):.1f}")
    for g in G:
        t=np.arange(g["W0"],g["T"]+STEP,STEP); gs=np.clip(clock(g,t),0,g["du"]); b=B["late"] if g["W0"]>=CUT else B[fold[g["ev"]]]; g["gt"]=t; g["gs"]=gs; g["P_m"]=prob(feats(state(g,gs),np.full(len(t),g["L"])),b)
    pickle.dump(G,open(D+("lol_grid_kills.pkl" if ONLYK else "lol_grid.pkl"),"wb"))
