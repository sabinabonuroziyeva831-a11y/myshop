"""orders — buyurtmalar mikroxizmati (8-, 9- va 11-amaliy mashg'ulotlar uchun).

Muhit o'zgaruvchilari:
  DATABASE_URL       postgresql://user:parol@host:5432/db  (yo'q bo'lsa — SQLite)
  INVENTORY_URL      http://inventory:8080                 (yo'q bo'lsa — ombor tekshirilmaydi)
  APP_VERSION        ilova versiyasi
  -- 11-mashg'ulot: chidamlilik sozlamalari --
  INVENTORY_TIMEOUT  ombor chaqiruvining kutish chegarasi, soniya (standart: 2)
  INVENTORY_RETRIES  vaqtinchalik xatoda qayta urinishlar soni (standart: 0)
  CB_ENABLED         1 — Circuit Breaker yoqilgan (standart: 0)
  CB_MAX_FAILURES    uzgichni ochadigan ketma-ket xatolar soni (standart: 5)
  CB_RESET_SECONDS   OPEN holatda turish vaqti, soniya (standart: 15)
  FALLBACK           reject — 503 qaytarish; pending — buyurtmani «kutilmoqda» holatida qabul qilish
  -- 12-mashg'ulot: kuzatuvchanlik --
  OTEL_EXPORTER_OTLP_ENDPOINT  http://jaeger:4318 — berilsa, trassirovka OpenTelemetry orqali yuboriladi
  OTEL_SERVICE_NAME            trassirovkadagi xizmat nomi (standart: orders)
  Metrikalar: GET /metrics (Prometheus formati). Jurnallar: stdout'ga JSON.
  -- 13-mashg'ulot: xavfsizlik --
  AUTH_MODE          off — tekshiruvsiz (standart); jwt — har so'rovda JWT imzosi va huquqlari tekshiriladi;
                     headers — XAVFLI rejim: Gateway yuborgan X-User-Id/X-User-Role sarlavhalariga ko'r-ko'rona ishonish
  AUTH_JWKS_URL      http://auth:8000/.well-known/jwks.json — ochiq kalitlar manzili
  VULN_BOLA          1 — GET /orders/{id} egalikni TEKSHIRMAYDI (OWASP API1 ni namoyish qilish uchun)
  *_FILE             DATABASE_URL_FILE: qiymat muhit o'zgaruvchisidan emas, fayldan (Docker secret) o'qiladi
"""
import contextvars, json, logging, os, random, socket, sys, threading, time, urllib.error, urllib.parse, urllib.request, uuid
from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

def env_or_file(name):
    """Maxfiy qiymat: avval NAME_FILE (Docker/Kubernetes secret fayli), keyin NAME muhit o'zgaruvchisi."""
    path = os.getenv(name + "_FILE")
    if path:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    return os.getenv(name)

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
DATABASE_URL = env_or_file("DATABASE_URL")
AUTH_MODE = os.getenv("AUTH_MODE", "off")
AUTH_JWKS_URL = os.getenv("AUTH_JWKS_URL", "http://auth:8000/.well-known/jwks.json")
VULN_BOLA = os.getenv("VULN_BOLA", "0") == "1"
INVENTORY_URL = os.getenv("INVENTORY_URL")
INVENTORY_TIMEOUT = float(os.getenv("INVENTORY_TIMEOUT", "2"))
INVENTORY_RETRIES = int(os.getenv("INVENTORY_RETRIES", "0"))
CB_ENABLED = os.getenv("CB_ENABLED", "0") == "1"
CB_MAX_FAILURES = int(os.getenv("CB_MAX_FAILURES", "5"))
CB_RESET_SECONDS = float(os.getenv("CB_RESET_SECONDS", "15"))
FALLBACK = os.getenv("FALLBACK", "reject")
HOST = os.getenv("INSTANCE_NAME") or socket.gethostname()   # konteyner/Pod nomi — yuklama taqsimotini ko'rish uchun

# ---------------------------------------------------------------- kuzatuvchanlik
# Jurnallar: har bir yozuv — bitta JSON qator (stdout)
correlation_id = contextvars.ContextVar("correlation_id", default=None)

def current_trace_id():
    if not TRACING:
        return None
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None

