"""Komponent testlari: butun orders xizmati, ombor esa soxta (stub) bilan almashtirilgan."""
import json
from fastapi.testclient import TestClient

def stub_inventory(monkeypatch, orders, stock=None, error=None):
    def fake(item):
        if error:
            raise orders.Transient(error)
        return {"item": item, "stock": stock}
    monkeypatch.setattr(orders, "call_inventory", fake)

def test_create_order_ok(orders, monkeypatch):
    stub_inventory(monkeypatch, orders, stock=10)
    c = TestClient(orders.app)
    r = c.post("/orders", json={"item": "olma", "qty": 2}, headers={"X-Request-ID": "test-123"})
    assert r.status_code == 201 and r.json()["status"] == "confirmed"
    assert r.headers["X-Request-ID"] == "test-123"          # korrelyatsiya ID qaytariladi

def test_insufficient_stock_409(orders, monkeypatch):
    stub_inventory(monkeypatch, orders, stock=1)
    r = TestClient(orders.app).post("/orders", json={"item": "olma", "qty": 5})
    assert r.status_code == 409

def test_inventory_down_503(orders, monkeypatch):
    stub_inventory(monkeypatch, orders, error="ombor javob bermadi")
    r = TestClient(orders.app).post("/orders", json={"item": "olma", "qty": 1})
    assert r.status_code == 503

def test_validation_422(orders):
    r = TestClient(orders.app).post("/orders", json={"item": "olma", "qty": 0})
    assert r.status_code == 422

def test_metrics_exposed(orders, monkeypatch):
    stub_inventory(monkeypatch, orders, stock=10)
    c = TestClient(orders.app)
    c.post("/orders", json={"item": "non", "qty": 1})
    text = c.get("/metrics").text
    assert 'http_requests_total{method="POST",route="/orders",status="201"}' in text
    assert "http_request_duration_seconds_bucket" in text

def test_json_log_line(orders, monkeypatch, capsys):
    stub_inventory(monkeypatch, orders, stock=10)
    TestClient(orders.app).post("/orders", json={"item": "non", "qty": 1}, headers={"X-Request-ID": "abc"})
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]
    assert any(l["correlation_id"] == "abc" and l["message"] == "buyurtma yaratildi" for l in lines)
