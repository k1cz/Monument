# Home Photos (working name)

An independent Android app for a photo device in the home network. It browses the library and backs up new photos and videos
from the phone by itself. No cloud, no account, no analytics; it talks only to the device and the computer it was paired with.

It is written from scratch against the device's local HTTP API and contains no code, pictures or built-in values of the
manufacturer's app. It is not made, endorsed or supported by Monument Labs.

## What it does
- **Photos** by day, by month, as a mosaic or as an overview of years, with a fast scroll handle; pinching changes the size of
  the thumbnails and the choice is remembered. **Albums**, **people**, **favorites**, **trash**; full screen with zoom, video
- **Search** by place, person, thing in the photo, camera, file name or date (`2021`, `10/2021`, `24. 10. 2021`), and **filters** with
  the number of photos each option gives. **Memories** from around this day in earlier years. **Trips**, which can get
  a name and a main photo of your own (kept in the phone) or be kept as an album
- **Search by content** with Monument Studio on a computer: text in photos, words said in videos and photos that match a description.
  It is off until both sides are connected, and everything else works without it
- **Map** of all photos or of what was found, on outlines of countries that are part of the app, so nothing is downloaded from the
  internet and nobody learns where the photos were taken. Near photos make a pile, tapping it comes closer. A position leaves the
  phone only when **Other map app** is tapped in the details of a photo
- **About the device**: firmware, network, storage, users, and a restart with a confirmation (not while a backup is running)
- **Changes on the device**, own photos only: rotation, date (offered from the file name, or moved together for several photos),
  album cover, removing a wrongly recognized person, renaming and merging people. Rotation works as in the official app: the device
  gets a rotated copy and keeps the original. The original is kept in the phone as well until the device proves that it still has it.
  A date is changed in the device's catalog, not in the file, and the previous one is offered back.
  Rotated and edited photos keep their date: after both changes the device handed out the edited copy instead of the original
- **Clean-up** of own photos: the same ones, series, blurred ones, screenshots, large videos, and drawings, documents, pictures from WhatsApp or photos
  without anyone you have named (what is in a photo is told by Monument Studio, the rest the app knows by itself). Filters by year, month, kind of groups
  and the device that took a video. Photos taken within 10 seconds of each
  other are compared by their thumbnails when asked for. Nothing is chosen without the user and everything goes to the trash only
- **Videos that are there twice**, under *Same* in Clean-up with a filter for photos or videos: identical files, and copies made smaller or sent by a
  messenger, told by their length and thumbnail. Copies from different times are marked and never selected in bulk
- **Faces**, on top of the People tab: groups of similar faces without a name, one after another, to be named, joined to somebody or put aside
  ("I don't know them", which can be taken back and is shared with Studio both ways; "Throw away" does the same and only the app keeps those apart); suggestions to confirm or refuse; and single faces nobody
  has, also the refused ones. A page of a person offers their suggestions and **Add more faces**. Another photo can be chosen for a person.
  One face can be in many photos: **Look at all faces** (or holding a tile) shows it in each of them, and those left out do not get the name
- **Who is in the photo**: a button in the opened photo frames the faces and shows their names. Tapping one confirms the name, takes it
  away or gives it to somebody else, also to a new person. In a turned photo the frames are turned as well; in a cropped one, where the
  place of a face is not known, only the names are shown
- **Restoring an old photo** on the computer with Monument Studio: less noise, a larger size, brighter dark areas, revived colors. The phone shows the original and
  the result next to each other, and only then Studio saves a new copy to the device. The original stays
- **Error log** (Backup, at the end): crashes, a stuck screen, failed and slow requests, backup runs, troubles with Studio. It stays in the
  phone until you send or save it, and holds no keys, codes, addresses or names of people and files (`Journal.kt`)
- **Memories on the home screen**: a widget with a photo from around this day in an earlier year, another one every three hours, and, when turned on in
  Memories, a quiet notification at about eight in the morning. At most four pictures a day are read from the device, one after another, and those for
  today and tomorrow stay in the phone, so they are there also away from home. Signing out deletes them.
- **Highlights** of a trip, an album, a person, a year or selected photos, made on the computer by Monument Studio. The app shows the chosen photos,
  lets you replace any of them and set the title and length, and shows the progress. The film stays on the computer; the phone downloads it to play,
  save or send it