class JsonFormatter(logging.Formatter):
    def format(self, rec):
        out = {"time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(rec.created)) + f".{int(rec.msecs):03d}Z",
               "level": rec.levelname, "service": "orders", "host": HOST,
               "correlation_id": correlation_id.get(), "trace_id": current_trace_id(),
               "message": rec.getMessage()}
        out.update(getattr(rec, "fields", {}))
        return json.dumps(out, ensure_ascii=False)

class StdoutHandler(logging.Handler):
    """12 omilli ilova: jurnal faylga emas, standart chiqishga yoziladi."""
    def emit(self, rec):
        print(self.format(rec), file=sys.stdout, flush=True)

log = logging.getLogger("orders")
_h = StdoutHandler()
_h.setFormatter(JsonFormatter())
log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False

def jlog(level, message, **fields):
    log.log(level, message, extra={"fields": fields})

# Metrikalar (RED: Rate, Errors, Duration + biznes va chidamlilik metrikalari)
HTTP_REQUESTS = Counter("http_requests_total", "HTTP so'rovlar soni", ["method", "route", "status"])
HTTP_DURATION = Histogram("http_request_duration_seconds", "HTTP so'rovlar davomiyligi", ["method", "route", "status"],
                          buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1, 2.5, 5, 10))
INVENTORY_CALLS = Counter("inventory_requests_total", "Ombor xizmatiga murojaatlar", ["result"])
ORDERS_CREATED = Counter("orders_created_total", "Yaratilgan buyurtmalar", ["status"])
BREAKER_OPEN = Gauge("circuit_breaker_open", "Circuit Breaker ochiq (1) yoki yopiq (0)")

# Trassirovka: OpenTelemetry (faqat OTEL_EXPORTER_OTLP_ENDPOINT berilganda yoqiladi)
TRACING = bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"))
if TRACING:
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.urllib import URLLibInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    _provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "orders"),
                                                         "service.instance.id": HOST}))
    _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(_provider)
    URLLibInstrumentor().instrument()        # ombor chaqiruvlari -> span + traceparent sarlavhasi

if DATABASE_URL:
    import psycopg
    DB_KIND, PH = "postgresql", "%s"
    def connect():
        return psycopg.connect(DATABASE_URL, connect_timeout=3)
    DDL = ["CREATE TABLE IF NOT EXISTS orders (id SERIAL PRIMARY KEY, item TEXT NOT NULL, "
           "qty INTEGER NOT NULL, created_by TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
           "ALTER TABLE orders ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'confirmed'",
           "ALTER TABLE orders ADD COLUMN IF NOT EXISTS user_id TEXT"]
else:
    import sqlite3
    DB_KIND, PH = "sqlite", "?"
    def connect():
        return sqlite3.connect(os.getenv("SQLITE_PATH", "/tmp/orders.db"))
    DDL = ["CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT NOT NULL, "
           "qty INTEGER NOT NULL, created_by TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)",
           "ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'confirmed'",
           "ALTER TABLE orders ADD COLUMN user_id TEXT"]

if TRACING and DATABASE_URL:
    from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor
    PsycopgInstrumentor().instrument()       # SQL so'rovlar -> span

def run(sql, params=(), fetch=False):
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows
    finally:
        conn.close()

_schema_ok = False
_schema_lock = threading.Lock()
def ensure_schema():
    """Jadvalni bir marta yaratadi. Bir nechta nusxa bir vaqtda ishga tushganda
    to'qnashmaslik uchun PostgreSQL'da advisory lock ishlatiladi."""
    global _schema_ok
    if _schema_ok:
        return
    with _schema_lock:
        if _schema_ok:
            return
        conn = connect()
        try:
            cur = conn.cursor()
            if DB_KIND == "postgresql":
                cur.execute("SELECT pg_advisory_xact_lock(4242)")
            for sql in DDL:
                try:
                    cur.execute(sql)
                except Exception as e:       # SQLite: ustun allaqachon bor
                    if "duplicate column" not in str(e):
                        raise
            conn.commit()
        finally:
            conn.close()
        _schema_ok = True

# ---------------------------------------------------------------- chidamlilik
STATS = {"inventory_calls": 0, "inventory_failures": 0, "retries": 0,
         "short_circuited": 0, "fallbacks": 0}
_stats_lock = threading.Lock()
def count(key):
    with _stats_lock:
        STATS[key] += 1

