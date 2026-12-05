import sys, os, numpy as np, pandas as pd
W='/private/tmp/claude-501/s/439239089489/scratchpad/debate/markets/work'
DUR={'5m':300,'15m':900,'1h':3600,'4h':14400}
def stat(d,val='v30'):
    d=d.dropna(subset=[val])
    if len(d)==0: return (0,0,np.nan,np.nan)
    s=d['size'].sum(); m=(d[val]*d['size']).sum()/s
    g=d.assign(a=d[val]*d['size']).groupby('key').agg(a=('a','sum'),s=('size','sum'))
    se=np.sqrt(((g['a']-m*g['s'])**2).sum())/s
    return (g.shape[0],s,100*m,100*se)
def row(lbl,d):
    n,s,m,se=stat(d,'v30'); n2,s2,m2,se2=stat(d,'out'); e=stat(d,'edge')[2]
    print(f'   {lbl:22s} win {n:4d} sh {s:9.0f}  edge {e:6.2f}  v30 {m:6.2f} ({se:4.2f})  outcome {m2:6.2f} ({se2:5.2f})')
def tables(kind):
    df=pd.read_pickle(f'{W}/tape_{kind}.pkl'); dur=DUR[kind]
    df['tleft']=(df['st']+dur-62)-(df['st']+df['rel']-2)
    nw=df['key'].nunique()
    print(f'\n##### {kind}: windows {nw}, maker rows {len(df)}, shares/window {df["size"].sum()/nw:.0f}, maker $/window {(df["size"]*df["price"]).sum()/nw:.0f}, wallets {df.wallet.nunique()}')
    row('ALL',df)
    print('  by acquired price:')
    for lo,hi in [(0,.1),(.1,.3),(.3,.7),(.7,.9),(.9,1.01)]: row(f'[{lo:.1f},{hi:.2f})',df[(df.price>=lo)&(df.price<hi)])
    c=df[(df.price>=.2)&(df.price<=.8)]
    print('  centre only (price 0.2-0.8), by depth below the best level hit in the tx (c):')
    for lo,hi in [(-1,0.005),(0.005,0.015),(0.015,0.025),(0.025,0.045),(0.045,1)]: row(f'depth [{lo*100:.1f},{hi*100:.1f})',c[(c.depth>=lo)&(c.depth<hi)])
    print('  centre only, by taker order size (shares):')
    for lo,hi in [(0,20),(20,100),(100,500),(500,1e9)]: row(f'tx [{lo},{hi})',c[(c.txsize>=lo)&(c.txsize<hi)])
    print('  centre only, by edge at fill (c):')
    for lo,hi in [(-1,-0.02),(-0.02,0),(0,0.01),(0.01,0.02),(0.02,0.03),(0.03,0.05),(0.05,1)]: row(f'edge [{lo*100:.0f},{hi*100:.0f})',c[(c.edge>=lo)&(c.edge<hi)])
    print('  centre only, by time left to the closing TWAP (s):')
    for lo,hi in [(0,30),(30,60),(60,120),(120,240),(240,500),(500,1000),(1000,2000),(2000,4000),(4000,8000),(8000,16000)]:
        g=c[(c.tleft>=lo)&(c.tleft<hi)]
        if len(g)>50: 
            secs=nw*(min(hi,dur)-lo) if lo<dur else 0
            row(f'T [{lo},{hi})',g); 
    return df
if __name__=='__main__':
    for k in sys.argv[1:]: tables(k)
