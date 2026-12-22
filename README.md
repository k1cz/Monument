# Monument Studio

A desktop client for **Monument / Monument 2** photo devices that keeps working
**after the Monument Labs cloud shutdown**. It talks **directly to the device's
local REST API** (`https://<device-ip>:8201/v2/...`) through a small local proxy
that handles the self‑signed certificate and authentication for you.

No cloud. No accounts. No dependencies — **Python standard library only**.

![status](https://img.shields.io/badge/cloud-not%20required-brightgreen)

## Features
- **Library** – all photos & videos, infinite scroll, lazy disk‑cached thumbnails, sort & filter
- **Albums** – browse albums and their contents
- **People** – face‑recognition person tiles (`/v2/person/{id}/thumbnail`)
- **Favorites** and offline **Search** (text / year / id, videos‑only, favorites‑only)
- **Viewer** – large preview, arrow keys, **download original**
- **Export / backup** – select items → pick a folder on your PC → downloads them (videos too)
- **Device** – firmware, network, storage usage, users, restart
- **API Explorer** – fire any GET at the device and inspect the raw JSON; great for
  discovering endpoints this UI doesn't surface yet
- **Settings** – device IP, port, clid, serial, Authorization; connection test

## Run (Windows)
1. Install Python 3.8+ (if you don't have it).
2. Double‑click **run.bat** (or `python monument_studio.py`).
3. A browser opens at `http://127.0.0.1:8787`.
4. Open **Settings**, enter your device IP and credentials (below), **Save**, **Test**.
5. In **Library** click **Download catalog** once (walks `/v2/transactions`; large
   libraries take a while, then everything is cached and fast).

Works on macOS/Linux too: `python3 monument_studio.py`.

## Credentials (clid + Authorization)
The device authenticates every request with `clid`, `Authorization` and
`X-Monument-Serial`. Grab them from a **phone that is still paired**, with no root:

1. On a PC: `pip install mitmproxy` → `mitmweb --listen-port 8081 --ssl-insecure`
2. On the paired phone: Wi‑Fi → Proxy → Manual → PC IP, port `8081`
3. Open the Monument app, browse a few photos
4. In mitmweb click any request to `https://<device-ip>:8201/...` and read the
   **request headers**: `clid`, `Authorization`, `X-Monument-Serial`
5. Put the phone's proxy back to **None** afterwards

Enter these in **Settings** (saved to a local, git‑ignored `config.json`), or fill
the `CONFIG` block at the top of `monument_studio.py`.

> **Security:** `Authorization` is effectively the key to your device. Keep
> `config.json` private and never commit it. This repo ships with an empty `CONFIG`.

## Build a standalone .exe (optional)
```bash
pip install pyinstaller
pyinstaller --onefile --name MonumentStudio monument_studio.py
```
Output: `dist/MonumentStudio.exe` — double‑click, no Python needed.

## How it works
A local `ThreadingHTTPServer` serves the single‑page UI and proxies `/api/*` to the
device, adding auth headers and disabling TLS verification (the device cert is for
the now‑dead `*.device.getmonument.com` domain). The catalog is reconstructed from
the device's `transactions` change‑log and cached to `cache/catalog.json`;
thumbnails cache to `cache/thumbs/`.

## Notes & limitations
- Built from reverse‑engineering the Android app; some field names (date, video
  type, volume usage) are best‑effort — use the **API Explorer** to refine.
- "Download original" tries several endpoint variants and uses the first that works.
- Deleting **shared** content owned by another user is rejected by the device
  server‑side; the client cannot override that.


## Also in this repo
- [`android-patch/`](android-patch/) — rebuild the **cloud‑free patched Android app** from your own stock apk (patcher + documented smali patches + first‑run cloud mock). See [android-patch/PATCHES.md](android-patch/PATCHES.md).

## License
MIT. Not affiliated with Monument Labs.
