import sys, pickle
import rule2 as r2
from rule2 import *
from union import U, money
A,B=sys.argv[1:3]
def ld(m):
    a,b=(calendar.timegm(time.strptime(x,"%Y-%m-%d")) for x in(A,B)); return [s for s in pickle.load(open(f"../dl/series_{m}.pkl","rb")) if a<=s["t0"]<b]
for m in("gb","gxb"):
    S=ld(m); days=(max(s["t0"] for s in S)-min(s["t0"] for s in S))/86400; print("== model",m,len(S),"series",round(days,1),"days")
    for D in(0,30,60,90,120,180,300): line(f"{m} D {D}, ALL four kinds, first",bets(S,D))
    for D in(60,90):
        for gap in(10,20,60): line(f"{m} D {D}, ALL, +{gap} s",bets(S,D,gap=gap))
    for ty in("game","moneyline","map_handicap","totals"): line(f"{m} D 60, {ty}",bets(S,60,types=[ty]))
    line(f"{m} D 60, ALL, only taker buys",bets(S,60,buy_only=True))
    for D in(60,):
        for gap in(0,20):
            R=bets(S,D,gap=gap)
            for w in(300,1000): t,wd,dd,n=money(S,R,w); print(f"   wallet {w}, +{gap} s: {t/days:+.2f} $ a day, worst day {wd:+.0f}, deepest fall {dd:+.0f}, on {n} days")
