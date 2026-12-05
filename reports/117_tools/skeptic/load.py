"""Skeptic loader: all units -> pandas (fills with mo5/mo30/sig, window sets, fv series). Cached in pickle."""
import json, glob, bisect, os, pickle, collections
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5'
OUT=json.load(open(f'{D}/outcomes.json'))
UNITS=['live','v2','v2h','v3h','v7','v7e','v7f']
CACHE='/private/tmp/claude-501/s/439239089489/scratchpad/debate/skeptic/cache.pkl'

def load_unit(name):
    fills=[]; settles={}; sig=[]; quoted=collections.defaultdict(float); fv=collections.defaultdict(list); pend=[]
    nq=0
    for fn in sorted(glob.glob(f'{D}/j/maker-{name}/*/events.jsonl')):
        pend=[]
        for line in open(fn):
            if ('"mm_fill"' not in line and '"mm_markout"' not in line and '"settle"' not in line and '"type":"status"' not in line
                and '"type":"fv"' not in line and '"mm_quote"' not in line): continue
            try: r=json.loads(line)
            except Exception: continue
            t=r.get('type')
            if t=='status':
                s=r.get('sigma_bp')
                if s and s.get('btc'): sig.append((r['t'],s['btc']))
            elif t=='mm_fill':
                f=dict(key=r['key'],side=r['side'],price=r['price'],size=r['size'],p=r.get('p'),edge=r.get('edge'),rel=r.get('rel'),
                       bn2=r.get('bn2'),t=r['t'],lag=r.get('lag_ms'),up=r.get('up'),dn=r.get('dn'))
                fills.append(f); pend.append(f)
            elif t=='mm_markout':
                for f in reversed(pend):
                    if (f['key']==r['key'] and f['side']==r['side'] and abs(f['price']-r['price'])<1e-9 and abs(f['size']-r['size'])<1e-6
                        and f'mo{r["h"]}' not in f and r['t']-f['t']<r['h']+3):
                        f[f'mo{r["h"]}']=r['d']; break
            elif t=='settle': settles[r['key']]=r
            elif t=='fv': fv[r['key']].append((r['t'],r['mid'],r['p']))
            elif t=='mm_quote':
                quoted[r['key']]=min(quoted[r['key']] or 1e18, r['t'])
    sig.sort(); ts=[x[0] for x in sig]
    for f in fills:
        i=bisect.bisect_right(ts,f['t'])-1
        f['sig']=sig[i][1] if i>=0 and f['t']-ts[i]<120 else np.nan
    df=pd.DataFrame(fills)
    if len(df):
        df['unit']=name
        df['win']=df['key'].str.split('-').str[1].astype(int)
        df['coin']=df['key'].str.split('-').str[0]
        df['day']=pd.to_datetime(df['t'],unit='s').dt.strftime('%m-%d')
        for c in ('mo5','mo30'):
            if c not in df: df[c]=np.nan
        df['v30']=df['edge']+df['mo30']
        df['winner_up']=df['key'].map(lambda k: OUT.get(k)).astype(float)
        df['won']=np.where(df['side']=='U',df['winner_up'],1-df['winner_up'])
        df['oc']=df['won']-df['price']       # outcome pnl per share
        df['settled']=df['key'].isin(settles)
    return df, settles, sig, dict(quoted), dict(fv)

if __name__=='__main__':
    data={}
    for u in UNITS:
        data[u]=load_unit(u); print(u,len(data[u][0]),'fills',len(data[u][1]),'settles',len(data[u][3]),'quoted windows',len(data[u][2]),'sig pts',flush=True)
    pickle.dump(data,open(CACHE,'wb'))
