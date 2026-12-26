"""one record per matched game: wall clock <-> game clock, state per minute, buildings by second, offers taken on Polymarket. out ../dl/games.pkl   python games.py [C]"""
import json, pickle, sys, numpy as np, collections
C=float(sys.argv[1]) if __name__=="__main__" and len(sys.argv)>1 else 262.; D="../dl/"; F='/tmp/claude-0/s/591621585521/scratchpad/night/esp/dota'
mk=pickle.load(open(F+'.pkl','rb')); a=np.load(F+'.npz')['a']; a=a[np.lexsort((a[:,1],a[:,0]))]; j=a[:,0].astype(int); lo=np.searchsorted(j,np.arange(len(mk))); hi=np.searchsorted(j,np.arange(len(mk)),side="right")
good=pickle.load(open(D+"map.pkl","rb"))["good"]; seq=pickle.load(open(D+"seq.pkl","rb")); O={int(r["match_id"]):r for r in pickle.load(open(D+"od_test.pkl","rb"))}; det={}
for l in open(D+"det.jsonl"): x=json.loads(l); det[int(x["match_id"])]=x
def offers(i):
    """(time, side offered, price asked, shares, 1 = a taker bought it / 0 = a taker sold the other side into the bid)"""
    x=a[lo[i]:hi[i]]; b=x[:,5]==1; return np.c_[x[:,1],np.where(b,x[:,4],1-x[:,4]),np.where(b,x[:,2],1-x[:,2]),x[:,3],b]
if __name__!="__main__": good_iter=[]
else: good_iter=list(good.items())
G=[]; why=collections.Counter()
for ev,v in good_iter:
    T_prev=None
    for n,(mid,xr) in enumerate(v["games"],1):
        mid=int(mid); s,d,r=seq.get(mid),det.get(mid),O[mid]
        if s is None or not s["med"] or s["n"]<40: why["no clock"]+=1; T_prev=None; continue
        T=float(s["med"])+C
        if d is None: why["no pauses yet"]+=1; T_prev=T; continue
        i=v["child"].get(n); dec=False
        if i is None and v["bo"]>1 and n==v["bo"]: i=v["ml"]; dec=True          # the deciding game has no market of its own: the series winner IS its winner
        if i is None: why["no market"]+=1; T_prev=T; continue
        du=r["duration"]; pa=sorted((q["time"],q["duration"]) for q in d["pauses"] or [])
        after=lambda g: sum(q for t,q in pa if t>=g)
        W0=T-du-after(0)                                           # wall clock of 0:00
        o=offers(i)
        g0=np.array(r["radiant_gold_adv"] or [],float); x0=np.array(r["radiant_xp_adv"] or [],float)
        if len(g0)<10: why["no gold"]+=1; T_prev=T; continue
        X=mk[v["ml"]]["outs"][0]; same=mk[i]["outs"][0]==X; rad=0 if xr==same else 1              # index of the outcome that is the radiant team
        b=[]
        ros=[]
        for q in r["objectives"] or []:
            k=q.get("key") or ""
            if q["type"]=="building_kill" and isinstance(k,str) and "guys" in k:
                sd=0 if "goodguys" in k else 1; kind=5 if "rax" in k else int(k.split("tower")[1][0]) if "tower" in k else 0
                if kind: b.append((q["time"],sd,kind))
            elif q["type"]=="CHAT_MESSAGE_ROSHAN_KILL": ros.append((q["time"],q.get("team")))
        kl=sorted((t,0 if p["slot"]<128 else 1) for p in d["players"] for t,_ in p["kills"] if t is not None)
        G.append({"ev":ev,"n":n,"mid":mid,"i":i,"lg":r["league"],"lid":r["leagueid"],"bo":v["bo"],"dec":dec,"rad":rad,"rw":int(r["radiant_win"]),"win":int(mk[i]["px"][0]!=1.) ,"T":T,"W0":W0,"du":du,"pa":pa,"g":g0,"x":x0,"b":b,"ros":ros,"kl":kl,"o":o,"prev":T_prev,"start":mk[i]["start"],"fee":float(mk[i]["fee"] or .05),"close":mk[i]["end"],"seq_iqr":s["q3"]-s["q1"],"st":r["start_time"],"kills":(r["radiant_score"],r["dire_score"])})
        assert (mk[i]["px"][rad]==1.)==bool(r["radiant_win"]),(ev,n)
        T_prev=T
if __name__=="__main__": print(len(G),"games;",dict(why)); pickle.dump(G,open(D+"games.pkl","wb"))
if __name__=="__main__": z=np.array([g["W0"]-g["st"] for g in G]); print("0:00 minus start_time (draft + pre-game + early pauses): quantiles",np.quantile(z,[0,.02,.1,.25,.5,.75,.9,.98,1]).round())
