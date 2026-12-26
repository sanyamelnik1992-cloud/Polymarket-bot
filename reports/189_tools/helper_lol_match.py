"""Polymarket LoL series <-> wiki games (names + time). out ../dl/lol_map.pkl"""
import pickle, re, time, calendar, collections, difflib, unicodedata, numpy as np
F='/tmp/claude-0/s/591621585521/scratchpad/night/esp/lol'; mk=pickle.load(open(F+'.pkl','rb')); L=pickle.load(open("../dl/lp_games.pkl","rb")); a=np.load(F+'.npz')['a']; usd=np.bincount(a[:,0].astype(int),a[:,2]*a[:,3],minlength=len(mk))
def nm(s):
    s=unicodedata.normalize("NFKD",s or "").lower(); s="".join(c for c in s if not unicodedata.combining(c)); s0=s; s=re.sub(r"\([^)]*\)"," ",s); s=re.sub(r"\b(team|esports?|e-sports|gaming|club|the|academy team)\b"," ",s); s=re.sub(r"[^\w]+","",s); return s or re.sub(r"\W+","",s0)
AL={"gen.g":"geng","t1":"t1","dplus":"dpluskia","dk":"dpluskia","hle":"hanwhalife","ktrolster":"kt","btw":"bitwin"}
def sim(a,b):
    a,b=nm(a),nm(b); a,b=AL.get(a,a),AL.get(b,b)
    if not a or not b: return 0.
    if a==b: return 1.
    if len(a)>=4 and len(b)>=4 and (a in b or b in a): return .9
    return difflib.SequenceMatcher(None,a,b).ratio()
by=collections.defaultdict(list)
for x in L:
    x["t"]=calendar.timegm(time.strptime(x["DateTime UTC"],"%Y-%m-%d %H:%M:%S")); by[x["MatchId"]].append(x)
M=[]
for k,v in by.items(): v.sort(key=lambda x:(int(x.get("N GameInMatch") or 0),x["t"])); M.append((min(x["t"] for x in v),v))
M.sort(key=lambda x:x[0]); MT=np.array([x[0] for x in M])
G=collections.defaultdict(list)
for i,m in enumerate(mk): G[m["ev"]].append(i)
out={}; st=collections.Counter(); left=collections.Counter()
for ev,ix in G.items():
    ml=[i for i in ix if mk[i]["ty"]=="moneyline"]
    if not ml: st["no moneyline"]+=1; continue
    m=mk[ml[0]]; X,Y=m["outs"]; t0=m["start"]; st["series"]+=1; best=None
    for q in range(np.searchsorted(MT,t0-4*3600),np.searchsorted(MT,t0+8*3600)):
        v=M[q][1]; A,B=v[0]["Team1"],v[0]["Team2"]; s1=(sim(X,A),sim(Y,B)); s2=(sim(X,B),sim(Y,A)); s=max(s1,s2,key=lambda z:min(z)+sum(z)/2)
        if min(s)<.55: continue
        sc=min(s)+sum(s)/2-abs(M[q][0]-t0)/86400
        if best is None or sc>best[0]: best=(sc,q)
    bo=re.search(r"\(BO(\d)\)",m["q"]); bo=int(bo.group(1)) if bo else None; lg=re.sub(r"^.*\) - ","",m["q"])
    if best is None: st["no match"]+=1; left[re.sub(r" (Group|Playoffs|Regular|Round|Play-In|Swiss|Knockout|Week|Season).*","",lg)]+=sum(usd[i] for i in ix); continue
    v=M[best[1]][1]; ch={}
    for i in ix:
        g=re.search(r"Game (\d) Winner",mk[i]["q"])
        if mk[i]["ty"]=="child_moneyline" and g: ch[int(g.group(1))]=i
    if bo==1 and not ch: ch={1:ml[0]}
    gm=[]; ok=[]
    for x in v:
        n=int(x.get("N GameInMatch") or 0); xf=sim(X,x["Team1"])>=sim(X,x["Team2"]) if sim(X,x["Team1"])!=sim(X,x["Team2"]) else sim(Y,x["Team2"])>=sim(Y,x["Team1"]); xw=(x["Winner"]=="1")==xf; gm.append((n,x.get("RiotPlatformGameId"),xf,xw,x["t"],x.get("Gamelength Number"),x["GameId"]))
        i=ch.get(n)
        if i is not None and mk[i]["px"][0] in(0.,1.): ok.append(((mk[i]["px"][0]==1.)==(mk[i]["outs"][0]==X))==xw)
    st["matched"]+=1; good=bool(ok) and all(ok); st["every winner agrees" if good else "a winner disagrees" if ok else "no game market"]+=1; st["games ok"]+=sum(ok); st["games wrong"]+=len(ok)-sum(ok)
    if good or not ok: out[ev]={"ml":ml[0],"bo":bo,"child":ch,"games":gm,"lg":lg,"usd":sum(usd[i] for i in ix),"good":good}
print(dict(st)); print("volume share kept",round(sum(v["usd"] for v in out.values() if v["good"])/usd.sum(),3)); print("left out, $M",[(k,round(x/1e6,1)) for k,x in left.most_common(12)])
W=[(usd[v["child"][n]],rid) for v in out.values() if v["good"] for n,rid,*_ in v["games"] if n in v["child"] and rid]; print("games with a market and a timeline id:",len(W),"| volume",round(sum(x for x,_ in W)/1e6),"M$; with > $20k:",sum(x>2e4 for x,_ in W))
pickle.dump(out,open("../dl/lol_map.pkl","wb"))
