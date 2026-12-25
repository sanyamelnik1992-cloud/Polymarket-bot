"""Real money behind a paper bot that has passed its exam (reports/179): this process buys for real what the paper bot has just bought.

The paper bot (pmbot-dips, ...) writes a line per purchase into <its folder>/buys.jsonl (pmbot/buys.py). It has no keys, is not changed by the real purchases, and its exam goes on:
it stays the yardstick of the real one. This process reads the new lines and sends ONE order for each that its limits allow: fill-and-kill, some dollars at the paper bot's price, never
above the highest price of the rule. No order of it ever rests on the exchange. What it holds is sold the same way (fill-and-kill, into the bids) when the rule of that bot says so
(`tgt`, `exit_h`, `last_h`), or kept to the payout.

Money, all of it apart from the other bots of the wallet:
- `usd` at most for a purchase, `max_usd` in open positions and orders together, `test_stop` = the most the whole test can lose: what is open counts as lost already, so no purchase is made
  that could take the test below it. A new `test_since` = a new test = a human decision;
- every order is written to the state file before it leaves. An answer that never came, or "accepted, not matched yet", keeps its dollars reserved until the exchange's own list of our
  trades says what happened;
- `reserve_usd` of the wallet stays free for the other bots; the kill file STOP stops purchases and sales; a lost state file refuses to start.
It never sends an approval (a market whose contract may not take our dollars or our shares is left out) and never cancels anything."""
import asyncio
import json
import logging
import math
import os
import time
import tomllib
from collections import deque
from dataclasses import dataclass, field, fields

from ..buys import FILE, read_buy
from ..config import CLOB, GAMMA
from .live import NO_MATCH_CODES, LiveGateError, OrderNotSent, TakerLiveBroker

log = logging.getLogger("pmbot.mirror")
H, DAY = 3600.0, 86400.0
UA = "Mozilla/5.0 (compatible; research-script)"
MIN_USD = 1.05                       # the exchange refuses a marketable purchase under $1 (reports/69)
TAIL_S = 0.05                        # how often the file of the paper bot is looked at
LOOK_S = (2.0, 5.0, 10.0, 20.0, 45.0)            # an order without a clear answer: seconds after it left at which our trades are read
LAST_LOOK_S = 600.0                  # ... and once more, although its dollars are free again
SALE_AGAIN_S = 60.0                  # after a sale that did not come about
MAX_SALES = 200                      # tries per position
V2_ZEROS = ((1 << 64) - 1) << 40     # polymarket._internal.protocol.is_v2_position_id


# ------------------------------------------------------------------------------------------------ config
@dataclass
class MirrorCfg:
    """[mirror] of config/<bot>_live.toml"""
    dir: str = ""                    # folder of the paper bot
    groups: list = field(default_factory=list)   # its groups that are bought for real
    shares: int = 5                  # about so many a purchase
    min_shares: int = 5
    usd: float = 5.0                 # at most for a purchase, before the fee
    max_usd: float = 40.0            # open positions and orders together
    open_max: int = 12
    per_event: int = 1
    max_age_s: float = 5.0           # an older line is no news any more
    max_spread: float = 0.0          # only purchases out of a book not wider than this (0 = any); a line without a bid does not pass
    max_apart: float = 0.0           # only when the two old trades behind the value were not further apart (0 = any)
    test_since: str = ""
    test_stop: float = 20.0
    reserve_usd: float = 60.0
    orders_hour: int = 30
    sells: bool = False              # the rule sells before the payout
    exit_h: float = 0.0              # after so many hours to the bids, once the spread is `spread` or less (0 = never)
    last_h: float = 0.0              # ... at any spread
    spread: float = 0.10
    slip: float = 0.05               # such a late sale goes down to so much under the best bid
    exit_every_s: float = 20.0
    results_s: float = 600.0


@dataclass
class Config:
    mirror: MirrorCfg
    mode: str
    journal_dir: str
    state_file: str
    kill_file: str


# what a live config may ask for at most: a test. Growing it is the owner's decision.
CAPS = {"shares": 10, "usd": 10.0, "max_usd": 40.0, "test_stop": 40.0, "open_max": 20, "per_event": 2, "max_age_s": 60.0, "orders_hour": 60}


