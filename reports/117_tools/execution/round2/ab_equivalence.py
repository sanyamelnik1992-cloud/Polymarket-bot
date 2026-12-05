# PROOF that a unit that does not name the v8 keys behaves exactly as before: the same scripted scenario (time frozen, honest-broker rng seeded)
# on the pristine 912c6b4 tree and on the patched tree; the journal streams and the final counters must be identical.
import sys, os, json, math, random, asyncio, time, tempfile, pathlib, hashlib
repo, cfgs = sys.argv[1], sys.argv[2].split(',')
T = [1_796_431_000.0]
time.time = lambda: T[0]                                   # frozen clock (patched before pmbot is imported)
sys.path.insert(0, repo)
from pmbot.bot.fairmaker import load_maker_config
from pmbot.bot.laddermaker import LadderMaker
from pmbot.bot.paper import HONEST_KNOWN_MS
from pmbot.bot.state import Book, Window
class JJ:
    def __init__(self): self.rows = []
    def log(self, type_, **kw): self.rows.append({"type": type_, **kw})
    def __getattr__(self, name): return lambda *a, **k: None
def run(c): return asyncio.run(c)
def mid(bot, tok, m): bot.st.books[tok] = Book(bids={round(m - 0.175, 3): 100.0}, asks={round(m + 0.175, 3): 50.0})
def scenario(cfgfile, over, tmp):
    T[0] = 1_796_431_000.0                                  # every scenario starts at the same instant
    o = {"risk": {"state_file": str(tmp / "s.json"), "kill_file": str(tmp / "STOP")}, "journal_dir": str(tmp / "j")}
    if over: o["maker"] = over
    cfg, mm = load_maker_config(cfgfile, overrides=o)
    j = JJ(); bot = LadderMaker(cfg, mm, j); bot.broker.rng = random.Random(42)
    async def fast(s): pass
    bot.broker.sleep = fast
    now = int(T[0] * 1000); start = now // 1000 - 120
    w = bot.st.add_window(Window(asset="btc", start=start, slug="s", condition_id="c", token_up="U", token_down="D"))
    px = bot.sig_px("btc")
    for s in range(start - 70, start): px.bn_sec_mid[s] = 100.0
    px.bn_hist.append((now - 5000, 100.0 * math.exp(10.0 * 1e-4)))
    bot.bsig["btc"].r2.extend([1e-8 * 10] * 360); bot.bsig["btc"].last_sec = now // 1000 - 2
    bot.st.books["U"] = Book(bids={0.55: 100.0}, asks={0.90: 50.0}); bot.st.books["D"] = Book(bids={0.09: 100.0}, asks={0.25: 50.0})
    def at(ms):
        T[0] = ms / 1000.0
        bot.st.feed_alive["clob"]["btc"] = ms; bot.st.feed_alive["binance"] = bot.st.feed_alive["binance_fut"] = ms
    def go(ms): at(ms); run(bot.decide_once(ms))
    go(now)
    for i, m in enumerate((0.735, 0.715, 0.745, 0.71, 0.725)): mid(bot, "U", m); go(now + 200 * (i + 1))
    mid(bot, "U", 0.70); go(now + 1400); go(now + 1600)
    mid(bot, "U", 0.68); go(now + 1800); bot._cool.clear(); go(now + 2000)
    mid(bot, "U", 0.85); go(now + 2200)
    for k in bot._far: bot._far[k] -= 3100
    go(now + 2400); go(now + 2600)
    t = now + 3000; px.bn_hist.append((t - 50, px.bn_hist[-1][1] * math.exp(-2e-4))); go(t)
    mid(bot, "D", 0.20); go(now + 3400)
    k0 = sorted(bot.mm_bids)[0]; b0 = bot.mm_bids[k0]; ts = bot.broker.orders[b0["oid"]].live_from + 1
    tok, other = ("U", "D") if k0[1] == "U" else ("D", "U")
    bot.broker.on_public_trade(tok, lambda x: other if x == tok else tok, "SELL", round(b0["price"] - 0.01, 2), 5, ts)
    at(ts + HONEST_KNOWN_MS[-1] + 1); bot.broker.pump(ts + HONEST_KNOWN_MS[-1] + 1)
    go(ts + HONEST_KNOWN_MS[-1] + 300)
    t2 = ts + HONEST_KNOWN_MS[-1] + 900; px.bn_hist.append((t2 - 30, px.bn_hist[-1][1] * math.exp(-30e-4))); go(t2)
    go(t2 + 500); go(t2 + 2600); go(t2 + 3000)
    return j.rows, dict(bot.stats)
out = {}
for c in cfgs:
    name, _, flag = c.partition(':')
    over = {"gap_min_c": 0.0, "gap_mode": "G2", "feed_guard_ms": 0.0, "feed_silent_ms": 0.0, "log_feed": False, "cancel_task": False} if flag == 'off' else None
    cfgfile = os.path.join(repo, "config", f"maker_{name}.toml")
    tmp = pathlib.Path(tempfile.mkdtemp())
    rows, stats = scenario(cfgfile, over, tmp)
    rows = [r for r in rows if r["type"] not in ("mm_config", "start", "gc_freeze")]      # mm_config lists the config keys: the new ones are additive there
    blob = json.dumps([rows, stats], sort_keys=True, default=str)
    if os.environ.get('DUMP'): open(os.environ['DUMP'] + '_' + c.replace(':', '_') + '.json', 'w').write(json.dumps([rows, stats], sort_keys=True, default=str, indent=0))
    out[c] = {"events": len(rows), "types": {t: sum(1 for r in rows if r["type"] == t) for t in sorted({r["type"] for r in rows})}, "sha": hashlib.sha256(blob.encode()).hexdigest()[:16]}
print(json.dumps(out, sort_keys=True))
