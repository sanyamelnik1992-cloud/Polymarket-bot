"""Polymarket Dota series <-> OpenDota matches (names + time), game number by order; checks the winner of every game.  out: ../dl/map.pkl"""
import pickle, re, time, collections, difflib, unicodedata, numpy as np
D='/tmp/claude-0/s/591621585521/scratchpad/night/esp/dota'; mk=pickle.load(open(D+'.pkl','rb')); L=pickle.load(open('../dl/od_test.pkl','rb'))
def nm(s):
    s=unicodedata.normalize("NFKD",s or "").lower(); s="".join(c for c in s if not unicodedata.combining(c)); s=re.sub(r"\b(team|esports?|e-sports|gaming|club|dota ?2?|gg|the)\b"," ",s); s=re.sub(r"[^\w]+","",s); return s or re.sub(r"\W+","",(s or "").lower())
AL={"lfo":"lookingfororg","skyreavers":"bot","thebot":"bot","thebot$":"bot"}
def sim(a,b):
    a,b=nm(a),nm(b); a,b=AL.get(a,a),AL.get(b,b)
    if not a or not b: return 0.
    if a==b: return 1.
    if len(a)>=4 and len(b)>=4 and (a in b or b in a): return .9
    return difflib.SequenceMatcher(None,a,b).ratio()
G=collections.defaultdict(list)
for i,m in enumerate(mk): G[m["ev"]].append(i)
ST=np.array([r["start_time"] for r in L]); O=np.argsort(ST)
out={}; stat=collections.Counter(); bad=[]; un=[]
for ev,ix in G.items():
    ml=[i for i in ix if mk[i]["ty"]=="moneyline"]; 
    if not ml: stat["no moneyline"]+=1; continue
    m=mk[ml[0]]; X,Y=m["outs"]; t0=m["start"]; end=max(mk[i]["end"] or 0 for i in ix); stat["series"]+=1
    bo=re.search(r"\(BO(\d)\)",m["q"]); bo=int(bo.group(1)) if bo else None
    c=[]
    for k in O[np.searchsorted(ST[O],t0-3*3600):np.searchsorted(ST[O],max(end,t0+3600)+600)]:
        r=L[k]
        rn=max(sim(X,r["rn"]),sim(X,r["an"])); dy=max(sim(Y,r["dn"]),sim(Y,r["bn"])); rx=max(sim(Y,r["rn"]),sim(Y,r["an"])); dx=max(sim(X,r["dn"]),sim(X,r["bn"]))
        a,b=(rn,dy),(rx,dx); s,xr=(min(a)+sum(a)/2,True) if min(a)+sum(a)/2>=min(b)+sum(b)/2 else (min(b)+sum(b)/2,False)
        # both sides must look alike; or one side exact and the other one unknown
        if (xr and min(a)>=.6) or (not xr and min(b)>=.6): c.append((k,xr,s))
    # one opendota series id with the best score
    if not c: stat["no match"]+=1; un.append((ev,m["q"],t0)); continue
    by=collections.defaultdict(list)
    for k,xr,s in c: by[(L[k]["series_id"] or 0) or -int(L[k]["match_id"])].append((k,xr,s))
    # prefer the names; then the nearest start
    best=max(by.values(),key=lambda v:(round(np.mean([x[2] for x in v]),1),-abs(L[v[0][0]]["start_time"]-t0)))
    sc=np.mean([x[2] for x in best])
    out[ev]={"ml":ml[0],"bo":bo,"score":sc,"games":[(L[k]["match_id"],xr) for k,xr,s in sorted(best,key=lambda x:L[x[0]]["start_time"])],"n_cand":len(by)}
    stat["matched"]+=1; stat["matched score>=1.8" if sc>=1.8 else "score 1.2-1.8" if sc>=1.2 else "score<1.2"]+=1
B={r["match_id"]:r for r in L}; ok=no=0; gm={}
for ev,v in out.items():
    ch={}
    for i in G[ev]:
        g=re.search(r"Game (\d) Winner",mk[i]["q"])
        if mk[i]["ty"]=="child_moneyline" and g: ch[int(g.group(1))]=i
    if v["bo"]==1 and not ch: ch={1:v["ml"]}
    v["child"]=ch; X,Y=mk[v["ml"]]["outs"]; v["res"]=[]
    for n,(mid,xr) in enumerate(v["games"],1):
        i=ch.get(n)
        if i is None: continue
        r=B[mid]; x_won=(r["radiant_win"]==xr); px=mk[i]["px"][0] if mk[i]["outs"][0]==X else 1-mk[i]["px"][0]
        good=(px==(1. if x_won else 0.)); v["res"].append(good); ok+=good; no+=not good
print(stat); print("games with a market:",ok+no,"winner agrees",ok,"disagrees",no)
b=[(ev,v["score"],v["res"],v["n_cand"],mk[v["ml"]]["q"][:70],[(B[m]["rn"],B[m]["dn"]) for m,_ in v["games"]][:1]) for ev,v in out.items() if not all(v["res"])]
for x in b[:25]: print(x)
low=[(ev,round(v["score"],2),v["res"],mk[v["ml"]]["q"][:60],[(B[m]["rn"],B[m]["dn"]) for m,_ in v["games"]][:1]) for ev,v in out.items() if v["score"]<1.8]
print("low scores",len(low)); 
for x in low[:25]: print(x)
print("unmatched",len(un)); print(collections.Counter(re.sub(r"^.*\) - ","",q) for _,q,_ in un).most_common(30))
vol=lambda e: sum(mk[i]["vol"] for i in G[e])
good={e:v for e,v in out.items() if v["res"] and all(v["res"])}
print("series kept (every game's winner agrees):",len(good),"games",sum(len(v["res"]) for v in good.values()),"| volume share of all series",round(sum(vol(e) for e in good)/sum(vol(e) for e in G),3))
lgv=collections.Counter()
for e in G:
    if e not in good: lgv[re.sub(r"^.*\) - ","",mk[[i for i in G[e] if mk[i]["ty"]=="moneyline"][0]]["q"])]+=vol(e)
print("volume of the series left out, $M:",[(k,round(x/1e6,1)) for k,x in lgv.most_common(14)])
pickle.dump({"out":out,"good":good,"un":un,"G":dict(G)},open("../dl/map.pkl","wb"))