class CircuitBreaker:
    """CLOSED -> (ketma-ket xatolar >= chegara) -> OPEN -> (vaqt o'tdi) -> HALF_OPEN -> CLOSED/OPEN"""
    def __init__(self, max_failures, reset_seconds):
        self.max_failures, self.reset_seconds = max_failures, reset_seconds
        self.failures, self.state, self.opened_at = 0, "CLOSED", 0.0
        self.lock = threading.Lock()

    def allow(self):
        with self.lock:
            if self.state == "OPEN":
                if time.monotonic() - self.opened_at < self.reset_seconds:
                    return False
                self.state = "HALF_OPEN"       # bitta sinov so'rovini o'tkazamiz
            return True

    def success(self):
        with self.lock:
            if self.state != "CLOSED":
                jlog(logging.INFO, "Circuit Breaker yopildi")
            self.failures, self.state = 0, "CLOSED"
            BREAKER_OPEN.set(0)

    def failure(self):
        with self.lock:
            self.failures += 1
            if self.state == "HALF_OPEN" or self.failures >= self.max_failures:
                if self.state != "OPEN":
                    jlog(logging.WARNING, "Circuit Breaker ochildi", failures=self.failures)
                self.state, self.opened_at = "OPEN", time.monotonic()
                BREAKER_OPEN.set(1)

breaker = CircuitBreaker(CB_MAX_FAILURES, CB_RESET_SECONDS)

class Transient(Exception):
    """Qayta urinsa bo'ladigan xato: timeout, ulanish xatosi, 5xx."""

def call_inventory(item):
    count("inventory_calls")
    # item URL ichiga kodlanadi: foydalanuvchi matni URL tuzilmasini buzmasligi (va SSRF ga yo'l ochmasligi) uchun
    req = urllib.request.Request(f"{INVENTORY_URL}/stock/{urllib.parse.quote(item, safe='')}",
                                 headers={"X-Request-ID": correlation_id.get() or ""})   # korrelyatsiya ID ni uzatish
    try:
        with urllib.request.urlopen(req, timeout=INVENTORY_TIMEOUT) as r:
            INVENTORY_CALLS.labels("ok").inc()
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            INVENTORY_CALLS.labels("not_found").inc()
            raise HTTPException(404, f"«{item}» omborda yo'q")      # qayta urinish ma'nosiz
        INVENTORY_CALLS.labels("error").inc()
        jlog(logging.WARNING, "ombor xato qaytardi", item=item, upstream_status=e.code)
        raise Transient(f"ombor {e.code} qaytardi")
    except Exception as e:
        INVENTORY_CALLS.labels("error").inc()
        jlog(logging.WARNING, "ombor javob bermadi", item=item, error=type(e).__name__)
        raise Transient(f"ombor javob bermadi: {type(e).__name__}")

def check_stock(item, qty):
    """Ombor xizmatidan qoldiqni so'raydi: timeout + retry + Circuit Breaker.
    Qaytaradi: (inventory_host, status)."""
    if not INVENTORY_URL:
        return None, "confirmed"
    if CB_ENABLED and not breaker.allow():
        count("short_circuited")
        INVENTORY_CALLS.labels("short_circuit").inc()
        return degrade("Circuit Breaker ochiq — ombor chaqirilmadi")
    last = None
    for attempt in range(INVENTORY_RETRIES + 1):
        if attempt > 0:
            count("retries")
            time.sleep(0.1 * 2 ** (attempt - 1) + random.uniform(0, 0.1))   # backoff + jitter
        try:
            data = call_inventory(item)
            breaker.success()
            if data["stock"] < qty:
                raise HTTPException(409, f"omborda faqat {data['stock']} dona bor")
            return data.get("host"), "confirmed"
        except Transient as e:
            count("inventory_failures")
            last = str(e)
    breaker.failure()
    return degrade(last)

def degrade(reason):
    jlog(logging.WARNING, "ombor tekshiruvi bajarilmadi", reason=reason, fallback=FALLBACK)
    if FALLBACK == "pending":
        count("fallbacks")
        return None, "pending"           # zaxira: buyurtma qabul qilinadi, keyinroq tekshiriladi
    raise HTTPException(503, reason)

# ---------------------------------------------------------------- autentifikatsiya va avtorizatsiya
ALL_SCOPES = {"orders:read", "orders:write", "orders:admin"}
_jwks_client = None

