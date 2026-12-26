"""Rehearsal of the live weather bot: its own code and settings, the real list of markets, the real best prices and the real stream, but an exchange that exists only in this process: no keys, no orders. python rehearse_wx.py MINUTES DIR"""
import asyncio, collections, json, os, sys, time
W = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")); sys.path[:0] = [W, W + "/tests"]; D = sys.argv[2]
import test_traps as t, test_traps_ingame as ti
from pmbot.bot import traps as tb
from pmbot.bot.journal import Journal
cfg = tb.load_config(W + "/config/traps_weather_live.toml", live_flag=True); run = D + "/" + time.strftime("%H%M%S"); os.makedirs(run)
cfg.state_file, cfg.journal_dir, cfg.kill_file, cfg.traps.yields_to, cfg.traps.neighbours = run + "/risk.json", run, D + "/STOP", run + "/ingame/wants.json", []
j = Journal(run); cl = t.Client(); br = ti.real_broker(cfg, cl, time.time, j); n = collections.Counter(); post, cancel = cl.post_order, cl.cancel_orders
async def slow_post(signed):
    n["post"] += 1; await asyncio.sleep(.06); return await post(signed)
async def slow_cancel(*a, **kw):
    n["cancel calls"] += 1; await asyncio.sleep(.035); return await cancel(*a, **kw)
async def ok(*a, **kw): return True
async def none(*a, **kw): return 0
cl.post_order, cl.cancel_orders = slow_post, slow_cancel; br.start, br.stop, br.clear_leftovers = ok, ok, none
b = tb.Traps(cfg, j, broker=br)
async def main():
    task = asyncio.create_task(b.run()); t0 = time.time(); last = time.process_time()
    while time.time() - t0 < 60 * float(sys.argv[1]) and not task.done():
        await asyncio.sleep(60); c = time.process_time(); g = collections.Counter(round(float(o.price), 2) for k, o in br.orders.items())
        kids = [int(x) for x in os.popen(f"pgrep -P {os.getpid()}").read().split()]; mem = {p: int(open(f"/proc/{p}/statm").read().split()[1]) * 4 // 1024 for p in [os.getpid(), *kids] if os.path.exists(f"/proc/{p}/statm")}
        print(time.strftime("%H:%M:%S", time.gmtime()), "markets", len(b.M), "wants", b.wants, "resting", len(br.orders), dict(g), "why", repr(b.why), dict(n), dict(b.stats), f"cpu {100 * (c - last) / 60:.1f} %", "MB", list(mem.values()), "late ms", b.spread(collections.deque(b.lates)), "pull ms", b.spread(collections.deque(b.pulls)), "watch", b.watch.report() if b.watch else None, flush=True); last = c
    b._stop = True; await task
asyncio.run(main())
