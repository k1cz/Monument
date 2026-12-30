# -*- coding: utf-8 -*-
"""
Zmenseni velkych videi na graficke karte NVIDIA (HEVC pres NVENC) a vymena za original.

Postup u jednoho videa:
  1. original se stahne do cache/compress/<id>, prevede a vysledek se cely zkontroluje; na zarizeni se nic nemeni
  2. ceka se na uzivatele: porovna obe verze a vymenu potvrdi, nebo vysledek zahodi
  3. nova verze se nahraje, stahne zpatky a porovna, prenesou se datum, alba a oblibene
  4. teprve potom jde original do kose. Kdyz se neco prenest nepodarilo, zustanou obe a rozhodne uzivatel.
"""
import hashlib, http.client, json, os, re, shutil, struct, threading, time

import safe_file, studio_log
import updates
import video_tracks
from ffmpeg_tool import FfmpegError, FfmpegOutput, plain_colors
from pc_backup import WHOLE, BackupError, checksum, upload
from quick_import import NotFiled

QUALITY = {"high": 24, "normal": 26, "small": 30}      # -cq: vetsi cislo = mensi soubor
MIN_GAIN = 0.15             # pod touhle usporou nema smysl original menit
PICTURES = 0.2, 0.5, 0.8    # ze kterych mist videa jsou obrazky pro porovnani
LEAN = 3                    # Mbit/s na milion bodu obrazu; videa pod touhle hranici se na vzorcich zmensila jen o 17-19 %
PROCESSING_LIMIT = 3600     # tak dlouho (s) se ceka, nez zarizeni nahrany soubor zaradi
REST = 300                  # po vypadku se zarizeni nechava tak dlouho (s) byt
TRIES = 3                   # kolikrat se stahovani po vypadku zopakuje
DROPS = 1                   # po kolika zahozenich se nahravani vzda; velke video se samo znovu neposila, rozhodne clovek
LOG = "Video je natočené v Logu, zůstává v původní podobě"
CUT = "Původní soubor je useknutý, část videa v něm chybí. Zůstává beze změny."
BROKEN = "Program ffmpeg na tomhle videu skončil chybou, originál zůstává"
RUIN = "Obraz se převodem pokazil, originál zůstává beze změny"
RUINED = 70                 # s nizsi podobnosti (VMAF) uz to neni horsi kvalita, ale rozbity obraz; k potvrzeni se nenabidne
REFUSED_ROW = 2             # po kolika nezarazenych videich za sebou se fronta zastavi; jedno vadne nema zdrzet ostatni
LOG_MARK, LOG_TAIL = b"Log_Video_Version_Info", 4096      # Samsung to pise uplne na konec souboru, staci tedy maly kousek
LOG_TIME = 20               # sekund smi trvat zjistovani pred prevodem; na co nezbude cas, to se pozna pri prevodu
PLACES, PLACE = 12, 256 << 10       # rychla kontrola nahraneho videa: kolik mist a kolik bajtu na kazdem
KEEP_CONTAINER = ("mov", "m4v", "mp4")

# stavy
QUEUED, READY, NOGAIN, ERROR, SEND, REVIEW, DONE = "queued", "ready", "nogain", "error", "send", "review", "done"


class CompressError(Exception):
    pass


class Unavailable(Exception):
    """Zarizeni neodpovida, prace se odlozi."""


# ======================= prevod =======================
def video_stream(info):
    """Hlavni obrazova stopa (ne vlozeny nahled)."""
    for s in info.get("streams", ()):
        if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic"):
            return s
    raise CompressError("Soubor neobsahuje video")


def tags(info):
    return {k.lower(): v for k, v in ((info.get("format") or {}).get("tags") or {}).items()}


def location(info):
    """Poloha ve tvaru ISO 6709 (+49.5940+017.2510/), nebo None."""
    t = tags(info)
    return t.get("com.apple.quicktime.location.iso6709") or t.get("location")


def duration(info):
    return float((info.get("format") or {}).get("duration") or 0)


SUFFIX = "_komprese"


def output_name(name):
    """Jiny nazev nez original: video se stejnym nazvem skutecne zarizeni pri zkousce prijalo a pak zahodilo."""
    base, ext = os.path.splitext(name)
    return base + SUFFIX + (ext if ext[1:].lower() in KEEP_CONTAINER else ".mp4")


def is_log(info):
    """Je video natocene v Logu? Telefon ho ukazuje pres LUT; bez LUTu je sede a podle ceho ho telefon pozna, neni overene."""
    v = video_stream(info)
    return "com.samsung.android.logvideo" in tags(info) or \
        v.get("color_primaries") == "bt2020" and v.get("color_transfer") in (None, "unknown", "unspecified")


