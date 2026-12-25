"""offers near the end of soccer games with the model's chance.  build.py EV.pkl MATCH.pkl SUM.pkl ES.pkl TRDIR OUT.pkl"""
import sys,pickle,os,re,datetime,numpy as np,functools
from multiprocessing import Pool
sys.path.insert(0,".")
import model as Mo
D=Mo.D; ts=Mo.ts
Z=np.load(D+"model.npz"); P,H=Z["p"],Z["h"]
@functools.lru_cache(300000)
def F(t0,lead,d,rd): return Mo.ahead(P,H,t0,lead,d,rd)
I,J=np.meshgrid(np.arange(7),np.arange(7),indexing="ij")
GOAL=lambda ty: ty.startswith("goal") or ty in("own-goal","penalty---scored")
def side_chance(mk,f,h,a):
    """chance of outcome 0 of a market given the distribution f of further goals and the score h:a (the exchange's home side first); None = not a market of the full 90 minutes"""
    ty,line,hm,name=mk; x,y=h+I,a+J
    if ty=="W": k=(x>y) if hm==1 else (x<y) if hm==-1 else (x==y)
    elif ty=="T": k=(x+y)>line
    elif ty=="S": k=((x-y) if hm==1 else (y-x))+line>0
    elif ty=="TT": k=(x if hm==1 else y)>line
    elif ty=="B": k=(x>0)&(y>0)
    return float(f[k].sum())
def markets(e,home,away):
    """[(type, line, home = 1 / away = -1 / 0, question)] by index"""
    n=lambda s: re.sub(r"\W+"," ",(s or "").lower()).strip()
    H_={n(x) for x in home[:2] if x}; A_={n(x) for x in away[:2] if x}
    who=lambda s: 1 if any(n(s)==x for x in H_) else -1 if any(n(s)==x for x in A_) else 1 if any(n(s).startswith(x) for x in H_) else -1 if any(n(s).startswith(x) for x in A_) else 0
    r=[]
    for m in e["mk"]:
        _,q,ty,line,gt,oc,pr,cl,vol,ft=m; z=None
        if ty=="moneyline":
            if (gt or "").startswith("Draw"): z=("W",0,0,q)
            elif who(gt): z=("W",0,who(gt),q)
        elif ty=="totals" and oc==["Over","Under"]: z=("T",float(line),0,q)
        elif ty=="spreads" and len(oc)==2 and who(oc[0]): z=("S",float(line),who(oc[0]),q)
        elif ty=="soccer_team_totals" and oc==["Over","Under"]:
            t=re.sub(r"^.*?: ","",q); w=who(re.sub(r" O/U.*$","",t)); 
            if w: z=("TT",float(line),w,q)
        elif ty=="both_teams_to_score": z=("B",0,0,q)
        r.append(z)
    return r
