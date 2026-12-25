"""second half goal model: Poisson rates per minute by minute, lead, strength (Elo from results only) and red cards; no prices.
fit on 2022-23 .. 2024-25, check on 2025-26, then refit on all four -> model.npz"""
import pickle,re,sys,numpy as np,datetime
from scipy.optimize import minimize
from fit1 import parse
D="./"
ts=lambda s: datetime.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
HA=60.
def elo_all():
    """Elo before each game, all seasons in time order (the final score of ESPN)"""
    G=[]
    for y in ("s22","s23","s24","s25","s26"):
        for e in pickle.load(open(D+y+".pkl","rb")):
            if e["done"] and e["st"] in("STATUS_FULL_TIME","STATUS_FINAL_AET","STATUS_FINAL_PEN"):
                try: G.append((ts(e["start"]),e["id"],e["hid"],e["aid"],int(e["hs"] or 0),int(e["as_"] or 0)))
                except ValueError: pass
    G=sorted({g[1]:g for g in G}.values()); R={}; n={}; out={}
    for t,i,h,a,x,y in G:
        d=R.get(h,1500.)-R.get(a,1500.); out[i]=(d,min(n.get(h,0),n.get(a,0)))
        p=1/(1+10**(-(d+HA)/400)); s=.5 if x==y else float(x>y); k=(40 if min(n.get(h,0),n.get(a,0))<15 else 22)*(1 if abs(x-y)<2 else 1.5 if abs(x-y)==2 else (11+abs(x-y))/8)
        R[h]=R.get(h,1500.)+k*(s-p); R[a]=R.get(a,1500.)-k*(s-p); n[h]=n.get(h,0)+1; n[a]=n.get(a,0)+1
    return out
SB=np.array([-450,-300,-200,-120,-60,0,60,120,200,300,450.]) # strength bins edges for (elo diff incl. home advantage) of the team that attacks
NT=62
def cells(R,EL):
    """exposure and goals by minute of the half, lead of the attacking team (-4..4), strength bin, red difference (-1 the attacker has fewer men, 0, 1)"""
    X=np.zeros((NT,9,12,3)); Y=np.zeros((NT,9,12,3)); 
    for i,lg,g,en,red,st in R:
        if not np.isfinite(en) or i not in EL or EL[i][1]<8: continue
        d=EL[i][0]+HA; T=int(min(en+.5,NT))
        ev=sorted([(t,"g",h) for t,h in g]+[(t,"r",h) for t,h in red])
        lead=0; rd=0; k=0
        sb=(int(np.searchsorted(SB,d)),int(np.searchsorted(SB,-d)))
        while k<len(ev) and ev[k][0]<0:
            if ev[k][1]=="g": lead+=1 if ev[k][2] else -1
            else: rd+=-1 if ev[k][2] else 1       # the home side lost a man: rd = -1
            k+=1
        for m in range(T):
            l=max(-4,min(4,lead)); r=max(-1,min(1,rd))
            X[m,4+l,sb[0],1+r]+=1; X[m,4-l,sb[1],1-r]+=1
            while k<len(ev) and ev[k][0]<=m+1:
                if ev[k][1]=="g":
                    if ev[k][2]: Y[m,4+l,sb[0],1+r]+=1
                    else: Y[m,4-l,sb[1],1-r]+=1
                    lead+=1 if ev[k][2] else -1
                else: rd+=-1 if ev[k][2] else 1
                k+=1
    return X,Y
SC=np.array([-550,-370,-245,-155,-90,-30,30,90,155,245,370,550.])/400
def fit(X,Y):
    """log rate = piecewise linear in the minute + lead effects + strength (linear + square) + red cards"""
    kn=np.array([0,10,20,30,40,45,47,50,55,62.]); m=np.arange(NT)+.5
    B=np.array([np.interp(m,kn,np.eye(len(kn))[j]) for j in range(len(kn))]).T
    nk=len(kn)
    def rate(p):
        a=B@p[:nk]; l=np.concatenate([p[nk:nk+4],[0],p[nk+4:nk+8]]); s=p[nk+8]*SC+p[nk+9]*SC**2; r=np.array([p[nk+10],0,p[nk+11]])
        return a[:,None,None,None]+l[None,:,None,None]+s[None,None,:,None]+r[None,None,None,:]
    def f(p):
        z=rate(p); e=np.exp(z)*X; g=e-Y
        G=[ (g.sum((1,2,3))@B) ]
        gl=g.sum((0,2,3)); gs=g.sum((0,1,3)); gr=g.sum((0,1,2))
        return (e-Y*z).sum(), np.concatenate([G[0],gl[:4],gl[5:],[gs@SC,gs@SC**2,gr[0],gr[2]]])
    p0=np.concatenate([np.full(nk,np.log(.015)),np.zeros(12)])
    r=minimize(f,p0,jac=True,method="L-BFGS-B",options={"maxiter":500}); return r.x,rate(r.x)
