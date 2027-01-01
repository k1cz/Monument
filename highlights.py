# -*- coding: utf-8 -*-
"""
Sestrih: z fotek a videi vyletu, alba nebo roku vybere to nejlepsi a slozi z toho jedno video.

1. pick()    vybere polozky: hodnoti je podle toho, co uz aplikace vi (oblibene, lide, ostrost), a hlida,
             aby byl zastoupeny kazdy den a zadna chvile nebyla dvakrat.
2. Film.make() stahne vybrane fotky a kousky videi, srovna je na stejny rozmer a spoji prolinackami.

Kazdy dil filmu zacina prolinackou z predchoziho zaberu a koduje se zvlast; hotove dily se jen slepi. Pamet tak
nezavisi na delce filmu a nic se nekoduje znovu. Na zarizeni se nic nezapisuje.
"""
import array, concurrent.futures, heapq, json, math, os, re, shutil, struct, sys, threading, time, wave

import ffmpeg_tool as ff

W, H, FPS = 1920, 1080, 30
PHOTO, CLIP, FADE = 108, 150, 18        # delky ve snimcich; prolinacka se pocita do obou sousedu
CLIP_MIN = 75                           # kratsi video do sestrihu nejde
CLIP_SHARE = 0.35                       # nejvys tolik casu zaberou videa
ZOOM = 1.07                             # o kolik se fotka behem zaberu priblizi
RATE = 48000
PAUSE = 0.5                             # sekund klidu pro zarizeni mezi polozkami
LONG = 120 * 86400                      # delsi obdobi se cleni po mesicich


class FilmError(Exception):
    pass


# ======================= vyber =======================
class Shot:
    """Co o polozce vime. look je otisk z Uklidu [bity, barva, pomer stran, kontrast, ostrost] nebo None."""
    __slots__ = ("id", "s", "video", "dur", "w", "h", "fav", "album", "faces", "known", "look", "place", "bits", "rgb",
                 "score", "day", "month", "moment")

    def __init__(self, id, s, video=False, dur=0, w=0, h=0, fav=False, album=False, faces=0, known=0, look=None, place=None):
        self.id, self.s, self.video, self.dur, self.w, self.h = id, s, video, dur or 0, w or 0, h or 0
        self.fav, self.album, self.faces, self.known, self.look, self.place = fav, album, faces, known, look, place
        self.bits = int(look[0], 16) if look else None
        self.rgb = tuple(int(look[1][k:k + 2], 16) for k in (0, 2, 4)) if look else None

    def like(self, o):
        """Vypada skoro stejne? Meze jsou stejne jako u serii v Uklidu."""
        return (self.bits is not None and o.bits is not None and max(abs(a - b) for a, b in zip(self.rgb, o.rgb)) <= 40
                and bin(self.bits ^ o.bits).count("1") <= 26)


def timeline(shots):
    """Seradi polozky podle casu a doplni jim den, mesic a chvili (mezera pres pul hodiny zacina dalsi)."""
    shots = sorted(shots, key=lambda k: (k.s, k.id))
    moment, last = 0, None
    for k in shots:
        if last is not None and k.s - last > 1800:
            moment += 1
        last = k.s
        t = time.gmtime(k.s)
        k.day, k.month, k.moment = k.s // 86400, (t.tm_year, t.tm_mon), moment
    return shots


def repeats(k, o):
    """Je to skoro totez, co uz vybrane o?"""
    return abs(k.s - o.s) <= (15 if k.video == o.video else 5) or (k.day == o.day and k.like(o))


def rate(shots, blur):
    """Ohodnoti polozky, ktere prosly timeline()."""
    sharp = sorted(k.look[4] for k in shots if k.look)
    rank = {v: n / max(1, len(sharp) - 1) for n, v in enumerate(sharp)}
    per_day = {}
    for k in shots:
        per_day[k.day] = per_day.get(k.day, 0) + 1
    for k in shots:
        x = 1 + 1.5 * k.fav + 0.4 * k.album + 0.35 * min(k.known, 3) + 0.3 * bool(k.faces)
        if k.w and k.h:
            x += 0.15 * (k.w > k.h) - 0.8 * (not k.video and k.w * k.h < 1200000)
        if k.video:
            x -= 0.4 * (k.dur > 300)
        elif k.look:
            x += 0.4 * rank[k.look[4]] - 1.2 * (k.look[4] < blur) - 0.5 * (k.look[3] < 12) - 0.4 * (sum(k.rgb) < 75)
        else:
            x += 0.1
        # den, kdy se hodne fotilo, byl nejspis zajimavejsi
        k.score = max(0.05, x) * (1 + 0.12 * math.log2(per_day[k.day]))


