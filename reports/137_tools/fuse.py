import csv,datetime as dt,collections
rows=[(u,k,float(t0),float(t1),float(c),float(p)) for u,k,t0,t1,c,p in csv.reader(open('settles.csv'))]
day=lambda t: dt.datetime.utcfromtimestamp(t).strftime('%m-%d')
def sim(rows,X,own=True):
    # own unit stops stay as they were (already in data). global: after day's cumulative settled pnl (all units) <= -X, drop later entries
    out=0;kept=0;drop_w=0;drop_l=0;dn=0;byday=collections.defaultdict(float)
    for d in sorted({day(r[2]) for r in rows}):
        rs=sorted([r for r in rows if day(r[2])==d],key=lambda r:r[2])
        keptrs=[]
        for r in rs:
            cum=sum(q[5] for q in keptrs if q[3]<=r[2])
            if X is not None and cum<=-X:
                dn+=1
                if r[5]>0: drop_w+=r[5]
                else: drop_l+=r[5]
                continue
            keptrs.append(r)
        byday[d]=sum(q[5] for q in keptrs)
    tot=sum(byday.values())
    return tot,min(byday.values()),dn,drop_w,drop_l,byday
for name,sel in [('all time',lambda r:True),('since 8 Dec',lambda r:r[2]>=dt.datetime(2026,12,8,tzinfo=dt.timezone.utc).timestamp()),('19 Nov-7 Dec',lambda r:dt.datetime(2026,11,19,tzinfo=dt.timezone.utc).timestamp()<=r[2]<dt.datetime(2026,12,8,tzinfo=dt.timezone.utc).timestamp())]:
    R=[r for r in rows if sel(r)]
    print(name,len(R),'entries, losses',sum(1 for r in R if r[5]<0))
    for X in [None,10,20,30,40,60]:
        tot,worst,dn,dw,dl,bd=sim(R,X)
        print(f'  X={X}: total {tot:8.2f} worst day {worst:7.2f} dropped {dn} (wins {dw:6.2f}, losses {dl:7.2f})')
tot,worst,dn,dw,dl,bd=sim(rows,None); t2,_,_,_,_,bd2=sim(rows,30)
for d in sorted(bd):
    if d>='12-08': print(d,round(bd[d],2),round(bd2[d],2))
# size-normalised: loss clustering - per day count of losses by unit
ld=collections.defaultdict(list)
for r in rows:
    if r[5]<0: ld[day(r[2])].append((r[0][13:],r[1],dt.datetime.utcfromtimestamp(r[2]).strftime('%H:%M:%S'),round(r[5],2)))
for d in sorted(ld): print(d,ld[d])
