# Patches — what each change does and why

The stock Monument Android app refuses to work once the Monument Labs cloud is
gone: setup, device discovery, auth and some screens all depend on dead servers.
These are the smali patches that make it talk straight to the device over LAN/VPN.
Each is applied by `patch_monument.py` to the decompiled stock apk.

| # | Smali location | Change | Why |
|---|----------------|--------|-----|
| 1 | `l5/e.B()` | return a hard‑coded device IP | App finds the device only via mDNS (`_workstation._tcp`), which many networks/VPNs don't pass. Pin the LAN/VPN IP instead. |
| 1b | `l5/e.C()` | return a second device IP (`--ip-remote`, optional) | The connection manager tries the "local" (`B()`) and "remote" (`C()`) address in parallel and prefers local. Use it for the device's other interface, e.g. LAN + Wi‑Fi. |
| 2 | `l5/e.u0()` | return `true` | Makes the app believe it is **already paired**, so it skips the cloud setup flow and the failing `POST /client`. |
| 3 | `l5/e.j()` | return your `clid` | Client id used in the auth header. Taken from a still‑paired phone. |
| 4 | `l5/e.N()` | return a dummy secret | Stops the app falling back into setup because the stored secret is empty. The real auth is injected in #9. |
| 5 | `l5/e.r()` | return `2` | Force **Monument 2 mode** (duplicate review, sharing UI, `/mss/` screens). Omit with `--no-m2`. |
| 6 | `s4/a.d()` | return `2` | Force **API v2**. The device only speaks `/v2/`; a fresh profile would wrongly pick `/v1/` and hit 404s. |
| 7 | `s4/a.h()` | return `true` | Always use the app's permissive‑TLS path. The device cert is for the dead `*.device.getmonument.com` domain, so normal validation fails. |
| 8 | `ea/d0.a()` | return `false` | Skip the "firmware update required" screen (the update server is dead, so it would hang forever). |
| 9 | `z4/a.c()` | inject real `clid` + `Authorization`, and send `mduid` on every request | The core auth. Without the right headers the device returns 400 (incl. the `/v2/mss/*` WebView screens). |
| 10 | `i4/h` / `t4/k` | force `https` + port `8201` | Some code paths otherwise build `http://…:8200`, which is dead on this firmware. |
| 11 | `ea/s.b()` / `ea/s.c()` | return `true` | Enable the **delete** button for shared content in the UI. (The device still enforces ownership server‑side, so deleting another user's photos is refused — this only unblocks the button.) Omit with `--no-delete`. |
| 12 | cloud hosts → `--mock` | rewrite `c1.getmonument.com` / `cloud-api.getmonument.com` to a local mock | Only needed for first‑run email verification; see `mock_monument.py`. |

## Credentials
`clid` and `Authorization` come from a phone that is still paired, captured with
mitmproxy (no root needed — the app doesn't pin certs). See the repo README.

## Reliability note (device‑side)
None of this fixes the device's own instability: its clock jumps after boot
(the RTC/NTP issue), which briefly crashes the backend (`502`, TLS timeouts) for a
few minutes until the time settles. That is a device problem, not an app one.

## Legal
These patches describe transformations applied to **your own** copy of the app.
This repo contains no Monument Labs code. Not affiliated with Monument Labs.
