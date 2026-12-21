import json, os, time, urllib.parse, urllib.request

KEY = os.environ.get("G2B_KEY", "")
BASE = "https://apis.data.go.kr/1230000"


def call(path, params, tries=5):
    q = {"serviceKey": KEY, "type": "json", **params}
    url = f"{BASE}/{path}?" + urllib.parse.urlencode(q)
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                txt = r.read().decode("utf-8", "replace")
            d = json.loads(txt)
            if "response" in d:
                h = d["response"]["header"]
                if h.get("resultCode") != "00":
                    raise RuntimeError(f"{h}")
                return d["response"]["body"]
            raise RuntimeError(txt[:300])
        except Exception as e:  # noqa
            last = e
            if "입력범위" in str(e) or "SERVICE_KEY" in str(e):
                raise
            time.sleep(2 + i * 2)
    raise RuntimeError(f"failed {path}: {last}")


def items(body):
    it = body.get("items") or []
    if isinstance(it, dict):
        it = it.get("item", [])
        if isinstance(it, dict):
            it = [it]
    return it


def fetch_all(path, params, rows=999):
    out, page = [], 1
    while True:
        b = call(path, {**params, "numOfRows": rows, "pageNo": page})
        its = items(b)
        out += its
        tot = int(b.get("totalCount", 0))
        if page * rows >= tot or not its:
            return out
        page += 1
