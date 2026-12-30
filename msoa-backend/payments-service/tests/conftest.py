import os
import time

import jwt as pyjwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Les tests ne dependent ni d'un vrai Kafka ni d'une vraie base :
#  - KAFKA_ENABLED=false : le producteur et le consommateur sont desactives ;
#  - DATABASE_URL force une base SQLite de test separee (tests/test_payments.db)
#    pour ne jamais toucher PostgreSQL ni data/payments.db.
os.environ["KAFKA_ENABLED"] = "false"
os.environ["DATABASE_URL"] = "sqlite:///./tests/test_payments.db"

# Cle RS256 de test (remplacee en production par la cle publique d'Auth).
_TEST_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PRIVATE_PEM = _TEST_KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
PUBLIC_PEM = _TEST_KEY.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
).decode()
os.environ["AUTH_PUBLIC_KEY"] = PUBLIC_PEM

ISSUER = "msoa-auth"
AUDIENCE = "msoa-api"


def make_token(role="CUSTOMER", user_id="user-1", exp_delta=1800, key=None,
               **overrides):
    """Construit un JWT RS256 signe avec la cle de test."""
    now = int(time.time())
    claims = {
        "sub": user_id,
        "user_id": user_id,
        "role": role,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + exp_delta,
        "jti": "test-jti",
    }
    claims.update(overrides)
    return pyjwt.encode(claims, key or PRIVATE_PEM, algorithm="RS256")


def auth_header(role="ADMIN", user_id="user-1"):
    return {"Authorization": f"Bearer {make_token(role, user_id)}"}