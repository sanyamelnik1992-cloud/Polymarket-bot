"""config/soccer_model.npz: the goal model (p, h) and the Elo of every team after its last game (ESPN ids, results only)"""
import pickle,sys,numpy as np,time
sys.path.insert(0,"."); import model as Mo
from model import ts,HA,D
G=[]
for y in ("s22","s23","s24","s25","s26"):
    for e in pickle.load(open(D+y+".pkl","rb")):
        if e["done"] and e["st"] in("STATUS_FULL_TIME","STATUS_FINAL_AET","STATUS_FINAL_PEN"):
            try: G.append((ts(e["start"]),e["id"],e["hid"],e["aid"],int(e["hs"] or 0),int(e["as_"] or 0)))
            except ValueError: pass
G=sorted({g[1]:g for g in G}.values()); R={}; n={}
for t,i,h,a,x,y in G:
    d=R.get(h,1500.)-R.get(a,1500.)
    p=1/(1+10**(-(d+HA)/400)); s=.5 if x==y else float(x>y); k=(40 if min(n.get(h,0),n.get(a,0))<15 else 22)*(1 if abs(x-y)<2 else 1.5 if abs(x-y)==2 else (11+abs(x-y))/8)
    R[h]=R.get(h,1500.)+k*(s-p); R[a]=R.get(a,1500.)-k*(s-p); n[h]=n.get(h,0)+1; n[a]=n.get(a,0)+1
last=max(g[0] for g in G); print(len(G),"games, last",time.strftime("%Y-%m-%d %H:%M",time.gmtime(last)),"teams",len(R),"odd ids",[k for k in R if not str(k).isdigit()][:5])
EL=pickle.load(open(D+"elo.pkl","rb")); z=G[-1]; print("check: last game",z, EL[z[1]])
Z=np.load(D+"model.npz"); ids=np.array(sorted(int(k) for k in R)); 
np.savez_compressed(sys.argv[1],p=Z["p"],h=Z["h"],ids=ids.astype(np.int32),elo=np.array([R[str(i)] if str(i) in R else R[i] for i in ids]).round(1).astype(np.float32),n=np.array([n[str(i)] if str(i) in n else n[i] for i in ids]).astype(np.int16),as_of=np.array([int(last)]))
import os; print(os.path.getsize(sys.argv[1]))
g=[g[1] for g in G[-40:]]
