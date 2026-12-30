"""Cree une paire de cles RSA de DEMONSTRATION dans demo-keys/.

Sert a tester Inventory tant qu'Auth n'emet pas encore de JWT RS256.
En integration, utiliser la cle publique d'Auth.
"""
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

out = Path(__file__).resolve().parents[1] / "demo-keys"
out.mkdir(exist_ok=True)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(out / "private.pem").write_bytes(key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
(out / "public.pem").write_bytes(key.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
print("Cles creees dans", out)
