"""The falls of the best prices, told at once (reports/184).

"Ловушки: во время игры" asks the best prices of all markets in play twice a second (PollFeed), so a bid went 0.6 - 1.7 s after the price had gone. 26 Dec 2026, 01:44:20.100 UTC, NFL, "first
quarter over / under 7.5": a score, everybody else takes his bids away, the best price falls from 27 to 13 cents; 999 ms later somebody buys the other side for 94 cents: our 166 shares at 6 cents,
worth nothing. On two hours of recorded books (2 112 markets) bids that went after 0.6 s and the way bought five times and lost $48, those that went after 50 ms bought twice and lost $20, and both
rested at 53 of the same 56 moments at which a taker's order ran 6 cents or more through a book.
The markets of an evening with NBA and NFL games send 2 600 - 5 000 messages a second, a score many more at once: too much for the loop that sends the orders. So a process of its own, without keys,
reads the stream and says one thing only: "the best price of this market has fallen under a line". It reads the connection itself, all that has come at a time: the library took 81 microseconds
of the server's processor for a message, 40 % of a core, its expression to find the prices another 6; here both together take about 6.

    w = Watch(lines, on_fall)                lines = the prices under which a bid has to go; on_fall(id, best bid, best ask) of the YES token
    w.want({id: (yes token, no token)})      what to follow from now on (id = the condition id)
    await w.run()                            until w.stop; the process is started again when it ends
    w.ok()                                   does it hear the exchange now? Without it the prices asked twice a second pull the bids, later

The process itself: python -m pmbot.bot.watch p0.05 0.3 0.24 0.21 (p = the patience, in seconds; t<folder> = write down what it hears, `Tape`). In: "+ id yes no", "- id", "." = the end of a list. Out: "F id bid ask" = a fall, "H age lag markets messages" every second."""
import asyncio
import base64
import collections
import hashlib
import heapq
import json
import logging
import os
import select
import socket
import ssl
import sys
import time
from urllib.parse import urlsplit

from ..config import WS_CLOB_MARKET

log = logging.getLogger("pmbot.watch")
PATIENCE_S = 0.05          # after a score the quotes flicker: 0.56 -> 0.34 -> 0.53 within 6 ms. Without it twice as many bids go and come back, and they buy no less.
                           # In the short markets of coins (reports/200) nobody holds a taker's order back: there a bid goes at the first word (`traps.patience_s` = 0)
HIT_S = 0.03               # a fall that comes with a trade is no flicker of quotes: no patience (reports/202). A trade heard so shortly before the fall belongs to it
BEAT_S = 3.0               # so long without its word (one a second) and the process is not believed any more
SLEEP_S = 0.002            # what comes within this time is read together
SILENT_S = 20.0            # a connection that carries something and says nothing for so long is dead
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


class Falls:
    """From the best prices to the falls. `lines` = the prices under which a bid has to go; a side that has come back above a line is told again when it falls again."""

    def __init__(self, lines, tell, later, patience=PATIENCE_S, mono=time.monotonic):
        self.lines, self.tell, self.later, self.patience, self.mono = sorted(lines, reverse=True), tell, later, patience, mono
        self.top, self.told, self.due, self.hit = {}, {}, set(), {}

    def level(self, v):
        return sum(v < x - 1e-9 for x in self.lines)

    def on_best(self, i, b, a):
        self.top[i] = (b, a)
        for s, v in ((0, b), (1, 1 - a)):
            k, n = (i, s), self.level(v)
            if n < self.told.get(k, 0):
                self.told[k] = n
            elif n > self.told.get(k, 0) and k not in self.due:
                if self.patience <= 0 or self.mono() - self.hit.get(i, -1e9) < HIT_S:
                    self.look(k)
                    continue
                self.due.add(k)
                self.later(self.patience, self.look, k)

    def on_trade(self, i):
        """Somebody has traded in this market: a fall that waits for its patience is told now."""
        self.hit[i] = self.mono()
        for s in (0, 1):
            if (i, s) in self.due:
                self.look((i, s))

    def look(self, k):
        self.due.discard(k)
        t = self.top.get(k[0])
        if t is None:
            return
        n = self.level(t[0] if k[1] == 0 else 1 - t[1])
        if n > self.told.get(k, 0):
            self.told[k] = n
            self.tell(k[0], *t)

    def forget(self, i):
        self.top.pop(i, None)
        self.hit.pop(i, None)
        for s in (0, 1):
            self.told.pop((i, s), None)


