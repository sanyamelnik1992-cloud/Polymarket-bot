"""rules F and W, frozen on Dota, on League of Legends. python lol_look.py series_file"""
import pickle,sys
from rule2 import *
from money2 import W,money
S=pickle.load(open("../dl/"+sys.argv[1],"rb")); CUT=calendar.timegm((2026,10,1,0,0,0)); C2=calendar.timegm((2026,11,16,0,0,0))
P=(("29 Jun - 30 Sep",[s for s in S if s["t0"]<CUT]),("1 Oct - 15 Nov",[s for s in S if CUT<=s["t0"]<C2]),("16 Nov on",[s for s in S if s["t0"]>=C2]),("ALL",S))
print(len(S),"series",[(a,len(b)) for a,b in P]); days=len({int(s["t0"]//86400) for s in S}); span=(max(s["t0"] for s in S)-min(s["t0"] for s in S))/86400; print("days with games",days,"span",round(span))
for nm,rule in(("F",r173),("W",W)):
    for a,Q in P:
        if not Q: continue
        for D in((60,) if a!="ALL" else (30,60,120,180,300)): line(f"{nm} {a}, D {D}",bets(Q,D,rule))
        line(f"{nm} {a}, D 60, +20 s",bets(Q,60,rule,gap=20))
    for ty in("game","moneyline","map_handicap","totals"): line(f"{nm} ALL D 60 {ty}",bets(S,60,rule,types=[ty]))
    for gap in(0,20):
        R=bets(S,60,rule,gap=gap); print(f"   {nm} +{gap} s",*[f"${w}/{int(100*fr)}%: {m:+.2f} a day (worst {wd:+.0f}, fall {dd:+.0f}, {n:.1f} bets)" for w,fr in((300,.05),(1000,.05),(1500,.05)) for m,wd,dd,n in[money(R,w,fr,days=span)]])
    R=bets(S,60,rule); L=[r for r in R if r[6]<.5]; print("   lost:",[(S[r[0]]["ev"],r[2],time.strftime("%d %b",time.gmtime(r[3])),round(float(r[4]),3),round(float(r[5]),3)) for r in L][:14])
any_=lambda q,p,f:(p>=.90)&(p<=.985); low=lambda a,b:(lambda q,p,f:(p>=.90)&(p<=.985)&(q>=a)&(q<b))
line("control: first ask .90-.985, whatever the state",bets(S,60,any_)); line("control: state says < .80",bets(S,60,low(0,.8))); line("control: state says .80-.95",bets(S,60,low(.8,.95)))
