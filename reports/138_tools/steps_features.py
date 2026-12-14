import json,collections,sys
S='ev.tsv'
ent=collections.defaultdict(list);st={}
for l in open(S):
    u,j=l.rstrip('\n').split('\t',1)
    try:e=json.loads(j)
    except:continue
    if e['type']=='lock_entry': ent[(u,e['key'])].append(e)
    elif e['type']=='settle': st[(u,e['key'])]=e
def tab(u,name,f,cut=0):
    b=collections.defaultdict(lambda:[0,0,0.0,0.0])
    for (uu,k),es in ent.items():
        if uu!=u or (uu,k) not in st: continue
        s=st[(uu,k)]; e=es[0]
        if e['t']<cut: continue
        x=b[f(e,es,k)];x[0]+=1;x[1]+=s['pnl']<0;x[2]+=s['cost'];x[3]+=s['pnl']
    print('--',u[13:],name)
    for k in sorted(b):
        x=b[k];print('  %-14s n=%3d lost=%2d (%.1f%%) cost=%6.0f pnl=%+7.2f'%(k,x[0],x[1],100*x[1]/x[0],x[2],x[3]))
if __name__=='__main__':
    u='journal-lock-15-live'
    tab(u,'asset',lambda e,es,k:k.split('-')[0])
    tab(u,'p',lambda e,es,k:'%.2f'%(min(int(e['p']*100),99)/100) if e['p']<0.99 else ('0.99' if e['p']<0.999 else '0.999+'))
    tab(u,'ask',lambda e,es,k:'%.2f'%(int(e['ask']*20+1e-9)/20))
    tab(u,'price(fill)',lambda e,es,k:'%.2f'%(int(e['price']*20+1e-9)/20))
    tab(u,'ask-price',lambda e,es,k:'gap>=.03' if e['ask']-e['price']>=0.03 else ('gap<=-.01' if e['price']-e['ask']>=0.01 else 'same'))
    tab(u,'rel',lambda e,es,k:'%03d'%(int(e['rel']//10)*10))
    tab(u,'dist/sigma',lambda e,es,k:'%02d'%min(int(abs(e['dist_bp'])/max(e['sigma_bp'],1e-9)),9))
    tab(u,'p-ask edge',lambda e,es,k:'%+.2f'%(round((e['p']-e['ask'])*50)/50))
    tab(u,'hour',lambda e,es,k:'%02d'%(int(e['t']%86400//3600)//4*4))
    tab(u,'shares',lambda e,es,k:'%03d'%round(sum(x['shares'] for x in es),-1))

def cheap():
    import datetime as d
    u='journal-lock-15-live'
    print('t, key, rel, p, ask, fill, shares, cost, pnl')
    for (uu,k),es in sorted(ent.items(),key=lambda x:x[1][0]['t']):
        if uu!=u or (uu,k) not in st: continue
        e=es[0];s=st[(uu,k)]
        if e['ask']-e['price']>=0.03 or s['pnl']<0:
            print(d.datetime.fromtimestamp(e['t'],d.UTC).strftime('%m-%d %H:%M'),k.split('-')[0],'%5.0f p=%.3f ask=%.2f sz=%5.0f fill=%.3f sh=%6.1f n=%d cost=%6.2f pnl=%+7.2f %s'%(e['rel'],e['p'],e['ask'],e.get('ask_sz',0),e['price'],sum(x['shares'] for x in es),len(es),s['cost'],s['pnl'],'CHEAP' if e['ask']-e['price']>=0.03 else ''))
cheap()