def slowing(info):
    """Kolikrat se ma video pro prevod zpomalit, aby karta dostala rozumnou frekvenci snimku; 1 = netreba.

    U nepravidelne snimaneho videa ffmpeg nekdy misto frekvence hlasi jednotku casu (90000). Pod 70 snimku za sekundu si vezme prumer sam,
    u 90 ne: karta pak rozdeli datovy tok na 90000 snimku za sekundu a obraz se rozpadne na kostky.
    """
    v = video_stream(info)
    told, mean = (int(a) / int(b) if int(b) else 0 for a, b in ((v.get(k) or "0/1").split("/") for k in ("r_frame_rate", "avg_frame_rate")))
    return int(mean // 70) + 1 if told > 250 and told > 2 * mean else 1


def slow_args(info, src, slow):
    """Stejne snimky beze zmeny, jen s delsimi casy."""
    return ["-itsscale", str(slowing(info)), "-i", src, "-map", "0:{}".format(video_stream(info)["index"]), "-c", "copy", "-y", slow]


def encode_args(info, src, out, cq, slow=None):
    """slow = kopie obrazu ze slow_args; filtr vrati snimkum puvodni casy."""
    v = video_stream(info)
    if is_log(info):
        raise CompressError(LOG)
    if v.get("field_order") in ("tt", "bb", "tb", "bt"):
        raise CompressError("Prokládané video ze starší kamery neumím zmenšit bez ztráty kvality")
    deep = re.search(r"1[0-6]", re.sub(r"^yuvj?4\d\d|^nv\d\d", "", v.get("pix_fmt") or ""))
    picture = ["-hwaccel", "auto", "-i", slow, "-map", "1:0"] if slow else ["-map", "0:{}".format(v["index"])]
    args = ["-hwaccel", "auto", "-i", src] + picture + ["-map", "0:a?", "-map_metadata", "0", "-map_chapters", "-1", "-c:v", "hevc_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr",
            "-cq", str(cq), "-b:v", "0", "-maxrate", "200M", "-bufsize", "400M", "-spatial-aq", "1", "-temporal-aq", "1", "-tag:v", "hvc1"]
    args += ["-profile:v", "main10", "-pix_fmt", "p010le"] if deep else ["-pix_fmt", "yuv420p"]
    # mobil snima nepravidelne; v case zaokrouhlenem na 1/59 s by dva snimky pripadly na stejne misto a ffmpeg by jeden zahodil
    args += ["-fps_mode", "passthrough", "-enc_time_base:v", "demux"]
    if slow:
        args += ["-vf", "setpts=PTS/{}".format(slowing(info))]
    if any(k.startswith("com.apple.quicktime.") for k in tags(info)):
        args += ["-movflags", "use_metadata_tags"]      # jinak by zdvojil creation_time
    # bez techto udaju by HDR video vypadalo vybledle
    for key, opt in (("color_primaries", "-color_primaries"), ("color_transfer", "-color_trc"),
                     ("color_space", "-colorspace")):
        if v.get(key) not in (None, "unknown", "reserved"):
            args += [opt, v[key]]
    audio = {s.get("codec_name") for s in info["streams"] if s.get("codec_type") == "audio"}
    args += ["-c:a", "copy"] if audio <= {"aac", "mp3", "ac3", "eac3", "alac"} else ["-c:a", "aac", "-b:a", "192k"]
    return args + ["-f", "mov" if out.lower().endswith(".mov") else "mp4", "-y", out]


def side_tracks(info):
    """Druhy stop, ktere nejsou obraz ani zvuk: senzory, GPS, titulky dronu."""
    return [s.get("codec_tag_string") or "" for s in info["streams"] if s.get("codec_type") not in ("video", "audio")]


def losses(info, after=None):
    """Co prevod ze souboru zahodi; uzivatel to vidi pred potvrzenim."""
    out, left = [], side_tracks(after) if after else []
    for kind in side_tracks(info):
        if kind in left:
            left.remove(kind)
        elif kind not in ("fdsc", "tmcd"):      # zachranny popis puvodniho kodovani a casova znacka nikomu chybet nebudou
            out.append("telemetry")
    for s in info["streams"]:
        if any("dovi" in (d.get("side_data_type") or "").lower() for d in s.get("side_data_list") or ()):
            out.append("dolby")
        if s.get("color_transfer") == "smpte2084":
            out.append("hdr10")
    return sorted(set(out))


def is_lean(row):
    """Je video podle katalogu uz tak uspore ulozene, ze ho nema smysl ani stahovat?"""
    pixels, length = (row.get("width") or 0) * (row.get("height") or 0), row.get("duration") or 0
    return pixels > 0 and length > 0 and row["filesize"] * 8 / length / pixels < LEAN


def compare_args(before, after, src, out):
    """Srovnani s originalem (VMAF 0-100, kazdy desaty snimek); vysledek je v souboru vmaf.json.

    Snimky se paruji podle poradi: podle casu by se u videi z mobilu s promenlivou frekvenci porovnavaly ruzne.
    """
    order = "settb=AVTB,setpts=N/30/TB"
    return ["-xerror", "-hwaccel", "auto", "-i", out, "-hwaccel", "auto", "-i", src, "-lavfi",
            "[0:{}]{}[a];[1:{}]{}[b];[a][b]libvmaf=log_fmt=json:log_path=vmaf.json:n_subsample=10:n_threads=4".format(
                video_stream(after)["index"], order, video_stream(before)["index"], order), "-an", "-sn", "-dn", "-f", "null", "-"]


def read_score(path):
    try:
        with open(path, encoding="utf-8") as f:
            return round(json.load(f)["pooled_metrics"]["vmaf"]["mean"], 1)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def add_location(path, place):
    """Doplni polohu jako moov/udta/©xyz, jak ji zapisuji telefony; ffmpeg ji do MP4 pise jen jinak.

    Soubor ma moov na konci, takze pridani bajtu neposune zadna data videa.
    """
    raw = place.encode("ascii", "ignore")
    box = struct.pack(">I4sHH", 12 + len(raw), b"\xa9xyz", len(raw), 0x15C7) + raw
    with open(path, "r+b") as f:
        end, pos = f.seek(0, 2), 0
        while pos + 8 <= end:
            f.seek(pos)
            size, kind = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
            if kind == b"moov":
                break
            pos += size or end
        else:
            raise CompressError("Převedené video je poškozené")
        if pos + size != end:
            raise CompressError("Převedené video je poškozené")
        f.seek(pos)
        moov = f.read()
        at, udta = 8, b""
        while at + 8 <= len(moov):
            n, kind = struct.unpack(">I4s", moov[at:at + 8])
            if n < 8:
                raise CompressError("Převedené video je poškozené")
            if kind == b"udta":
                udta = moov[at + 8:at + n]
                moov = moov[:at] + moov[at + n:]
                break
            at += n
        if b"\xa9xyz" in udta:
            return
        moov += struct.pack(">I4s", 8 + len(udta) + len(box), b"udta") + udta + box
        f.seek(pos)
        f.write(struct.pack(">I", len(moov)) + moov[4:])


def sound_length(info):
    return max((float(s.get("duration") or 0) for s in info["streams"] if s.get("codec_type") == "audio"), default=0)


def same_pictures(tool, before, after, src, out):
    """Ma vysledek vsechny snimky, ktere original opravdu ukaze, a ve stejnych casech?

    Pocet snimku a delka z hlavicky neplati vzdy: stare fotaky pocitaji i prazdne snimky (obraz se jen o chvili zdrzi), GoPro i snimky
    pred zacatkem sestrihaneho videa a nektera videa maji v hlavicce kratsi delku, nez kolik se prehraje.
    """
    a = video_stream(before)
    was, now = tool.packets(src, a["index"]), tool.packets(out, video_stream(after)["index"])
    told, times = int(a.get("nb_frames") or 0), [sorted(t for t, skipped in p if t is not None and not skipped) for p in (was, now)]
    up, down = (int(x) for x in (a.get("r_frame_rate") or "0/1").split("/"))
    if len(was) < told - max(2, told // 1000) and up and down:
        length = told * down / up       # prazdne snimky na delce nic nemeni, u useknuteho souboru konec chybi
        if not times[0] or times[0][-1] + down / up < length - max(0.5, length * 0.005):
            raise CompressError(CUT)
    return bool(times[0]) and all(None not in (t for t, _ in p) for p in (was, now)) and len(times[0]) == len(times[1]) and \
        all(abs(x - y) < 0.02 for x, y in zip(*times))


def check(before, after, same=lambda: False):
    """Vyhodi CompressError, kdyz vysledek neodpovida originalu. same() je podrobne srovnani snimku; pta se na ne, jen kdyz nesedi hlavicky.

    Vrati True, kdyz podrobne srovnani probehlo a snimky sedi.
    """
    a, b = video_stream(before), video_stream(after)
    length, limit = duration(before), max(0.5, duration(before) * 0.005)
    frames = [int(s.get("nb_frames") or 0) for s in (a, b)]
    longer, fewer = abs(length - duration(after)) > limit, all(frames) and frames[0] - frames[1] > max(2, frames[0] // 1000)
    proven = (longer or fewer) and same()
    if longer and not (proven and abs(sound_length(before) - sound_length(after)) <= limit):
        raise CompressError("Převedené video má jinou délku než originál")
    if sorted((a["width"], a["height"])) != sorted((b["width"], b["height"])):
        raise CompressError("Převedené video má jiné rozlišení než originál")
    if fewer and not proven:
        raise CompressError("V převedeném videu chybí snímky")
    sound = [sum(s.get("codec_type") == "audio" for s in i["streams"]) for i in (before, after)]
    if sound[0] != sound[1]:
        raise CompressError("V převedeném videu chybí zvuk")
    hdr = ("smpte2084", "arib-std-b67")
    if a.get("color_transfer") in hdr and a["color_transfer"] != b.get("color_transfer"):
        raise CompressError("Převedené video ztratilo HDR")
    if location(before) and not location(after):
        raise CompressError("Převedené video ztratilo polohu")
    return proven


def play_through(tool, src, out, progress, stop):
    """Prehraje cely vysledek. Vadny kousek zvuku, ktery je beze zmeny prevzaty z originalu, chyba prevodu neni."""
    play = ["-xerror", "-hwaccel", "auto", "-i", out]
    try:
        return tool.run(play + ["-f", "null", "-"], progress, stop)
    except FfmpegOutput:
        sums, home = [], os.path.dirname(out)
        for path in (src, out):
            tool.run(["-i", path, "-map", "0:a", "-c", "copy", "-f", "streamhash", "-y", "sound.txt"], None, stop, cwd=home)
            with open(os.path.join(home, "sound.txt"), encoding="ascii") as f:
                sums.append(f.read())
        os.remove(os.path.join(home, "sound.txt"))
        if not sums[0] or sums[0] != sums[1]:
            raise
    tool.run(play + ["-map", "0:v", "-f", "null", "-"], progress, stop)


def compare(tool, before, after, src, out, progress, stop, paired=False):
    """Podobnost s originalem, nebo None, kdyz ji ffmpeg neumi spocitat. paired: snimky k sobe sedi, i kdyz je hlavicky pocitaji jinak."""
    frames = [video_stream(i).get("nb_frames") for i in (before, after)]
    if not paired and (not frames[0] or frames[0] != frames[1]):
        return None
    home = os.path.dirname(out)
    try:
        tool.run(compare_args(before, after, src, out), progress, stop, cwd=home)
    except FfmpegError as e:
        print("Compression, VMAF:", e)
    log = os.path.join(home, "vmaf.json")
    score = read_score(log)
    if os.path.exists(log):
        os.remove(log)
    return score


def convert(tool, src, out, quality, phase, stop, what, play=True, score=True):
    """Prevede video a cele ho zkontroluje. phase(nazev, delka) vrati funkci pro hlaseni prubehu, what je oznaceni do logu.

    Vrati (udaje originalu, udaje vysledku, velikost vysledku, podobnost); udaje vysledku jsou None, kdyz se prevod nevyplati.
    """
    before = tool.probe(src)
    size, length = os.path.getsize(src), duration(before)
    slow = os.path.join(os.path.dirname(out), "slow.mp4") if slowing(before) > 1 else None
    try:
        if slow:
            tool.run(slow_args(before, src, slow), None, stop)
        tool.run(encode_args(before, src, out, QUALITY[quality], slow), phase("encode", length), stop)
    finally:
        if slow and os.path.exists(slow):
            os.remove(slow)
    try:
        video_tracks.carry(src, out)
    except video_tracks.TrackError as e:        # video je i bez nich v poradku, chybejici stopu ohlasi losses
        studio_log.note("compress", "{}: camera data not carried over: {}".format(what, e))
    if location(before):
        add_location(out, location(before))
    video_tracks.tail(src, out)         # az uplne nakonec, add_location potrebuje moov na konci
    new = os.path.getsize(out)
    studio_log.note("compress", "{}: converted at quality {}, {} -> {} B".format(what, quality, size, new))
    if new > size * (1 - MIN_GAIN):
        return before, None, new, None
    after = tool.probe(out)
    paired = check(before, after, lambda: same_pictures(tool, before, after, src, out))
    # cele prehrani odhali i poskozeni uprostred souboru
    if play:
        play_through(tool, src, out, phase("check", length), stop)
    return before, after, new, compare(tool, before, after, src, out, phase("compare", length), stop, paired) if score else None


# ======================= fronta =======================
class Compressor:
    """Fronta videi. dev je rozhrani na zarizeni (viz CompressDevice v monument_studio.py), tool je ffmpeg_tool."""

    def __init__(self, folder, dev, tool):
        self.folder, self.dev, self.tool = folder, dev, tool
        self.file = os.path.join(folder, "jobs.json")
        self.lock = threading.RLock()
        self.wake = {QUEUED: threading.Event(), SEND: threading.Event()}
        self.now = {}           # stav fronty -> {"id", "phase", "part"}
        self.stopped = set()    # id, ktera uzivatel zastavil uprostred prace
        self.asked = set()      # id, ktera uzivatel zadal od spusteni Studia; ostatni jen pokracuji sama
        self.jobs, self.resting = {}, 0
        self.refused = 0        # kolik videi za sebou Monument nezaradil
        self.logs = {}          # id -> je video v Logu? jen co uz se zjistilo
        try:
            with open(self.file, encoding="utf-8") as f:
                self.jobs = {j["id"]: j for j in json.load(f)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("Could not load the compression queue:", e)
        # do 27. 12. 2026 prevod videim z mobilu nekdy vynechal jednotlive snimky; obraz pak nesel ohodnotit, prevedou se znovu
        for j in self.jobs.values():
            if j["state"] == READY and j.get("score") is None and not j.get("frames"):
                j.update(state=QUEUED, pictures=None)
            # do 30. 12. 2026 se rozbity obraz nabidl k potvrzeni; prevede se znovu, i kdyz uz ho nekdo potvrdil
            elif j["state"] in (READY, SEND) and not j.get("new_id") and (j.get("score") or 100) < RUINED:
                studio_log.note("compress", "{}: score {}, converting again".format(j["id"], j["score"]))
                j.update(state=QUEUED, pictures=None, halted=False, confirmed_upload=False)
        # co uz se s videi zkusilo; na rozdil od fronty se nemaze: {id: {"tried": {kvalita: [pred, po, obraz]}, "replaced": kvalita}}
        self.past_file, self.past = os.path.join(folder, "history.json"), {}
        try:
            with open(self.past_file, encoding="utf-8") as f:
                self.past = {int(k): v for k, v in json.load(f).items()}
        except FileNotFoundError:
            for j in self.jobs.values():
                self.remember(j)
        except (OSError, ValueError, AttributeError) as e:
            print("Could not load the compression history:", e)

    def remember(self, job, replaced=False):
        """Zapise vysledek prevodu. Po vymene patri k nove polozce, original je v kosi."""
        if not job.get("new_size"):
            return
        with self.lock:
            result = {job["quality"]: [job["size"], job["new_size"], job.get("score")]}
            self.past.setdefault(job["id"], {}).setdefault("tried", {}).update(result)
            if replaced:
                self.past[job["new_id"]] = {"tried": result, "replaced": job["quality"]}
                self.past[job["id"]]["into"] = job["new_id"]        # kos podle toho pozna original i po odebrani ze seznamu
                self.past[job["id"]]["sums"] = [s for s in (job.get("source_sha1"), job.get("checksum")) if s]
            self._save_past()

    def originals(self, row):
        """Zmensene verze v knihovne podle otisku originalu: {otisk: {id, size, sha1, was}}; row(id) = radek katalogu.

        Otisk je SHA-1 obsahu, nebo to, co original mel v katalogu (u videi z mobilu to byva SHA-1 z "nazev.velikost"). Pise se do historie,
        protoze po vyprazdneni kose uz v katalogu neni.
        """
        with self.lock:
            out, new = {}, False
            for cid, one in self.past.items():
                if not one.get("into"):
                    continue
                sizes = next(iter(self.past.get(one["into"], {}).get("tried", {}).values()), None)
                job, now = self.jobs.get(cid) or {}, row(one["into"]) or {}
                if not one.get("sums"):         # vymena z doby, kdy se otisky jeste nepsaly
                    one["sums"] = [s for s in {job.get("checksum"), (row(cid) or {}).get("checksum")} if s]
                    new = new or bool(one["sums"])
                if sizes and now.get("type") and not now.get("deleted_at") and now.get("filesize") == sizes[1]:
                    for s in one["sums"]:
                        out[s] = {"id": one["into"], "size": sizes[1], "sha1": job.get("sha1") or "", "was": sizes[0]}
            if new:
                self._save_past()
            return out

    def stored(self, cid, link):
        """Nove video se do Monumentu ulozilo rovnou zmensene (fresh_video.py)."""
        with self.lock:
            self.past[cid] = {"tried": {link["quality"]: [link["was"], link["size"], link["score"]]}, "replaced": link["quality"]}
            self._save_past()

    def _save_past(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.past_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.past, f)
        os.replace(tmp, self.past_file)

    def finished(self, row):
        """Je tohle video uz vysledek zmenseni? Starsi vymeny se poznaji jen podle nazvu."""
        return bool(self.past.get(row["id"], {}).get("replaced")) or \
            os.path.splitext(row.get("filename") or "")[0].endswith(SUFFIX)

    def save(self):
        with self.lock:
            os.makedirs(self.folder, exist_ok=True)
            safe_file.write(self.file, json.dumps(list(self.jobs.values()), ensure_ascii=False))

    def update(self, job, **kw):
        with self.lock:
            job.update(kw)
            self.save()
        if kw.get("state") == ERROR:
            studio_log.note("queue", "Compression {}: {}".format(job["id"], kw.get("error")))

    def home(self, cid):
        return os.path.join(self.folder, str(int(cid)))

    def output(self, cid):
        """Cesta k prevedenemu videu, ktere ceka na rozhodnuti."""
        job = self.jobs.get(cid)
        path = os.path.join(self.home(cid), job["out"]) if job and job.get("out") else None
        return path if path and os.path.isfile(path) else None

    def clean(self, cid):
        shutil.rmtree(self.home(cid), ignore_errors=True)

    # ---- pokyny uzivatele ----
    def add(self, ids, quality):
        if quality not in QUALITY:
            raise CompressError("Neznámá kvalita")
        rows = [self.dev.row(i) for i in ids]
        for r in rows:
            self.allowed(r)
        rows = [r for r in rows if not self.finished(r)]
        if not rows:
            raise CompressError("Video už je zkomprimované")
        with self.lock:
            for r in rows:
                self.asked.add(r["id"])
                old = self.jobs.get(r["id"])
                if old and old["state"] in (QUEUED, SEND, REVIEW):
                    continue
                self.clean(r["id"])
                self.jobs[r["id"]] = {"id": r["id"], "state": QUEUED, "quality": quality, "name": r.get("filename") or "",
                                      "size": r["filesize"], "checksum": r.get("checksum"), "at": time.time()}
                if is_lean(r):
                    self.jobs[r["id"]]["state"] = NOGAIN
            self.save()
        self.wake[QUEUED].set()

    def shot_in_log(self, row):
        """Je original podle konce souboru natoceny v Logu? None = nejde to ted zjistit."""
        cid = row["id"]
        if cid not in self.logs:
            try:
                self.logs[cid] = LOG_MARK in self.dev.tail(cid, row["filesize"], LOG_TAIL)
            except (OSError, http.client.HTTPException):
                return None
        return self.logs[cid]

    def log_videos(self, ids):
        """Pro upozorneni pred prevodem: ktera z vybranych videi jsou v Logu a kolik se jich zjistit nepodarilo."""
        found, unknown, until = [], 0, time.monotonic() + LOG_TIME
        for n, cid in enumerate(ids):
            row = self.dev.row(cid)
            self.allowed(row)
            if cid not in self.logs and (time.monotonic() > until or not self.dev.may_start(True)):
                unknown += 1
                continue
            log = self.shot_in_log(row)
            if log is None:         # zarizeni neodpovida, dalsi dotazy by mu nepomohly
                return {"log": found, "unknown": unknown + len(ids) - n}
            if log:
                found.append(cid)
        return {"log": found, "unknown": unknown}

    def allowed(self, row):
        if not row or row.get("type") != 2 or row.get("deleted_at"):
            raise CompressError("Zmenšit jde jen video z knihovny")
        if not self.dev.mine(row):
            raise CompressError("Zmenšit jde jen vlastní videa")
        if row.get("edited"):
            raise CompressError("Video je upravené v mobilu, úprava by se ztratila")
        if not row.get("filesize"):
            raise CompressError("Zařízení neuvádí velikost videa")

    def job(self, cid, *states):
        job = self.jobs.get(cid)
        if not job or job["state"] not in states:
            raise CompressError("Video už je v jiném stavu, obnov stránku")
        return job

    def replace(self, ids):
        """Uzivatel potvrdil vymenu techto videi."""
        with self.lock:
            jobs = [self.job(i, READY) for i in ids]
            for j in jobs:
                if not self.output(j["id"]):
                    raise CompressError("Převedené video už na disku není, spusť převod znovu")
            for j in jobs:
                self.stopped.discard(j["id"])
                self.asked.add(j["id"])
                j.update(state=SEND, error=None, halted=False)
            self.save()
        self.wake[SEND].set()

    def accept_loss(self, cid):
        """Uzivatel vi, co se neprenslo, a presto chce original do kose."""
        with self.lock:
            self.asked.add(cid)
            self.update(self.job(cid, REVIEW), state=SEND, accepted=True, error=None)
        self.wake[SEND].set()

    def retry(self, cid):
        with self.lock:
            job = self.job(cid, ERROR)
            self.asked.add(cid)
            again = bool(job.get("confirmed_upload") and self.output(cid))
            self.update(job, state=SEND if again else QUEUED, error=None, since=None, drops=0)
        self.wake[SEND if again else QUEUED].set()

    def undo(self, cid):
        """Necha original a novou verzi da do kose, pokud tam nebyla uz predtim."""
        with self.lock:
            job = self.job(cid, REVIEW)
        if not job.get("existing"):
            self.dev.op({"op": "trash", "ids": [job["new_id"]]})
        self.forget(cid)

    def discard(self, cid):
        """Zahodi praci na tomto pocitaci; na zarizeni se nic nemeni."""
        with self.lock:
            job = self.job(cid, QUEUED, READY, NOGAIN, ERROR, SEND, DONE)
            if any(n.get("id") == cid for n in self.now.values()):
                self.stopped.add(cid)       # uklidi vlakno, ktere na nem prave pracuje
                return
            if job["state"] == SEND:
                self.update(job, state=REVIEW if job.get("new_id") else READY)
                return
        self.forget(cid)

    def forget(self, cid):
        with self.lock:
            job = self.jobs.pop(cid, None)
            if job:     # po odebrani z fronty uz by se nedalo zjistit, jak prevod dopadl
                studio_log.note("compress", "{}: removed from the queue in state {}, source {}, {} -> {} B, score {}".format(
                    cid, job["state"], job.get("via"), job.get("size"), job.get("new_size"), job.get("score")))
            self.stopped.discard(cid)
            self.save()
        self.clean(cid)

    def allowed_now(self, job):
        """Smi se kvuli tomuto videu zatizit zarizeni, nebo se ma nejdriv nechat zotavit?"""
        return self.dev.may_start(job["id"] in self.asked)

    def status(self):
        with self.lock:
            busy = {n["id"] for n in self.now.values()}
            return {"jobs": sorted((dict(j) for j in self.jobs.values()), key=lambda j: j["at"]),
                    "now": [dict(n) for n in self.now.values()], "resting": self.resting > time.time(),
                    "past": {k: dict(v) for k, v in self.past.items()},
                    "settling": any(j["state"] in (QUEUED, SEND) and j["id"] not in busy and not self.allowed_now(j)
                                    for j in self.jobs.values())}

    # ---- prace na pozadi ----
    def start(self):
        for state, step in ((QUEUED, self.make), (SEND, self.send)):
            threading.Thread(target=self._loop, args=(state, step), daemon=True).start()

    def _loop(self, state, step):
        while True:
            busy = False
            try:
                busy = self.dev.ready() and self.work(state, step)
            except Exception as e:
                print("Compression:", e)
            if not busy:
                self.wake[state].wait(15)
                self.wake[state].clear()

    def work(self, state, step):
        """Zpracuje jedno video z fronty. Vrati False, kdyz ted neni co delat."""
        if time.time() < self.resting:
            return False
        with self.lock:
            todo = sorted((j for j in self.jobs.values() if j["state"] == state and j.get("next", 0) <= time.time()
                           and self.allowed_now(j)),
                          key=lambda j: j["at"])
            if not todo:
                return False
            job, cid = todo[0], todo[0]["id"]
            self.now[state] = {"id": cid, "phase": "start", "part": 0}
        try:
            step(job)
            if state == SEND:
                self.refused = 0
        except InterruptedError:
            if state == QUEUED:
                if cid in self.stopped:
                    self.forget(cid)
            else:
                self.update(job, state=REVIEW if job.get("new_id") else READY)
        except Unavailable as e:
            tries = job.get("tries", 0) + 1
            if tries >= TRIES:
                self.update(job, state=ERROR, error=str(e), tries=0)
                self.halt(state)
            else:
                self.update(job, tries=tries)
                studio_log.note("queue", "Compression {}: {}. The queue rests for {} s".format(job["id"], e, REST))
                self.resting = time.time() + REST       # odpocine si cela fronta, ne jen tohle video
        except NotFiled as e:
            self.update(job, state=ERROR, error=str(e))
            self.refused += 1
            if self.refused >= REFUSED_ROW:
                self.refused = 0
                self.halt(state)
        except FfmpegOutput as e:
            studio_log.note("compress", "{}: ffmpeg: {}".format(cid, e))
            self.update(job, state=ERROR, error=BROKEN)
            self.halt(state)
        except Exception as e:
            self.update(job, state=ERROR, error=str(e) or type(e).__name__)
            self.halt(state)
        finally:
            with self.lock:
                self.now.pop(state, None)
                self.stopped.discard(cid)
        return True

    def halt(self, state):
        """Po nepovedene vymene se dalsi potvrzene videa nenahravaji; vrati se a clovek rozhodne, jestli pokracovat."""
        if state != SEND:
            return
        with self.lock:
            for j in self.jobs.values():
                if j["state"] == SEND and not j.get("new_id"):      # co uz v Monumentu je, se dokonci
                    j.update(state=READY, halted=True)
            self.save()

    def _phase(self, state, phase, total=0):
        """Vrati funkci, ktera hlasi postup teto faze."""
        self.now[state].update(phase=phase, part=0, via=None, why=None)

        def progress(done):
            if total:
                self.now[state]["part"] = min(1, done / total)
        return progress

    def _source(self, state, reader):
        """Poznamena, odkud se cte a pripadne proc ne ze sitove slozky."""
        via = getattr(reader, "via", None)
        with self.lock:
            now = self.now.get(state)
            if now is None:
                return
            now.update(via=via, why=getattr(reader, "why", None))
            if state == QUEUED:
                self.jobs[now["id"]]["via"] = via

    def _stopper(self, cid):
        return lambda: cid in self.stopped

    def make(self, job):
        """Stahne original, prevede ho a zkontroluje. Na zarizeni nic nemeni."""
        cid, stopped = job["id"], self._stopper(job["id"])

        def stop():         # pred restartem Studia prevod skonci hned a video zustane ve fronte
            return stopped() or updates.held()
        row = self.dev.row(cid)
        self.allowed(row)
        if not self.tool.find():
            raise CompressError("Na počítači chybí program ffmpeg")
        if not self.tool.has_encoder("hevc_nvenc"):
            raise CompressError("Grafická karta převod videa neumí, nebo potřebuje novější ovladač")
        if self.shot_in_log(row):       # driv, nez se bude cist cely original
            raise CompressError(LOG)
        home, size = self.home(cid), row["filesize"]
        os.makedirs(home, exist_ok=True)
        if shutil.disk_usage(home).free < 3 * size + (1 << 30):
            raise CompressError("Na disku není dost místa")
        name, checks = output_name(self.dev.safe_name(row)), self.dev.checks()
        src, out = os.path.join(home, "source" + os.path.splitext(row.get("filename") or "")[1]), os.path.join(home, name)
        for f in os.listdir(home):      # rozdelane stahovani se nezahazuje, pokracuje se v nem
            if f != os.path.basename(src):
                os.remove(os.path.join(home, f))
        self.download(cid, src, size, self._phase(QUEUED, "download", size), stop)
        try:
            before, after, new, score = convert(self.tool, src, out, job["quality"], lambda phase, total: self._phase(QUEUED, phase, total), stop, cid,
                                                 checks["play"], checks["score"])
            if after is None:
                self.clean(cid)
                self.update(job, state=NOGAIN, new_size=new)
                return self.remember(job)
            if score is not None and score < RUINED:
                studio_log.note("compress", "{}: score {}, refused".format(cid, score))
                raise CompressError(RUIN)
            pictures = self.pictures(before, after, src, out, duration(before))
            source = checksum(src, stop)
        except BaseException:
            self.clean(cid)
            raise
        os.remove(src)
        self.update(job, state=READY, pictures=pictures, size=size, checksum=row.get("checksum"), source_sha1=source, out=name, new_size=new, score=score, unscored=not checks["score"], frames=True, sha1=checksum(out),
                    losses=losses(before, after), codec=video_stream(before).get("codec_name"))
        self.remember(job)

    def pictures(self, before, after, src, out, length):
        """Stejne okamziky z obou verzi pro porovnani v telefonu; original se pak uz znovu cist nemusi. Vrati pocet dvojic."""
        made = 0
        for n, part in enumerate(PICTURES):
            paths = [self.picture_path(os.path.dirname(out), n, new) for new in (False, True)]
            try:
                for path, info, picture in ((src, before, paths[0]), (out, after, paths[1])):
                    plain = plain_colors(video_stream(info).get("color_transfer"))
                    self.tool.run(["-ss", "{:.3f}".format(length * part), "-i", path, "-map", "0:{}".format(video_stream(info)["index"])] +
                                  (["-vf", plain.rstrip(",")] if plain else []) + ["-frames:v", "1", "-q:v", "2", "-y", picture])
                if not all(os.path.isfile(p) for p in paths):
                    break
            except FfmpegError as e:        # bez obrazku se da vysledek aspon prehrat
                print("Compression, pictures:", e)
                break
            made += 1
        return made

    @staticmethod
    def picture_path(home, n, new):
        return os.path.join(home, "{}_{}.jpg".format("after" if new else "before", n))

    def picture(self, cid, n, new):
        """Cesta k obrazku pro porovnani, nebo None."""
        path = self.picture_path(self.home(cid), int(n), new) if self.output(cid) else None
        return path if path and os.path.isfile(path) else None

    def download(self, cid, path, size, progress, stop):
        begin, have, via = time.monotonic(), 0, None
        try:
            with open(path, "ab") as f:
                have = f.seek(0, 2)
                if have > size:
                    have = f.truncate(0)
                if have < size:
                    with self.dev.open(cid, have, stop) as r:
                        self._source(QUEUED, r)
                        via = getattr(r, "via", None)
                        f.seek(0, 2)
                        for part in iter(lambda: r.read(1 << 20), b""):
                            f.write(part)
                            f.flush()
                            os.fsync(f.fileno())    # po padu pocitace nesmi na konci zustat dira
                            progress(f.tell())
                got = f.tell()
        except InterruptedError:
            raise
        except (OSError, http.client.HTTPException) as e:
            raise Unavailable("Originál se nepodařilo stáhnout: {}".format(e)) from e
        if got != size:
            raise Unavailable("Stažený originál nemá správnou velikost")
        studio_log.note("compress", "{}: original read, {} B from byte {}, source {}, {:.0f} s".format(
            cid, got - have, have, via, time.monotonic() - begin))

    def send(self, job):
        """Nahraje potvrzene video, overi ho, prenese udaje a original da do kose."""
        cid, stop = job["id"], self._stopper(job["id"])
        self._phase(SEND, "sync")
        self.dev.sync()
        old = self.dev.row(cid)
        self.allowed(old)
        if (old["filesize"], old.get("checksum")) != (job["size"], job.get("checksum")):
            raise CompressError("Originál se mezitím změnil, spusť převod znovu")
        if not job.get("new_id"):
            path = self.output(cid)
            if not path or checksum(path, stop) != job["sha1"]:
                raise CompressError("Převedené video už na disku není, spusť převod znovu")
            self.update(job, confirmed_upload=True)
            new_id, fresh = self.upload(path, job, old, stop)
            if type(new_id) is not int or new_id == cid:
                raise CompressError("Zařízení nové video nepřijalo jako samostatný soubor")
            # stejny obsah zarizeni pozna a vrati uz existujici polozku; ta nemusi byt nase
            self.update(job, new_id=new_id, existing=not fresh, since=time.time())
        new = self.arrived(job)
        if new is None:
            return
        if not job.get("verified"):
            self.verify(job, new, stop)
        self._phase(SEND, "transfer")
        lost = self.dev.transfer(cid, job["new_id"])
        if lost and not job.get("accepted"):
            return self.update(job, state=REVIEW, lost=lost)
        if stop():
            raise InterruptedError
        self.dev.remember(old)
        self.dev.op({"op": "trash", "ids": [cid]})
        self.update(job, state=DONE, lost=lost, finished=time.time())
        self.remember(job, True)
        self.clean(cid)

    def upload(self, path, job, old, stop):
        progress = self._phase(SEND, "upload", job["new_size"])
        for attempt in range(3):
            try:
                return upload(path, job["new_size"], max(0, int(old.get("taken_at") or 0)), self.dev.send, progress, stop)
            except NotFiled:
                raise
            except BackupError:
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))

    def arrived(self, job):
        """Radek noveho videa, nebo None, kdyz ho zarizeni jeste zpracovava."""
        self._phase(SEND, "wait")
        for delay in (0, 1, 2, 4, 8):
            time.sleep(delay)
            self.dev.sync()
            new = self.dev.row(job["new_id"])
            if new and new.get("type"):
                if new.get("deleted_at"):
                    raise CompressError("Stejné video už leží v koši Monumentu, nejdřív ho tam obnov nebo smaž")
                return new
        if self.dev.is_gone(job["new_id"]):
            drops = job.get("drops", 0) + 1
            self.update(job, new_id=None, drops=drops)
            if drops >= DROPS:
                if job["new_size"] > WHOLE:
                    raise CompressError("Monument velké video po nahrání zahodil, originál zůstal. V Nastavení zapni síťovou složku, přes ni projde.")
                raise CompressError("Monument nové video po nahrání zahodil, originál zůstal")
        elif time.time() - (job.get("since") or 0) > PROCESSING_LIMIT:
            raise CompressError("Zařízení nové video ani po hodině nezařadilo do knihovny")
        self.update(job, next=time.time() + 15)
        return None

    def verify(self, job, new, stop):
        """Porovna nove video s tim, co vzniklo na tomto pocitaci."""
        if new.get("filesize") == job["new_size"] and self.dev.mine(new) and new.get("checksum") == job["sha1"]:
            return self.update(job, verified=True)      # otisk si zarizeni spocitalo z celeho souboru, netreba ho stahovat zpatky
        progress, got = self._phase(SEND, "verify", job["new_size"]), 0
        same = new.get("filesize") == job["new_size"] and self.dev.mine(new)
        whole, begin = self.dev.checks()["readback"], time.monotonic()
        if same and not whole:
            same = self.places_match(job, new["id"], progress, stop)
        elif same:
            h = hashlib.sha1()
            try:
                with self.dev.open(new["id"], stop=stop) as r:
                    self._source(SEND, r)
                    for part in iter(lambda: r.read(1 << 20), b""):
                        h.update(part)
                        got += len(part)
                        progress(got)
            except InterruptedError:
                raise
            except (OSError, http.client.HTTPException) as e:
                raise Unavailable("Nahrané video se nepodařilo ověřit: {}".format(e)) from e
            same = h.hexdigest() == job["sha1"]
        studio_log.note("compress", "{}: stored video {}, {} B, {}, {:.0f} s".format(
            job["id"], "read back" if whole else "checked in {} places".format(PLACES), job["new_size"], "matches" if same else "differs", time.monotonic() - begin))
        if not same:
            raise CompressError("Video v Monumentu se liší od převedeného, originál zůstal na místě")
        self.update(job, verified=True)


    def places_match(self, job, new_id, progress, stop):
        """Rychla kontrola: zacatek, konec a mista mezi nimi. Velikost uz sedi, nedokopirovane video ji ma mensi."""
        size = job["new_size"]
        try:
            with open(self.output(job["id"]), "rb") as f:
                for n in range(PLACES):
                    if stop():
                        raise InterruptedError
                    at = (size - min(PLACE, size)) * n // (PLACES - 1)
                    f.seek(at)
                    mine = f.read(PLACE)
                    if self.dev.piece(new_id, at, len(mine)) != mine:
                        return False
                    progress(size * (n + 1) // PLACES)
        except InterruptedError:
            raise
        except (OSError, http.client.HTTPException) as e:
            raise Unavailable("Nahrané video se nepodařilo ověřit: {}".format(e)) from e
        return True


# ======================= sluzba pro Studio =======================
def action(c, p):
    act, ids = p.get("action"), p.get("ids")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise CompressError("Nejsou vybraná žádná videa")
    if act == "add":
        c.add(ids, p.get("quality"))
    elif act == "replace":
        c.replace(ids)
    elif act in ("accept_loss", "retry", "undo", "discard"):
        for i in ids:
            # hromadna akce plati jen pro videa, ktera jsou porad v seznamu, na ktery clovek kliknul
            if p.get("state") and (c.jobs.get(i) or {}).get("state") != p["state"]:
                continue
            getattr(c, act)(i)
    else:
        raise CompressError("Neznámá akce")


__all__ = ["Compressor", "CompressError", "FfmpegError", "action"]
