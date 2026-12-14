import sys,datetime as d
sys.path.insert(0,'.')
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()):
    import steps_features as an
from steps_features import tab,ent,st
u='journal-lock-15-early-live'
tab(u,'asset',lambda e,es,k:k.split('-')[0])
tab(u,'asset since 9 Dec',lambda e,es,k:k.split('-')[0],cut=1796774400+13*3600)
tab(u,'fill price',lambda e,es,k:'%.3f'%(int(e['price']*200+1e-9)/200) if e['price']>=0.97 else '<0.97')
tab(u,'|z|',lambda e,es,k:'%.1f'%(min(int(abs(e['z'])*2)/2,8)))
tab(u,'rel',lambda e,es,k:'%03d'%(int(e['rel']//30)*30))
tab(u,'n fills',lambda e,es,k:str(len(es)))
tab(u,'ask-price',lambda e,es,k:'cheap>=.01' if e['ask']-e['price']>=0.01 else 'same')
for (uu,k),es in sorted(ent.items(),key=lambda x:x[1][0]['t']):
    if uu==u and (uu,k) in st and st[(uu,k)]['pnl']<0:
        e=es[0];s=st[(uu,k)]
        print(d.datetime.fromtimestamp(e['t'],d.UTC).strftime('%m-%d %H:%M'),k.split('-')[0],'rel=%.0f z=%.2f ask=%.3f fill=%.3f sh=%.1f cost=%.2f pnl=%+.2f'%(e['rel'],e['z'],e['ask'],e['price'],sum(x['shares'] for x in es),s['cost'],s['pnl']))