def game(x):
    base,evs,(eid,flip,_),keys,es,elo=x
    main=evs[0]; T=sorted(main["teams"],key=lambda t:t[3]!="home"); home,away=T[0],T[1]
    r,_=keys
    hid=es["aid"] if flip else es["hid"]; aid=es["hid"] if flip else es["aid"]
    st=next((k[4] for k in r if k[0]=="start-2nd-half" and k[4]),None)
    if st is None:
        z=[k[4]-(k[1]-2700) for k in r if k[4] and k[3]==2 and k[1] and 2700<k[1]<5400 and "'" in (k[2] or "") and "+" not in k[2]]
        if len(z)<2: return base,"no clock"
        st=float(np.median(z))
        if np.percentile(np.abs(np.array(z)-st),75)>90: return base,"clock jumps"
    k0=ts(main["start"])
    if not 45*60+300<st-k0<45*60+3600: return base,"odd start"
    end=next((k[4] for k in r if k[0]=="end-regular-time" and k[4]),None)
    fin=ts(main["fin"]) if main["fin"] else None
    en=end if end else (fin if fin and st+45*60<fin<st+75*60 else None)
    G=sorted((k[4],1 if k[5]==hid else -1) for k in r if k[6] and not k[7] and k[4] and (k[3] or 1)<=2)
    RC=sorted((k[4],1 if k[5]==hid else -1) for k in r if k[0]=="red-card" and k[4])
    fh=sum(1 for _,s in G if s==1); fa=len(G)-fh
    if es["st"]=="STATUS_FULL_TIME":
        z=(int(es["hs"]),int(es["as_"])); z=z[::-1] if flip else z
        if z!=(fh,fa): return base,"goals differ"
    d=(-(elo[0]) if flip else elo[0]); hadv=60 if not flip else -60; d=round((d+hadv)/400/.1)*.1
    out=[]
    for e in evs:
        p=os.path.join(TR,e["slug"]+".npy")
        if not os.path.exists(p): continue
        a=np.load(p)
        if not len(a): continue
        a=a[np.argsort(a[:,0],kind="stable")]; mk=markets(e,home,away)
        for i,z in enumerate(mk):
            if z is None: continue
            m=e["mk"][i]
            if sorted(m[6])!=["0","1"]: continue
            q=a[(a[:,1]==i)]; 
            if not len(q): continue
            won0=m[6][0]=="1"
            # does the result agree with the score?
            f0=np.zeros((7,7)); f0[0,0]=1
            if (side_chance(z,f0,fh,fa)>.5)!=won0: out.append(("BAD",z,m[1])); continue
            buy=q[:,3]==1; side=np.where(buy,q[:,2],1-q[:,2]).astype(int); px=np.where(buy,q[:,4],1-q[:,4])
            ok=(px>=.80)&(px<.9985)&(q[:,0]>st+60)
            for t,s,p_,n_,w_ in zip(q[ok,0],side[ok],px[ok],q[ok,5],q[ok,6]):
                row=[]
                for lag in LAGS:
                    u=t-lag
                    if en and u>en+5: row.append((np.nan,)*4); continue
                    hh=sum(1 for g,s_ in G if g<=u and s_==1); aa=sum(1 for g,s_ in G if g<=u and s_==-1); rd=sum(-s_ for g,s_ in RC if g<=u)
                    t2=(u-st)/60
                    if t2<0: t2=0.
                    if t2>=61: row.append((np.nan,)*4); continue
                    f=F(round(t2*2)/2,int(np.clip(hh-aa,-4,4)),round(d,1),int(np.clip(rd,-1,1)))
                    c=side_chance(z,f,hh,aa); c=c if s==0 else 1-c
                    last=max([g for g,_ in G if g<=u],default=0); row.append((c,t2,hh-aa,(u-last)/60 if last else 999.))
                out.append((base,e["kind"] or "main",i,z[0],z[1],z[2],s,t,p_,n_,int(w_),int(won0==(s==0)),e["mk"][i][8],main["vol"],en is not None,end is not None)+tuple(row))
    return base,out
LAGS=(60,10,120)
if __name__=="__main__":
    evf,mf,sf,esf,TR,out=sys.argv[1:7]
    EV=pickle.load(open(evf,"rb")); M=pickle.load(open(mf,"rb")); K=pickle.load(open(sf,"rb")); ES={e["id"]:e for e in pickle.load(open(esf,"rb"))}; EL=pickle.load(open(D+"elo.pkl","rb"))
    g={}
    for e in EV:
        if e["base"] in M and e["kind"] in("","more-markets"): g.setdefault(e["base"],[]).append(e)
    X=[]; 
    for b,es in g.items():
        es.sort(key=lambda e:e["kind"]!=""); i=M[b][0]
        if es[0]["kind"]!="" or i not in K or i not in ES or i not in EL or EL[i][1]<4: continue
        if any(os.path.exists(os.path.join(TR,e["slug"]+".npy")) for e in es): X.append((b,es,M[b],K[i],ES[i],EL[i]))
    from collections import Counter
    c=Counter(); R=[]
    with Pool(4) as p:
        for b,o in p.imap_unordered(game,X,chunksize=20):
            if isinstance(o,str): c[o]+=1
            else: c["ok"]+=1; c["bad market"]+=sum(1 for r in o if r[0]=="BAD"); R+=[r for r in o if r[0]!="BAD"]; 
    print("games",len(X),c,"offers",len(R)); pickle.dump(R,open(out,"wb"),protocol=5)
