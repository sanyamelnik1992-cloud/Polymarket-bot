import json, os, time, urllib.request, urllib.parse, sys
BASE = '/private/tmp/claude-501/s/439239089489/scratchpad/research5/events'
CACHE = BASE + '/cache'
os.makedirs(CACHE, exist_ok=True)
UAS = [{'User-Agent': 'research-client', 'Accept': 'application/json'}, {'User-Agent': 'Mozilla/5.0 (compatible; research-client)', 'Accept': 'application/json, text/plain, */*', 'Accept-Language': 'en'}]
_last = [0.0]
def get(url, params=None, sleep=0.25, nocache=False):
    full = url + ('?' + urllib.parse.urlencode(params) if params else '')
    ck = full.replace('https://','').replace('/','_').replace('?','_').replace('&','_').replace('=','-').replace(',','_')[:200]
    fn = os.path.join(CACHE, ck + '.json')
    if os.path.exists(fn) and not nocache:
        try: return json.load(open(fn))
        except Exception: pass
    d = time.time() - _last[0]
    if d < sleep: time.sleep(sleep - d)
    data = None
    for hdr in UAS:
        req = urllib.request.Request(full, headers=hdr)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.loads(r.read().decode())
            break
        except Exception as e:
            print('ERR', full[:150], repr(e)[:150], file=sys.stderr)
            if '406' not in repr(e): break
    if data is None:
        _last[0] = time.time(); return None
    _last[0] = time.time()
    json.dump(data, open(fn,'w'))
    return data
G = 'https://gamma-api.polymarket.com'
C = 'https://clob.polymarket.com'
D = 'https://data-api.polymarket.com'
