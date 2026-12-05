import json, glob, re, pickle, collections, math, os
import numpy as np, pandas as pd
D='/private/tmp/claude-501/s/439239089489/scratchpad/d5/j'
UNITS=['maker-v7','maker-v7e','maker-v7f','maker-v2h','maker-v3h']
out={}
for u in UNITS:
    ev=collections.defaultdict(list); sess=[]
    for f in sorted(glob.glob(f'{D}/{u}/*/events.jsonl')):
        sname=f.split('/')[-2]; pend=None
        for line in open(f):
            try: r=json.loads(line)
            except Exception: continue
            ty=r.get('type'); r['sess']=sname
            if ty=='fill': pend=r; continue
            if ty=='mm_fill':
                if pend is not None and pend['key']==r['key'] and pend['side']==r['side']:
                    r['ts']=pend['ts']; r['oid']=pend['order_id']
                else:
                    r['ts']=None; r['oid']=None
                pend=None
                ev['mm_fill'].append(r); continue
            if ty in ('mm_quote','mm_cancel','mm_pull','mm_markout','fv','settle','stopped','strike','bn_strike','status'):
                ev[ty].append(r)
        # sigma_bp from bot.log
    sig=[]
    for f in sorted(glob.glob(f'{D}/{u}/*/bot.log')):
        for line in open(f):
            m=re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO pmbot.lock: .*sigma_bp=\{'btc': ([0-9.]+)\}",line)
            if m:
                import datetime as dt
                t=dt.datetime.strptime(m.group(1),'%Y-%m-%d %H:%M:%S').replace(tzinfo=dt.timezone.utc).timestamp()
                sig.append((t,float(m.group(2))))
    out[u]={k:pd.DataFrame(v) for k,v in ev.items() if k not in ('stopped','status')}
    out[u]['stopped']=ev['stopped']; out[u]['sigma']=pd.DataFrame(sig,columns=['t','sg']).drop_duplicates('t').sort_values('t')
    # dedupe overlapping sessions (same events can't overlap; but sessions may overlap in time): keep all
    print(u,{k:len(v) for k,v in out[u].items()})
pickle.dump(out,open('ev.pkl','wb'))
# cumulative ex stats at stop
for u in UNITS:
    tot=collections.Counter()
    for s in out[u]['stopped']:
        ex=s['stats'].get('ex',{})
        for k in ('placed','crossed','cancels','cancel_late','fills','cleared'):
            tot[k]+=ex.get(k,0)
        for k in ('quotes','near','far','pulls','fills'):
            tot['bot_'+k]+=s['stats'].get(k,0)
    print(u,dict(tot))