def pick(shots, seconds, clips=True, skip=(), blur=0.2):
    """Vybere polozky na zhruba tolik sekund a vrati je podle casu."""
    skip = set(skip)
    shots = timeline(k for k in shots if k.s is not None and k.id not in skip and
                     (not k.video or (clips and k.dur * FPS >= CLIP_MIN)))
    if not shots:
        return []
    long = shots[-1].s - shots[0].s > LONG
    rate(shots, blur)
    used, chosen = {}, []

    def gain(k):
        """Cim vic uz je z tehoz mesice, dne, pulhodiny a sceny (4 minuty) vybrano, tim mene dalsi polozka prida."""
        return k.score / ((1 + 0.25 * used.get(k.month, 0) * long) * (1 + 0.5 * used.get(k.day, 0)) *
                          (1 + used.get(("m", k.moment), 0)) * (1 + 2 * used.get(("s", k.s // 240), 0)))

    def fill(pool, frames):
        heap = [(-gain(k), k.id, k) for k in pool]
        heapq.heapify(heap)
        while heap and frames > 0:
            old, _, k = heapq.heappop(heap)
            now = -gain(k)
            if now > old + 1e-9:        # prinos mezitim klesl, zaradit znovu
                heapq.heappush(heap, (now, k.id, k))
                continue
            if any(repeats(k, o) for o in chosen):
                continue
            chosen.append(k)
            for key in (k.month, k.day, ("m", k.moment), ("s", k.s // 240)):
                used[key] = used.get(key, 0) + 1
            frames -= length(k) - FADE
        return frames

    total = seconds * FPS
    video = total * CLIP_SHARE
    left = fill([k for k in shots if k.video], video)
    fill([k for k in shots if not k.video], total - video + left)
    return sorted(chosen, key=lambda k: (k.s, k.id))


def length(k):
    return min(CLIP, int(k.dur * FPS)) if k.video else PHOTO


def film_seconds(shots):
    return (sum(length(k) - FADE for k in shots) + FADE) / FPS if shots else 0


MONTHS = {"cs": "Leden Únor Březen Duben Květen Červen Červenec Srpen Září Říjen Listopad Prosinec".split(),
          "en": "January February March April May June July August September October November December".split()}


def captions(shots, lang="cs"):
    """Popisky: u dlouheho obdobi mesic (a misto), u vyletu misto, kdyz se zmeni."""
    out, shown, since = {}, None, 99
    if not shots:
        return out
    long, many = shots[-1].s - shots[0].s > LONG, shots[-1].s - shots[0].s > 366 * 86400
    if not long and len({k.place for k in shots if k.place}) < 2:
        return out
    for k in shots:
        since += 1
        t = time.gmtime(k.s)
        key = (t.tm_year, t.tm_mon) if long else k.place
        if key and key != shown and (long or since >= 3):
            month = MONTHS.get(lang, MONTHS["cs"])[t.tm_mon - 1] + (" {}".format(t.tm_year) if many else "")
            out[k.id] = " · ".join(filter(None, (month, k.place))) if long else k.place
            shown, since = key, 0
    return out


# ======================= fotky =======================
def jpeg_info(raw):
    """(sirka, vyska, orientace EXIF, soubor bez EXIF). Pro jine formaty (0, 0, 1, raw).

    Ruzne verze ffmpegu orientaci bud ctou, nebo ne, proto se odstrani a otoci se tady.
    """
    if raw[:2] != b"\xff\xd8":
        return 0, 0, 1, raw
    pos, w, h, turn, out = 2, 0, 0, 1, [raw[:2]]
    while pos + 4 <= len(raw) and raw[pos] == 0xFF:
        kind = raw[pos + 1]
        if kind == 0xFF:
            pos += 1
            continue
        size = struct.unpack(">H", raw[pos + 2:pos + 4])[0]
        part = raw[pos:pos + 2 + size]
        if kind == 0xE1 and part[4:10] == b"Exif\0\0":
            turn = _orientation(part[10:])
        else:
            if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", part[5:9])
            out.append(part)
        pos += 2 + size
        if kind == 0xDA:
            break
    out.append(raw[pos:])
    return w, h, turn, b"".join(out)


def _orientation(tiff):
    try:
        e = {b"II": "<", b"MM": ">"}[tiff[:2]]
        at = struct.unpack(e + "I", tiff[4:8])[0]
        for n in range(struct.unpack(e + "H", tiff[at:at + 2])[0]):
            tag, _, _, value = struct.unpack(e + "HHIH", tiff[at + 2 + 12 * n:at + 12 + 12 * n])
            if tag == 0x0112:
                return value if 1 <= value <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


TURN = {2: "hflip,", 3: "hflip,vflip,", 4: "vflip,", 5: "transpose=0,", 6: "transpose=1,", 7: "transpose=3,", 8: "transpose=2,"}


def face_box(faces):
    """Ramecek kolem vsech obliceju i s vlasy a bradou (x0, y0, x1, y1), nebo None. faces viz framing()."""
    if not faces:
        return None
    box = (min(f[0] for f in faces), min(f[1] - 0.25 * f[3] for f in faces),
           max(f[0] + f[2] for f in faces), max(f[1] + 1.15 * f[3] for f in faces))
    return tuple(min(1.0, max(0.0, v)) for v in box)


def framing(w, h, faces=()):
    """Jak fotku dostat do sirokeho obrazu.

    Vrati (vyplnit, posun_x, posun_y, stred zoomu x, y); vse v podilech 0-1. Kdyz by orez uriznul obliceje, nebo je
    fotka na vysku, necha se cela pred rozmazanym pozadim. faces = [(x, y, sirka, vyska)] v podilech fotky.
    """
    ratio, want = w / h, W / H
    box = face_box(faces)
    cx, cy = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (0.5, 0.45)
    see_x, see_y = min(1, want / ratio), min(1, ratio / want)      # kolik z fotky bude pri vyplneni videt
    if 1.2 <= ratio <= 2.3 and not (box and (box[2] - box[0] > see_x or box[3] - box[1] > see_y)):
        left, top = (min(1 - see, max(0, c - see / 2)) for c, see in ((cx, see_x), (cy, see_y)))
        box = box or (cx, cy, cx, cy)
        return (True, left / (1 - see_x) if see_x < 1 else 0, top / (1 - see_y) if see_y < 1 else 0,
                zoom_center((box[0] - left) / see_x, (box[2] - left) / see_x),
                zoom_center((box[1] - top) / see_y, (box[3] - top) / see_y))
    fit_w, fit_h = min(1, ratio / want), min(1, want / ratio)
    box = [0.5 + (v - 0.5) * fit for v, fit in zip(box or (cx, cy, cx, cy), (fit_w, fit_h) * 2)]
    return False, 0, 0, zoom_center(box[0], box[2]), zoom_center(box[1], box[3])


def zoom_center(a, b):
    """Stred priblizeni pro obliceje mezi a-b: co nejbliz jejich stredu, ale aby je zoom neuriznul u kraje."""
    cut = 1 - 1 / ZOOM          # tolik obrazu zmizi, u kraje a z toho dil podle stredu
    low, high = max(0, 1 - (1 - b) / cut), min(1, a / cut)
    return min(high, max(low, (a + b) / 2)) if low <= high else min(1, max(0, (low + high) / 2))


def compose(fill, x=0.5, y=0.5):
    """Filtr, ktery z obrazku libovolneho tvaru udela snimek W x H."""
    if fill:
        return ("scale={0}:{1}:force_original_aspect_ratio=increase:flags=lanczos,crop={0}:{1}:(iw-ow)*{2:.4f}:(ih-oh)*{3:.4f},setsar=1"
                .format(W, H, x, y))
    # pozadi se rozmazava zmensene, vysledek je stejny a mnohem rychlejsi
    return ("split[a][b];[a]scale={2}:{3}:force_original_aspect_ratio=increase,crop={2}:{3},boxblur=12:3,"
            "scale={0}:{1}:flags=bicubic,eq=brightness=-0.12:saturation=0.85[bg];"
            "[b]scale={0}:{1}:force_original_aspect_ratio=decrease:flags=lanczos[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1").format(W, H, W // 4, H // 4)


# ======================= video =======================
TO_709 = "scale=out_color_matrix=bt709:out_range=tv"
TAG_709 = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"


def section_score(raw, w=96, h=54):
    """Ohodnoti kousek videa z malych sedych snimku: ostry obraz ano, trhani, tma a nehybnost ne."""
    size = w * h
    frames = [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]
    if not frames:
        return -99
    detail = light = 0
    for f in frames:
        detail += sum(abs(a - b) for a, b in zip(f, f[1:])) / size
        light += sum(f) / size
    moves = [sum(abs(a - b) for a, b in zip(f, g)) / size for f, g in zip(frames, frames[1:])] or [0]
    detail, light, move = detail / len(frames), light / len(frames), sum(moves) / len(moves)
    return (min(detail, 12) / 12 - max(0, move - 12) / 10 - max(0, max(moves) - 30) / 20 - (0.3 if move < 0.6 else 0) -
            max(0, 45 - light) / 45)


def even_gain(samples):
    """Zesileni, ktere srovna hlasitost klipu; ticho a sum se nezesiluji o moc."""
    part = samples[::7]
    rms = math.sqrt(sum(v * v for v in part) / len(part)) if len(part) else 0
    return min(1.8, max(0.25, 3000 / rms)) if rms > 60 else 1


# ======================= sklad filmu =======================
FONTS = (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf")

ENCODERS = {
    # bez B-snimku: dily se lepi bez prekodovani a casy musi navazovat na snimek presne
    "h264_nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "21", "-b:v", "0",
                   "-maxrate", "40M", "-bufsize", "80M", "-spatial-aq", "1", "-bf", "0", "-g", "60"],
    "libx264": ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-bf", "0", "-g", "60"],
}


def best_encoder():
    return "h264_nvenc" if ff.has_encoder("h264_nvenc") else "libx264"


class Part:
    """Jeden zaber hotovy k slozeni: obrazek (fotka) nebo kratke srovnane video."""

    def __init__(self, path, frames, still, focus=(0.5, 0.5), sound=None, cid=None):
        self.path, self.frames, self.still, self.focus, self.sound, self.cid = path, frames, still, focus, sound, cid


class Film:
    """Slozi film do souboru.

    get_photo(id) vrati bajty JPEG, video_urls(id) adresy videa od nejlepsi, faces(id) obliceje v podilech fotky.
    job je dict se stavem pro stranku: phase, done, total, skipped, encoder; nastavenim cancel se prace zastavi.
    """

    def __init__(self, shots, out, work, job, get_photo, video_urls, faces=lambda cid: (), title="", subtitle="",
                 texts=None, music=None, encoder=None):
        self.shots, self.out, self.work, self.job = shots, out, work, job
        self.get_photo, self.video_urls, self.faces = get_photo, video_urls, faces
        self.title, self.subtitle, self.texts, self.music = title, subtitle, texts or {}, music
        self.encoder = encoder or best_encoder()
        self.font, self.lock = None, threading.Lock()

    # ---- pomocne ----
    def ff(self, args, on_progress=None):
        ff.run(["-y"] + args, on_progress, lambda: self.job["cancel"], cwd=self.work)

    def path(self, name):
        return os.path.join(self.work, name)

    def each(self, fn, items, workers):
        """Spusti praci na vice vlaknech; prvni chyba zastavi zbytek."""
        def one(k):
            if self.job["cancel"]:
                raise InterruptedError("Zastaveno")
            r = fn(k)
            with self.lock:
                self.job["done"] += 1
            return r
        with concurrent.futures.ThreadPoolExecutor(workers) as ex:
            jobs = [ex.submit(one, k) for k in items]
            try:
                return [j.result() for j in jobs]
            except BaseException:
                for j in jobs:
                    j.cancel()
                raise

    # ---- priprava zaberu ----
    def prepare(self, k):
        """Part, nebo None, kdyz polozku nejde nacist; film se pak slozi bez ni."""
        try:
            return self.clip(k) if k.video else self.photo(k)
        except InterruptedError:
            raise
        except (ff.FfmpegError, FilmError, OSError) as e:
            self.job["skipped"].append([k.id, str(e)[-300:]])
            return None

    def load(self):
        """Nacita po jednom a s prestavkami; soubezna a dlouha cteni zarizeni nezvlada a muze se odpojit."""
        parts, bad = [], 0
        for n, k in enumerate(self.shots):
            if n:
                time.sleep(PAUSE)
            if self.job["cancel"]:
                raise InterruptedError("Zastaveno")
            part = self.prepare(k)
            bad = 0 if part else bad + 1
            if bad >= 4:
                raise FilmError("Zařízení přestalo odpovídat, zkus to později")
            if part:
                parts.append(part)
            self.job["done"] += 1
        return parts

    def photo(self, k):
        raw = self.get_photo(k.id)
        if not raw:
            raise FilmError("Fotku se nepodařilo stáhnout")
        w, h, turn, raw = jpeg_info(raw)
        src, out = "p{}.img".format(k.id), "p{}.png".format(k.id)
        with open(self.path(src), "wb") as f:
            f.write(raw)
        if not w:
            v = next(s for s in ff.probe(self.path(src))["streams"] if s["codec_type"] == "video")
            w, h = v["width"], v["height"]
        if not w or not h:
            raise FilmError("Fotku nejde přečíst")
        if turn >= 5:
            w, h = h, w
        fill, x, y, fx, fy = framing(w, h, self.faces(k.id))
        self.ff(["-i", src, "-filter_complex", TURN.get(turn, "") + compose(fill, x, y) + ",format=rgb24",
                 "-frames:v", "1", "-compression_level", "1", out])
        os.remove(self.path(src))
        return Part(out, PHOTO, True, (fx, fy), cid=k.id)

    def clip(self, k):
        error = None
        for url in self.video_urls(k.id):
            try:
                return self.clip_from(k, url)
            except ff.FfmpegError as e:
                error = e
        raise error or FilmError("Video se nepodařilo stáhnout")

    def clip_from(self, k, url):
        net = ["-rw_timeout", "60000000"] if url.startswith("http") else []
        info = ff.probe(url, 120)
        # telefony Samsung pridavaji do videa jeste nahledovy obrazek jako dalsi stopu
        v = next((s for s in info["streams"] if s["codec_type"] == "video" and
                  not s.get("disposition", {}).get("attached_pic")), None)
        if not v:
            raise ff.FfmpegError("Soubor nemá obraz")
        sound = any(s["codec_type"] == "audio" for s in info["streams"])
        dur = float(v.get("duration") or info["format"].get("duration") or k.dur)
        frames = min(CLIP, int(dur * FPS) - 2)
        if frames < CLIP_MIN:
            raise FilmError("Video je moc krátké")
        # misto se hleda v male verzi, aby se z originalu cetl jen vysledny kousek
        start = self.best_start(k, self.video_urls(k.id)[-1], net, dur, frames / FPS)
        w, h = v["width"], v["height"]
        turn = next((abs(int(float(d["rotation"]))) for d in v.get("side_data_list", ()) if "rotation" in d), 0)
        if turn % 180 == 90:
            w, h = h, w
        tone = ff.plain_colors(v.get("color_transfer"))     # i mala verze ze zarizeni zustava v barvach HDR
        out, wav = "v{}.mkv".format(k.id), "v{}.wav".format(k.id)
        args = net + ["-ss", "{:.3f}".format(start), "-i", url, "-filter_complex",
                      "[0:{}]fps={},{}{},{},{},setsar=1,format=yuv420p[v]".format(
                          v["index"], FPS, tone, compose(framing(w, h)[0]), TO_709, TAG_709),
                      "-map", "[v]", "-frames:v", str(frames), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", out]
        if sound:
            args += ["-map", "0:a:0", "-t", "{:.3f}".format(frames / FPS), "-ac", "2", "-ar", str(RATE),
                     "-c:a", "pcm_s16le", wav]
        self.ff(args)
        v = ff.probe(self.path(out))
        have = int(float(v["format"]["duration"]) * FPS + 0.5)
        if have < CLIP_MIN:
            raise ff.FfmpegError("Video nejde přečíst")
        return Part(out, min(frames, have), False, sound=wav if sound else None, cid=k.id)

    def best_start(self, k, url, net, dur, need):
        """Zkusi par mist ve videu a vrati zacatek toho nejlepsiho."""
        room = dur - need - 0.1
        if room < 1:
            return max(0, room / 2)
        spots = [room * p for p in ((0.3, 0.7) if room < 6 else (0.12, 0.35, 0.6, 0.85))]
        best = (-100, spots[0])
        for n, at in enumerate(spots):
            tmp = "s{}_{}.gray".format(k.id, n)
            try:
                self.ff(net + ["-ss", "{:.3f}".format(at), "-t", "{:.3f}".format(need), "-i", url, "-an",
                               "-vf", "fps=4,scale=96:54:flags=area,format=gray", "-f", "rawvideo", tmp])
                with open(self.path(tmp), "rb") as f:
                    best = max(best, (section_score(f.read()), at))
                os.remove(self.path(tmp))
            except ff.FfmpegError:
                pass
        if best[0] == -100:
            raise ff.FfmpegError("Video nejde přečíst")
        return best[1]

    # ---- skladani ----
    def text(self, name, text, size, x, y, a, b):
        """drawtext s nabehem mezi snimky a-b. Text i pismo jsou soubory v pracovni slozce, nic se tak neescapuje."""
        with open(self.path(name), "w", encoding="utf-8", newline="") as f:
            f.write(text)
        font = "fontfile=font.ttf" if self.font else "font=Sans"
        return (",drawtext={}:textfile={}:expansion=none:fontsize={}:fontcolor=white:shadowcolor=black@0.6:shadowx=2:shadowy=2:"
                "x={}:y={}:alpha='clip(min((n-{})/12,({}-n)/12),0,1)'").format(font, name, size, x, y, a, b)

    def source(self, n, part, skip, frames, label):
        """Vstup a filtr, ktery z dilu vyda `frames` snimku od snimku `skip`."""
        if part.still:
            # pomaly zoom; perspective pocita na zlomky pixelu, zoompan by poskakoval
            near = 1 / ZOOM
            s0, s1 = (1, near) if part.turn else (near, 1)
            s = "({:.5f}+({:.6f})*(on+{}))".format(s0, (s1 - s0) / part.frames, skip)
            x, y = ("({:.4f}*(1-{}))".format(f, s) for f in part.focus)
            move = ("x0='W*{x}':y0='H*{y}':x1='W*({x}+{s})':y1='H*{y}':x2='W*{x}':y2='H*({y}+{s})':x3='W*({x}+{s})':"
                    "y3='H*({y}+{s})'").format(x=x, y=y, s=s)
            return ["-framerate", str(FPS), "-i", part.path], (
                "[{}:v]{},format=yuv420p,{},loop=loop={}:size=1:start=0,setpts=N/{}/TB,"
                "perspective={}:interpolation=cubic:sense=source:eval=frame,settb=1/{},fps={}[{}]").format(
                    n, TO_709, TAG_709, frames - 1, FPS, move, FPS, FPS, label)
        return ["-i", part.path], "[{}:v]trim=start_frame={}:end_frame={},setpts=PTS-STARTPTS,settb=1/{},fps={}[{}]".format(
            n, skip, skip + frames, FPS, FPS, label)

    def piece(self, n):
        """Dil n: prolinacka z predchoziho zaberu a zbytek zaberu az po dalsi prolinacku."""
        parts, cur = self.parts, self.parts[n]
        last = n == len(parts) - 1
        args, graph = self.source(0, cur, 0, cur.frames, "cur")
        if n:
            prev = parts[n - 1]
            more, g = self.source(1, prev, prev.frames - FADE, FADE, "old")
            args += more
            graph += ";" + g + ";[old][cur]xfade=transition=fade:duration={}:offset=0".format(FADE / FPS)
        else:
            graph += ";[cur]fade=in:0:15"
        size = cur.frames if last else cur.frames - FADE
        if last:
            graph += ",fade=out:{}:{}".format(size - 24, 24)
        if not n and self.title:
            # ztmaveni pod nazvem musi zmizet pred koncem dilu, dalsi dil uz ho nema
            graph += ("[raw];color=black@0.35:s={}x{}:r={},format=yuva420p,fade=out:{}:20:alpha=1[dim];"
                      "[raw][dim]overlay=shortest=1:format=auto").format(W, H, FPS, size - 22)
            big = min(96, int(1.6 * W * 0.86 / max(1, len(self.title))))
            graph += self.text("title.txt", self.title, big, "(w-tw)/2", "(h-th)/2" + ("-40" if self.subtitle else ""), 8, size - 2)
            if self.subtitle:
                graph += self.text("sub.txt", self.subtitle, 44, "(w-tw)/2", "h/2+50", 14, size - 2)
        elif cur.cid in self.texts:
            graph += self.text("t{}.txt".format(n), self.texts[cur.cid], 46, "80", "h-130", FADE - 4, size - 4)
        out = "d{:04d}.mp4".format(n)
        self.ff(args + ["-filter_complex", graph + ",format=yuv420p," + TAG_709 + "[v]", "-map", "[v]", "-frames:v", str(size),
                        "-r", str(FPS)] + ENCODERS[self.encoder] +
                ["-pix_fmt", "yuv420p", "-profile:v", "high", "-colorspace", "bt709", "-color_primaries", "bt709",
                 "-color_trc", "bt709", "-color_range", "tv", "-video_track_timescale", "30000", out])
        return out, size

    def sounds(self):
        """Zvuk klipu na spravnych mistech v jedne stope. Vrati (soubor, je v ni neco slyset)."""
        starts, at = [], 0
        for p in self.parts:
            starts.append(at)
            at += p.frames - FADE
        total, any_ = at + FADE, False
        track, ramp = array.array("h", bytes(4 * (total * RATE // FPS))), FADE * RATE // FPS
        for p, first in zip(self.parts, starts):
            if not p.sound:
                continue
            with wave.open(self.path(p.sound)) as f:
                a = array.array("h", f.readframes(p.frames * RATE // FPS))
            if sys.byteorder == "big":
                a.byteswap()
            n, gain, off = len(a) // 2, even_gain(a), 2 * (first * RATE // FPS)
            any_ = any_ or n > 0
            for i in range(n):
                g = gain * min(1, i / ramp, (n - i) / ramp)
                for c in (0, 1):
                    j = off + 2 * i + c
                    if j < len(track):
                        track[j] = max(-32768, min(32767, track[j] + int(a[2 * i + c] * g)))
        if sys.byteorder == "big":
            track.byteswap()
        with wave.open(self.path("sound.wav"), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(track.tobytes())
        return "sound.wav", any_

    def join(self, pieces):
        with open(self.path("list.txt"), "w", encoding="ascii") as f:
            f.write("ffconcat version 1.0\n" + "".join("file {}\nduration {:.6f}\n".format(p, n / FPS) for p, n in pieces))
        total = sum(n for _, n in pieces) / FPS
        sound, heard = self.sounds()
        args = ["-f", "concat", "-i", "list.txt", "-i", sound]
        if self.music:
            args += ["-stream_loop", "-1", "-i", self.music]
            graph = ("[2:a:0]aresample={r},aformat=channel_layouts=stereo,atrim=0:{t:.3f},afade=in:d=1,"
                     "afade=out:st={o:.3f}:d=3,volume=0.7[m];").format(r=RATE, t=total, o=max(0, total - 3))
            if heard:       # pod zvukem z videi se hudba ztisi
                graph += ("[1:a]asplit[v][key];[m][key]sidechaincompress=threshold=0.015:ratio=6:attack=150:release=1200[low];"
                          "[low][v]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
            else:
                graph += "[m]alimiter=limit=0.95[a]"
            args += ["-filter_complex", graph, "-map", "0:v", "-map", "[a]"]
        else:
            args += ["-map", "0:v"] + (["-map", "1:a"] if heard else [])
        self.ff(args + ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", "{:.3f}".format(total),
                        "-movflags", "+faststart", "film.mp4"])

    def step(self, phase, total):
        self.job.update(phase=phase, done=0, total=total)

    def make(self):
        for f in FONTS:
            if os.path.isfile(f):
                shutil.copyfile(f, self.path("font.ttf"))
                self.font = f
                break
        self.job["encoder"] = self.encoder
        self.step("load", len(self.shots))
        self.parts = self.load()
        if len(self.parts) < 2:
            raise FilmError("Ze zařízení se nepodařilo načíst dost fotek")
        for n, p in enumerate(self.parts):
            p.turn = n % 2 == 0
        self.step("render", len(self.parts))
        try:
            pieces = self.each(self.piece, range(len(self.parts)), 3 if self.encoder == "h264_nvenc" else 2)
        except ff.FfmpegError:
            if self.encoder == "libx264":
                raise
            # karta muze byt zrovna plna; dily z ruznych koderu nejdou slepit, proto vse znovu na procesoru
            self.encoder = self.job["encoder"] = "libx264"
            self.step("render", len(self.parts))
            pieces = self.each(self.piece, range(len(self.parts)), 2)
        self.step("join", 1)
        self.join(pieces)
        self.job["seconds"] = sum(n for _, n in pieces) / FPS
        shutil.move(self.path("film.mp4"), self.out)
        self.job["done"] = 1


# ======================= prace na pozadi a hotove filmy =======================
MUSIC = {".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma"}


def free_name(folder, name, ext=".mp4"):
    """Cesta k novemu souboru; hotovy soubor se nikdy neprepise."""
    path, n = os.path.join(folder, name + ext), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, "{} ({}){}".format(name, n, ext))
    return path


class Studio:
    """Drzi rozdelany film, instalaci ffmpegu, hudbu a seznam hotovych filmu. Slozka = cache/films."""

    def __init__(self, folder):
        self.folder, self.lock = folder, threading.Lock()
        self.job, self.setup = None, {"running": False, "error": "", "bytes": 0, "size": 0}

    def file(self, name):
        return os.path.join(self.folder, name)

    # ---- hudba ----
    def music(self):
        """Nazev naposledy vybrane skladby, nebo ''."""
        try:
            return sorted(os.listdir(self.file("music")))[0]
        except (OSError, IndexError):
            return ""

    def set_music(self, name, raw):
        name = re.sub(r"[^\w .()&+-]", "_", os.path.basename(name or "")).strip(" .")[-100:]
        if raw and os.path.splitext(name)[1].lower() not in MUSIC:
            raise FilmError("Tohle není hudební soubor")
        if self.running():
            raise FilmError("Ještě se skládá předchozí sestřih")
        shutil.rmtree(self.file("music"), ignore_errors=True)
        if raw:
            os.makedirs(self.file("music"))
            path = self.file(os.path.join("music", name))
            with open(path, "wb") as f:
                f.write(raw)
            try:
                if not any(s["codec_type"] == "audio" for s in ff.probe(path)["streams"]):
                    raise ff.FfmpegError()
            except ff.FfmpegError:
                shutil.rmtree(self.file("music"), ignore_errors=True)
                raise FilmError("Tuhle skladbu nejde přečíst")
        return self.music()

    # ---- ffmpeg ----
    def install(self):
        with self.lock:
            if self.setup["running"] or ff.find():
                return
            if not ff.can_install():
                raise FilmError("Nainstaluj program ffmpeg a zkus to znovu")
            self.setup = {"running": True, "error": "", "bytes": 0, "size": 0}

        def work():
            try:
                ff.install(self.setup)
            except Exception as e:
                self.setup["error"] = str(e)
            self.setup["running"] = False
        threading.Thread(target=work, daemon=True).start()

    # ---- filmy ----
    def films(self):
        try:
            with open(self.file("films.json"), encoding="utf-8") as f:
                return [r for r in json.load(f) if os.path.isfile(r["path"])]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def running(self):
        return bool(self.job and not self.job["finished"])

    def start(self, shots, out_dir, name, music=False, **kw):
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            raise FilmError("Do složky nejde zapisovat") from e
        # dily, meziklipy a hotovy film
        need, work = 60e6 + 12e6 * film_seconds(shots), self.file("work")
        os.makedirs(self.folder, exist_ok=True)
        if min(shutil.disk_usage(d).free for d in (self.folder, out_dir)) < need:
            raise FilmError("Na disku není dost místa")
        with self.lock:
            if self.running():
                raise FilmError("Ještě se skládá předchozí sestřih")
            job = self.job = {"id": str(int(time.time() * 1000)), "phase": "load", "done": 0, "total": len(shots), "skipped": [],
                              "encoder": "", "cancel": False, "finished": False, "error": "", "path": "", "seconds": 0,
                              "started": time.time()}
        shutil.rmtree(work, ignore_errors=True)     # zbytky po padu
        os.makedirs(work, exist_ok=True)
        song = self.file(os.path.join("music", self.music())) if music and self.music() else None

        def run():
            try:
                out = free_name(out_dir, name)
                Film(shots, out, work, job, music=song, **kw).make()
                job["path"] = out
                rows = [{"path": out, "name": os.path.basename(out)[:-4], "cover": shots[0].id, "seconds": job["seconds"],
                         "made": int(time.time())}] + self.films()
                with open(self.file("films.json"), "w", encoding="utf-8") as f:
                    json.dump(rows, f)
            except InterruptedError:
                job["cancel"] = True
            except Exception as e:
                job["error"] = str(e)[-600:] or type(e).__name__
            finally:
                shutil.rmtree(work, ignore_errors=True)
                job["finished"] = True
        threading.Thread(target=run, daemon=True).start()
        return job["id"]
