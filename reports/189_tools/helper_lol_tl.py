"""timelines of the matched LoL games (wiki API, 3 pages a request, pause between requests), reduced to state per minute + events. resumable. python lol_tl.py MIN_USD MAXREQ"""
from lp import C
import json, time, sys, os, pickle, numpy as np
MINU=float(sys.argv[1]); MX=int(sys.argv[2]); F="../dl/lol_tl.jsonl"; mp=pickle.load(open("../dl/lol_map.pkl","rb")); a=np.load('/tmp/claude-0/s/591621585521/scratchpad/night/esp/lol.npz')['a']; usd=np.bincount(a[:,0].astype(int),a[:,2]*a[:,3])
val=lambda i: float(usd[i]) if i<len(usd) else 0.
W=sorted(((val(v["child"][n]) if n in v["child"] else val(v["ml"]),rid) for v in mp.values() if v["good"] for n,rid,*_ in v["games"] if rid and (n in v["child"] or (v["bo"] and v["bo"]>1 and n==v["bo"]))),reverse=True)          # the deciding game trades in the series market; have=set()
if os.path.exists(F): have={json.loads(l)["rid"] for l in open(F)}
todo=[r for u,r in W if u>=MINU and r not in have]; print(len(todo),"to do",flush=True); n=0; t0=time.time(); fail={}; miss=[]
def red(rid,c):
    fr=c["frames"]; g=[];x=[];cs=[];ev=[]
    team=lambda p: 0 if 1<=int(p)<=5 else 1
    for f in fr:
        P=f["participantFrames"]; g.append([sum(P[str(k)]["totalGold"] for k in range(1,6)),sum(P[str(k)]["totalGold"] for k in range(6,11))]); x.append([sum(P[str(k)]["xp"] for k in range(1,6)),sum(P[str(k)]["xp"] for k in range(6,11))]); cs.append(f["timestamp"])
        for e in f["events"]:
            t=e["type"]
            if t=="CHAMPION_KILL": ev.append((e["timestamp"],"K",1-team(e["victimId"]) if e.get("victimId") else team(e["killerId"])))
            elif t=="BUILDING_KILL": ev.append((e["timestamp"],"B",0 if e["teamId"]==100 else 1,e.get("buildingType"),e.get("towerType"),e.get("laneType")))
            elif t=="ELITE_MONSTER_KILL": ev.append((e["timestamp"],"M",0 if e.get("killerTeamId")==100 else 1,e.get("monsterType"),e.get("monsterSubType")))
            elif t=="DRAGON_SOUL_GIVEN": ev.append((e["timestamp"],"S",0 if e.get("teamId")==100 else 1,e.get("name")))
            elif t in("PAUSE_START","PAUSE_END","GAME_END"): ev.append((e["timestamp"],t,e.get("realTimestamp"),e.get("winningTeam")))
    return {"rid":rid,"ts":cs,"g":g,"x":x,"ev":ev}
Q=[todo[i:i+3] for i in range(0,len(todo),3)]
while Q and n<MX:
    b=Q.pop(0); t=time.time()
    try: r=C.get("https://lol.fandom.com/api.php",params={"action":"query","prop":"revisions","rvprop":"content","rvslots":"main","format":"json","formatversion":"2","maxlag":"5","titles":"|".join(f"V5 data:{i.replace('_',' ')}/Timeline" for i in b)}); n+=1; d=r.json()
    except Exception as e: print(repr(e)[:90],flush=True); time.sleep(20); Q.append(b); continue
    if "error" in d: print(str(d["error"])[:120],flush=True); time.sleep(60); Q.append(b); continue
    got=set()
    with open(F,"a") as f:
        for p in d["query"]["pages"]:
            rid=p["title"].split(":")[1].split("/")[0].replace(" ","_")
            if p.get("missing"): got.add(rid); miss.append(rid); continue
            if "revisions" not in p: continue
            try: f.write(json.dumps(red(rid,json.loads(p["revisions"][0]["slots"]["main"]["content"])),separators=(",",":"))+"\n"); got.add(rid)
            except Exception as e: print(rid,repr(e)[:90],flush=True); got.add(rid)
    rest=[i for i in b if i not in got and fail.setdefault(i,0)<3]
    for i in rest: fail[i]+=1; Q.append([i])
    if n%40==0: print(n,"requests",len(have)+3*n,"~games",round(time.time()-t0),"s; missing",len(miss),"left",len(Q),flush=True)
    time.sleep(max(1.,1.8-(time.time()-t)))
print("done",n,round(time.time()-t0),"s missing",len(miss),flush=True)
