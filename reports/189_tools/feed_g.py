"""Records the public Skinport sale feed (documented, no authorization). Seller ids are dropped."""
import socketio,time,sys,json,struct,datetime
out=sys.argv[1]; T=float(sys.argv[2])
F=open(out,"a",buffering=1)
sio=socketio.Client(serializer='msgpack',reconnection=True,reconnection_delay=5,reconnection_delay_max=60)
sio.eio.timestamp_requests=False
cnt={"listed":0,"sold":0,"conn":0}
KEEP=("saleId","productId","marketHashName","version","salePrice","suggestedPrice","wear","pattern","saleType","category","stattrak","souvenir")
def lock(v):
    try: return struct.unpack(">Q",v.data)[0]/1000
    except Exception: return None
@sio.on('saleFeed')
def f(r):
    t=time.time(); e=r.get("eventType")
    for s in r.get("sales",[]):
        d={k:s.get(k) for k in KEEP}; d["t"]=round(t,3); d["e"]=e; d["lock"]=lock(s.get("lock")) if s.get("lock") else None
        d["ns"]=len(s.get("stickers") or [])
        F.write(json.dumps(d,ensure_ascii=False,default=str)+"\n"); cnt[e]=cnt.get(e,0)+1
@sio.event
def connect():
    cnt["conn"]+=1; F.write(json.dumps({"e":"conn","t":time.time()})+"\n")
    sio.emit('saleFeedJoin',{'currency':'USD','locale':'en','appid':int(sys.argv[3])})
@sio.event
def disconnect(*a): F.write(json.dumps({"e":"disc","t":time.time()})+"\n")
sio.connect('https://skinport.com',transports=['websocket'],headers={"User-Agent":"Mozilla/5.0 (compatible; research-script)"},wait_timeout=30)
t0=time.time()
while time.time()-t0<T:
    time.sleep(300); print(datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M"),cnt,flush=True)
sio.disconnect(); F.close()
