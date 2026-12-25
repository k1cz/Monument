# -*- coding: utf-8 -*-
"""
Certifikat, ktery si Studio podepise samo (EC P-256), jen se standardni knihovnou.

Neplati pro nej zadna autorita: telefon si pri sparovani zapamatuje otisk verejneho klice z QR kodu a jinemu neveri.
Vypocty tady nejsou chranene proti mereni casu, bezi ale jen jednou pri vytvoreni; samotne spojeni sifruje OpenSSL.
"""
import base64, hashlib, os, secrets, ssl

P = 2**256 - 2**224 + 2**192 + 2**96 - 1
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _add(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0]:
        if (a[1] + b[1]) % P == 0:
            return None
        k = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, P) % P
    else:
        k = (b[1] - a[1]) * pow(b[0] - a[0], -1, P) % P
    x = (k * k - a[0] - b[0]) % P
    return x, (k * (a[0] - x) - a[1]) % P


def _times(k, point=G):
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point, k = _add(point, point), k >> 1
    return out


def _der(tag, *parts):
    body = b"".join(parts)
    n = len(body)
    size = bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + size + body


def _int(n):
    return _der(2, n.to_bytes(n.bit_length() // 8 + 1, "big"))


_CURVE = bytes.fromhex("06082a8648ce3d030107")                                  # prime256v1
_KEY_TYPE = _der(0x30, bytes.fromhex("06072a8648ce3d0201"), _CURVE)             # ecPublicKey
_SIGNATURE = _der(0x30, bytes.fromhex("06082a8648ce3d040302"))                  # ecdsa-with-SHA256


def _public(point):
    return _der(3, b"\0\4" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big"))


def _sign(d, data):
    e = int.from_bytes(hashlib.sha256(data).digest(), "big")
    while True:
        k = secrets.randbelow(N - 1) + 1
        r = _times(k)[0] % N
        s = pow(k, -1, N) * (e + r * d) % N
        if r and s:
            return _der(3, b"\0", _der(0x30, _int(r), _int(s)))


def _pem(kind, raw):
    text = base64.b64encode(raw).decode()
    return "-----BEGIN {0}-----\n{1}\n-----END {0}-----\n".format(kind, "\n".join(text[i:i + 64] for i in range(0, len(text), 64)))


def make(name="Monument Studio"):
    d = secrets.randbelow(N - 1) + 1
    point = _times(d)
    who = _der(0x30, _der(0x31, _der(0x30, bytes.fromhex("0603550403"), _der(0x0c, name.encode("utf-8")))))
    valid = _der(0x30, _der(0x17, b"200101000000Z"), _der(0x17, b"491231235959Z"))
    body = _der(0x30, _der(0xa0, _int(2)), _int(secrets.randbits(120) | 1), _SIGNATURE, who, valid, who, _der(0x30, _KEY_TYPE, _public(point)))
    key = _der(0x30, _int(1), _der(4, d.to_bytes(32, "big")), _der(0xa0, _CURVE), _der(0xa1, _public(point)))
    return _pem("EC PRIVATE KEY", key) + _pem("CERTIFICATE", _der(0x30, body, _SIGNATURE, _sign(d, body)))


def ensure(path):
    """Vytvori klic s certifikatem, kdyz jeste neni. Hotovy nikdy nevymeni, telefony by Studio nepoznaly."""
    if os.path.exists(path):
        return
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
        f.write(make())
    os.replace(tmp, path)


def fingerprint(path):
    """SHA-256 verejneho klice (SubjectPublicKeyInfo), stejne ho pocita appka."""
    with open(path, encoding="ascii") as f:
        text = f.read()
    raw = ssl.PEM_cert_to_DER_cert(text[text.index("-----BEGIN CERTIFICATE"):])
    at = raw.index(_KEY_TYPE) - 2       # pred typem klice je hlavicka SEQUENCE (delka pod 128)
    return hashlib.sha256(raw[at:at + 2 + raw[at + 1]]).hexdigest()
