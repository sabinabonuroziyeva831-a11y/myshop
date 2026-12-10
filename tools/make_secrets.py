#!/usr/bin/env python3
"""13-mashg'ulot: tasodifiy parol va JWT imzo kalitini yaratib, secrets/ katalogiga yozadi.
secrets/ katalogi .gitignore da — u hech qachon Git'ga tushmasligi kerak."""
import os, secrets, subprocess, sys

os.makedirs("secrets", exist_ok=True)
pw = secrets.token_urlsafe(24)                       # kriptografik tasodifiy parol
open("secrets/db_password.txt", "w").write(pw)
open("secrets/database_url.txt", "w").write(f"postgresql://app:{pw}@db:5432/orders")
try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    open("secrets/jwt_private.pem", "wb").write(pem)
except ImportError:                                  # cryptography yo'q bo'lsa — openssl
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                    "-out", "secrets/jwt_private.pem"], check=True)
for f in os.listdir("secrets"):
    os.chmod(os.path.join("secrets", f), 0o644)      # konteynerdagi root bo'lmagan foydalanuvchi o'qiy olishi uchun
print("Yaratildi:", ", ".join(sorted(os.listdir("secrets"))))