def principal(request: Request):
    """So'rov kimdan kelganini aniqlaydi: {"sub", "role", "scopes"}. Xato bo'lsa — 401."""
    if AUTH_MODE == "off":
        return {"sub": None, "role": "admin", "scopes": ALL_SCOPES}
    if AUTH_MODE == "headers":      # XAVFLI: sarlavhani istalgan kishi yozishi mumkin
        uid = request.headers.get("X-User-Id")
        if not uid:
            raise HTTPException(401, "autentifikatsiya talab qilinadi")
        role = request.headers.get("X-User-Role", "customer")
        return {"sub": uid, "role": role,
                "scopes": ALL_SCOPES if role == "admin" else {"orders:read", "orders:write"}}
    # AUTH_MODE == "jwt": Zero Trust — Gateway'dan o'tgan bo'lsa ham tokenni o'zimiz tekshiramiz
    global _jwks_client
    import jwt
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        raise HTTPException(401, "autentifikatsiya talab qilinadi", headers={"WWW-Authenticate": "Bearer"})
    try:
        if _jwks_client is None:
            _jwks_client = jwt.PyJWKClient(AUTH_JWKS_URL, cache_keys=True)
        key = _jwks_client.get_signing_key_from_jwt(h[7:]).key
        c = jwt.decode(h[7:], key, algorithms=["RS256"], audience="myshop", issuer="myshop-auth",
                       options={"require": ["exp", "iss", "aud", "sub"]})
    except Exception as e:
        jlog(logging.WARNING, "token rad etildi", reason=type(e).__name__)   # tokenning o'zi jurnalga yozilmaydi
        raise HTTPException(401, "token yaroqsiz", headers={"WWW-Authenticate": "Bearer"})
    return {"sub": c["sub"], "role": c.get("role"), "scopes": set(c.get("scope", "").split())}

def require(p, scope):
    if scope not in p["scopes"]:
        jlog(logging.WARNING, "ruxsat berilmadi", sub=p["sub"], required=scope)
        raise HTTPException(403, f"«{scope}» huquqi talab qilinadi")

# ---------------------------------------------------------------- API
STATE = {"ready": True, "alive": True}   # probe'larni sinash uchun

app = FastAPI(title="orders", version=APP_VERSION)

QUIET = ("/metrics", "/health/live", "/health/ready")     # tez-tez chaqiriladi — jurnalga yozilmaydi

@app.middleware("http")
async def observe(request: Request, call_next):
    """Har bir so'rov uchun: correlation ID, RED metrikalari va bitta JSON jurnal yozuvi."""
    cid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    token = correlation_id.set(cid)
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = cid
        response.headers["X-App-Version"] = APP_VERSION     # 14-mashg'ulot: qaysi versiya javob berdi
        return response
    finally:
        dt = time.perf_counter() - t0
        route = getattr(request.scope.get("route"), "path", "unmatched")   # /orders/{id} emas, shablon — kardinallik!
        HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
        HTTP_DURATION.labels(request.method, route, str(status)).observe(dt)
        if route not in QUIET:
            jlog(logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO,
                 "so'rov", method=request.method, path=request.url.path, status=status,
                 duration_ms=round(dt * 1000, 1))
        correlation_id.reset(token)

if TRACING:   # middleware'dan KEYIN: trassirovka spani butun so'rovni (shu jumladan jurnal yozuvini) qamrab oladi
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health")

class OrderIn(BaseModel):
    model_config = {"extra": "forbid"}      # kutilmagan maydonlar (status, user_id ...) rad etiladi — OWASP API3
    item: str = Field(min_length=1, max_length=50)
    qty: int = Field(gt=0, le=1000)

@app.get("/")
def info():
    return {"service": "orders", "version": APP_VERSION, "host": HOST, "db": DB_KIND}

@app.get("/health/live")
def live(response: Response):
    if not STATE["alive"]:
        response.status_code = 500
        return {"status": "broken"}
    return {"status": "ok", "host": HOST}

@app.get("/health/ready")
def ready(response: Response):
    try:
        if not STATE["ready"]:
            raise RuntimeError("readiness qo'lda o'chirilgan")
        ensure_schema()
        run("SELECT 1")
        return {"status": "ready", "host": HOST}
    except Exception as e:
        response.status_code = 503
        return {"status": "not ready", "reason": str(e)[:200], "host": HOST}

