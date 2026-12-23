#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_monument.py - rebuilds the patched Monument Android app from the STOCK apk.

This does NOT contain Monument's code. You supply your own legally obtained stock
`Monument_Photo_Management.apk`; this script decompiles it, applies a documented set
of smali patches that make the app work directly against the device over LAN/VPN
WITHOUT the (dead) Monument cloud, then rebuilds and signs it.

Tested against the stock Monument Photo Management apk with:
  - apktool 2.10.0            (https://github.com/iBotPeaches/Apktool/releases)
  - uber-apk-signer 1.3.0     (https://github.com/patrickfav/uber-apk-signer/releases)
  - Java 11+ and Python 3.8+
Put apktool.jar and uber-apk-signer.jar next to this script (or pass --apktool/--signer).

Usage:
  python patch_monument.py --apk Monument_Photo_Management.apk \
      --ip 192.168.1.50 --clid 19 \
      --auth <your-authorization-hex> --serial 312A12-00000000 \
      [--mock 192.168.1.10:8080] [--no-m2] [--no-delete] --out out

See PATCHES.md for a plain-language description of every change.
"""
import argparse, glob, hashlib, os, re, shutil, subprocess, sys, zipfile

def run(cmd):
    print("+", " ".join(cmd)); subprocess.check_call(cmd)

def replace_method(text, sig, new_body, required=True):
    """Replace a whole smali method `.method ...<sig>... .end method`."""
    pat = re.compile(r'\.method [^\n]*' + re.escape(sig) + r'.*?\.end method', re.S)
    m = pat.search(text)
    if not m:
        msg = "method not found: " + sig
        if required: raise SystemExit("ERROR: " + msg)
        print("  WARN:", msg); return text
    return text[:m.start()] + new_body + text[m.end():]

def must_replace(text, old, new, label):
    if old not in text:
        raise SystemExit("ERROR: pattern not found: " + label)
    return text.replace(old, new)

def replace_hex_by_hash(text, want_sha256, new, label):
    """Find the 64-hex token in `text` whose SHA-256 is `want_sha256` and
    replace it with `new`. Lets us locate a value baked into the stock app
    without shipping that literal value in this repo."""
    hits = [t for t in set(re.findall(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])', text))
            if hashlib.sha256(t.encode()).hexdigest() == want_sha256]
    if not hits:
        raise SystemExit("ERROR: pattern not found: " + label)
    for t in hits:
        text = text.replace(t, new)
    return text

def ret_int(sig, value):
    return ".method public %s\n    .locals 1\n\n    const v0, %d\n\n    return v0\n.end method" % (sig, value)
def ret_true(sig):
    return ".method public %s\n    .locals 1\n\n    const/4 v0, 0x1\n\n    return v0\n.end method" % sig
def ret_false_static(sig):
    return ".method public static final %s\n    .locals 1\n\n    const/4 v0, 0x0\n\n    return v0\n.end method" % sig
def ret_true_static(sig):
    return ".method public static final %s\n    .locals 1\n\n    const/4 v0, 0x1\n\n    return v0\n.end method" % sig
def ret_str(sig, s):
    return '.method public %s\n    .locals 1\n\n    const-string v0, "%s"\n\n    return-object v0\n.end method' % (sig, s)

def smali(work, rel):
    for base in ("smali", "smali_classes2", "smali_classes3"):
        p = os.path.join(work, base, rel)
        if os.path.exists(p): return p
    return os.path.join(work, "smali", rel)

def patch(work, args):
    # ---- l5/e.smali : connection / identity ----
    p = smali(work, "l5/e.smali"); s = open(p, encoding="utf-8").read()
    s = replace_method(s, "B()Ljava/lang/String;", ret_str("B()Ljava/lang/String;", args.ip))      # fixed device IP (skip mDNS)
    if args.ip_remote:
        s = replace_method(s, "C()Ljava/lang/String;", ret_str("C()Ljava/lang/String;", args.ip_remote))  # second device IP
    s = replace_method(s, "u0()Z", ret_true("u0()Z"))                                                # setup_completed = true
    s = replace_method(s, "j()I", ret_int("j()I", int(args.clid)))                                   # client id
    s = replace_method(s, "N()Ljava/lang/String;", ret_str("N()Ljava/lang/String;", "patched-secret"))
    if not args.no_m2:
        s = replace_method(s, "r()I", ret_int("r()I", 2))                                            # force Monument 2 mode
    open(p, "w", encoding="utf-8").write(s)

    # ---- s4/a.smali : api version + permissive TLS ----
    p = smali(work, "s4/a.smali"); s = open(p, encoding="utf-8").read()
    s = replace_method(s, "d()I", ret_int("d()I", 2))                                                # always API v2
    s = replace_method(s, "h()Z", ret_true("h()Z"))                                                  # permissive TLS always
    open(p, "w", encoding="utf-8").write(s)

    # ---- ea/d0.smali : skip "firmware update required" ----
    p = smali(work, "ea/d0.smali"); s = open(p, encoding="utf-8").read()
    s = replace_method(s, "a(Ll5/e;)Z", ret_false_static("a(Ll5/e;)Z"))
    open(p, "w", encoding="utf-8").write(s)

    # ---- ea/s.smali : enable delete of shared content in the UI (device still enforces ownership) ----
    if not args.no_delete:
        p = smali(work, "ea/s.smali"); s = open(p, encoding="utf-8").read()
        s = replace_method(s, "b(Lio/realm/y1;Ljava/util/Collection;)Z",
                           ret_true_static("b(Lio/realm/y1;Ljava/util/Collection;)Z"))
        s = replace_method(s, "c(Lio/realm/y1;Ljava/util/Collection;Z)Z",
                           ret_true_static("c(Lio/realm/y1;Ljava/util/Collection;Z)Z"))
        open(p, "w", encoding="utf-8").write(s)

    # ---- z4/a.smali : inject real clid + Authorization, send mduid always ----
    p = smali(work, "z4/a.smali"); s = open(p, encoding="utf-8").read()
    # The stock app hardcodes a 64-hex Authorization placeholder here. We locate
    # it by its SHA-256 (not by the literal, which we don't keep in this repo) and
    # overwrite it with the user's own token.
    s = replace_hex_by_hash(s, "23de1eb7028f3206efe717efd19e3ee459e5b6beb6820732419c461665b94a40",
                            args.auth, "z4/a Authorization")
    s = must_replace(s,
        '    if-eqz v1, :cond_4\n\n    .line 121\n    .line 122\n    invoke-interface {v0, v5, v2}',
        '    const/4 v1, 0x0\n\n    if-nez v1, :cond_4\n\n    .line 121\n    .line 122\n    const-string v2, "%s"\n\n    invoke-interface {v0, v5, v2}' % args.clid,
        "z4/a force clid")
    s = must_replace(s,
        '    const/4 v3, 0x1\n\n    .line 13\n    if-ne v1, v3, :cond_0\n\n    .line 14\n    .line 15\n    const-string v1, "mduid"',
        '    const/4 v3, 0x1\n\n    const/4 v1, 0x1\n\n    .line 13\n    if-ne v1, v3, :cond_0\n\n    .line 14\n    .line 15\n    const-string v1, "mduid"',
        "z4/a mduid-always")
    open(p, "w", encoding="utf-8").write(s)

    # ---- i4/h.smali + t4/k.smali : force https:8201 ----
    p = smali(work, "i4/h.smali"); s = open(p, encoding="utf-8").read()
    s = must_replace(s,
        '    :cond_1\n    iget-boolean v1, p0, Li4/h;->f:Z\n\n    .line 61\n    .line 62\n    if-eqz v1, :cond_2',
        '    :cond_1\n    iget-boolean v1, p0, Li4/h;->f:Z\n\n    const/4 v1, 0x1\n\n    .line 61\n    .line 62\n    if-eqz v1, :cond_2',
        "i4/h force https")
    open(p, "w", encoding="utf-8").write(s)

    p = smali(work, "t4/k.smali"); s = open(p, encoding="utf-8").read()
    s = must_replace(s,
        '    :goto_1\n    if-eqz p2, :cond_3\n\n    .line 65\n    .line 66\n    const-string v1, "https"',
        '    :goto_1\n    const/4 p2, 0x1\n\n    if-eqz p2, :cond_3\n\n    .line 65\n    .line 66\n    const-string v1, "https"',
        "t4/k force https")
    open(p, "w", encoding="utf-8").write(s)

    # ---- optional: redirect the dead cloud to a local mock (mock_monument.py) ----
    if args.mock:
        for f in glob.glob(os.path.join(work, "smali*", "**", "*.smali"), recursive=True):
            t = open(f, encoding="utf-8", errors="ignore").read()
            if "getmonument.com" in t:
                t = t.replace("https://c1.getmonument.com", "http://" + args.mock)
                t = t.replace("https://cloud-api.getmonument.com/v", "http://" + args.mock + "/v")
                open(f, "w", encoding="utf-8").write(t)

def sign_release(args):
    """Re-sign the aligned debug-signed apk with the release key, using the apksigner bundled in uber-apk-signer.

    With --lineage the apk also proves that the old debug key handed over to the release key
    (APK Signature Scheme v3), so Android 9+ accepts it as an update of a debug-signed install.
    """
    src = os.path.join(args.out, "patched_unsigned-aligned-debugSigned.apk")
    dst = os.path.join(args.out, "Monument-release.apk")
    cmd = ["java", "-cp", args.signer, "com.android.apksigner.ApkSignerTool", "sign"]
    release = ["--ks", args.ks, "--ks-key-alias", args.ks_alias, "--ks-pass", "env:MONUMENT_KS_PASS"]
    if args.lineage:
        with zipfile.ZipFile(args.signer) as z:
            z.extract("debug.keystore", args.out)
        debug_ks = os.path.join(args.out, "debug.keystore")
        cmd += ["--lineage", args.lineage, "--rotation-min-sdk-version", "28",
                "--ks", debug_ks, "--ks-key-alias", "androiddebugkey", "--ks-pass", "pass:android", "--next-signer"]
    run(cmd + release + ["--out", dst, src])
    os.remove(src)
    if args.lineage:
        os.remove(debug_ks)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True, help="stock Monument apk")
    ap.add_argument("--ip", required=True, help="device LAN/VPN IP, e.g. 192.168.1.50")
    ap.add_argument("--ip-remote", default="", help="second device IP (e.g. its Wi-Fi interface), tried alongside --ip")
    ap.add_argument("--clid", required=True, help="client id from a paired phone (e.g. 19)")
    ap.add_argument("--auth", required=True, help="Authorization header value (hex) from a paired phone")
    ap.add_argument("--serial", default="", help="device serial (optional, cosmetic)")
    ap.add_argument("--mock", default="", help="host:port of mock_monument.py (optional cloud stand-in)")
    ap.add_argument("--no-m2", action="store_true", help="do NOT force Monument 2 mode")
    ap.add_argument("--no-delete", action="store_true", help="do NOT enable delete of shared content")
    ap.add_argument("--apktool", default="apktool.jar")
    ap.add_argument("--signer", default="uber-apk-signer.jar")
    ap.add_argument("--ks", default="", help="release keystore; without it the apk is debug-signed")
    ap.add_argument("--ks-alias", default="monument", help="key alias in --ks")
    ap.add_argument("--lineage", default="", help="rotation lineage from the debug key to --ks (keeps in-place updates)")
    ap.add_argument("--out", default="out")
    args = ap.parse_args()

    if args.ks and not os.environ.get("MONUMENT_KS_PASS"):
        raise SystemExit("ERROR: --ks needs the keystore password in the MONUMENT_KS_PASS environment variable")

    for jar in (args.apktool, args.signer):
        if not os.path.exists(jar):
            raise SystemExit("ERROR: missing " + jar + " (download it, see README)")

    work = "work_monument"
    if os.path.isdir(work): shutil.rmtree(work)
    run(["java", "-jar", args.apktool, "d", "-f", "-o", work, args.apk])
    print("Applying patches...")
    patch(work, args)
    run(["java", "-jar", args.apktool, "b", "-o", "patched_unsigned.apk", work])
    os.makedirs(args.out, exist_ok=True)
    run(["java", "-jar", args.signer, "-a", "patched_unsigned.apk", "-o", args.out, "--allowResign"])
    if args.ks:
        sign_release(args)
    print("\nDONE -> signed apk is in:", args.out)
    if args.ks and not args.lineage:
        print("New signing key: uninstall the debug-signed build first (this drops the synced catalog).")
    else:
        print("Install over your existing build to keep the synced catalog.")

if __name__ == "__main__":
    main()
