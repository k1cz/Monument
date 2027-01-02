# Monument Studio

A desktop client for **Monument / Monument 2** photo devices that keeps working
**after the Monument Labs cloud shutdown**. It talks **directly to the device's
local REST API** (`https://<device-ip>:8201/v2/...`) through a small local proxy
that handles the self‑signed certificate and authentication for you.

No cloud. No accounts. No dependencies — **Python standard library only** (content search is an optional extra).

![status](https://img.shields.io/badge/cloud-not%20required-brightgreen)

## Screenshots
| | |
|---|---|
| ![Library timeline](docs/library.png) | ![Offline map](docs/map.png) |
| ![Albums](docs/albums.png) | ![Full-screen viewer](docs/viewer.png) |

*Library timeline, the offline map, albums, and the full‑screen viewer. (Screenshots use made‑up demo data — your real photos never leave your device.)*

## Features
The left menu has ten items. Pages that belong together share one and switch by tabs: **Memories** (on this day, best of the year, highlights),
**Clean-up** (what to clean up, to approve, video compression, fix dates, rotated photos, fixes into files, trash), **Backup and copies**
(PC backup, copies to me) and **Settings** (general, device, API Explorer). A yellow number says how many things wait for you there.

- **Work bar** – a bar at the bottom of every page says whether Studio is doing something right now, how far it is and how many items
  wait for the Monument. A click opens the list of all tasks with their progress and, for the waiting ones, the reason. The bar only
  reads what Studio already knows and never asks the device
- **Library** – all photos & videos on a timeline, newest first, grouped by day or month, with a
  year strip for quick jumps; clicking a year also unfolds its months. Items without a usable date (no EXIF, camera clock reset) take the date
  from the file name; the rest go to a "no date" group at the end
- **Search** – place, person, camera, tag, file name or date (`2021`, `10/2021`, `24.10.2021`)
- **Search by a sentence** – a person, their age, time, place and what is in the picture together, written in Czech as people write it:
  `Anička ve 3 letech na pláži`, `když byla Anna malá`, `3. narozeniny Marka`, `Honza bez Petry loni v Chorvatsku`, `videa z kola v létě 2019`.
  It copes with inflected names, common short forms, missing accents and typos. A bar above the photos shows how the sentence was
  understood; any part can be removed or changed, and what is unsure is only asked about (*Who is "dcera"?*). The age needs the birthday
  of that person, text in quotes is always searched as it is. Nicknames (also on the page of a person) stay in the git‑ignored
  `nicks.json`. The picture part needs the content search index, the rest works without it
- **Content search** (optional, needs an NVIDIA card) – describe a scene (`dog on a beach`, in Czech, English and many other
  languages), find text on receipts, documents and screenshots, or find a video by what was said in it and jump to that
  moment. Everything runs on your computer, see [below](#content-search-optional)
- **Filters** – people (all together / any of them), period, country and town, what is in the photo (the
  device's own tags, in Czech), camera, owner, favorites, not in any album, no location, no date, duplicates.
  Every option shows how many photos it gives; combinations can be saved
- **Map** – photos grouped by place; works **offline** on built‑in country outlines, a detailed
  OpenStreetMap background is opt‑in. Filters and search apply to the map too
- **User switch** – when the device has more than one user, a menu above the navigation shows everyone's photos or just
  one person's, across the library, map, trips, memories, albums and people. It only narrows the view; you stay signed
  in as yourself, so rotation, clean-up and trash still cover your own photos only
- **Trips** – days spent more than 30 km from the usual place of that year, one click makes an album.
  **Change photo** picks the photo that stands for the trip and **Rename** gives it your own name, used also for
  albums, exports, collages and highlights made from it. Both stay on this PC in the git‑ignored `covers.json`
- **Also in the photo…** – add a known person to a photo where the device did not find their face; the photo then belongs to them
  in People, search and filters. The official app does not see it; the list stays in the git‑ignored `marks.json`
- **Memories** – photos taken around today's date in previous years
- **Albums** – create, rename, set cover, delete, add and remove photos; deleted albums can be viewed and restored
- **People** – name the groups of faces the device has found, confirm its guesses, merge, rename, change
  a person's photo, remove wrong photos, see who appears together. Faces you reject wait under **Rejected faces**, where you can
  name several at once. A group you mark as **Unknown** is no longer offered and waits under **Unknown people**, from where it can be
  brought back. Studio remembers both in the git‑ignored `hidden.json`, so an answered offer stays gone.
  The page of a person offers more faces the local recognition on this computer thinks are theirs, with the year: the likely ones
  are preselected, the unsure ones stand apart. Nothing is added before you confirm, for 10 seconds it can still be taken back,
  and refused faces are not offered again. It reads only thumbnails already on the computer;
  **Fill in thumbnails** on the People page downloads the missing ones of photos with faces, one at a time with breaks. Faces without a
  name go first, it can be paused and it steps aside for any other work with the Monument
- **Birthdays and age** – enter a person's date of birth and their photos show how old they were. The dates stay in the git‑ignored
  `births.json` and are never written to the device
- **Faces** (on the page of a person) – every face merged into that person as a crop, the least similar first. Select the wrong ones and
  remove them or give them to the right person; a face in more photos can be opened and only some of its photos taken out
- **Face check** – goes through the confirmed faces of all named people and offers those that probably do not belong: dated before the
  birth, closer to somebody else (siblings), unlike everybody known, or not matching the age, which often means a wrong date. Each comes
  with a confirmed photo of both people to compare. Nothing changes until you decide, and a change can be taken back for 8 seconds.
  Only photos whose thumbnail is on the computer can be checked; the page says how many that is
- **Favorites** and **Trash** – star photos, move them to the trash and restore them. The trash can be emptied, or selected
  items deleted for good; Studio first says how many go, how much space it frees and which are originals of replaced videos
- **Clean-up** – near-identical photos, bursts, blurry photos, screenshots and the largest videos. The app suggests
  which photo of a group to keep (favorites and album photos always stay), you pick what goes to the trash. Filter by
  year, month or kind of group and let **Preselect suggestions** mark the worse photos of what you see; you adjust the
  marks, nothing is deleted until you confirm. Videos can be filtered by the device that took them, with the number and size
  of its videos; where the Monument does not know it, Studio goes by the file name and by photos taken around that time.
  **Compare** opens a group side by side in large pictures that zoom and
  move together, with keep or trash on the keys 1 to 6. From different dates it takes only clear smaller copies of the same
  picture (with the same file name any lower resolution counts, otherwise at most half the pixels). A smaller copy that
  has a place or a confirmed face the larger one lacks is labelled and left for you, and the larger one always stays; if only the smaller one has a date, the larger can take it over first. Comparing runs in your browser on
  the device's thumbnails (roughly half an hour for 50,000 photos, can be paused); nothing is sent to the internet.
  **Judge faces** then looks at groups with people in full-screen size and prefers the shot where everyone is sharp
  and has open eyes, and labels what is wrong with the others. It uses Google's MediaPipe model, downloaded once (10
  MB) and run locally in the browser; photos never leave the computer
  The **Drawings, WhatsApp, no people** tab finds what is not really a photo: drawings, pictures with text and greetings, screens,
  documents and blank shots (needs the content search index), everything from WhatsApp and photos without camera data. It
  combines with who is in it: no one you have named, no face at all, or a face without a name. The groups are a guess and
  "no one named" also holds landscapes and food, so nothing is preselected; favorites and album photos are skipped by
  **Select all**
- **To approve** (a tab of Clean-up, also on a phone) – everything that waits for your yes in one list: compressed videos, fixed and
  turned files, suggested faces, dates and turns. **Go through** shows one thing at a time over the whole screen with yes, no and
  skip (`Y`, `N`, right arrow); photos can be zoomed together, and an original can be sent to the trash only once both large photos have
  loaded. There is no single button that approves everything: bulk replacing stays limited to videos without a visible
  difference. Uncertain suggestions are only linked, not counted. During an outage of the Monument videos and turns can still
  be approved and wait in their queue, the rest is offered again once it is well
- **Videos that are there twice** – smaller or re-sent copies of a video are found by length, shape and thumbnail and listed among the near-identical ones,
  with a filter for photos or videos. Copies from different dates are never preselected
- **Fix dates** – finds your photos with no date or an impossible one (reset camera clock, future, too old for a digital
  camera) and offers similar photos that do have a date: near-identical and similar ones by the Clean-up fingerprints,
  neighboring file numbers and, if the content search index exists, similar content. The date is filled in from the file
  name (also `010520071917.jpg`; other photos of that series tell whether the end is a time or a counter) or from the best
  match, ready to confirm. **Clear cases** lists the ones that can be checked at a glance and confirmed together; related undated photos can be fixed along with it and the place can be taken over.
  The device refuses a place, so Studio remembers it and adds it with *Fixes into files* or an export.
  The device only changes its own catalog, the stored original keeps its EXIF, so the corrected date and location are
  written into EXIF when a JPEG is exported (other formats only get the right file time). Original values are kept in
  the git‑ignored `dates.json`; a wrong date can be put back, but the device probably cannot store an empty one
- **Fix the date of a series** – select the photos in the Library and choose *Fix date*. Set the date of one photo and the
  others line up around it: by file name, in the stored order, or keeping their gaps. You can set several photos,
  such as the first and the last one, and the rest is spread between them, also past midnight. Other photos of the same night
  are shown next to it, so a time can be taken over from a different camera with one click. Undo works as in Fix dates
  *Fix dates > Series* finds such series by itself: undated photos with consecutive file names, or a run from a camera with
  a reset clock. It compares them with dated photos of the same event (this needs the content search index) and keeps only
  matches that also agree in order, or in one common clock shift. The matched pairs are shown side by side, all other times
  are marked as estimates (expect them to be off by tens of minutes), and without a clear match no time is suggested. Nothing is written until you confirm.
  When the event cannot be told, the series gets an approximate period instead: from dated photos of the same people (the faces the
  Monument grouped), similar photos, the same camera and what was uploaded just before and after it. The card says how sure
  the period is and shows the dated photos behind it; opening the
  series fills in an approximate date, marked as such, to adjust and confirm. If the file names tell the day but not the year, you pick the year
- **Fixes into files** – writes the corrected date, the location taken over with it and the rotation into the photo file
  itself, so they hold outside the Monument too (JPEG only). The picture data is not re-encoded. The fixed file is uploaded as a
  new photo named `…_exif.jpg`, read back and compared, and albums and favorites are carried over. The original goes to
  the trash only after you compare both and confirm; anything that did not carry over is listed first.
  The device deletes an upload whose picture it already holds, even one in the trash, so a photo that is not rotated loses
  its last row (or column) of pixels in the header. If the device deletes it anyway, it is sent
  again one row shorter. One failed photo does not stop the queue; after several in a row it pauses, says why and goes on
  by itself.
  A crop or a filter made on the phone cannot be written into the file; such photos have their own group and can be saved
  whole, without that edit. Photos you leave as they are stop being offered.
  The device recognizes the people on the new photo by itself within minutes; the page checks once a minute and one
  button confirms all photos, including those where people are still missing. Studio itself remembers whoever the device
  did not find on the new photo
- **Viewer** – large preview, video playback, arrow keys, **download original**. Photo details (the `I` key) open under
  the picture and stay open while you move on; **Compare with others** (`P`) keeps the details of one item as a second
  line, also across pages, e.g. a compressed video against its original in the trash
- **Rotate** – buttons in the viewer or the `R` key (`Shift+R` the other way). A JPEG goes straight
  into a new file in one step through **Fixes into files**: downloaded, rotated without re-encoding, uploaded, and the
  original goes to the trash after you compare both. Other formats are saved on the device the way the Android app saves
  an edit; the original file is kept and rotating back restores it
- **Rotated photos** (optional, needs the content search index) – finds your photos that lie on their side or are upside
  down. Each is shown as it lies now and as it will look after turning. Clear cases are preselected; click off what
  should stay, fix the direction with the arrow and confirm a whole page at once. Upside-down and ambiguous ones are
  listed separately with nothing preselected. The search waits while confirmed photos are being turned. Confirmed
  JPEGs go straight into new files (see Rotate); a wrong rotation can be refused before the original leaves. Other formats
  are turned on the device one by one in a queue that survives a restart, and each can be undone. The rest between photos is chosen in
  *Settings > Speed of turning photos* (calm by default); when the device answers slowly or not at all, the queue goes
  back to the calm pace by itself. On 1,000 public
  photos the clear cases held 60 % of the truly rotated ones and 0.6 % of the upright ones, so look before you confirm.
  Straightened JPEGs can be sent on to **Fixes into files** from the same page. HEIC photos are
  decoded on your PC by a small add-on (pi-heif, 2 MB) that the page offers to download; RAW files (DNG) are left out
- **Restore old photos** (optional, needs the local AI install) – removes noise and grain, enlarges 2× or 4× and revives
  faded colors. A before/after slider with a zoom on every face shows what changed; the result is saved as a **new copy**
  with the original's date and place, the original is only read. The default method stays close to the source; the
  "sharper" one draws in detail and can change faces. Scratches and tears are not repaired. It can also
  brighten dark areas, such as faces against the light, without drawing anything in
- **Edit photos** – the `E` key or the sliders button in the viewer. **Look**: eight filters with adjustable strength, light, contrast, highlights,
  shadows, warmth, saturation and dark corners; *Auto* sets the sliders to suit the photo. **Crop**: free or a fixed shape, and levelling the horizon. Neither uses AI or needs an
  install; *Edit* in the selection bar applies one look to many photos, and *Auto* judges each of them by itself.
  **Portrait**: tap a style (natural, fresh, soft light, day make-up, evening) and set its strength, or fine-tune skin, spots, shine, dark circles, eyes, teeth, light, lipstick,
  blush and eye shadow. Each face in a group photo has its own settings, and the shape of the face never changes. It works without the AI install.
  **Focus** (only on portraits from Samsung phones that keep the needed data): tap what should be sharp, set the background blur or make everything sharp. No AI install.
  **Background** (needs the local AI install): blur it like a portrait
  lens, make it black and white, replace it with a color or another photo, or save the cut-out as a PNG. AI only finds where the
  foreground is and a brush corrects it; the people themselves are never redrawn.
  **Eraser** (same install): brush over a stranger, a wire or a date stamp and AI fills the place in from its surroundings; everything else stays as it was.
  **Find the stamp** in the eraser brushes over a phone name, a burned-in date or an app label by itself; check it and press Erase. If the
  Monument does not know the right date, the date in the picture is offered first. **Clean-up > Stamps in photos** lists such photos
  from your library and goes through them one by one; each copy is saved only when you press the button and the original stays.
  Watermarks that protect someone else's work (previews, photo banks, signatures, web addresses) and labels saying a picture was made
  with AI are left out.
  **Paint**: a brush with any color and size, undo and an eraser for the paint, no AI needed. With the local AI, a rough painting (a boat on a lake, a hat) can be turned into
  a real thing that fits the photo, best with a few words about what it is; only the painted place changes.
  **Text** (same install): write what should change, in Czech or English (*make it winter*, *turn it into a watercolor*), and AI redraws the photo on your
  graphics card. By default people and the foreground stay from the original and only the surroundings change; without that AI redraws faces too, so people may look slightly
  different.
  **Colors** (same install): AI colors an old black and white photo; yellowed and brown scans work too. The colors are its guess, not the real historical ones. Only the
  color is added, so faces and details stay from the original, and a slider sets the strength. The result is always a **new copy**
  with the original's date, place and camera, saved to the Monument or a folder
- **Slideshow** – full screen, from an album, memories, a trip, a person or any filtered list; 3–15 s per photo, shuffle,
  videos play to the end. Space pauses, arrows move, Esc ends
- **Motion photos** – photos with a short video inside (Samsung, Google and compatible phones) get a badge and a Play motion button
  (key M). The Monument does not mark them, so Studio recognizes them by the last 64 KB of the original: each phone photo when it is
  opened, or all of them after Settings → Find motion photos, one at a time and pausable. Writing dates and rotation into files keeps
  the video, and Clean-up does not preselect a motion photo when the copy to keep is a still.
- **Best of the year** – *Memories > Best of the year* suggests 30 to 300 photos and videos of any year: favorites, named people and
  sharp photos first, spread over months, trips and people, without near-identical shots. Drawings, screenshots, documents, WhatsApp
  pictures and files whose name says another year are left out (favorites stay). Replace or remove what you do not like, add photos
  from anywhere with *To best of the year*, then make an album, a collage or a highlight video from it. Nothing is written to the
  Monument until you create the album; your changes are kept on this PC in the git‑ignored `best.json`
- **Smart albums** – *Albums > Smart albums*: an album is a rule and fills itself as photos arrive, for example two people together in the
  summer of 2026. A rule combines people (all of them, any of them, without somebody, nobody else), their age, dates, months of any year,
  places, what is in the picture (needs content search), photos or videos and favorites. A library filter can be saved as one. What does not
  belong can be removed by hand. Everything stays on this PC in the git‑ignored `smart.json`; *Save to the Monument* makes an ordinary
  album of what is in it now, and only when you ask
- **Highlights** – one click on a trip, album, person or a whole year makes a video: the app picks good photos and short
  video clips (favorites, people, sharpness, every day represented, no near-identical shots), you can swap any of them,
  add a title and your own music, and get a 1080p MP4 in a folder on the PC. Needs [ffmpeg](https://ffmpeg.org); on Windows
  the app offers to download it. Uses an NVIDIA card when there is one, otherwise the processor
- **Collages and GIFs** – from memories, a trip, an album, a person or any selected photos. The app picks good photos and
  finds a layout that crops as little as possible and keeps faces whole; swap, replace or remove photos, move the crop, add
  a caption. A burst becomes a GIF and/or a short MP4, with hand shake evened out. Saved to a folder on the PC; a copy goes
  to the Monument only when you tick it. GIF and MP4 need ffmpeg
- **Export / backup** – originals in full quality with their real file names. An album or a trip gets its own
  folder, anything else can be sorted into year/month folders. Shows the size and free space first, never
  overwrites a different file, and re‑running it only downloads what is missing
- **PC backup** – pick folders on this computer; Studio shows which photos and videos are missing on the
  Monument and uploads them, once or automatically every 15 minutes while it runs. Files are matched by content,
  so a photo that is already there under another name is not uploaded again, and one you deleted on the Monument
  does not come back by itself. Files on the computer are only read, never changed
- **Backup check** – *Backup and copies > Backup check* compares your part of the library with another copy of the photos, a folder or a
  disk this computer can see, and lists what is missing there, what is probably damaged and what is there only as another version,
  such as the original from before a date fix, a rotation or video compression. It only reads the copy, never changes it, and asks the Monument
  for nothing but thumbnails of the listed items. Photos are matched by content (SHA-1). For most videos the device keeps no fingerprint of the content, so only the
  name and size can be confirmed, and the page says so. Damage is reported only when the file itself shows it: empty, cut off, zeros, or content that changed since the last check
  while the file date did not. Reading a large disk takes hours; it has low priority, continues after a restart or when the disk comes back,
  files already read are not read again, and with night mode on it reads only at night unless you say otherwise. Results are in `cache/copies/`
- **Video compression** – shrinks large videos to HEVC on an NVIDIA graphics card (needs [ffmpeg](https://ffmpeg.org);
  on Windows Studio can download it). You compare both versions and confirm; only then is the new one uploaded and
  the original moved to the trash
- **New videos stored compressed** (off by default, *Settings*, offered only when the graphics card can do it) – videos from the PC backup and
  large ones the phone sends through Studio are compressed first and only the smaller version is stored. The original stays on the computer or phone
- **Night mode** (off by default, *Settings > Night mode*) – photo rotation, *Fixes into files* and content search indexing run only
  within the hours you set (23:00 to 6:00), one after another, so the day stays free. It runs only what you have confirmed or
  switched on; confirming a fix or undoing a rotation still works at once, and **Start now** does not wait for the night. New
  uploads to the Monument from elsewhere, such as a phone backup, get five quiet minutes each time; they are noticed from the
  catalog, so up to a minute or so after the first photo arrives. A queue that keeps failing stops until you let it go on, and
  after three outages the device is left alone until the next night. In the morning Studio shows what was done, what failed and
  why, what is left and what held it up, including a sleeping computer. On Windows it can put off idle sleep while it works; it does
  not wake a sleeping computer or change power settings. Settings and the summary are in the git‑ignored `night.json`
- **Monument watchdog** – when the device stops answering, or says it has no storage, Studio stops sending it anything: sync,
  uploads, compression, rotation, indexing, thumbnails and night mode all wait. Only one light request goes out, after 30 s and
  then less and less often, at most every 5 minutes. One good answer is not enough to go on: the device has to answer for 2
  minutes in a row (longer after repeated outages) and hand out a byte of an original from its disk; long tasks then wait
  another 10 minutes. A strip on every page and a Windows notification say what is going on. *Settings > Monument watchdog*
  keeps the history of outages with what Studio was doing in the 10 minutes before each of them, in the git‑ignored `guard.json`.
  While the Monument is fine, the disk is tested with a one byte read every 10 minutes
- **Copy to me** – select another user's photos or videos and copy them into your own library. The device has no call for
  changing the owner, so Studio downloads the original, uploads it under your account, then downloads the copy back and
  compares it. Date and coordinates carry over; albums, favorites, names of people and edits do not. The other user's items are
  only read, so deleting the originals is up to them. In that user's view, what you already have carries a "Have it"
  badge, can be hidden with one button and is left out when you select a whole day or everything
- **Device** – firmware, network, disks, users, restart
- **API Explorer** – fire any GET at the device and inspect the raw JSON

Click a photo's round check mark to start selecting; Shift+click selects a range.

## Run (Windows)
1. Install Python 3.8+ (if you don't have it).
2. Double‑click **run.bat** (or `python monument_studio.py`).
3. A browser opens at `http://127.0.0.1:8787`.
4. Open **Settings**. Click **Find on network** to scan your local network for the device and fill in
   its IP automatically, or type the IP yourself. Then enter your credentials (below), **Save**, **Test**.
5. The catalog downloads by itself. The first run takes a few minutes on a large library;
   after that only changes are fetched, automatically once a minute.

Works on macOS/Linux too: `python3 monument_studio.py`.

## Finding the device's IP
The **Find on network** button in Settings scans the private networks this computer is on
(`10.x`, `172.16–31.x`, `192.168.x`) for anything answering the Monument API on the chosen port,
and lists what it finds with the firmware version. Pick one and the IP is filled in for you.
It only probes your own local network, never the internet, and it only finds the **address** —
you still need the `clid` + `Authorization` below. If the scan finds nothing, make sure the device
is powered on and on the same network, then enter the IP by hand (your router's device list, or a tool
like Advanced IP Scanner, will show it). The IP can change when the device reconnects; a fixed/reserved
IP in your router avoids re‑scanning.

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

## Content search (optional)
The app works without it. To add it on Windows with an NVIDIA card (8 GB of memory is enough) and about 15 GB of free disk space:
1. In **Settings → Content search** click **Install**, or run `install-ai.bat`. It creates `ai-env/` (PyTorch and other
   packages) and `ai-models/` next to the app; the downloads are several GB.
2. Click **Start**. The app goes through the library in the background: first what is in the pictures, then text in photos and
   speech in videos. You can pause it, close the app and continue later, and search what is already done. New photos are added
   by themselves. The device is read slowly on purpose (two requests at a time, with rests) and left alone when it stops answering;
   after an outage or a restart of the app, indexing continues once the device has been fine for 10 minutes.

Models: [SigLIP 2](https://huggingface.co/google/siglip2-so400m-patch14-384) for pictures,
[Whisper large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) for speech, PP-OCRv6 (via RapidOCR) for text,
[opus-mt-cs-en](https://huggingface.co/Helsinki-NLP/opus-mt-cs-en) to translate Czech descriptions. Search by picture always shows
the closest matches, even when nothing in the library really fits.
The internet is used only for the installation. The index in `cache/ai/` holds texts from your photos and videos, so keep it
private like the photos; delete that folder to remove it. To remove the AI itself, delete `ai-env/` and `ai-models/`.

On Linux: `python3 -m venv ai-env && ai-env/bin/pip install -r requirements-ai.txt && ai-env/bin/python ai_worker.py setup
&& touch ai-env/ready.txt` (not tested).

## Updates
When Studio runs from a git clone on the `main` branch, it asks GitHub every 30 minutes whether `main` is newer (`git fetch`, nothing else
is sent). **New version** then appears at the top; it lists the merged changes and, once you confirm, updates and restarts Studio.

- Before the restart Studio waits for exports, highlights and photo repairs, then stops the queues and finishes the item in progress. The
  queues are on disk and go on about 10 minutes after the start, once the device has been answering well.
- The update is a fast-forward only. With hand-changed files, local commits or another branch, Studio says so and changes nothing.
  Git-ignored files (`config.json`, `dates.json`, `covers.json`, `best.json`, `smart.json`, `marks.json`, `stamps.json`, `hidden.json`, `births.json`, `nicks.json`, `phones.json`, `web_access.json`, `cache/`...) are not touched.
- If the new version does not start, the previous one comes back by itself. A version that starts but is broken can be taken back in
  **Settings → Studio version**, or at `http://127.0.0.1:8787/update`, a page that works without the main one.
- **Restart Studio** in the same place does the same without changing the version.
- A browser signed in on another device can update and restart Studio as well; the page waits and comes back by itself. If the new version does not answer
  other devices although the old one did, it is taken back like one that does not start. The Android app cannot start an update.

`python monument_studio.py` therefore runs as two processes: `studio_launcher.py` holds the window and restarts the other one.

An APK of the Android app put into the git-ignored `phone-app/` folder is offered to paired phones as an update (the highest version code
wins). Android itself checks that it is signed with the same key and asks before it installs it. What a version brings is written in
`android-app/app/src/main/assets/news.json`; every new version code needs an entry there, and Studio reads the list from the APK itself.

## When something goes wrong
Studio writes errors, slow answers of the device, long waits and script errors of the page to `logs/studio.log` (git‑ignored, at most
8 MB). **Settings → Error log** downloads it as one text file. The device key, search queries and names of people are left out of the
download; file names may be in it, so look through it before you post it publicly.

## Android app
[`android-app/`](android-app/) holds an independent Android app for the same device: timeline, albums, people, trash and
automatic upload of new photos. **Settings → Connect a phone** shows a code it can scan. See its [README](android-app/README.md).
**Settings → Studio on the phone** lets the app ask Studio for content search, have a photo restored, the foreground of a photo found, a highlight video made or large videos made smaller on this computer, hand over videos over 50 MB that the Monument does not take from the phone (or all photos and videos, when chosen in the app), and share the names and main photos of trips, the people added to photos and the nicknames of people. It is off by default. When turned on, Studio opens a
second, encrypted entry on port 8788 for paired phones in the home network (`phone_link.py`); it answers searches, exchanges those names, photos and people in both directions (the newer choice wins), restores a photo and saves the copy to the Monument when asked, finds the foreground of a photo, erases things from it, changes it by text, colors it or turns a painting on it into a real thing for the editor in the app (also a photo sent from the phone, which is deleted when the editor is closed and needs no Monument to be set up), makes a highlight video, hands finished ones over together with a newer version of the app, makes videos smaller and replaces an original (which goes to the trash) only one at a time after it is confirmed on the phone, copies large videos from the phone to the Monument through its network folder (`phone_videos.py`), and does nothing else, and
does not serve the page of Studio itself (that is a separate switch, see below). The key and the list of phones are in the git‑ignored `phone_link.pem` and `phones.json`.

A phone can also be connected **for photo editing only** (for example a child's phone), or switched to that later in the same place. Studio itself then refuses
everything but editing the phone's own photos and downloading a new version of the app.

## Studio in a phone browser
Studio's own address, `127.0.0.1:8787`, answers this computer only and has no sign-in, so do not expose it. **Settings → Studio in a phone browser**
(off by default) opens a second entry for the same page on port 8789 (`web_access.py`), for a phone or another computer at home or over a VPN:

1. Turn it on. If Windows asks about the firewall, allow private networks.
2. Click **Sign in a device**, scan the code with the phone camera and open the link. The code works once, for 5 minutes.
3. The browser warns about the certificate, because Studio made it itself. Choose *Advanced* and *Proceed*. The connection is encrypted.
4. Next time just open `https://<address of the computer>:8789`. Over a VPN it is the same address, as long as the VPN leads to the home network.

A signed-in device can do almost everything the page on the computer can, including deleting photos. Only on the computer: the device key and connection,
the network folder, the API Explorer, connecting phones and signing in devices. Each device can be signed out on its own and an unused one
lapses after 90 days. Requests are taken only from private and VPN addresses (`10.x`, `172.16–31.x`, `192.168.x`, `100.64–127.x`), under the numeric
address of the computer, and writes only from Studio's own page. Do not forward the port to the internet on your router. The list of devices (hashes of
their keys only) is in the git‑ignored `web_access.json`.

If the phone cannot connect: check that Studio is running and the computer awake, then in *Windows Security → Firewall & network protection → Allow an
app through firewall* tick Python for private networks, or for public ones if Windows treats the VPN as public.

## Build a standalone .exe (optional)
```bash
pip install pyinstaller
pyinstaller --onefile --add-data "ai_search.js;." --add-data "photo_edit.js;." --add-data "portrait.js;." --add-data "refocus.js;." --name MonumentStudio monument_studio.py
```
Output: `dist/MonumentStudio.exe` — double‑click, no Python needed.

## How it works
A local `ThreadingHTTPServer` serves the single‑page UI and proxies `/api/*` to the
device, adding auth headers and disabling TLS verification (the device cert is for
the now‑dead `*.device.getmonument.com` domain). The catalog is reconstructed from
the device's `transactions` change‑log (10 = insert/update, 11 = image changed, 20 = delete,
21 = delete all) and cached to `cache/catalog.json`; thumbnails cache to `cache/thumbs/`.
The server only answers requests from its own page on this computer; other devices go through a separate entry with a sign-in, if you turn it on.

**What leaves your network:** nothing, unless you turn on the detailed map or click "Download ffmpeg" (about 200 MB from
GitHub, checked against the published SHA-256). With the detailed map on, the local server downloads map
tiles from `tile.openstreetmap.org` and keeps them in `cache/tiles/` for 30 days. OpenStreetMap sees your IP address
and which map areas you look at; no photos, names or coordinates of photos are sent. The "Mapy.cz" link in photo
details opens that photo's position on mapy.cz, only when you click it.

**PC backup:** the device's `checksum` is the SHA-1 of the whole file for photos, but for most videos only the SHA-1 of
the lowercased `name.size`. A renamed video is therefore recognized by downloading the device's video of the same size and
comparing it. Videos under 50 MB are uploaded in one piece (`POST v2/content`): the official app sends them in 10 MB parts to
`v2/content/chunk`, but in a trial the device dropped 22 of 27 such videos a minute later and kept every one sent whole.
It refuses a 67 MB body (413), so larger videos go through the network folder if it is on, otherwise in parts like
photos of 10 MB and more. A file counts as
backed up only once it shows up in the catalog. The device can take minutes to process an accepted file and sometimes drops
it; Studio keeps following such files and uploads dropped ones again. The folder list and file hashes are in the local, git‑ignored `backup.json`.

**Reading originals:** the device stopped answering when a large video was downloaded in one piece, so every original
(compression, export, backup check, highlights, viewer) is read in 4 MB parts, one at a time, with a pause of at least one
second between them. That is about 3 MB/s, so a 4 GB video takes roughly 20 minutes. An interrupted download for compression continues where
it stopped. After an outage or a restart of the app, the
compression queue, the "copy to me" queue and the PC backup wait until the device has been fine for 10 minutes; a job you start yourself
begins at once unless there has been an outage since the app started.

**Network folder:** in Settings, compression can be switched to read videos from the Monument's network folder (Samba) instead of
downloading them, in the same small parts but with a pause of only 0.15 s, or as long as the part took if that is more. New videos over 50 MB (compression, PC backup, copies) are written to its
`QuickImport` folder, from which the device files them by itself; in a trial it kept all of them up to 311 MB. The device takes a file
as soon as it is closed, even an incomplete one, so Studio looks for the new item with the full size in the catalog and moves an
incomplete copy to the trash. Nothing else is written there. A second switch sends everything that way: photos and videos from the phone,
the PC backup, edited and restored photos. They are then never sent over the web service instead. Only photos that Studio writes fixes into keep
using it, because the original is replaced only when the checksum of the new one fits. Whether the device takes photos from the folder is untested. A file is used only if
its name, size and a 64 kB sample match what the device returns; otherwise, or when the folder is not available, the video is downloaded
directly, and the compression page says which way was used and why. Leave the user name empty to use the sign-in Windows already has. A password
is kept in `config.json` encrypted for your Windows account (DPAPI) and is never shown in the page. Windows allows only one sign-in per server, so an
existing one wins.

**Video compression:** the converted file must match the original in number of frames, length, resolution, sound, HDR and location, and decode
from start to end. After you confirm, it is uploaded, compared, and gets the original's date,
albums and favourite flag. The new file is named `<name>_komprese`, because the device once dropped
one that had the original's name. If anything could not be carried over (for example tagged people), both versions stay and you
decide. The picture is also scored against the original (VMAF, if ffmpeg has it); videos scoring under 90 or
missing camera data are kept out of the first "Replace all" button and have their own. Bulk replacing goes one at a time; if one fails, the rest goes back to waiting for you. Videos already below 3 Mbit/s per megapixel are skipped without downloading, results that save less than 15 % are thrown away. Dolby Vision and HDR10+ become regular HDR;
Studio says so before you confirm. Work files and the queue are in `cache/compress/`.
Slow checks are optional in Settings (`compress_checks.py`): reading the whole uploaded video back (off by default), playing the converted file from
start to end and scoring the picture (both on). The size and 12 places of 256 kB from start to end are always compared before the original goes to the trash.
Videos shot in Log are never converted: the phone shows them through a LUT and it is not proven which mark in the file it goes by. Studio reads the last 4 kB of each chosen video and says so before
the conversion starts; the way out is to edit the video on the phone and compress the edited copy. The still pictures
for comparing HDR videos are converted to ordinary colors, otherwise both sides would look faded.
Tracks that ffmpeg would drop (GoPro telemetry with GPS, DJI and other sensor or subtitle tracks) and the camera's settings are copied into the
new file byte for byte and compared afterwards; if that is not possible, Studio says so and leaves the video out of bulk replacing. `history.json`
there remembers which quality was tried and what it saved, so a compressed video is not offered again. If the device drops an uploaded video, Studio
does not send it again by itself.

**New videos stored compressed:** (`fresh_video.py`) the same conversion and checks. Nobody confirms these, so the original goes unchanged when
the gain is under 15 %, the picture scores under 90 or cannot be scored, camera data or Dolby Vision would be lost, or the file has no recording date
inside. HDR10+ becomes regular HDR. `small_videos.json` (git-ignored) records which original is stored as which smaller item; the backup check counts
such an original as stored only while that item is in the library with the same size. Keep that file: without it Studio cannot tell they belong together.
The phone app asks with `POST /link/small` (`{device, user, files: [{sha1, size}]}`, up to 200) and gets
`{found: [{original, id, size, sha1, checksum}]}`, also for originals replaced later on the compression page (kept in its history by SHA-1 and by the
original's catalog checksum, so it works after the trash is emptied). In `/link/video` it sends `small: true` to allow a smaller version and then gets `small: {size, sha1}` with the
`id`, and `making` (0 to 1) while it is being compressed; without `small` its original is stored.

Restoring photos runs on this computer's graphics card. The only download is the model weights (up to 145 MB, on first
use, SHA-256 checked) from the official GitHub releases of [SwinIR](https://github.com/JingyunLiang/SwinIR) (Apache 2.0),
[SCUNet](https://github.com/cszn/SCUNet) (Apache 2.0) and [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) (BSD 3-Clause).

Photo editing draws the picture in the browser on the graphics card (WebGL 2), so the preview and the saved copy come from the same code.
Portraits (`portrait.js`) use Google's MediaPipe Face Landmarker (Apache 2.0, 10 MB, the same download as **Judge faces**) only to find 478 points of each face. Masks are
drawn from them and the original pixels are adjusted on the graphics card: nothing is generated, pores stay, and outside the face the photo is untouched. Beards, glasses and moles are kept.
Sizes are in multiples of the face width, so a preview and a full-size copy match. Studio cannot tell children from adults: no style is applied by itself, the first three have no
make-up, and **Use on the other faces too** leaves make-up out. Faces seen from the side or lying sideways may not be found.

Refocusing (`refocus.js`) uses what the phone stores behind the photo: the complete picture before blurring and a depth map (`depth_photo.py` reads them). Sharp places are therefore real
pixels and only the blur is computed, from the depth. The **Focus** tab is hidden when either is missing or they do not match the photo. The format was checked on one landscape JPEG from a
Galaxy S25 Ultra; HEIC portraits are not supported.
The eraser fills the brushed area in with [LaMa](https://github.com/advimman/lama) (Apache 2.0, 195 MB, downloaded from huggingface.co on first
use, SHA-256 checked; the weights were compared with the authors' own release). LaMa works on a shrunken copy, where it is at its best, and
the fine texture and grain are then copied from similar places of the same photo at full resolution (`erase_fill.py`). Only the brushed pixels
are replaced. With too little free memory on the graphics card it runs on the processor.
Stamps in the library are found from the text that content search has already read (`stamps.py`), so the device is not asked for anything.
Their exact place is read from the opened photo with the same text recognition (`stamp_find.py`). What you decided is kept in the git-ignored `stamps.json`.
The Android app has both too; computing and the list stay in Studio (`/link/edit`, `/link/stamps`).
Editing by text uses [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) (Apache 2.0, 16 GB with its language model,
downloaded from huggingface.co on first use, SHA-256 checked, an interrupted download continues). The weights stay in RAM and go to the card one block at
a time, so the card does not need room for the whole model. Large intermediate results are computed in strips that wait in RAM, so about 3 GB free on the card is enough. With less, a smaller picture is drawn (1 or 0.6 megapixels) and Studio says so. It takes about 14 GB of RAM and one to two minutes per edit on an RTX 5060. The picture is drawn at up to 1.5 megapixels and enlarged to the size of the photo, so redrawn areas have softer
detail. Two things are always refused and there is no setting for it: undressed or sexual pictures of people, and changing clothes when the
photo probably shows a child. The instruction is checked by a word list and the language model, the photo by the content search model (without it, changes of clothes are refused),
and the photo and the result by the [classifier](https://huggingface.co/Falconsai/nsfw_image_detection) (Apache 2.0) that the model's authors use. These checks can make mistakes.
Coloring old photos uses the same FLUX.2 klein model and the same download, with a fixed instruction (`colorize.py`). The model redraws the whole
picture, so only the colors (the a and b parts of the Lab color space) are taken from it and the lightness of every pixel comes from the original at full resolution.
Painting needs no AI: the strokes lie over the photo and its filters and are saved as you see them. **Make it real** hands a crop around the painting to the
same FLUX.2 klein model (`paint_edit.py`), which replaces the rough shape with a photorealistic thing. Only the painting and its close surroundings, where the picture really changed
(a shadow, a reflection), come from the model, everything else keeps the original pixels. The two limits above apply here too.
The Text tab can also use [Qwen-Image 2.1 Turbo](https://huggingface.co/Qwen/Qwen-Image-2.1-Turbo) (`qwen_edit.py`), run by [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (MIT).
Its Qwen Research License allows only research and evaluation, so FLUX stays the default and the weights are only downloaded from huggingface.co (11 GB, SHA-256 checked), never
bundled. Files already downloaded by [Kokon](https://github.com/GabrieleLozupone/kokon) in its default folder are used in place. The same checks run before and after both models.
On an RTX 5060 an edit took 90 to 140 s, against 55 to 75 s with FLUX. Qwen can shift the picture by a few pixels.
The foreground is found by [BiRefNet](https://github.com/ZhengPeng7/BiRefNet) (MIT, 444 MB, downloaded from huggingface.co on first use, SHA-256
checked). It takes about 3.5 GB of memory on the graphics card; with less than 4 GB free it runs on the processor instead, which is slower.

Finding rotated photos first reuses the image descriptions made by content search, so it needs nothing from the device, and
rules out photos that are clearly upright. The rest (about half on public photos) are then loaded as thumbnails and judged by
[deep-image-orientation-detection](https://github.com/duartebarbosadev/deep-image-orientation-detection) (MIT, 80 MB,
downloaded on first use, SHA-256 checked) on the processor. `orientation_head.bin` holds the weights of the first step, trained on
1,500 photos from [Open Images](https://storage.googleapis.com/openimages/web/index.html).

Sorting by content also reuses those image descriptions: `kind_worker.py` compares each one with the sentences in
`photo_kinds.py` ("a colouring page", "a photo of a child"...), whose vectors are in `photo_kinds.bin`. It reads nothing from the
device and needs no graphics card.

Suggesting who an unnamed group of faces is: `people_worker.py` compares the faces with those already confirmed and prefers photos
from about the same time. Faces come from the thumbnails, the vectors stay in `cache/people/` on the computer, and nobody is
named without a click. It uses [AuraFace v1](https://huggingface.co/fal/AuraFace-v1) and
[SFace](https://huggingface.co/opencv/face_recognition_sface) (both Apache 2.0) with
[YuNet](https://huggingface.co/opencv/face_detection_yunet) (MIT), 300 MB downloaded when turned on, SHA-256 checked, on the
processor. The model cards do not name the training photos, so check that before publishing a product with them.
`tests/try_people.py` measures the accuracy on faces already confirmed.

Files: `monument_studio.py` (server and UI), `pc_backup.py` (PC backup), `photo_repair.py` + `repair_worker.py`
(photo restoration), `photo_edit.py` + `photo_edit.js` + `portrait.js` + `refocus.js` + `depth_photo.py` + `edit_worker.py` + `cutout_model.py` + `erase_fill.py` + `paint_edit.py` (photo editing), `stamps.py` + `stamp_find.py` + `stamps.js` (stamps in photos), `photo_turns.py` + `photo_turns_page.py` + `orientation_worker.py` (rotated photos), `photo_kinds.py` + `photo_kinds_page.py` + `kind_worker.py` (clean-up by content and people), `original_read.py` (gentle reading of originals), `share_read.py` + `share_page.py` (network folder), `quick_import.py` (large videos through QuickImport), `video_compress.py` (video compression), `fresh_video.py` (new videos stored compressed), `compress_checks.py` (optional checks), `trash_bin.py` + `trash_page.py` (emptying the trash), `video_source.py` (which device took a video), `video_tracks.py` (sensor tracks in compressed videos), `people_marks.py` (people the device did not see), `people_match.py` + `people_match_page.py` + `people_worker.py` (suggesting who it is), `people_births.py` + `people_ages.py` + `people_ages_page.py` (birthdays, age, all faces of a person, face check), `thumb_fill.py` + `thumb_fill_page.py` (filling in thumbnails), `find_query.py` + `find_people.py` + `find_page.py` (search by a sentence), `photo_rule.py` (photos by a rule), `world_map.py` (country outlines, Natural Earth, public domain),
`tag_names.py` (Czech names of the device's tags), `ai_search.py`, `ai_search.js`, `ai_worker.py`, `ai_env.py` (content search), `highlights.py` +
`highlights_page.py` (highlight videos), `best_year.py` + `best_year_page.py` (best of the year), `photo_rule.py` (picking photos by a rule) + `smart_albums.py` + `smart_albums_page.py` (smart albums), `motion.py` (the file formats) +
`motion_store.py` + `motion_page.py` (motion photos), `collage.py` + `collage_page.py` (collages and GIFs), `ffmpeg_tool.py` (finding, running and installing ffmpeg).

Image sizes the device knows: `tn`, `fs` (screen size, playable MP4 for videos) and `orig`.

## Tests
```bash
python -m unittest discover tests      # against a fake device, no Monument needed
python tests/fake_monument.py 20000    # try the UI with a made-up library
```

## Notes & limitations
- Built from reverse‑engineering the Android app and checked against firmware 3.3.5.
- The device cannot undo merging or deleting people. The requests for people follow the Android app; they are
  tested against the fake device only.
- Rotation uses `POST`/`DELETE content/{id}/edit` as found in the Android app. The device redraws its previews a few
  seconds after it answers, so saving waits for the new preview.
  Before saving, the original is copied to `cache/originals/`; the copy is removed only after the device has returned the
  original unchanged. Export and "download original" give the original, unrotated file. Videos, other users' photos and
  photos edited on the phone (crop, filters) cannot be rotated here.
  The queue of **Rotated photos** and its undo, and `turns.json` which it needs for that, were tested against the fake device only.
- Deleting **shared** content owned by another user is rejected by the device
  server‑side; the client cannot override that.


## Also in this repo
- [`android-patch/`](android-patch/) — rebuild the **cloud‑free patched Android app** from your own stock apk (patcher + documented smali patches + first‑run cloud mock). See [android-patch/PATCHES.md](android-patch/PATCHES.md).

## License
MIT. Not affiliated with Monument Labs.