- **Making large videos smaller** on the computer by Monument Studio, picked in Clean-up or in the library. The app compares pictures of both versions, plays the
  new one, and only after you confirm does Studio upload it, verify it and put the original in the Monument's trash, one video at a time also when you confirm more of them at once. A card among the albums shows what is being done, also when it was started on the computer. Videos made smaller before
  are left out and labeled with the quality and the saving, as long as Studio on the computer remembers them; other qualities that were tried are shown too.
  Videos shot in Log would stay faded, so they are named before the start and left out
- **Videos shot in Log** are recognized by the end of the file and opened in Samsung Gallery, which can give them full colors. One that is only on the
  device is first saved to the phone, in small parts and only when asked for (`LogShot.kt`, `LogScreens.kt`)
- **People the device did not see**: "Also in the photo…" says who else is there. It works in the person's photos and in search. The device has no way to
  store it, so the list is kept in the phone and shared with Studio both ways; the official app does not show it
- **Updates**: when Studio on the computer has a newer version of the app, the Backup tab offers it. The app checks that the file is whole,
  Android checks its signature and asks before it installs it
- **Collages** of 2 to 9 selected photos, made in the phone: several layouts that cut off as little as possible and keep to the faces, four
  shapes, a frame, swapping photos. The result goes to the phone's gallery or to another app, the device gets nothing
- **Animations (GIF)** of 2 to 30 selected photos in the order they were taken, with a choice of speed, shape and playing there and back.
  Made in the phone as well (`Gif.kt`)
- Selecting several photos: favorite, album, trash, restore. Sharing the original
- **Automatic backup** of chosen folders, soon after a photo is taken and once an hour, on unmetered networks unless allowed
- **Uploads**: which file is on its way and how much of it has gone out, what waits, what is done, what failed and why
- **Folders of the phone** with a mark on every photo (on the device, missing, waiting, failed, unsure), and picking single
  photos to be uploaded. The marks come from the copy of the catalog in the phone, browsing folders asks the device nothing
- **Videos in the phone**: which of all of them the Monument really has, whichever app sent them, and which are missing or unsure. Missing
  ones can be picked and sent
- **Photos not backed up yet** are on the timeline among the others with a mark on them, taken from the folders that are backed up. They
  can be opened, shared and backed up from there; the look menu hides them. Files deleted on the device stay out (`OnlyHere.kt`)
- **Details** open under the photo (next to it when the phone lies on its side), stay open while you swipe and also the next time, until you turn
  them off. **Compare with others** keeps the details of one photo or video as a second line, wherever the next one is opened from (`InfoPanel.kt`)
- **Motion photos** from Samsung and Google phones: a mark on the small picture and a button in the opened photo that plays the video inside it. The device does
  not mark them. A photo from a phone is recognized by the last 64 kB of its original when you stay at it for a moment, and those that Studio has found are taken
  over; the app never searches the library by itself. Clean-up prefers to keep the motion photo, and before a similar one goes to the trash it checks whether a
  video would be lost with it (`Motion.kt` in both modules)
- **Without a Monument** the app is a gallery of the phone: all its photos by date, folders, details from the file, collages, animations, the photo
  editor and the phone clean-up. Edits are saved as new files in the phone. Studio can be connected for the AI tools of the editor, it does not need
  a Monument for them either. A Monument can be connected at any time on the page **More**, everything that depends on it is hidden until then
- **From Studio**, when it is connected: what the computer is working on and how much waits for the Monument (`/link/work`), the **best of a year** with
  swapping and an album, a collage or a highlight video made of it (`/link/best`, the choice is shared with Studio), and clear proposals of dates and turns
  **to approve** one by one, with undo (`/link/approve`). Studio makes the changes, with the same checks as on its own pages.
  **Series without a date** get one at once from a guess that the user can change (`/link/series`, `SeriesPlan`), and the result of the **backup check** is shown
  with previews, only to look at (`/link/check`)
- **Offers on the page of a person**: faces that Studio recognizes as theirs (`/link/person`), to confirm several at once or refuse for good (`OffersScreen.kt`).
  Names are sent to the Monument by the phone, after a confirmation and ten seconds for taking it back
- **Birthdays and faces under a wrong person** (`AgesScreen.kt`, `/link/ages`): the age next to names and dates, all faces of a person, and suspicious faces that Studio has found.
  Birthdays are kept in the phone and in Studio only. Faces are moved by Studio, eight seconds after the tap so that it can be taken back
