#!/usr/bin/env python3
"""Ta'minotchi tomonida kontraktni tekshirish (Pact g'oyasining soddalashtirilgan ko'rinishi).

  python3 tools/verify_contract.py contracts/orders-inventory.json http://localhost:8081
Chiqish kodi: 0 — kontrakt bajarildi, 1 — buzilgan (CI quvurida joylashtirishni to'xtatadi).
"""
import json, sys, urllib.error, urllib.request

TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}

def verify(contract, base):
    ok = True
    for it in contract["interactions"]:
        req, exp = it["request"], it["response"]
        try:
            with urllib.request.urlopen(urllib.request.Request(base + req["path"], method=req["method"]), timeout=5) as r:
                status, body = r.status, json.load(r)
        except urllib.error.HTTPError as e:
            status, body = e.code, None
        errors = []
        if status != exp["status"]:
            errors.append(f"status {status}, kutilgan {exp['status']}")
        for field, typ in exp.get("types", {}).items():
            if not isinstance(body, dict) or field not in body:
                errors.append(f"«{field}» maydoni yo'q")
            elif not isinstance(body[field], TYPES[typ]) or (typ == "integer" and isinstance(body[field], bool)):
                errors.append(f"«{field}» turi {type(body[field]).__name__}, kutilgan {typ}")
        print(("  OK    " if not errors else "  XATO  ") + it["name"] + ("" if not errors else ": " + "; ".join(errors)))
        ok = ok and not errors
    return ok

if __name__ == "__main__":
    contract = json.load(open(sys.argv[1], encoding="utf-8"))
    print(f"Kontrakt: {contract['consumer']} -> {contract['provider']} ({sys.argv[2]})")
    good = verify(contract, sys.argv[2].rstrip("/"))
    print("NATIJA:", "kontrakt bajarildi" if good else "KONTRAKT BUZILGAN — joylashtirish mumkin emas")
    sys.exit(0 if good else 1)