def load_config(path, live_flag=False):
    """The config, or ValueError. A live config needs --live and a paper one refuses it."""
    with open(path, "rb") as f:
        d = tomllib.load(f)
    if set(d) - {"journal_dir", "mirror", "risk", "execution"}:
        raise ValueError(f"unknown keys {sorted(set(d) - {'journal_dir', 'mirror', 'risk', 'execution'})}")
    raw, risk, mode = d.get("mirror") or {}, d.get("risk") or {}, (d.get("execution") or {}).get("mode")
    extra = set(raw) - {f.name for f in fields(MirrorCfg)}
    if extra:
        raise ValueError(f"unknown keys in [mirror]: {sorted(extra)}")
    c = MirrorCfg(**raw)
    if mode not in ("live", "paper") or (mode == "live") != bool(live_flag):
        raise ValueError(f"execution.mode = {mode!r} does not go with --live = {bool(live_flag)}")
    if not (d.get("journal_dir") and risk.get("state_file") and risk.get("kill_file") and c.dir and c.groups):
        raise ValueError("journal_dir, risk.state_file, risk.kill_file, mirror.dir and mirror.groups are required")
    if time.strftime("%Y-%m-%d", time.strptime(c.test_since, "%Y-%m-%d")) != c.test_since:
        raise ValueError("mirror.test_since is no date")
    for k, cap in CAPS.items():
        if not 0 < getattr(c, k) <= cap:
            raise ValueError(f"mirror.{k} = {getattr(c, k)} is outside 0 .. {cap}")
    if not (5 <= c.min_shares <= c.shares and MIN_USD <= c.usd <= c.max_usd and c.reserve_usd >= 40 and 0 <= c.exit_h <= c.last_h and 0 < c.spread < .5 and 0 <= c.slip < .2
            and c.exit_every_s >= 5 and c.results_s >= 60 and (c.sells or not c.last_h) and 0 <= c.max_spread < 1 and 0 <= c.max_apart < 1):
        raise ValueError("bad limits in [mirror]")
    return Config(c, mode, d["journal_dir"], risk["state_file"], risk["kill_file"])


# ------------------------------------------------------------------------------------------------ rule
def size(x, c):
    """A purchase of the paper bot -> (highest price, dollars) of our order; None = c.usd is not enough for the smallest order.

    The dollars buy about c.shares at the price the paper bot paid. They are a whole number of shares at the highest price: the exchange wants amounts with few decimals, at least five
    shares and at least $1 (reports/53, 69). At a better price a fill-and-kill order of so many dollars simply brings more shares."""
    limit = math.floor(x["cap"] * 100 + 1e-6) / 100              # two decimals fit every price grid
    if limit < x["ask"] - 1e-9:
        limit = math.floor(x["cap"] * 1000 + 1e-6) / 1000        # the paper bot bought at a price of three decimals: this market has the finer grid
    if limit <= 0:
        return None
    n = max(c.min_shares, math.floor(c.shares * x["ask"] / limit + 1e-6), math.ceil(MIN_USD / limit - 1e-9))
    if n * limit > c.usd + 1e-9:
        n = math.floor(c.usd / limit + 1e-9)
        if n < c.min_shares or n * limit < MIN_USD - 1e-9:
            return None
    return round(limit, 3), round(n * limit, 2)


def reserve(usd, rate):
    """The most an order of `usd` dollars can cost: the fee is rate x p x (1 - p) a share, at most rate x the dollars."""
    return math.ceil(usd * (1 + rate) * 100 - 1e-9) / 100 + 0.01


def exit_floor(p, bid, ask, now, c):
    """The lowest price at which a position is sold now; None = it is kept. The same three cases as the result "taker" of the paper bot (reports/171 section 8)."""
    if bid is None or bid <= 0:
        return None
    age = now - p["t"]
    if c.last_h and (age >= c.last_h * H or age >= c.exit_h * H and ask is not None and ask - bid <= c.spread + 1e-9):
        return max(0.01, math.floor((bid - c.slip) * 100 + 1e-6) / 100)
    if p.get("tgt") is not None and bid >= p["tgt"] - 1e-9:
        return math.floor(p["tgt"] * 100 + 1e-6) / 100
    return None


