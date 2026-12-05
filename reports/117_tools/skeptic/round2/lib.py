"""Skeptic round-2 loader: re-implements the v116 verdict-tool join (so it can be audited) and adds strict-time join, mid at fill, sigma variants, book sanity flags.
Writes rows.pkl (one DataFrame, all units) + quotes diagnostics."""
import json, glob, bisect, collections, math, pickle, sys
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5'
UNITS=['live','v2','v2h','v3h','v7','v7e','v7f']

def load_unit(name):
    fills=[]; settles={}; sig=[]; fv=collections.defaultdict(list); qh=collections.defaultdict(list); pend=[]; quoted=set()
    for fn in sorted(glob.glob(f'{D}/j/maker-{name}/*/events.jsonl')):
        pend=[]
        for line in open(fn):
            if not any(s in line for s in ('"mm_fill"','"mm_markout"','"settle"','"type":"status"','"type":"fv"','"mm_quote"')): continue
            try: r=json.loads(line)
            except Exception: continue
            t=r.get('type')
            if t=='mm_quote':
                quoted.add(r['key']); qh[(r['key'],r['side'],round(r['price'],4))].append((r['t'],r.get('p'),r.get('bb'),r.get('ba'),r.get('rung'),r.get('depth'),r.get('rel')))
            elif t=='status':
                s=r.get('sigma_bp')
                if isinstance(s,dict): sig.append((r['t'],s.get('btc')))
            elif t=='fv': fv[r['key']].append((r['t'],r['mid']))
            elif t=='mm_fill':
                f=dict(key=r['key'],side=r['side'],price=r['price'],size=r['size'],edge=r.get('edge'),t=r['t'],bn2=r.get('bn2'),lag_ms=r.get('lag_ms') or 0,rel=r.get('rel'),p_fill=r.get('p'))
                f['_ord']=len(fills); fills.append(f); pend.append(f)
            elif t=='mm_markout':
                for f in reversed(pend):
                    if (f['key']==r['key'] and f['side']==r['side'] and abs(f['price']-r['price'])<1e-9 and abs(f['size']-r['size'])<1e-6
                        and f'mo{r["h"]}' not in f and r['t']-f['t']<r['h']+3):
                        f[f'mo{r["h"]}']=r['d']; break
            elif t=='settle': settles[r['key']]=r
    sig.sort(key=lambda x:x[0]); ts=[x[0] for x in sig]
    def sigma_at(t,nz=False):
        i=bisect.bisect_right(ts,t)-1
        if nz:
            while i>=0 and not sig[i][1]: i-=1
            return sig[i][1] if i>=0 and t-ts[i]<1200 else None
        return sig[i][1] if i>=0 and t-ts[i]<400 else None
    fvt={k:([x[0] for x in sorted(v)],[x[1] for x in sorted(v)]) for k,v in fv.items()}
    def fvmid(key,tt,side,maxage=20):
        if key not in fvt: return None
        a,b=fvt[key]; i=bisect.bisect_right(a,tt)-1
        if i>=0 and tt-a[i]<maxage: return b[i] if side=='U' else 1-b[i]
        return None
    rows=[]
    for f in fills:
        s=settles.get(f['key'])
        if not s: continue
        start=int(f['key'].split('-')[1]); won=1.0 if (s['winner']=='Up')==(f['side']=='U') else 0.0
        f['start']=start; f['out']=won-f['price']
        f['full']=f['edge']+f['mo30'] if f.get('edge') is not None and f.get('mo30') is not None else f['out']
        tm=f['t']-f['lag_ms']/1000.0; f['t_match']=tm
        # quote joins
        L=qh.get((f['key'],f['side'],round(f['price'],4)),[])
        tool=[q for q in L if q[0]<=f['t']]; strict=[q for q in L if q[0]<=tm]
        for lab,qq in (('tool',tool),('strict',strict)):
            if qq:
                q=qq[-1]; f[f'tq_{lab}']=q[0]; f[f'p_{lab}']=q[1]; f[f'bb_{lab}']=q[2]; f[f'ba_{lab}']=q[3]
                f[f'gap_{lab}']=100*(q[1]-(q[2]+q[3])/2) if None not in (q[1],q[2],q[3]) else None
                if lab=='tool': f['rung']=q[4]; f['depth']=q[5]; f['qrel']=q[6]
                # book sanity at the quote
                if lab=='tool' and None not in (q[2],q[3]): f['crossed']=q[2]>q[3]; f['spread_c']=100*(q[3]-q[2]); f['bbmid']=(q[2]+q[3])/2
                # staleness of the quoted book vs the fv mid at the quote time
                if lab=='tool' and None not in (q[2],q[3]):
                    m=fvmid(f['key'],q[0],f['side'],5); f['bk_vs_fv']=None if m is None else 100*((q[2]+q[3])/2-m)
            else: f[f'gap_{lab}']=None
        f['n_same_price_quotes']=len(L)
        # mids: at match (mm0) and 30 s after the known time (as the tool), also drift
        m0=fvmid(f['key'],tm,f['side'],20); f['mid0']=None if m0 is None else m0
        tt=f['t']+30
        if tt>=start+295: m30=won
        else: m30=fvmid(f['key'],tt,f['side'],20)
        f['mid30']=m30
        f['mm30']=None if m30 is None else m30-f['price']
        f['mm0']=None if m0 is None else m0-f['price']
        f['drift30']=None if (m30 is None or m0 is None) else m30-m0
        f['sig_tool']=sigma_at(start); f['sig_nz']=sigma_at(start,True); f['sig_fill']=sigma_at(f['t'],True)
        rows.append(f)
    df=pd.DataFrame(rows); df['unit']=name
    qwin={k:(sigma_at(int(k.split('-')[1])),sigma_at(int(k.split('-')[1]),True)) for k in quoted}
    return df,qwin

if __name__=='__main__':
    allr=[]; qw={}
    for u in UNITS:
        df,q=load_unit(u); allr.append(df); qw[u]=q
        n=len(df)
        print(f'{u:5s} fills {n:5d} | gap_tool avail {df.gap_tool.notna().mean():.3f} | leak (tool quote later than match) {(df.tq_tool>df.t_match).mean():.3f} | strict avail {df.gap_strict.notna().mean():.3f} | '
              f'sig_tool==0: {(df.sig_tool==0).mean():.3f} None: {df.sig_tool.isna().mean():.3f} | crossed {df.crossed.mean():.3f} spread>=10c {(df.spread_c>=10).mean():.3f} | mid30 missing {df.mm30.isna().mean():.3f} | late(settle-proxy) {((df.t+30)>=df.start+295).mean():.3f} | same-price quotes median {df.n_same_price_quotes.median():.0f}')
        z=sum(1 for k,(a,b) in q[u if False else None].items()) if False else None
    big=pd.concat(allr,ignore_index=True); big['day']=pd.to_datetime(big['start'],unit='s').dt.strftime('%m-%d')
    big.to_pickle('rows.pkl'); pickle.dump(qw,open('qwin.pkl','wb')); print('saved',big.shape)
    for u in UNITS:
        q=qw[u]; a=np.array([v[0] if v[0] is not None else np.nan for v in q.values()]); b=np.array([v[1] if v[1] is not None else np.nan for v in q.values()])
        print(f'{u:5s} quoted windows {len(q):5d} | sigma_tool==0: {(a==0).sum():4d} | None: {np.isnan(a).sum():4d} | tool-calm(<1.3 incl 0): {(a<1.3).sum():4d} | nz-calm: {((b<1.3)&(b>0)).sum():4d} | hot {(a>=1.3).sum():4d}')
