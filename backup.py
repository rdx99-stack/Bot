"""Encrypted settings backup (stdlib only): HMAC-SHA256 in counter mode + HMAC tag."""
import hashlib, hmac, json, os, zlib

MAGIC = b"TGB1"


def _keys(secret, salt):
    k = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 200_000, 64)
    return k[:32], k[32:]


def _xor(key, data):
    stream = bytearray()
    for i in range(len(data) // 32 + 1):
        stream += hmac.new(key, i.to_bytes(8, "big"), hashlib.sha256).digest()
    return bytes(a ^ b for a, b in zip(data, stream))


def seal(secret, obj):
    salt = os.urandom(16)
    enc, mac = _keys(secret, salt)
    body = MAGIC + salt + _xor(enc, zlib.compress(json.dumps(obj).encode()))
    return body + hmac.new(mac, body, hashlib.sha256).digest()


def open_sealed(secret, blob):
    body, tag = blob[:-32], blob[-32:]
    if body[:4] != MAGIC:
        raise ValueError("not a backup file")
    enc, mac = _keys(secret, body[4:20])
    if not hmac.compare_digest(tag, hmac.new(mac, body, hashlib.sha256).digest()):
        raise ValueError("wrong SECRET_KEY or damaged backup")
    return json.loads(zlib.decompress(_xor(enc, body[20:])))