@app.post("/orders", status_code=201)
def create_order(o: OrderIn, request: Request, response: Response):
    p = principal(request)
    require(p, "orders:write")
    inv_host, status = check_stock(o.item, o.qty)
    ensure_schema()
    rows = run(f"INSERT INTO orders (item, qty, created_by, status, user_id) VALUES ({PH}, {PH}, {PH}, {PH}, {PH}) RETURNING id",
               (o.item, o.qty, HOST, status, p["sub"]), fetch=True)
    ORDERS_CREATED.labels(status).inc()
    jlog(logging.INFO, "buyurtma yaratildi", order_id=rows[0][0], item=o.item, qty=o.qty, status=status)
    if status == "pending":
        response.status_code = 202
    return {"id": rows[0][0], "item": o.item, "qty": o.qty, "status": status,
            "host": HOST, "inventory_host": inv_host}

def order_row(r):
    return {"id": r[0], "item": r[1], "qty": r[2], "created_by": r[3], "status": r[4], "user_id": r[5]}

@app.get("/orders")
def list_orders(request: Request, limit: int = 20):
    p = principal(request)
    require(p, "orders:read")
    ensure_schema()
    limit = max(1, min(limit, 100))        # OWASP API4: javob hajmi cheklangan
    cols = "SELECT id, item, qty, created_by, status, user_id FROM orders"
    if "orders:admin" in p["scopes"]:      # administrator — hamma buyurtmalar
        rows = run(f"{cols} ORDER BY id DESC LIMIT {PH}", (limit,), fetch=True)
    else:                                  # mijoz — faqat o'ziniki
        rows = run(f"{cols} WHERE user_id = {PH} ORDER BY id DESC LIMIT {PH}", (p["sub"], limit), fetch=True)
    return [order_row(r) for r in rows]

@app.get("/orders/{order_id}")
def get_order(order_id: int, request: Request):
    p = principal(request)
    require(p, "orders:read")
    ensure_schema()
    rows = run(f"SELECT id, item, qty, created_by, status, user_id FROM orders WHERE id = {PH}", (order_id,), fetch=True)
    if not rows:
        raise HTTPException(404, "buyurtma topilmadi")
    order = order_row(rows[0])
    # OWASP API1 (BOLA): obyektga kirishda egalikni tekshirish. Begona buyurtma uchun ham 404 —
    # 403 qaytarilsa, hujumchi qaysi ID lar mavjudligini bilib oladi.
    if not VULN_BOLA and "orders:admin" not in p["scopes"] and order["user_id"] != p["sub"]:
        jlog(logging.WARNING, "begona buyurtmaga kirish urinishi", sub=p["sub"], order_id=order_id)
        raise HTTPException(404, "buyurtma topilmadi")
    return order

@app.delete("/orders/{order_id}", status_code=204)
def delete_order(order_id: int, request: Request):
    """Faqat administrator uchun (OWASP API5: funksiya darajasidagi avtorizatsiya)."""
    p = principal(request)
    require(p, "orders:admin")
    ensure_schema()
    run(f"DELETE FROM orders WHERE id = {PH}", (order_id,))
    jlog(logging.INFO, "buyurtma o'chirildi", sub=p["sub"], order_id=order_id)
    return Response(status_code=204)

@app.get("/work")
def work(ms: int = 100):
    """Protsessorni `ms` millisekund band qiladi — yuklama tajribalari uchun."""
    ms = max(1, min(ms, 2000))
    end, n = time.perf_counter() + ms / 1000, 0
    while time.perf_counter() < end:
        n += 1
    return {"host": HOST, "ms": ms, "iterations": n}

@app.get("/block")
async def block(ms: int = 100):
    """`ms` millisekund ish, lekin voqealar tsiklini BLOKLAYDI: nusxa bir vaqtda faqat
    bitta so'rovni bajaradi (bir oqimli server modeli, masalan Node.js). A bosqichi uchun."""
    ms = max(1, min(ms, 2000))
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        pass
    return {"host": HOST, "ms": ms}

@app.get("/stats")
def stats():
    with _stats_lock:
        s = dict(STATS)
    s.update(host=HOST, breaker=breaker.state if CB_ENABLED else "o'chirilgan",
             timeout=INVENTORY_TIMEOUT, max_retries=INVENTORY_RETRIES, fallback=FALLBACK)
    return s

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.post("/admin/toggle-ready")
def toggle_ready():
    STATE["ready"] = not STATE["ready"]
    return {"host": HOST, "ready": STATE["ready"]}

@app.post("/admin/break-liveness")
def break_liveness():
    STATE["alive"] = False
    return {"host": HOST, "alive": False}
