#!/usr/bin/env python3
"""Oddiy yuklama generatori (faqat standart kutubxona).

Misollar:
  python3 tools/loadtest.py http://localhost:8080/ -n 300 -c 10
  python3 tools/loadtest.py http://localhost:8080/orders -n 100 -c 20 --post '{"item":"olma","qty":1}'
  python3 tools/loadtest.py "http://localhost:8080/work?ms=20" "http://localhost:8080/work?ms=400" -n 200 -c 12
  python3 tools/loadtest.py http://localhost:8080/ -n 200 --by-header X-App-Version   # versiyalar bo'yicha
"""
import argparse, collections, json, random, statistics, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

def one(url, body, timeout, by_header=None):
    req = urllib.request.Request(url, data=body, method="POST" if body else "GET",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, text, hdr = r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        code, text, hdr = e.code, e.read(), e.headers
    except Exception as e:
        code, text, hdr = type(e).__name__, b"", {}
    dt = (time.perf_counter() - t0) * 1000
    if by_header:
        return code, dt, (hdr.get(by_header) or "?") if hdr else "?"
    try:
        host = json.loads(text).get("host")
    except Exception:
        host = None
    return code, dt, host

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="+", help="bir nechta URL berilsa, har so'rov uchun tasodifiy tanlanadi")
    ap.add_argument("-n", type=int, default=100, help="jami so'rovlar soni")
    ap.add_argument("-c", type=int, default=10, help="bir vaqtdagi so'rovlar soni")
    ap.add_argument("--post", help="POST so'rov tanasi (JSON)")
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--by-header", help="natijalarni shu javob sarlavhasi bo'yicha guruhlash (masalan, X-App-Version)")
    a = ap.parse_args()
    body = a.post.encode() if a.post else None
    t0 = time.perf_counter()
    with ThreadPoolExecutor(a.c) as ex:
        res = list(ex.map(lambda _: one(random.choice(a.urls), body, a.timeout, a.by_header), range(a.n)))
    total = time.perf_counter() - t0
    lat = sorted(r[1] for r in res)
    q = lambda p: lat[min(len(lat) - 1, int(p * len(lat)))]
    print(f"So'rovlar: {a.n}, parallel: {a.c}, vaqt: {total:.1f} s, tezlik: {a.n / total:.1f} so'rov/s")
    print("Javob kodlari:", dict(collections.Counter(str(r[0]) for r in res)))
    print(f"Kechikish (ms): o'rtacha {statistics.mean(lat):.0f} | p50 {q(.5):.0f} | p95 {q(.95):.0f} | maks {lat[-1]:.0f}")
    if a.by_header:
        groups = collections.defaultdict(collections.Counter)
        for code, _, key in res:
            groups[key][str(code)] += 1
        print(f"{a.by_header} bo'yicha:", {k: dict(v) for k, v in sorted(groups.items())})
    else:
        hosts = collections.Counter(r[2] for r in res if r[2])
        if hosts:
            print("Javob bergan nusxalar:", dict(hosts.most_common()))

if __name__ == "__main__":
    main()