# ------------------------------------------------------------------------------------------------ orders
class MirrorTaker(TakerLiveBroker):
    """The live fill-and-kill orders (pmbot/bot/live.py) and the read-only questions a mirror has."""

    def __init__(self, c, journal=None, **kw):
        super().__init__(c.max_usd + c.reserve_usd, journal=journal, **kw)

    def log(self, kind, **kw):
        super().log({"order_pending": "order_held", "sale_pending": "sale_held"}.get(kind, kind), **kw)   # "held, not matched yet" is looked up by itself (look_up): no alarm

    async def free_usd(self):
        return (await self.client.get_balance_allowance(asset_type="COLLATERAL")).balance / 1e6

    async def traded(self, tok, cid, side, since):
        """(shares, dollars) of `tok` this wallet bought or sold as a taker since then, by the exchange's own list; trades that failed on chain left out."""
        c, shares, usd = self.client, 0.0, 0.0
        async for t in c.list_account_trades(asset_id=tok, market=cid, maker_address=str(c.wallet)).iter_items():
            if str(t.asset_id) == tok and (t.side, t.trader_side) == (side, "TAKER") and t.status != "FAILED" and t.matched_at.timestamp() >= since:
                q = float(t.size)
                q = q / 1e6 if q >= 1e5 else q                   # the docs show raw units of 1e-6 shares; no order of this bot is near either way
                shares += q
                usd += q * float(t.price)
        return shares, usd

    async def approved(self, tok, nr):
        """{"BUY": may the exchange contract of this market take our dollars, "SELL": ... our shares}: False only when the exchange itself reports a zero."""
        from polymarket._internal.actions.orders.context import resolve_order_exchange_address
        from polymarket.environments import PRODUCTION
        who, out = str(resolve_order_exchange_address(PRODUCTION._config, asset_id=tok, neg_risk=nr)).lower(), {}
        for side, kw in (("BUY", {"asset_type": "COLLATERAL"}), ("SELL", {"asset_type": "CONDITIONAL", "token_id": tok})):
            got = {str(k).lower(): int(v) for k, v in ((await self.client.get_balance_allowance(**kw)).allowances or {}).items()}.get(who)
            out[side] = got is None or got > 0
        return out


class PaperTaker:
    """The same orders against the real books, without money: a rehearsal of the whole process."""
    mode = "paper"

    def __init__(self, books, delay_s=0.25, usd=300.0):
        self.books, self.delay_s, self.usd, self.last_reject = books, delay_s, usd, ""

    async def start(self):
        return True

    async def free_usd(self):
        return self.usd

    async def approved(self, tok, nr):
        return {"BUY": True, "SELL": True}

    async def traded(self, tok, cid, side, since):
        return 0.0, 0.0

    async def balance_of(self, tok):
        return 1e9, True

    async def _levels(self, tok, what, before_post):
        why = before_post and before_post()
        if why:
            raise OrderNotSent(why)
        await asyncio.sleep(self.delay_s)
        b = (await self.books([tok])).get(tok)
        self.last_reject = "" if b else "fak_not_filled"
        return sorted((b or {}).get(what) or [], reverse=what == "bids")

    async def place_fak(self, token, key, side, limit, usd, max_spend=None, *, before_post=None):
        spent = got = 0.0
        for p, n in await self._levels(token, "asks", before_post):
            k = min(n, (usd - spent) / p)
            if p > limit + 1e-9 or k <= 1e-9:
                break
            spent, got = spent + k * p, got + k
        if got <= 0:
            self.last_reject = "fak_not_filled"
            return None
        return {"price": spent / got, "size": got}

    async def place_fak_sell(self, token, key, side, floor, shares, *, before_post=None):
        usd, left = 0.0, float(int(shares))
        for p, n in await self._levels(token, "bids", before_post):
            k = min(n, left)
            if p < floor - 1e-9 or k <= 0:
                break
            usd, left = usd + k * p, left - k
        sold = int(shares) - left
        if sold <= 0:
            self.last_reject = "fak_not_filled"
            return None
        return {"price": usd / sold, "size": sold}


