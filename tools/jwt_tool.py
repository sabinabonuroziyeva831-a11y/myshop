#!/usr/bin/env python3
"""13-mashg'ulot: JWT ni ko'rish va «soxtalashtirish» (faqat standart kutubxona).

  python3 tools/jwt_tool.py decode <token>
  python3 tools/jwt_tool.py tamper <token> role=admin "scope=orders:read orders:write orders:admin"
  python3 tools/jwt_tool.py none   <token> role=admin
"""
import base64, json, sys

def b64d(s):
    return json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))

def b64e(obj):
    return base64.urlsafe_b64encode(json.dumps(obj, separators=(",", ":")).encode()).rstrip(b"=").decode()

def main():
    cmd, tok, changes = sys.argv[1], sys.argv[2], sys.argv[3:]
    h, p, s = tok.split(".")
    header, payload = b64d(h), b64d(p)
    if cmd == "decode":
        print("SARLAVHA:", json.dumps(header, ensure_ascii=False, indent=2))
        print("YUK:     ", json.dumps(payload, ensure_ascii=False, indent=2))
        print("IMZO:    ", s[:20] + "…", f"({len(s)} belgi)")
        return
    for c in changes:
        k, v = c.split("=", 1)
        payload[k] = v
    if cmd == "tamper":          # yuk o'zgartirildi, imzo eskisicha qoldi
        print(f"{h}.{b64e(payload)}.{s}")
    elif cmd == "none":          # «imzosiz» token: alg=none
        print(f"{b64e({'alg': 'none', 'typ': 'JWT'})}.{b64e(payload)}.")

if __name__ == "__main__":
    main()