class Line:
    """A WebSocket connection, only what the public market stream needs: text out, everything that has arrived in."""
    GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, url=WS_CLOB_MARKET, timeout=10.0, context=None):
        u = urlsplit(url)
        tls = u.scheme == "wss"
        s = socket.create_connection((u.hostname, u.port or (443 if tls else 80)), timeout=timeout)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.s = s = (context or ssl.create_default_context()).wrap_socket(s, server_hostname=u.hostname) if tls else s
            key = base64.b64encode(os.urandom(16))
            s.sendall(f"GET {u.path or '/'} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key.decode()}\r\nSec-WebSocket-Version: 13\r\n"
                      f"User-Agent: research-client/1.0\r\n\r\n".encode())
            got = b""
            while b"\r\n\r\n" not in got:
                x = s.recv(4096)
                if not x or len(got) > 65536:
                    raise ConnectionError("no answer")
                got += x
            top, _, self.buf = got.partition(b"\r\n\r\n")
            if b" 101" not in top.split(b"\r\n")[0] or base64.b64encode(hashlib.sha1(key + self.GUID).digest()) not in top:
                raise ConnectionError(f"refused: {top[:80]!r}")
            s.setblocking(False)
        except BaseException:
            s.close()
            raise
        self.part, self.timeout = [], timeout

    def fileno(self):
        return self.s.fileno()

    def send(self, data, op=1):
        """One frame; the sender has to mask what he sends."""
        b, m = data if isinstance(data, bytes) else data.encode(), os.urandom(4)
        n = len(b)
        size = bytes([128 | n]) if n < 126 else b"\xfe" + n.to_bytes(2, "big") if n < 65536 else b"\xff" + n.to_bytes(8, "big")
        x = (int.from_bytes(b, "big") ^ int.from_bytes((m * (n // 4 + 1))[:n], "big")).to_bytes(n, "big")
        self.s.settimeout(self.timeout)
        try:
            self.s.sendall(bytes([128 | op]) + size + m + x)
        finally:
            self.s.setblocking(False)

    def read(self):
        """The messages that have come (bytes), oldest first. Raises when the connection is over."""
        got, n = [self.buf], 0
        while n < 2 ** 23:                                     # the first books of thousands of markets are many megabytes: in steps
            try:
                x = self.s.recv(2 ** 18)
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                break
            if not x:
                raise ConnectionError("closed")
            got.append(x)
            n += len(x)
        b, i, end, out = b"".join(got) if len(got) > 1 else self.buf, 0, sum(map(len, got)), []
        while end - i >= 2:
            op, size, j = b[i], b[i + 1] & 127, i + 2
            if size == 126:
                size, j = int.from_bytes(b[i + 2:i + 4], "big"), i + 4
            elif size == 127:
                size, j = int.from_bytes(b[i + 2:i + 10], "big"), i + 10
            if j > end or end - j < size:
                break
            x, i = b[j:j + size], j + size
            if op == 129:                                      # a whole text, nearly always
                out.append(x)
            elif op & 15 in (0, 1, 2):
                self.part.append(x)
                if op & 128:
                    out.append(b"".join(self.part))
                    self.part = []
            elif op & 15 == 9:
                self.send(x, 10)
            elif op & 15 == 8:
                raise ConnectionError("closed by the exchange")
        self.buf = b[i:]
        return out

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


class Tape:
    """What this process hears, written down for the research: the recorders of 26 Dec took the same stream a second and a third time, 55 of 126 Mbit/s of the server, and all bids went later (reports/203).
    A file an hour, <folder>/<yyyymmddhh>.csv: "M,ms,n,id,yes token,no token" = market n of this file; "Q,ms,heard,n,bid,ask" = its best prices changed (ms = the clock of the exchange, heard = ours);
    "T,ms,heard,n,0 / 1 = the token the taker traded,BUY / SELL,price,size". Files older than `KEEP_S` go. A full disk or a broken file ends the writing, never the process."""
    KEEP_S, EVERY_S = 3 * 86400, 1.0

    def __init__(self, folder, wall=time.time, mono=time.monotonic):
        self.folder, self.wall, self.mono, self.out, self.n, self.f, self.hour, self.at, self.off = folder, wall, mono, [], {}, None, None, 0.0, False

    def number(self, i, t):
        n = self.n.get(i)
        if n is None:
            n = self.n[i] = len(self.n) + 1
            self.out.append(f"M,{self.wall() * 1000:.0f},{n},{i},{t[0]},{t[1]}\n")
        return n

    def quote(self, i, t, ms, b, a):
        if not self.off:
            self.out.append(f"Q,{ms},{self.wall() * 1000:.0f},{self.number(i, t)},{b:g},{a:g}\n")

    def trade(self, i, t, e):
        if not self.off:
            self.out.append(f"T,{e.get('timestamp')},{self.wall() * 1000:.0f},{self.number(i, t)},{int(e.get('asset_id') == t[1])},{e.get('side')},{e.get('price')},{e.get('size')}\n")

    def flush(self):
        if self.off or self.mono() - self.at < self.EVERY_S:
            return
        self.at = self.mono()
        try:
            if self.out:
                if self.f is None:
                    os.makedirs(self.folder, exist_ok=True)
                    self.hour = time.strftime("%Y%m%d%H", time.gmtime(self.wall()))
                    self.f = open(os.path.join(self.folder, self.hour + ".csv"), "ab", buffering=0)
                self.f.write("".join(self.out).encode())
                self.out = []
            if self.f is not None and time.strftime("%Y%m%d%H", time.gmtime(self.wall())) != self.hour:
                self.f.close()
                self.f, self.n = None, {}                      # the next file says its markets again
                for x in os.listdir(self.folder):
                    x = os.path.join(self.folder, x)
                    if x.endswith(".csv") and self.wall() - os.path.getmtime(x) > self.KEEP_S:
                        os.remove(x)
        except OSError as e:
            log.warning("tape: %s", repr(e)[:160])
            self.off, self.out = True, []


class Stream:
    """The best prices of the wanted markets from one connection -> on_best(id, bid, ask), only when they changed; with `on_trade` also every trade -> on_trade(id)."""

    def __init__(self, on_best, connect=Line, mono=time.monotonic, wall=time.time, on_trade=None):
        self.on_best, self.on_trade, self.connect, self.mono, self.wall = on_best, on_trade, connect, mono, wall
        self.ids, self.yes, self.last, self.sent = {}, {}, {}, {}      # id -> tokens; id (bytes) -> how its yes token is written; -> the piece of text with its prices; id -> tokens the exchange was asked for
        self.ws, self.heard, self.lag, self.lag_at, self.pinged = None, 0.0, 0.0, -1e18, 0.0
        self.stats, self.retry_at, self.back, self.asked, self.second, self.tape = collections.Counter(), 0.0, 1.0, 0.0, set(), None

    def want(self, ids):
        self.ids = dict(ids)
        self.yes = {i.encode(): b'"asset_id":"%s"' % t[0].encode() for i, t in ids.items()}
        self.last = {i: x for i, x in self.last.items() if i in self.yes}
        self.second = {t[1].encode() for t in ids.values()}

    def tokens(self, xs):
        """What to ask the exchange for. A message about prices names both tokens of its market and comes once, however many of them we ask for; a trade comes only under the token that the taker traded."""
        xs = list(xs)
        return [x[0] for x in xs] + ([x[1] for x in xs] if self.on_trade is not None else [])

    def age(self):
        return self.mono() - self.heard if self.ws is not None else 1e6 if self.ids else 0.0

    def tend(self):
        """The connection: opened, told what we want, kept alive, given up."""
        now = self.mono()
        if self.ws is None:
            if self.ids and now >= self.retry_at:
                try:
                    self.sent = dict(self.ids)
                    self.ws = self.connect()
                    self.ws.send(json.dumps({"assets_ids": self.tokens(self.sent.values()), "type": "market"}))
                    self.heard = self.pinged = self.asked = self.mono()
                    self.stats["connected"] += 1
                except Exception as e:  # noqa: BLE001
                    self.lost(e)
            return
        try:
            if now - self.heard > SILENT_S:
                raise ConnectionError("silent")
            if now - self.asked >= 1:
                self.asked = now
                for word, xs in (("subscribe", {i: x for i, x in self.ids.items() if i not in self.sent}), ("unsubscribe", {i: x for i, x in self.sent.items() if i not in self.ids})):
                    if xs:
                        self.ws.send(json.dumps({"assets_ids": self.tokens(xs.values()), "operation": word}))
                self.sent = dict(self.ids)
            if now - self.pinged >= 8:
                self.pinged = now
                self.ws.send("PING")
        except Exception as e:  # noqa: BLE001
            self.lost(e)

    def lost(self, e):
        log.warning("stream: %s", repr(e)[:160])
        self.stats["lost"] += 1
        if self.ws is not None:
            self.ws.close()
        self.back = 1.0 if self.mono() - self.asked > 60 else min(20.0, self.back * 2)
        self.ws, self.last, self.retry_at = None, {}, self.mono() + self.back

    def read(self):
        if self.ws is None:
            return
        try:
            got = self.ws.read()
        except Exception as e:  # noqa: BLE001
            self.lost(e)
            return
        if got:
            self.heard = self.mono()
            self.stats["messages"] += len(got)
            if self.heard - self.lag_at > 0.2:
                m = got[-1]
                k = m.rfind(b'"timestamp":"')
                if k >= 0 and m[k + 13:k + 26].isdigit():
                    self.lag, self.lag_at = self.wall() - int(m[k + 13:k + 26]) / 1000, self.heard
            for m in got:
                self.message(m)

    def message(self, m):
        """{"market":"0x...","price_changes":[{"asset_id":"...", ... ,"best_bid":"0.23","best_ask":"0.24", ...}, ...], ...}: read by its places, whatever looks different by the parser."""
        if m[:11] == b'{"market":"' and m[79:94] == b'"price_changes"':
            i = m[11:77]
            t = self.yes.get(i)
            if t is None:
                return
            k = m.rfind(t)                                     # the last word about this token counts
            k = m.find(b'"best_bid":"', k) if k >= 0 else -1
            if k < 0:
                return
            x = m[k:k + 42]
            if self.last.get(i) == x:                          # nine of ten messages change nothing at the top of the book
                return
            self.last[i] = x
            a = x.split(b'"')                                  # '', best_bid, :, 0.23, ',', best_ask, :, 0.24
            if len(a) > 7 and a[5] == b"best_ask":
                i, b, a = i.decode(), float(a[3] or 0), float(a[7] or 1)
                self.on_best(i, b, a)
                if self.tape is not None:
                    k = m.rfind(b'"timestamp":"')
                    self.tape.quote(i, self.ids[i], m[k + 13:k + 26].decode() if k >= 0 else "", b, a)
            return
        if m[:1] not in (b"{", b"["):                          # PONG
            return
        if len(m) > 4096 and self.known(m):
            return
        d = json.loads(m)
        for e in d if isinstance(d, list) else [d]:
            i = str(e.get("market"))
            t = self.ids.get(i)
            if t is None:
                continue
            if e.get("event_type") == "last_trade_price":
                if self.on_trade is not None:
                    self.stats["trades"] += 1
                    self.on_trade(i)
                    if self.tape is not None:
                        self.tape.trade(i, t, e)
                continue
            if e.get("event_type") == "book" and e.get("asset_id") == t[0]:
                b, a = max((float(x["price"]) for x in e.get("bids") or []), default=0.0), min((float(x["price"]) for x in e.get("asks") or []), default=1.0)
            else:
                x = [x for x in e.get("price_changes") or [] if x.get("asset_id") == t[0]]
                if not x:
                    continue
                self.stats["parsed"] += 1
                b, a = float(x[-1].get("best_bid") or 0), float(x[-1].get("best_ask") or 1)
            self.last.pop(i.encode(), None)
            self.on_best(i, b, a)
            if self.tape is not None:
                self.tape.quote(i, t, e.get("timestamp") or "", b, a)

    def known(self, m):
        """Books of second tokens only (they come in the order in which the tokens were asked for): the first ones say the same, and 700 of them take 80 ms to read."""
        k = [x + 12 for x in (m.find(b'"asset_id":"'), m.rfind(b'"asset_id":"')) if x >= 0]
        return len(k) == 2 and all(m[x:m.find(b'"', x)] in self.second for x in k)


def follow(lines, inp, write, stream=None, sleep=time.sleep, mono=time.monotonic, patience=PATIENCE_S, tape=None):
    """The process: `inp` = the file number of the bot's words, `write` takes ours. Ends when the bot is gone."""
    due, ids, rest, beat, n = [], {}, b"", 0.0, 0
    falls = Falls(lines, lambda i, b, a: write(f"F {i} {b:g} {a:g}\n"), lambda s, f, k: heapq.heappush(due, (mono() + s, len(due), k)), patience, mono)
    st = stream or Stream(None)
    st.on_best, st.on_trade, st.tape = falls.on_best, falls.on_trade if patience > 0 else None, tape
    while True:
        wait = 0.25 if not due else max(0.0, min(0.25, due[0][0] - mono()))
        r = select.select([inp] + ([st.ws] if st.ws is not None else []), [], [], wait)[0]
        if inp in r:
            x = os.read(inp, 2 ** 20)
            if not x:
                return
            *got, rest = (rest + x).split(b"\n")
            for a in (g.decode().split() for g in got):
                if a[:1] == ["+"]:
                    ids[a[1]] = (a[2], a[3])
                elif a[:1] == ["-"]:
                    ids.pop(a[1], None)
                elif a == ["."]:
                    for i in [i for i in st.ids if i not in ids]:
                        falls.forget(i)
                    st.want(ids)
        st.read()
        while due and due[0][0] <= mono():
            falls.look(heapq.heappop(due)[2])
        st.tend()
        if mono() - beat >= 1:
            beat = mono()
            write(f"H {min(st.age(), 9999):.2f} {st.lag if beat - st.lag_at < 5 else 0:.3f} {len(st.ids)} {st.stats['messages']}\n")
            if tape is not None:
                tape.flush()
        sleep(SLEEP_S)


def main(argv):
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        wait, tape = next((float(x[1:]) for x in argv if x.startswith("p")), PATIENCE_S), next((x[1:] for x in argv if x.startswith("t")), None)
        follow([float(x) for x in argv if x[:1] not in "pt"], sys.stdin.fileno(), lambda s: (sys.stdout.write(s), sys.stdout.flush()), patience=wait, tape=Tape(tape) if tape else None)
    except (KeyboardInterrupt, BrokenPipeError):               # a stop of the unit reaches every process of it
        pass


# ------------------------------------------------------------------------------------------------ the side of the bot
class Watch:
    LATE_S = 2.0           # the stream is so far behind the clock of the exchange: it is late, not only quiet

    def __init__(self, lines, on_fall, cmd=None, mono=time.monotonic, patience=PATIENCE_S, tape=None):
        self.on_fall, self.mono = on_fall, mono
        self.cmd = cmd or [sys.executable, "-m", "pmbot.bot.watch", *([f"t{tape}"] if tape else []), f"p{patience:g}", *(f"{x:g}" for x in lines)]
        self.ids, self.told, self.proc, self.stop = {}, set(), None, False
        self.stats, self.beat = collections.Counter(), (-1e9, 0.0, 0.0, 0, 0)      # when; age, lag, markets, messages
        self.born = 0.0

    def ok(self):
        t, age, lag, n, _ = self.beat
        return self.mono() - t < BEAT_S and age < BEAT_S and lag < self.LATE_S and n > 0

    def want(self, ids):
        self.ids = ids
        if self.proc is None:
            return
        if self.mono() - max(self.born, self.beat[0]) > 30:    # it hangs: run() starts another one
            self.stats["hung"] += 1
            self.born = self.mono()
            self.proc.kill()
            return
        new, off = [i for i in ids if i not in self.told], [i for i in self.told if i not in ids]
        if new or off:
            self.proc.stdin.write("".join([*(f"- {i}\n" for i in off), *(f"+ {i} {ids[i][0]} {ids[i][1]}\n" for i in new), ".\n"]).encode())
            self.told = set(ids)

    def line(self, raw):
        a = raw.split()
        if a[:1] == ["F"] and len(a) == 4:
            self.stats["falls"] += 1
            self.on_fall(a[1], float(a[2]), float(a[3]))
        elif a[:1] == ["H"] and len(a) == 5:
            self.beat = (self.mono(), float(a[1]), float(a[2]), int(a[3]), int(a[4]))

    def report(self):
        return dict(self.stats, ok=self.ok(), lag=self.beat[2], markets=self.beat[3], messages=self.beat[4])

    async def run(self):
        back = 1.0
        while not self.stop:
            t = self.mono()
            try:                                               # its environment has none of the keys of the bot
                self.proc = await asyncio.create_subprocess_exec(*self.cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, cwd=ROOT,
                                                                 env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TZ")})
                self.told, self.born = set(), self.mono()
                self.stats["starts"] += 1
                self.want(self.ids)
                async for raw in self.proc.stdout:
                    self.line(raw.decode())
            except Exception as e:  # noqa: BLE001  (the bids are still guarded by the prices asked twice a second)
                self.stats["errors"] += 1
                log.warning("watch: %s", repr(e)[:200])
            finally:
                await self.end()
            if not self.stop:
                back = 1.0 if self.mono() - t > 60 else min(30.0, back * 2)
                await asyncio.sleep(back)

    async def end(self):
        p, self.proc = self.proc, None
        self.beat = (-1e9, 0.0, 0.0, 0, 0)
        if p is not None and p.returncode is None:
            try:
                p.kill()
                await p.wait()
            except ProcessLookupError:
                pass


if __name__ == "__main__":
    main(sys.argv[1:])