# ------------------------------------------------------------------------------------------------ process
class Mirror:
    def __init__(self, cfg, journal, broker=None, clock=time.time, client=None):
        self.cfg, self.c, self.j, self.clock = cfg, cfg.mirror, journal, clock
        self.http = client                                       # public requests (books, results); made in run()
        self.broker = broker or (MirrorTaker(self.c, journal) if cfg.mode == "live" else PaperTaker(self.books))
        self.pos, self.orders, self.by_day = {}, {}, {}          # positions; orders on their way or without a clear answer; result by UTC day
        self.realized, self.bets, self.lost, self.over = 0.0, 0, 0, False
        self.seen, self.sent = deque(maxlen=2000), deque(maxlen=CAPS["orders_hour"])
        self.free, self.ok, self.halt = None, {}, ""             # dollars in the wallet; approvals by kind of market; why no order may leave before a restart
        self.stop, self.jobs = asyncio.Event(), set()
        self.load()

    # -------------------------------------------------------------------------------------------- state
    def load(self):
        p, born = self.cfg.state_file, self.cfg.state_file + ".born"
        if os.path.exists(p):
            with open(p) as f:
                s = json.load(f)
            self.pos, self.orders, self.by_day = s["positions"], s["orders"], s["realized_by_day"]
            self.seen.extend(s["seen"])
            if s["since"] == self.c.test_since:                  # another date = another test: its loss is counted from zero, the open positions go on
                self.realized, self.bets, self.lost, self.over = s["realized"], s["bets"], s["lost"], s["over"]
            for o in self.orders.values():                       # the process ended before the answer came
                o.setdefault("next", 0.0)
        elif os.path.exists(born):
            raise RuntimeError("the state file of a running test is gone; refusing to start it from zero")
        self.save()
        if not os.path.exists(born):
            with open(born, "w") as f:
                f.write(self.day() + "\n")

    def save(self):
        p = self.cfg.state_file
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p + ".tmp", "w") as f:
            json.dump({"t": round(self.clock(), 1), "since": self.c.test_since, "realized": round(self.realized, 6), "realized_by_day": self.by_day, "bets": self.bets, "lost": self.lost,
                       "over": self.over, "positions": self.pos, "orders": self.orders, "seen": list(self.seen)}, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(p + ".tmp", p)

    def day(self, t=None):
        return time.strftime("%Y-%m-%d", time.gmtime(self.clock() if t is None else t))

    # -------------------------------------------------------------------------------------------- money
    def at_risk(self):
        """dollars that could still be lost: open positions less what their sold part brought, and orders"""
        return sum(max(0.0, p["cost"] - p["got"]) for p in self.pos.values()) + sum(o["usd"] for o in self.orders.values() if o["side"] == "BUY" and not o.get("freed"))

    def room(self):
        return min(self.c.max_usd, self.c.test_stop + self.realized) - self.at_risk()

    def killed(self):
        return os.path.exists(self.cfg.kill_file)

    def blocked(self):
        """why no order at all may leave now"""
        return self.halt or ("stopping" if self.stop.is_set() else "") or ("kill_file" if self.killed() else "")

    def refuse(self, x, now):
        """why this purchase of the paper bot is not repeated; "" = it is"""
        c = self.c
        why = self.blocked() or ("test_over" if self.over else "")
        if why:
            return why
        if x["g"] not in c.groups:
            return "group"
        if not -5 < now - x["t"] <= c.max_age_s:
            return "late"
        if x["id"] in self.seen:
            return "seen"
        if c.max_spread and not (x["bid"] is not None and x["ask"] - x["bid"] <= c.max_spread + 1e-9):
            return "spread"
        if c.max_apart and not (x["ap"] is not None and x["ap"] <= c.max_apart + 1e-9):
            return "old_trades"
        live = [*self.pos.values(), *(o for o in self.orders.values() if o["side"] == "BUY")]
        if any(p["cid"] == x["cid"] for p in live):
            return "held"
        if sum(p["ev"] == x["ev"] for p in live) >= c.per_event:
            return "event"
        if len(live) >= c.open_max:
            return "open_max"
        if sum(t > now - H for t in self.sent) >= c.orders_hour:
            return "orders_hour"
        ok = self.ok.get(self.kind(x), {})
        if ok.get("BUY") is False or c.sells and ok.get("SELL") is False:
            return "no_approval"
        return ""

    @staticmethod
    def kind(x):
        """markets of one kind share a contract: ordinary, neg-risk, and those of the exchange's protocol v2 (known by zeros inside the token number)"""
        return "v2" if int(x["tok"]) & V2_ZEROS == 0 else "nr" if x["nr"] else "std"

    # -------------------------------------------------------------------------------------------- purchases
    async def take(self, x):
        """One purchase of the paper bot. Everything up to the reservation happens without a pause, so two at once cannot use the same dollars."""
        now, c = self.clock(), self.c
        why, order = self.refuse(x, now), None
        if not why:
            order = size(x, c)
            need = reserve(order[1], x["rate"]) if order else 0.0
            why = "too_dear" if order is None else "room" if need > self.room() + 1e-9 else "wallet" if self.free is None or need + c.reserve_usd > self.free else ""
            if why == "room" and not self.at_risk() and not self.over:
                self.finish()
        if x["g"] in c.groups:
            self.j.log("mirror_seen", id=x["id"], g=x["g"], why=why or "sent", ask=x["ask"], cap=x["cap"], age_ms=round(1000 * (now - x["t"])))
            self.seen.append(x["id"])
        if why:
            return
        limit, usd = order
        o = {**{k: x[k] for k in ("g", "ev", "cid", "tok", "s", "out", "q", "ask", "rate", "nr", "tgt", "end")}, "side": "BUY", "limit": limit, "usd": need, "t": round(now, 2), "empty": 0}
        self.orders[x["id"]] = o
        self.sent.append(now)
        self.save()
        f = await self.send(x["id"], o, lambda: self.broker.place_fak(x["tok"], x["q"][:60], "BUY", limit, usd, max_spend=need, before_post=self.blocked))
        if f:
            self.bought(x["id"], f["size"], f["price"] * f["size"])

    async def send(self, oid, o, post):
        """Post an order that is already written down. A dict = filled; None = the order is gone, or nobody knows (then look_up finds out)."""
        try:
            f = await post()
        except OrderNotSent as e:
            self.j.log("order_suppressed", key=o["q"][:60], reason=str(e))
            self.drop(oid)
            return None
        except Exception as e:  # noqa: BLE001
            if getattr(e, "status", None) in (401, 403):         # refused at the door: nothing was created, and nothing else will be
                self.halt = "auth"
                self.j.log("broker_fatal", mode=self.cfg.mode, reason=f"HTTP {e.status}: биржа не принимает наши заявки, до перезапуска новых не будет")
                self.drop(oid)
            else:
                self.unclear(oid, o, type(e).__name__)
            return None
        if f:
            return f
        if self.broker.last_reject in NO_MATCH_CODES:            # nothing matched, nothing was created
            self.drop(oid)
        else:                                                    # "accepted, not matched yet" (sports hold a taker for a second), or refused in words we do not know
            self.unclear(oid, o, self.broker.last_reject)
        return None

    def drop(self, oid):
        o = self.orders.pop(oid, None)
        if o and o["side"] == "SELL" and o["pid"] in self.pos:
            self.pos[o["pid"]]["next"] = self.clock() + SALE_AGAIN_S
        self.save()

    def unclear(self, oid, o, why):
        o["next"] = o["t"] + LOOK_S[0]
        self.save()
        self.j.log("order_unclear", key=o["q"][:60], side=o["side"], why=str(why)[:80])

    async def look_up(self):
        """Orders without a clear answer: the exchange's list of our trades decides. Nothing in it for 45 s = nothing happened."""
        now = self.clock()
        for oid, o in [(k, o) for k, o in self.orders.items() if "next" in o and now >= o["next"]]:
            try:
                shares, usd = await self.broker.traded(o["tok"], o["cid"], o["side"], o["t"] - 3)
            except Exception as e:  # noqa: BLE001
                o["next"] = now + 30
                self.j.log("mirror_error", where="trades", error=f"{type(e).__name__} {e}"[:200])
                continue
            if oid not in self.orders:
                continue
            if shares > 0.01:
                self.j.log("order_found", key=o["q"][:60], side=o["side"], shares=round(shares, 4), usd=round(usd, 4), after_s=round(now - o["t"], 1))
                self.bought(oid, shares, usd) if o["side"] == "BUY" else self.sold(oid, shares, usd)
                continue
            age, o["empty"] = now - o["t"], o["empty"] + 1
            later = next((s for s in LOOK_S if s > age), None)
            if o.get("freed") or o["side"] == "SELL" and later is None:
                self.drop(oid)
            elif later is None and o["empty"] >= 3:
                o.update(freed=True, next=o["t"] + max(LAST_LOOK_S, age + 60))
                self.save()
            else:
                o["next"] = now + 10 if later is None else o["t"] + later

    def bought(self, oid, shares, usd):
        o, now = self.orders.pop(oid), self.clock()
        price = usd / shares
        fee = shares * o["rate"] * price * (1 - price)
        self.pos[oid] = {**{k: o[k] for k in ("g", "ev", "cid", "tok", "s", "out", "q", "ask", "rate", "nr", "tgt", "end")}, "t": round(now, 1), "n": round(shares, 6), "n0": round(shares, 6),
                         "price": round(price, 6), "cost": round(usd + fee, 6), "got": 0.0, "next": now + 5, "tries": 0}
        self.bets += 1
        if self.free is not None:
            self.free -= usd + fee
        self.save()
        self.j.log("fill", mode=self.cfg.mode, key=o["q"], side=o["out"], price=round(price, 4), size=round(shares, 4), fee=round(fee, 4), ts=int(now * 1000), ask=o["ask"], limit=o["limit"], g=o["g"], id=oid,
                   ms=round(1000 * (now - o["t"])))
        self.j.log("probe", mode=self.cfg.mode, text=f"куплено {shares:.4g} «{o['out']}» по {price:.3g} (бумага {o['ask']:.3g}) · {o['q'][:140]}")

    # -------------------------------------------------------------------------------------------- sales and payouts
    async def books(self, toks):
        out = {}
        for i in range(0, len(toks), 400):
            r = await self.http.post(CLOB + "/books", json=[{"token_id": t} for t in toks[i:i + 400]], timeout=20)
            r.raise_for_status()
            for b in r.json():
                out[b["asset_id"]] = {k: [(float(x["price"]), float(x["size"])) for x in b.get(k) or []] for k in ("bids", "asks")}
        return out

    async def exits(self):
        c, now = self.c, self.clock()
        hold = {k: p for k, p in self.pos.items() if c.sells and p["n"] >= 1 and now >= p["next"] and p["tries"] < MAX_SALES and "S|" + k not in self.orders}
        if not hold or self.blocked():
            return
        bk = await self.books(sorted({p["tok"] for p in hold.values()}))
        for k, p in hold.items():
            b = bk.get(p["tok"])
            if not b or k not in self.pos:
                continue
            bid, ask = max((x for x, _ in b["bids"]), default=None), min((x for x, _ in b["asks"]), default=None)
            p["bid"], floor = bid, exit_floor(p, bid, ask, self.clock(), c)
            if floor is None:
                continue
            whole = int(p["n"] + 1e-6)
            n = min(whole, int(sum(q for x, q in b["bids"] if x >= floor - 1e-9)))
            if n >= min(c.min_shares, whole):
                await self.sell(k, p, n, floor)

    async def sell(self, k, p, n, floor):
        oid, now = "S|" + k, self.clock()
        p["tries"] += 1
        self.orders[oid] = o = {"side": "SELL", "pid": k, "q": p["q"], "tok": p["tok"], "cid": p["cid"], "n": n, "limit": floor, "usd": 0.0, "t": round(now, 2), "empty": 0}
        self.save()
        f = await self.send(oid, o, lambda: self.broker.place_fak_sell(p["tok"], p["q"][:60], p["out"], floor, n, before_post=self.blocked))
        if f:
            self.sold(oid, f["size"], f["price"] * f["size"])
        elif oid in self.orders and self.broker.last_reject in ("not_enough_balance", "no_allowance"):          # refused in so many words: nothing was sold
            why = self.broker.last_reject
            self.drop(oid)
            if why == "no_allowance":
                self.ok.setdefault(self.kind(p), {})["SELL"] = False
                p["tries"] = MAX_SALES                           # it waits for the payout
                self.j.log("mirror_error", where="sale", error="the wallet has not let the exchange move these shares: kept to the payout")
            elif now > p["t"] + 60:                              # before that the purchase may still be settling on chain
                await self.recount(k, p)

    async def recount(self, k, p):
        """The wallet holds fewer shares than this bot believes: a sale it never heard of, or a fee taken in shares. The exchange's own numbers decide."""
        shares, usd = await self.broker.traded(p["tok"], p["cid"], "SELL", p["t"])
        have = (await self.broker.balance_of(p["tok"]))[0]
        self.j.log("mirror_recount", key=p["q"][:60], n=p["n"], sold=round(shares, 4), have=round(have, 4))
        if k not in self.pos:
            return
        if shares > p["n0"] - p["n"] + 0.01:
            price = usd / shares
            p["got"] = round(usd - shares * p["rate"] * price * (1 - price), 6)
        p["n"] = round(min(p["n"], p["n0"] - shares, have), 6)
        if p["n"] < 1:
            self.close(k, "продано")
        else:
            self.save()

    def sold(self, oid, shares, usd):
        o = self.orders.pop(oid)
        p, now = self.pos.get(o["pid"]), self.clock()
        if p is None:
            self.save()
            return
        price = usd / shares
        fee = shares * p["rate"] * price * (1 - price)
        p["n"], p["got"], p["next"] = round(max(0.0, p["n"] - shares), 6), round(p["got"] + usd - fee, 6), now + 5
        self.j.log("mirror_sale", key=p["q"][:60], id=o["pid"], shares=round(shares, 4), price=round(price, 4), fee=round(fee, 4), floor=o["limit"], left=p["n"], held_h=round((now - p["t"]) / H, 1))
        if p["n"] < 1:                                           # less than a share cannot be sold: counted as nothing
            self.close(o["pid"], "продано")
        else:
            self.save()

    def close(self, k, how):
        p = self.pos.pop(k)
        pnl, day = p["got"] - p["cost"], self.day()
        self.realized += pnl
        self.lost += pnl < 0
        self.by_day[day] = round(self.by_day.get(day, 0.0) + pnl, 6)
        self.save()
        self.j.log("settle", mode=self.cfg.mode, key=p["q"][:140], winner=how, side=p["out"], shares=p["n0"], cost=round(p["cost"], 4), payoff=round(p["got"], 4), pnl=round(pnl, 4), g=p["g"], id=k,
                   held_h=round((self.clock() - p["t"]) / H, 1), paper_ask=p["ask"], price=p["price"], total=round(self.realized, 4))
        if self.room() < reserve(MIN_USD, 0.05) and not self.at_risk() and not self.over:
            self.finish()

    def finish(self):
        """The test money is gone: nothing is bought any more, not even after a restart; a new test_since is a human's decision."""
        self.over = True
        self.save()
        self.j.log("kill", mode=self.cfg.mode, reason=f"деньги теста закончились: {self.realized:+.2f}$ (предел −{self.c.test_stop:g}$)")

    async def results(self):
        """Markets that are decided pay out by themselves; here they are only counted."""
        by = {}
        for k, p in self.pos.items():
            by.setdefault(p["cid"], []).append(k)
        ids = list(by)
        for i in range(0, len(ids), 40):
            r = await self.http.get(GAMMA + "/markets", params={"condition_ids": ids[i:i + 40], "closed": "true", "limit": 40}, timeout=30)
            r.raise_for_status()
            for m in r.json():
                px = m.get("outcomePrices")
                px = [float(v) for v in (json.loads(px) if isinstance(px, str) else px or [])]
                if not m.get("closed") or len(px) != 2 or sorted(px) not in ([0.0, 1.0], [0.5, 0.5]):
                    continue
                for k in by.get(m.get("conditionId"), []):
                    p = self.pos.get(k)
                    if p and "S|" + k not in self.orders:
                        p["got"] = round(p["got"] + p["n"] * px[p["s"]], 6)
                        self.close(k, "выиграла" if px[p["s"]] == 1 else "проиграла" if px[p["s"]] == 0 else "пополам")

    # -------------------------------------------------------------------------------------------- loops
    async def wallet(self):
        self.free = await self.broker.free_usd()

    async def approvals(self, x):
        """May the exchange take our dollars and our shares on this kind of market? Asked with the token of the first purchase there, before its order; a "no" again after an hour."""
        k, now = self.kind(x), self.clock()
        had = self.ok.get(k)
        if had and (had.get("BUY") and had.get("SELL") or now - had["t"] < H):
            return
        try:
            got = await asyncio.wait_for(self.broker.approved(x["tok"], x["nr"]), 5)
        except Exception as e:  # noqa: BLE001
            self.j.log("mirror_error", where="approvals", error=f"{type(e).__name__} {e}"[:200])
            got = {}                                             # not known: the order itself will tell
        self.ok[k] = {**got, "t": now}
        self.j.log("mirror_approvals", market=k, **got)

    async def tail(self):
        """The new lines of the paper bot, from the moment this process started."""
        path, pos, rest = os.path.join(self.c.dir, FILE), None, b""
        while not self.stop.is_set():
            try:
                end = os.path.getsize(path)
            except OSError:
                end = 0
            if pos is None or end < pos:                         # the start, or another file
                pos, rest = (end if pos is None else 0), b""
            if end > pos:
                with open(path, "rb") as f:
                    f.seek(pos)
                    rest += f.read(end - pos)
                pos = end
                *lines, rest = rest.split(b"\n")
                for line in lines:
                    if line.strip():
                        self.line(line)
            await self.nap(TAIL_S)

    def line(self, line):
        try:
            x = read_buy(line.decode())
        except ValueError as e:
            self.j.log("mirror_error", where="line", error=str(e)[:200])
            return

        async def go():
            if x["g"] in self.c.groups and -5 < self.clock() - x["t"] <= self.c.max_age_s:
                await self.approvals(x)
            await self.take(x)
        t = asyncio.create_task(go())
        self.jobs.add(t)
        t.add_done_callback(self.done)

    def done(self, t):
        self.jobs.discard(t)
        if not t.cancelled() and t.exception():
            e = t.exception()
            log.error("purchase failed", exc_info=e)
            self.j.log("mirror_error", where="purchase", error=repr(e)[:200])

    async def nap(self, s):
        try:
            await asyncio.wait_for(self.stop.wait(), max(0.0, s))
        except asyncio.TimeoutError:
            pass

    async def every(self, name, s, fn):
        while not self.stop.is_set():
            try:
                await fn()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.exception("%s failed", name)
                self.j.log("mirror_error", where=name, error=f"{type(e).__name__} {e}"[:200])
            await self.nap(s)

    async def status(self):
        self.j.log("status", open_worst=round(self.at_risk(), 2), open=len(self.pos), orders=len(self.orders), room=round(self.room(), 2), realized=round(self.realized, 2), bets=self.bets, lost=self.lost,
                   free=None if self.free is None else round(self.free, 2), why=self.blocked() or ("test_over" if self.over else ""))

    async def run(self, seconds=None):
        import httpx
        c = self.c
        if self.over and not self.pos and not self.orders:
            self.j.log("mirror_refused", reason="деньги теста закончились")
            return
        own = self.http is None
        if own:
            self.http = httpx.AsyncClient(headers={"User-Agent": UA})
        if seconds:
            asyncio.get_running_loop().call_later(seconds, self.stop.set)
        try:
            await self.broker.start()
            await self.wallet()
            self.j.log("start", mode=self.cfg.mode, mirror=c.dir, groups=c.groups, shares=c.shares, usd=c.usd, max_usd=c.max_usd, test_stop=c.test_stop, since=c.test_since, open=len(self.pos), total=round(self.realized, 4),
                       free=round(self.free, 2))
            ts = [asyncio.create_task(x) for x in (self.tail(), self.every("orders", 1, self.look_up), self.every("exits", c.exit_every_s, self.exits), self.every("results", c.results_s, self.results),
                                                   self.every("wallet", 300, self.wallet), self.every("status", 300, self.status))]
            await self.stop.wait()
            if self.jobs:                                        # an order on its way gets its answer
                await asyncio.wait(self.jobs, timeout=15)
            for t in ts:
                t.cancel()
            await asyncio.gather(*ts, return_exceptions=True)
        finally:
            self.save()
            if own:
                await self.http.aclose()
        self.j.log("stopped", mode=self.cfg.mode, open=len(self.pos), total=round(self.realized, 4))


__all__ = ["Config", "LiveGateError", "Mirror", "MirrorCfg", "MirrorTaker", "PaperTaker", "exit_floor", "load_config", "reserve", "size"]