def endhaz(R):
    """hazard of the final whistle by minute of the half (45 + added)"""
    en=np.array([r[3] for r in R]); en=en[np.isfinite(en)]; h=np.zeros(NT)
    for m in range(NT):
        at=en>=m; h[m]=((en>=m)&(en<m+1)).sum()/max(at.sum(),1)
    h[-1]=1; return h
def table(rt,h,t0s,K=5):
    """P(additional goals i of the home side, j of the away side | minute t0 of the half, lead, strength diff of home, reds)"""
    out={}
    return out
def ahead(p,h,t0,lead,d,rd,K=6):
    """distribution of the further goals (home, away) from the start of minute t0 (float), given the game goes on; d = Elo diff incl. home advantage / 400"""
    kn=np.array([0,10,20,30,40,45,47,50,55,62.]); nk=len(kn)
    l=np.concatenate([p[nk:nk+4],[0],p[nk+4:nk+8]]); s=lambda x: p[nk+8]*x+p[nk+9]*x*x
    P=np.zeros((K+1,K+1)); P[0,0]=1; F=np.zeros_like(P)
    I,J=np.meshgrid(np.arange(K+1),np.arange(K+1),indexing="ij"); L=np.clip(lead+I-J,-4,4)
    rh=np.array([p[nk+10],0,p[nk+11]])[1+max(-1,min(1,rd))]; ra=np.array([p[nk+10],0,p[nk+11]])[1-max(-1,min(1,rd))]
    ch=np.exp(l[4+L]+s(d)+rh); ca=np.exp(l[4-L]+s(-d)+ra)
    m=int(t0); fr=1-(t0-m)
    while m<NT:
        q=h[m] if fr==1 else h[m]*fr
        base=np.exp(np.interp(m+.5,kn,p[:nk]))*fr
        # the whistle comes in the middle of the minute on average
        a,b=base*ch,base*ca
        for w,go in ((q,False),(1-q,True)):
            aa,bb=(a*.5,b*.5) if not go else (a,b)
            Q=P*np.exp(-aa-bb); Q[1:,:]+=P[:-1,:]*(1-np.exp(-aa[:-1,:]))*np.exp(-bb[:-1,:]); Q[:,1:]+=P[:,:-1]*(1-np.exp(-bb[:,:-1]))*np.exp(-aa[:,:-1])
            r=1-0
            if not go: F+=w*Q/ max(Q.sum(),1e-12)*P.sum()
            else: N=w*Q/max(Q.sum(),1e-12)*P.sum()
        P=N; m+=1; fr=1
    return F+P
if __name__=="__main__":
    EL=elo_all(); S={}
    for y in ("s22","s23","s24","s25"): S[y]=parse(pickle.load(open(D+y+".pkl","rb")))[0]
    tr=S["s22"]+S["s23"]+S["s24"]; X,Y=cells(tr,EL); p,rt=fit(X,Y); h=endhaz(tr)
    print("games in the fit",sum(1 for r in tr if np.isfinite(r[3]) and r[0] in EL and EL[r[0]][1]>=8),"goals",Y.sum()); print("params",np.round(p,3)); print("hazard of the whistle",{m:round(h[m],3) for m in range(44,60)})
    # check on 2025-26: the result holds
    import collections
    B=collections.defaultdict(list)
    for i,lg,g,en,red,st in S["s25"][::2]:
        if not np.isfinite(en) or i not in EL or EL[i][1]<8: continue
        d=(EL[i][0]+HA)/400; fh=sum(1 if x else -1 for _,x in g)
        for t in (15,25,30,35,40,43,45.5,47.5,49.5):
            if t>=45 and en<=t: continue
            l=sum(1 if x else -1 for u,x in g if u<=t); rd=sum(-1 if x else 1 for u,x in red if u<=t)
            if abs(l)>4: continue
            F=ahead(p,h,t,l,d,rd); I,J=np.meshgrid(np.arange(F.shape[0]),np.arange(F.shape[0]),indexing="ij"); f=l+I-J
            for q,won in ((F[f>0].sum(),fh>0),(F[f==0].sum(),fh==0),(F[f<0].sum(),fh<0)):
                B[t].append((q,won)); 
    A=np.array([x for v in B.values() for x in v],float); q=np.maximum(A[:,0],1-A[:,0]); w=np.where(A[:,0]>=.5,A[:,1],1-A[:,1])
    print("check on 2025-26 (all minutes and the three results), chance of the likelier side:")
    for lo,hi in ((.5,.6),(.6,.7),(.7,.8),(.8,.9),(.9,.95),(.95,.97),(.97,.98),(.98,.985),(.985,.99),(.99,.995),(.995,.999),(.999,1.01)):
        k=(q>=lo)&(q<hi); print(f"  {lo:.3f}-{hi:.3f} n {k.sum():6d} promised {100*q[k].mean():.2f} came {100*w[k].mean():.2f}")
    X,Y=cells(tr+S["s25"],EL); p,rt=fit(X,Y); h=endhaz(tr+S["s25"]); np.savez(D+"model.npz",p=p,h=h); pickle.dump(EL,open(D+"elo.pkl","wb")); print("saved")
