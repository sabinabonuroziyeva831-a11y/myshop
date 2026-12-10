"""auth — o'quv avtorizatsiya serveri (13-mashg'ulot).

JWT (RS256) access token beradi va API Gateway uchun tokenni tekshiradi.
Haqiqiy tizimlarda bu vazifani Keycloak, Auth0, Azure Entra ID kabi tayyor serverlar bajaradi.

  POST /token                    {"username": "ali", "password": "..."} -> access_token
  GET  /.well-known/jwks.json    ochiq kalit (xizmatlar imzoni shu bilan tekshiradi)
  GET  /verify                   API Gateway (NGINX auth_request) uchun: 200 yoki 401

Muhit o'zgaruvchilari:
  PRIVATE_KEY_FILE   yopiq kalit fayli (Docker secret). Berilmasa — vaqtinchalik kalit yaratiladi.
  TOKEN_TTL_SECONDS  token amal qilish muddati (standart: 900 = 15 daqiqa)
"""
import base64, hashlib, hmac, json, os, sys, time, uuid
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

ISSUER, AUDIENCE, KID = "myshop-auth", "myshop", "myshop-key-1"
TTL = int(os.getenv("TOKEN_TTL_SECONDS", "900"))

def log(level, message, **fields):
    print(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": level,
                      "service": "auth", "message": message, **fields}, ensure_ascii=False), flush=True)

# --- kalitlar: yopiq kalit faqat auth xizmatida, ochiq kalit — hammaga (JWKS)
key_file = os.getenv("PRIVATE_KEY_FILE")
if key_file and os.path.exists(key_file):
    PRIVATE_KEY = serialization.load_pem_private_key(open(key_file, "rb").read(), password=None)
    log("INFO", "yopiq kalit fayldan yuklandi", file=key_file)
else:
    PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    log("WARNING", "PRIVATE_KEY_FILE yo'q — vaqtinchalik kalit yaratildi (qayta ishga tushganda tokenlar bekor bo'ladi)")
PUBLIC_KEY = PRIVATE_KEY.public_key()

def b64u(n):
    return base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()

_nums = PUBLIC_KEY.public_numbers()
JWKS = {"keys": [{"kty": "RSA", "use": "sig", "alg": "RS256", "kid": KID, "n": b64u(_nums.n), "e": b64u(_nums.e)}]}

# --- demo foydalanuvchilar. Parollar ochiq emas, PBKDF2 xeshi saqlanadi.
def pbkdf2(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()

USERS = {   # username: (user_id, rol, salt, xesh)
    "ali":   ("u-1001", "customer", "s1", pbkdf2("ali12345", "s1")),
    "vali":  ("u-1002", "customer", "s2", pbkdf2("vali12345", "s2")),
    "admin": ("u-0001", "admin",    "s3", pbkdf2("Admin!2026", "s3")),
}
SCOPES = {"customer": "orders:read orders:write", "admin": "orders:read orders:write orders:admin"}

app = FastAPI(title="auth")

class Login(BaseModel):
    username: str
    password: str

@app.post("/token")
def token(body: Login, request: Request):
    u = USERS.get(body.username)
    # hmac.compare_digest — vaqt bo'yicha hujumlardan himoya; noto'g'ri login va parolga bir xil javob
    if not u or not hmac.compare_digest(pbkdf2(body.password, u[2]), u[3]):
        log("WARNING", "muvaffaqiyatsiz kirish urinishi", username=body.username,
            client=request.client.host if request.client else None)        # parol jurnalga YOZILMAYDI
        raise HTTPException(401, "login yoki parol noto'g'ri")
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": u[0], "name": body.username, "role": u[1],
              "scope": SCOPES[u[1]], "iat": now, "exp": now + TTL, "jti": uuid.uuid4().hex}
    tok = jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})
    log("INFO", "token berildi", sub=u[0], role=u[1])
    return {"access_token": tok, "token_type": "Bearer", "expires_in": TTL}

@app.get("/.well-known/jwks.json")
def jwks():
    return JWKS

def decode(token):
    return jwt.decode(token, PUBLIC_KEY, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER,
                      options={"require": ["exp", "iss", "aud", "sub"]})

@app.get("/verify")
def verify(request: Request, response: Response):
    """NGINX auth_request uchun: token yaroqli bo'lsa 200 va foydalanuvchi sarlavhalari, aks holda 401."""
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        response.status_code = 401
        return {"error": "token yo'q"}
    try:
        c = decode(h[7:])
    except jwt.PyJWTError as e:
        log("WARNING", "token rad etildi", reason=type(e).__name__)
        response.status_code = 401
        return {"error": type(e).__name__}
    response.headers["X-User-Id"], response.headers["X-User-Role"] = c["sub"], c["role"]
    return {"sub": c["sub"], "role": c["role"]}

@app.get("/health")
def health():
    return {"status": "ok"}
