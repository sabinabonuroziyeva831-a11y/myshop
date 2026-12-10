#!/usr/bin/env python3
"""C bosqichi: oddiy xeshlash (mod N) va izchil xeshlash (consistent hashing) ni solishtirish.

  python3 tools/hashring.py                 # standart tajriba: 4 -> 5 tugun
  python3 tools/hashring.py --nodes 10 --vnodes 1
"""
import argparse, bisect, hashlib, statistics

def h(s):
    return int(hashlib.md5(s.encode()).hexdigest(), 16)

def mod_n(key, nodes):
    return nodes[h(key) % len(nodes)]

class Ring:
    def __init__(self, nodes, vnodes=100):
        self.points = sorted((h(f"{n}#{i}"), n) for n in nodes for i in range(vnodes))
        self.hashes = [p for p, _ in self.points]
    def owner(self, key):
        i = bisect.bisect(self.hashes, h(key)) % len(self.points)   # soat yo'nalishidagi birinchi tugun
        return self.points[i][1]

def spread(owners, nodes):
    c = {n: 0 for n in nodes}
    for o in owners:
        c[o] += 1
    vals = list(c.values())
    return c, statistics.pstdev(vals) / statistics.mean(vals) * 100

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", type=int, default=50000)
    ap.add_argument("--nodes", type=int, default=4)
    ap.add_argument("--vnodes", type=int, default=100)
    a = ap.parse_args()
    keys = [f"user:{i}" for i in range(a.keys)]
    old = [f"node{i}" for i in range(1, a.nodes + 1)]
    new = old + [f"node{a.nodes + 1}"]
    moved = sum(mod_n(k, old) != mod_n(k, new) for k in keys)
    print(f"mod N:       {a.nodes} -> {a.nodes + 1} tugun: {moved / len(keys):.1%} kalit ko'chdi")
    r_old, r_new = Ring(old, a.vnodes), Ring(new, a.vnodes)
    moved = sum(r_old.owner(k) != r_new.owner(k) for k in keys)
    print(f"Izchil xesh: {a.nodes} -> {a.nodes + 1} tugun: {moved / len(keys):.1%} kalit ko'chdi "
          f"(nazariy: {1 / (a.nodes + 1):.1%})")
    c, cv = spread((r_new.owner(k) for k in keys), new)
    print(f"Yuklama taqsimoti (vnodes={a.vnodes}): {c}")
    print(f"Notekislik (variatsiya koeffitsiyenti): {cv:.1f}%")

if __name__ == "__main__":
    main()
