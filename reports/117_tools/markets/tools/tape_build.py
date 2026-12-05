"""maker fills of the public tape -> DataFrame (one row per maker row), per product. Fair value = bot model on Binance 1 s (tape_lib.Fair)."""
import os, sys, json, gzip, glob, math
os.environ['R110_WORK']='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
sys.path.insert(0,'/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/tools')
import numpy as np, pandas as pd
from tape_lib import Fair, txs, maker_view
BN='/Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/bn1s.npz'
T5='/Users/maksym/Projects/Polymarket-strategy/research-2026-12-03/work/tape'
T2='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work/tape'
DUR={'5m':300,'15m':900,'1h':3600,'4h':14400}
fair=Fair(BN)
LAG=2.0
def build(kind):
    files=sorted(glob.glob(f'{T5}/btc_5m_*.json.gz')) if kind=='5m' else sorted(glob.glob(f'{T2}/btc_{kind}_*.json.gz'))
    dur=DUR[kind]; out=[]; nwin=0; vol=[]
    for fn in files:
        try: d=json.load(gzip.open(fn,'rt'))
        except Exception: continue
        st=d['start']; win=d['win']; nwin+=1
        K=fair.K(st)
        if K is None: continue
        wvol=0.0
        for ts,tk,mk in txs(d):
            tot=sum(m[4] for m in mk)
            best=None
            for j,m in enumerate(mk):
                acq,q=maker_view(m)
                if best is None: best=q
                tf=ts-LAG
                pu=fair.up(st,tf,dur=dur,K=K); pu30=fair.up(st,tf+30,dur=dur,K=K)
                if pu is None: fa=np.nan
                else: fa=pu if acq=='U' else 1-pu
                fa30=np.nan if pu30 is None else (pu30 if acq=='U' else 1-pu30)
                out.append((kind,st,m[1],ts-st,acq,q,m[4],best-q,tot,j,fa,fa30,1.0 if acq==win else 0.0,m[2]))
                wvol+=m[4]*q
        vol.append(wvol)
    cols=['kind','st','wallet','rel','acq','price','size','depth','txsize','rank','fair','fair30','win','mside']
    df=pd.DataFrame(out,columns=cols)
    df['edge']=df['fair']-df['price']; df['v30']=df['fair30']-df['price']; df['out']=df['win']-df['price']
    df['key']=df['kind']+'-'+df['st'].astype(str)
    return df, nwin, vol
if __name__=='__main__':
    for kind in sys.argv[1:]:
        df,n,vol=build(kind)
        df.to_pickle(f'{os.environ["R110_WORK"]}/tape_{kind}.pkl')
        print(kind,'windows',n,'maker rows',len(df),'shares/window',round(df['size'].sum()/max(n,1)),'maker $ vol/window',round(np.mean(vol)) if vol else 0,flush=True)
