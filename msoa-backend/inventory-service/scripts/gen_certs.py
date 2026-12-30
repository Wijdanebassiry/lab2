"""Lab 9, Probleme 3 : genere la CA et les certificats mTLS (sans openssl).

Usage : python scripts/gen_certs.py   ->  dossier certs/
"""
import datetime as dt
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID as EKU
from cryptography.x509.oid import NameOID


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(cn, issuer=None, usage=None, san=None):
    """Retourne (certificat, cle). Sans `issuer`, c'est une CA auto-signee."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_cert, ca_key = issuer or (None, key)
    now = dt.datetime.now(dt.timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(ca_cert.subject if ca_cert else _name(cn))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True)
    )
    if usage:
        builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    if san:
        builder = builder.add_extension(x509.SubjectAlternativeName(san), critical=False)
    return builder.sign(ca_key, hashes.SHA256()), key


def _write(out, stem, pair):
    cert, key = pair
    (out / f"{stem}.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (out / f"{stem}.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def generate(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    ca = _cert("msoa-ca")
    rogue_ca = _cert("rogue-ca")
    san = [x509.DNSName("localhost"), x509.DNSName("inventory-service"),
           x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    _write(out, "ca", ca)
    _write(out, "server", _cert("inventory-service", ca, EKU.SERVER_AUTH, san))
    _write(out, "orders", _cert("orders-service", ca, EKU.CLIENT_AUTH))
    _write(out, "shipping", _cert("shipping-service", ca, EKU.CLIENT_AUTH))
    _write(out, "rogue", _cert("orders-service", rogue_ca, EKU.CLIENT_AUTH))
    return out


if __name__ == "__main__":
    print("Certificats crees dans", generate(Path(__file__).resolve().parents[1] / "certs"))
