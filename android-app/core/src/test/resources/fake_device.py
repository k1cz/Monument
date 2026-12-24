"""Runs the fake device of Monument Studio and takes commands from the Kotlin tests on stdin, one JSON list per line."""
import json
import os
import ssl
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
from fake_monument import FakeMonument, demo  # noqa: E402

fake = demo(int(sys.argv[3])) if len(sys.argv) > 3 else FakeMonument()
server = fake.serve()
if "tls" in sys.argv[2:3]:      # a certificate signed by itself, like on the real device
    with tempfile.TemporaryDirectory() as d:
        key, cert = os.path.join(d, "key.pem"), os.path.join(d, "cert.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=fake", "-keyout", key,
                        "-out", cert], check=True, stderr=subprocess.DEVNULL)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
print(server.server_address[1], flush=True)
for line in sys.stdin:
    name, args, kw = json.loads(line)
    if name == "set":
        for k, v in kw.items():
            setattr(fake, k, v)
        out = None
    elif name == "uploads":
        out = sum(c[0] == "UPLOAD" for c in fake.calls)
    elif name == "reset":       # factory reset: empty library, numbering from the start
        first = fake.log[:2]
        fake.log.clear()
        fake.log.extend(first)
        fake.stored.clear()
        fake.files.clear()
        out = None
    elif name == "file":        # what the device really holds
        out = fake.files[args[0]].hex()
    elif name == "damage":      # the device kept something else than it was sent
        fake.files[args[0]] = b"\0" * len(fake.files[args[0]])
        out = None
    else:
        out = getattr(fake, name)(*args, **kw)
    print(json.dumps(out if isinstance(out, (int, str, type(None))) else None), flush=True)
