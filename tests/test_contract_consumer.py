"""Kontrakt testi (iste'molchi tomoni): orders kontraktdagi namunaviy javobni to'g'ri tushunadimi?"""
import json, os
from fastapi.testclient import TestClient

CONTRACT = json.load(open(os.path.join(os.path.dirname(__file__), "..", "contracts", "orders-inventory.json"), encoding="utf-8"))

def test_orders_understands_contract_response(orders, monkeypatch):
    example = CONTRACT["interactions"][0]["response"]["body"]      # {"item": "olma", "stock": 120}
    monkeypatch.setattr(orders, "call_inventory", lambda item: dict(example))
    r = TestClient(orders.app).post("/orders", json={"item": "olma", "qty": 1})
    assert r.status_code == 201

def test_contract_lists_fields_orders_uses():
    # orders kodida ishlatiladigan maydonlar kontraktda ko'rsatilgan bo'lishi shart
    types = CONTRACT["interactions"][0]["response"]["types"]
    assert "stock" in types and types["stock"] == "integer"