- **Similar photos side by side** in Clean-up, both zoomed at once (`BesideScreen.kt`)
- **Photo editing**: filters, sliders with an Auto button, crop, leveling, a new background, painting with a finger (Studio can make a real thing of it), an eraser that can also find the stamp of a phone by itself, changes described in words and colors for
  black and white photos, always saved as a new photo next to the original. Two fingers zoom in, one paints. It works for photos on the device and
  for those only in the phone; a filter and the sliders can be given to more photos at once. The picture is computed on the phone's processor in bands
  (`Render.kt`), the same way for the screen and the file, with the same formulas as Studio (`photo_edit.js`; `ToneTest` compares the colors). What
  needs AI is done by Studio (`/link/edit`): it returns a mask of the foreground or a patch, and the app lays that over its own copy of the photo.
- **Portraits** in the photo editor: natural and soft styles, make-up and sliders for skin, eyes, teeth and light, for each face separately. It works without
  Studio and downloads nothing. Two small networks of Google's MediaPipe Face Landmarker (Apache 2.0) are part of the app and find the points of a face (`Finder.kt`).
  They run in the app's own code (`Net.kt`): Google's library for Android contains classes that log its use, and this app has to stay silent. The formulas are those
  of Studio's `portrait.js` (`Portrait.kt`, masks in `Portraits.kt`), so a style looks the same in both; a change there has to be made here too. The app cannot
  tell children from adults, so nothing is put on by itself and make-up is never carried over to other faces
- **Focus** in the photo editor, for portraits from Samsung phones: another place can be made sharp, the background blurred more or less, or everything
  left sharp. The phone saves the picture before blurring and the depth at the end of such a JPEG, so nothing is made up and neither AI nor Studio is needed; other
  photos do not show the tab (`Focus.kt`). For a photo on the device only the end of its original is read when the editor opens, the rest when the tab does. The formulas are those of Studio's
  `refocus.js` and the format is that of `depth_photo.py`; a change there has to be made here too. When Studio is to erase or paint something afterwards, it is
  sent the refocused photo, and the focus can be changed again once that is taken back
- **Emptying the trash** of the device: everything, a selection or one photo, always after a question that says how much room it frees and names
  original videos whose smaller version is not in the library. Only the items that were confirmed and still are in the trash are sent
- **Free up space**: backed up photos and videos older than a chosen age can leave the phone. Nothing is selected in advance. What the app
  remembers is only good for the offer: before deleting, every selected file is read again in the phone and compared with the device (SHA-1
  in a fresh catalog and the start and end of the original; a video known by its name only is compared at nine places), the device must have
  had it for at least a day, and a last look at the catalog follows the confirmation. Files go to Android's trash for 30 days. Videos over 50 MB
  that Studio stored in a smaller version (switched on in Studio) count as backed up. Every video says whether the device has only a smaller,
  optimized version, and a filter shows just those or just the others. Studio tells the app also about videos it replaced later. An optimized
  video is the last copy in full quality, so "select all" takes it only under that filter, and it can go only when Studio confirms the pair,
  the device gives out exactly that item, and the content was checked: by its SHA-1, or against the original in the device's trash
- **Phone clean-up** for drawings, screenshots and what came in messages: pictures in the phone by folder, those that look like drawings (a
  guess from their colors), without camera data, not backed up, and without photos of people the Monument knows. Nothing is selected in advance.
  After you confirm, Android asks once more and keeps the files in its trash for 30 days; needs Android 11 (`ClutterScreen.kt`)
- Czech and English

Copies of photos from different times and everything else that needs the PC stay in Monument Studio for now.
Search, memories, trips and the map are worked out in the phone from its copy of the catalog and ask the device nothing. A copy made by a version
before 0.5 lacks places and things in photos, so the device's log is read once more after the update, in the background, one page at a time.

## Connecting the phone
In Monument Studio open **Settings → Connect a phone → Show code** and scan it in the app; or type the credentials by hand.
The code holds the key to all your photos: it is drawn only after that click, is not stored or logged, and disappears after
two minutes. Do not photograph or share it.

### Connecting to Monument Studio
Studio is closed to the network until **Settings → Studio on the phone → Allow access from a phone** is turned on. Then show the code
there and scan it in the app under **Backup → Connect Studio**. The code works once and for two minutes. The phone gets a key of its own,
which can only ask for a search, have a photo restored and saved as a copy, have highlights and smaller videos made, replace the videos you confirm, tell which photos are drawings or documents, hand over videos over 50 MB, and share the names and main photos of trips and the people added to photos (both ways, the newer choice wins), and can be taken back in Studio at any time. The app recognizes the computer by the key of its certificate
from the code, sends the words to nobody else, and refuses a Studio that works with another device. Studio answers with numbers of photos,
the pictures still come from the device.

