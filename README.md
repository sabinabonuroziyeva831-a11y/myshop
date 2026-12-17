# myshop — 8- va 9-amaliy mashg'ulotlar uchun o'quv loyihasi

| Katalog / fayl | Tavsif |
|---|---|
| `orders/` | Buyurtmalar xizmati (Python, FastAPI). PostgreSQL yoki SQLite bilan ishlaydi |
| `inventory/` | Ombor qoldiqlari xizmati (Go, faqat standart kutubxona) |
| `compose.yaml`, `.env.example` | Butun tizimni Docker Compose bilan ishga tushirish |
| `broken/` | Xatolarni topish topshirig'i (8-mashg'ulot, F bosqichi) |
| `k8s/` | Kubernetes manifestlari (9-mashg'ulot) |
| `compose.lab11.yaml`, `nginx/`, `tools/` | NGINX balanslagichi, yuklama generatori va xeshlash tajribasi (11-mashg'ulot) |
| `compose.lab12.yaml`, `observability/`, `tests/`, `contracts/` | Prometheus, Grafana, Jaeger; testlar va kontrakt (12-mashg'ulot) |
| `compose.lab13.yaml`, `auth/`, `nginx/nginx.lab13.conf` | Avtorizatsiya serveri (JWT), API Gateway, Docker secrets (13-mashg'ulot) |
| `.github/workflows/ci.yml`, `infra/`, `compose.lab14.yaml` | CI/CD quvuri, Terraform, blue-green va canary (14-mashg'ulot) |

## orders API

| So'rov | Vazifasi |
|---|---|
| `GET /` | Xizmat versiyasi va konteyner/Pod nomi (`host`) |
| `GET /health/live`, `GET /health/ready` | Liveness va readiness tekshiruvlari |
| `POST /orders` `{"item":"olma","qty":2}` | Buyurtma yaratish (omborni tekshiradi) |
| `GET /orders` | Oxirgi buyurtmalar |
| `GET /work?ms=100` | Protsessorni band qilish (HPA uchun) |
| `GET /block?ms=100` | Nusxani to'liq band qilish (balanslash algoritmlarini solishtirish uchun) |
| `GET /stats` | Chidamlilik hisoblagichlari va Circuit Breaker holati |
| `GET /metrics` | Prometheus metrikalari (RED, ombor chaqiruvlari, Circuit Breaker) |
| `POST /admin/toggle-ready`, `POST /admin/break-liveness` | Probe'larni sinash uchun «sindirish» |

Ombordagi mahsulotlar: `olma` (120), `non` (40), `sut` (25), `choy` (300), `shakar` (0).

## Tez boshlash

```bash
cp .env.example .env
docker compose up -d --build
curl -X POST localhost:8000/orders -H 'Content-Type: application/json' -d '{"item":"olma","qty":2}'
```

## 11-mashg'ulot: balanslash va chidamlilik

```bash
docker compose -f compose.lab11.yaml up -d --build        # NGINX (:8080) + 3 ta orders
python3 tools/loadtest.py http://localhost:8080/ -n 300 -c 10
curl -X POST "localhost:8081/admin/chaos?delay_ms=5000"   # omborga nosozlik kiritish
```

Chidamlilik sozlamalari `.env` faylida: `INVENTORY_TIMEOUT`, `INVENTORY_RETRIES`, `CB_ENABLED`, `FALLBACK`.
Ularni o'zgartirgach: `docker compose -f compose.lab11.yaml up -d && docker compose -f compose.lab11.yaml restart lb`.

## 12-mashg'ulot: kuzatuvchanlik va testlash

```bash
docker compose -f compose.lab12.yaml up -d --build
# Prometheus: http://localhost:9090   Grafana: http://localhost:3000   Jaeger: http://localhost:16686
python3 tools/loadtest.py http://localhost:8080/orders -n 300 -c 4 --post '{"item":"olma","qty":1}'
pip install -r orders/requirements.txt pytest httpx && python3 -m pytest tests
python3 tools/verify_contract.py contracts/orders-inventory.json http://localhost:8081
```

Har bir so'rovga `X-Request-ID` sarlavhasi bilan o'z korrelyatsiya identifikatoringizni berishingiz mumkin.

## 13-mashg'ulot: xavfsizlik

```bash
python3 tools/make_secrets.py                       # secrets/ — Git'ga QO'SHILMAYDI
docker compose -f compose.lab13.yaml up -d --build
TOKEN=$(curl -s -X POST localhost:8080/token -H 'Content-Type: application/json' \
  -d '{"username":"ali","password":"ali12345"}' | python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
curl localhost:8080/orders -H "Authorization: Bearer $TOKEN"
python3 tools/jwt_tool.py decode $TOKEN
```

O'quv foydalanuvchilari: `ali` / `ali12345`, `vali` / `vali12345` (mijozlar), `admin` / `Admin!2026`.

## 14-mashg'ulot: CI/CD, Terraform, joylashtirish strategiyalari

```bash
git init -b main && git add -A && git commit -m "myshop" && git push ...   # GitHub Actions quvuri ishga tushadi
cd infra && export TF_VAR_db_password=... && terraform init && terraform apply
docker compose -f compose.lab14.yaml up -d --build                           # blue (1.0.0) + green (2.0.0)
python3 tools/loadtest.py http://localhost:8080/orders -n 500 -c 4 --post '{"item":"olma","qty":1}' --by-header X-App-Version
```

CI/CD quvuri sinovdan o'tdi.
