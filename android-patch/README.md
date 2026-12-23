# Android patch — rebuild the cloud‑free Monument app

The Monument Android app is proprietary and obfuscated; there is **no Gradle source**.
The patched build is produced by decompiling your own stock apk, applying the smali
patches in [`PATCHES.md`](PATCHES.md), and rebuilding. `patch_monument.py` does all of it.

## Requirements
- Java 11+, Python 3.8+
- `apktool.jar` 2.10.0 — https://github.com/iBotPeaches/Apktool/releases
- `uber-apk-signer.jar` 1.3.0 — https://github.com/patrickfav/uber-apk-signer/releases
- your stock `Monument_Photo_Management.apk` (pull it from a working phone)

Put the two jars next to `patch_monument.py`.

## Build
```bash
python patch_monument.py \
  --apk Monument_Photo_Management.apk \
  --ip 192.168.1.50 \
  --clid 19 \
  --auth <your-authorization-hex> \
  --serial 312A12-00000000 \
  --out out
```
Result: `out/*-debugSigned.apk`. Install it (over your previous patched build — same
debug key — to keep the synced catalog).

Options:
- `--ip-remote IP` — second device IP (e.g. its Wi‑Fi interface), tried alongside `--ip`.
- `--ks`, `--ks-alias`, `--lineage` — sign with your own release key, see below.
- `--mock HOST:PORT` — redirect the dead cloud to `mock_monument.py` (only needed for
  first‑run email verification on a brand‑new install).
- `--no-m2` — don't force Monument 2 mode.
- `--no-delete` — don't unblock the delete button for shared content.

## Release signing
Create a key once and keep it safe; without it you can't update the installed app later.
```bash
export MONUMENT_KS_PASS=<password>
keytool -genkeypair -keystore release.keystore -alias monument -keyalg RSA -keysize 4096 \
  -validity 10950 -dname "CN=Monument Local Release" -storepass:env MONUMENT_KS_PASS
```
Then add `--ks release.keystore` to the build. Result: `out/Monument-release.apk`.

A phone with a debug-signed build refuses an apk signed by a different key. To update it in
place (Android 9+), prove the key change with a lineage file, created once:
```bash
unzip uber-apk-signer.jar debug.keystore
java -cp uber-apk-signer.jar com.android.apksigner.ApkSignerTool rotate --out lineage.bin \
  --old-signer --ks debug.keystore --ks-key-alias androiddebugkey --ks-pass pass:android \
  --new-signer --ks release.keystore --ks-key-alias monument --ks-pass env:MONUMENT_KS_PASS
```
and build with `--ks release.keystore --lineage lineage.bin`. Never commit the keystore.

## Getting clid + Authorization
From a phone that is still paired (no root needed, the app doesn't pin certs):
1. PC: `pip install mitmproxy` → `mitmweb --listen-port 8081 --ssl-insecure`
2. Phone Wi‑Fi → Proxy → Manual → PC IP, port 8081
3. Open the Monument app, browse a few photos
4. In mitmweb, open any request to `https://<device-ip>:8201/...` and read the
   request headers: `clid`, `Authorization`, `X-Monument-Serial`
5. Put the phone's proxy back to None

## first‑run cloud mock
`mock_monument.py` stands in for the dead `c1` / `cloud-api` endpoints so the app's
email‑verify step passes on a fresh install. Run it on a PC on the same LAN:
```bash
python mock_monument.py --device 192.168.1.50 --serial 312A12-00000000
```
Then build with `--mock <PC-IP>:8080`.

> Prefer **Monument Studio** (repo root) if you just want to browse/back up photos
> from a PC — it needs no patched apk at all.