## How the backup keeps photos safe
- The backup only reads the photos in the phone. The app adds nothing but the collages, animations and films you save, and has no permission to change or delete photos:
  in the phone clean-up it is Android that asks you each time and moves the files to its trash. The app says which of them are not backed up.
- "Accepted" is not "backed up": a file counts as safe only when the device lists it in its catalog. Videos and
  files from 10 MB count only ten minutes after the upload at the earliest, because the device has thrown videos away a minute after it took
  them. Videos sent by the official app are known to it by name and size alone, so when needed the start and the end are compared as well.
- Files up to 50 MB go in one piece. In parts, the way the official app sends videos, the device kept only 5 of 27 in December 2026, but
  it refuses larger bodies (HTTP 413 for 67 MB). Larger videos therefore go to Monument Studio on the computer, which checks their SHA-1 and
  copies them to the `QuickImport` folder of the device's network drive. While the computer is off or not connected they stay marked as not
  backed up and wait for the next run. The app compares the start and the end of the stored video with its own before it says it is safe.
- In Backup → Settings everything can be sent through Studio instead, and nothing goes to the device directly: without the computer files wait
  and say why. Studio passes them on over the web service, or through `QuickImport` when its settings say so for all files. What the device calls
  a photo from there in its catalog is not known, so its content is compared before it counts as backed up, and the result is remembered. After
  two files in a row that the device does not file the rest waits for the next run. Photos without a date inside get it from the phone
  afterwards, also when the device gave them the time of the import. Untested on a real device.
- A file the device accepted and lost is sent again. After three losses, or when anything else keeps failing, a
  notification says so and the file is tried again less and less often.
- Nothing is sent before the first comparison, which shows how much is missing and asks what to do.
- What the official app or Monument Studio uploaded is recognized by content (videos by name and size) and not sent again.
- Photos deleted on the device do not come back by themselves.
- Without access to the photo location Android hands out altered copies, so the app refuses to back up until it is allowed.

## How the device is spared
It is a small computer that stops answering when it is given too much, and needs minutes after a restart.
- A thumbnail that only flies by while scrolling is not asked for, and one that is no longer on the screen is cancelled.
- Every request opens its own connection and closes it, the way the device's own app does it.
- Rotations and dates wait in one queue, never next to a backup. When the device stops answering, the rest is not sent.
- Thumbnails for the clean-up are loaded one at a time, resting as long as each of them took, and never during a backup.
- Requests go one at a time, with a pause after each file, and after each 10 MB part of photos above 50 MB. Only thumbnails may go two at once, and
  never next to anything else.
- After an error or silence nobody asks for 5 seconds, then 10, 20 and so on up to 15 minutes.
- When the device stops answering during an upload, the backup stops, says so and goes on only after **Back up now**.
- The queue can be paused and goes on only after **Continue**, also after a restart of the phone. Cancelling the queue or one file only takes it
  off the list (Backup, *Left out*); photos in the phone are never touched. Both work while the device is silent.
- When the device says it has no storage, the whole queue stops and no file is blamed for it. Studio is told, because it can't see it by itself.
- Studio watches the device all the time. While it says that the device is silent or without its disk, the backup waits, and it goes on by itself when
  Studio says that it is over. Without an answer from Studio nothing waits, and what was paused by hand stays paused.

## Security
- The credentials are encrypted with a key in the phone's secure hardware, left out of phone backups and never logged.
- The device has a self-signed certificate. The app remembers its key when pairing and sends the credentials to nobody else,
  even if another device answers on the same address in a foreign network. **The first pairing trusts whatever answers**, so do
  it at home.

## Build
JDK 21 and the Android SDK (platform 37.1); put `sdk.dir=...` into `local.properties`.

```bash
./gradlew :core:test :app:testDebugUnitTest      # needs python3 and openssl: runs against tests/fake_monument.py
./gradlew :app:assembleRelease -Pkey=/path/to/key.properties
```

`key.properties` has `storeFile`, `storePassword` and `keyAlias`. The key and the APK do not belong in the repository.
The first build downloads the face model (3.8 MB, SHA-256 checked) from Google's storage and puts two of its networks into the app.
The outlines in `world.bin` are the decoded data of `world_map.py` (Natural Earth, public domain).
`core/` is plain Kotlin without Android (API, catalog, backup), `app/` is the Android part. The screen test leaves pictures in
`app/build/shots`.
