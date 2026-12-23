# Monument Studio

A desktop client for **Monument / Monument 2** photo devices that keeps working
**after the Monument Labs cloud shutdown**. It talks **directly to the device's
local REST API** (`https://<device-ip>:8201/v2/...`) through a small local proxy
that handles the self‑signed certificate and authentication for you.

No cloud. No accounts. No dependencies — **Python standard library only**.

![status](https://img.shields.io/badge/cloud-not%20required-brightgreen)

## Features
- **Library** – all photos & videos on a timeline, newest first, grouped by day or month, with a
  year strip for quick jumps. Items without a usable date (no EXIF, camera clock reset) take the date
  from the file name; the rest go to a "no date" group at the end
- **Search & filters** – place, person, camera, tag, file name or date (`2021`, `10/2021`, `24.10.2021`);
  photos/videos, owner, hide duplicates
- **Albums** – create, rename, set cover, hide, delete, add and remove photos
- **People** – face‑recognition tiles, click one to see their photos
- **Favorites** and **Trash** – star photos, move them to the trash and restore them
- **Viewer** – large preview, video playback, photo details, arrow keys, **download original**
- **Export / backup** – originals with their real file names, optionally in year/month folders;
  re‑running it only downloads what is missing
- **Device** – firmware, network, disks, users, restart
- **API Explorer** – fire any GET at the device and inspect the raw JSON

Click a photo's round check mark to start selecting; Shift+click selects a range.

## Run (Windows)
1. Install Python 3.8+ (if you don't have it).
2. Double‑click **run.bat** (or `python monument_studio.py`).
3. A browser opens at `http://127.0.0.1:8787`.
4. Open **Settings**, enter your device IP and credentials (below), **Save**, **Test**.
5. The catalog downloads by itself. The first run takes a few minutes on a large library;
   after that only changes are fetched, automatically once a minute.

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

Enter these in **Settings** (saved to a local, git‑ignored `config.json`).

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
the device's `transactions` change‑log (10 = insert/update, 11 = image changed, 20 = delete,
21 = delete all) and cached to `cache/catalog.json`; thumbnails cache to `cache/thumbs/`.
The server only answers requests from its own page on this computer.

Image sizes the device knows: `tn`, `fs` (screen size, playable MP4 for videos) and `orig`.

## Tests
```bash
python -m unittest discover tests      # against a fake device, no Monument needed
python tests/fake_monument.py 20000    # try the UI with a made-up library
```

## Notes & limitations
- Built from reverse‑engineering the Android app and checked against firmware 3.3.5.
- Deleting **shared** content owned by another user is rejected by the device
  server‑side; the client cannot override that.


## Also in this repo
- [`android-patch/`](android-patch/) — rebuild the **cloud‑free patched Android app** from your own stock apk (patcher + documented smali patches + first‑run cloud mock). See [android-patch/PATCHES.md](android-patch/PATCHES.md).

## License
MIT. Not affiliated with Monument Labs.
