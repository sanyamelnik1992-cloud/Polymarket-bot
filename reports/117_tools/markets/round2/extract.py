"""Round 2 (MARKETS): collect ALL fv samples (every window, every few seconds) and the book snapshots (bb/ba of mm_quote) per unit; cache in round2/r2.pkl."""
import json, glob, pickle, collections, bisect, sys
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5'
OUT=json.load(open(f'{D}/outcomes.json'))
UNITS=['live','v2','v2h','v3h','v7','v7e','v7f']
fv=[]; qs=[]; sig={}
for u in UNITS:
    s=[]
    for fn in sorted(glob.glob(f'{D}/j/maker-{u}/*/events.jsonl')):
        for line in open(fn):
            if '"fv"' in line and '"type":"fv"' in line.replace(': ',':'):
                try: r=json.loads(line)
                except Exception: continue
                if r.get('type')=='fv': fv.append((u,r['key'],r['t'],r['mid'],r['p']))
            elif '"mm_quote"' in line:
                try: r=json.loads(line)
                except Exception: continue
                if r.get('type')=='mm_quote' and r.get('bb') is not None and r.get('ba') is not None:
                    qs.append((u,r['key'],r['side'],r['t'],r['bb'],r['ba'],r['p'],r.get('rel')))
            elif '"status"' in line:
                try: r=json.loads(line)
                except Exception: continue
                if r.get('type')=='status':
                    x=r.get('sigma_bp')
                    if x and x.get('btc'): s.append((r['t'],x['btc']))
    s.sort(); sig[u]=s
FV=pd.DataFrame(fv,columns=['unit','key','t','mid','p']); Q=pd.DataFrame(qs,columns=['unit','key','side','t','bb','ba','p','rel'])
FV['start']=FV['key'].str.split('-').str[1].astype(int); FV['rel']=FV['t']-FV['start']
print('fv samples per unit / windows / rel range:')
for u,g in FV.groupby('unit'):
    print(f'  {u:5s} n {len(g):6d} windows {g.key.nunique():5d}  rel q05/q50/q95 {np.percentile(g.rel,[5,50,95]).round(0)}  median spacing {np.median(np.diff(np.sort(g.t.values))[np.diff(np.sort(g.t.values))<30]):.1f}s  days {pd.to_datetime(g.t.min(),unit="s").strftime("%m-%d %H:%M")} -> {pd.to_datetime(g.t.max(),unit="s").strftime("%m-%d %H:%M")}')
print('quote snapshots per unit:'); print(Q.groupby('unit').size().to_dict())
Q['spread']=Q['ba']-Q['bb']; print('spread (c) quantiles 10/50/90 all quotes:', (100*Q.spread.quantile([.1,.5,.9])).round(2).tolist(), ' mean', round(100*Q.spread.mean(),2))
print('windows with outcome known:', len(OUT))
pickle.dump(dict(FV=FV,Q=Q,sig=sig),open('r2.pkl','wb'))
