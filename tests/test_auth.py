"""Xavfsizlik testlari: JWT tekshiruvi, BOLA, funksiya darajasidagi avtorizatsiya, mass assignment."""
import base64, json, time
import jwt, pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

class FakeJWKS:                      # auth xizmatining JWKS manzili o'rniga
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})

def token(sub="u-1001", role="customer", scope="orders:read orders:write", key=KEY, **over):
    now = int(time.time())
    c = {"iss": "myshop-auth", "aud": "myshop", "sub": sub, "role": role, "scope": scope, "iat": now, "exp": now + 600}
    c.update(over)
    return jwt.encode(c, key, algorithm="RS256")

def auth(t):
    return {"Authorization": f"Bearer {t}"}

@pytest.fixture
def client(orders, monkeypatch):
    monkeypatch.setattr(orders, "AUTH_MODE", "jwt")
    monkeypatch.setattr(orders, "_jwks_client", FakeJWKS())
    monkeypatch.setattr(orders, "call_inventory", lambda item: {"item": item, "stock": 100})
    return TestClient(orders.app)

ADMIN = dict(sub="u-0001", role="admin", scope="orders:read orders:write orders:admin")

def test_no_token_401(client):
    assert client.post("/orders", json={"item": "olma", "qty": 1}).status_code == 401

def test_valid_token_creates_own_order(client):
    r = client.post("/orders", json={"item": "olma", "qty": 1}, headers=auth(token()))
    assert r.status_code == 201
    assert client.get(f"/orders/{r.json()['id']}", headers=auth(token())).json()["user_id"] == "u-1001"

@pytest.mark.parametrize("bad", [
    token(key=OTHER_KEY),                       # boshqa kalit bilan imzolangan
    token(exp=int(time.time()) - 10),           # muddati o'tgan
    token(aud="boshqa-tizim"),                  # boshqa auditoriya uchun
])
def test_invalid_tokens_401(client, bad):
    assert client.get("/orders", headers=auth(bad)).status_code == 401

def test_tampered_payload_401(client):
    h, p, s = token().split(".")
    claims = json.loads(base64.urlsafe_b64decode(p + "=="))
    claims["role"], claims["scope"] = "admin", "orders:read orders:write orders:admin"
    p2 = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    assert client.get("/orders", headers=auth(f"{h}.{p2}.{s}")).status_code == 401

def test_alg_none_401(client):
    h = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    p = token().split(".")[1]
    assert client.get("/orders", headers=auth(f"{h}.{p}.")).status_code == 401

def test_bola_other_users_order_404(client):
    oid = client.post("/orders", json={"item": "olma", "qty": 1}, headers=auth(token(sub="u-1002"))).json()["id"]
    assert client.get(f"/orders/{oid}", headers=auth(token(sub="u-1001"))).status_code == 404
    assert client.get(f"/orders/{oid}", headers=auth(token(**ADMIN))).status_code == 200

def test_bola_vulnerable_mode(client, orders, monkeypatch):
    monkeypatch.setattr(orders, "VULN_BOLA", True)
    oid = client.post("/orders", json={"item": "olma", "qty": 1}, headers=auth(token(sub="u-1002"))).json()["id"]
    assert client.get(f"/orders/{oid}", headers=auth(token(sub="u-1001"))).status_code == 200   # zaiflik!

def test_list_shows_only_own_orders(client):
    client.post("/orders", json={"item": "non", "qty": 1}, headers=auth(token(sub="u-1002")))
    client.post("/orders", json={"item": "sut", "qty": 1}, headers=auth(token(sub="u-1001")))
    mine = client.get("/orders", headers=auth(token(sub="u-1001"))).json()
    assert mine and all(o["user_id"] == "u-1001" for o in mine)

def test_delete_requires_admin(client):
    oid = client.post("/orders", json={"item": "olma", "qty": 1}, headers=auth(token())).json()["id"]
    assert client.delete(f"/orders/{oid}", headers=auth(token())).status_code == 403
    assert client.delete(f"/orders/{oid}", headers=auth(token(**ADMIN))).status_code == 204

def test_mass_assignment_rejected(client):
    r = client.post("/orders", json={"item": "olma", "qty": 1, "user_id": "u-1002", "status": "confirmed"},
                    headers=auth(token()))
    assert r.status_code == 422

def test_headers_mode_is_spoofable(orders, monkeypatch):
    """XAVFLI rejim: ichki tarmoqdagi hujumchi sarlavhani o'zi yozib, administrator bo'lib oladi."""
    monkeypatch.setattr(orders, "AUTH_MODE", "headers")
    r = TestClient(orders.app).get("/orders", headers={"X-User-Id": "hacker", "X-User-Role": "admin"})
    assert r.status_code == 200
