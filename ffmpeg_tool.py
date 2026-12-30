# -*- coding: utf-8 -*-
"""
Spolecna obsluha ffmpegu: najit, vyzkouset kodek, precist udaje o souboru, spustit s prubehem, nainstalovat.

Zadne nastaveni kvality tu neni, to patri funkcim, ktere ffmpeg pouzivaji. Jen standardni knihovna.
"""
import collections, hashlib, json, os, platform, re, shutil, subprocess, threading, time, urllib.request, zipfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(APP_DIR, "cache", "ffmpeg")      # sem se uklada kopie stazena z aplikace
# Sestaveni pro Windows, na ktera odkazuje ffmpeg.org. V kontrolnich souctech jsou vsechny nabizene verze.
BUILDS = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
_BUILD = re.compile(r"^([0-9a-f]{64})\s+\*?(ffmpeg-n(\d+)\.(\d+)-latest-win64-gpl-\d+\.\d+\.zip)\s*$", re.M)
_EXE = ".exe" if os.name == "nt" else ""
_encoders = {}      # (cesta k ffmpegu, kodek) -> funguje?
_encoders_lock = threading.Lock()


class FfmpegError(Exception):
    pass


class FfmpegOutput(FfmpegError):
    """Text chyby je surovy vypis programu; patri do zaznamu, ne cloveku na obrazovku."""


def _places():
    yield DIR
    yield from os.environ.get("PATH", "").split(os.pathsep)
    if os.name == "nt":
        env = os.environ.get
        yield os.path.join(env("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")
        yield os.path.join(env("USERPROFILE", ""), "scoop", "shims")
        yield os.path.join(env("ProgramData", r"C:\ProgramData"), "chocolatey", "bin")
        yield os.path.join(env("ProgramFiles", r"C:\Program Files"), "ffmpeg", "bin")
        yield r"C:\ffmpeg\bin"
    else:
        yield from ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")


def find():
    """(ffmpeg, ffprobe) ze stejne slozky, nebo None. Relativni polozky PATH se neberou."""
    for d in _places():
        d = d.strip('"')
        if os.path.isabs(d):
            pair = tuple(os.path.join(d, n + _EXE) for n in ("ffmpeg", "ffprobe"))
            if all(os.path.isfile(p) for p in pair):
                return pair
    return None


def _need():
    pair = find()
    if not pair:
        raise FfmpegError("Chybí program ffmpeg")
    return pair


def _quiet():
    """Bez okna konzole a s nizsi prioritou, at jde pocitac dal pouzivat."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return {}


def has_encoder(name):
    """Zkusi kodekem opravdu neco zakodovat. Vypis -encoders nestaci: NVENC v nem je i bez karty nebo ovladace."""
    exe = _need()[0]
    with _encoders_lock:
        if (exe, name) not in _encoders:
            try:
                r = subprocess.run([exe, "-hide_banner", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                    "testsrc2=s=640x360:r=30:d=0.5", "-pix_fmt", "yuv420p", "-c:v", name,
                                    "-f", "null", "-"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=60, **_quiet())
                _encoders[exe, name] = r.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                return False
        return _encoders[exe, name]


def probe(path, timeout=60):
    """Vystup ffprobe -show_format -show_streams jako dict."""
    exe = _need()[1]
    try:
        r = subprocess.run([exe, "-v", "error", "-of", "json", "-show_format", "-show_streams", path],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout, **_quiet())
        data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise FfmpegError("Soubor nejde přečíst: {}".format(e)) from e
    if r.returncode or not data.get("streams"):
        raise FfmpegOutput(r.stderr.decode("utf-8", "replace").strip()[-500:] or "Soubor nejde přečíst")
    return data


def packets(path, index, timeout=600):
    """Snimky stopy tak, jak jsou v souboru, bez dekodovani: [(cas nebo None, zahodi se pred zacatkem videa?)]."""
    try:
        r = subprocess.run([_need()[1], "-v", "error", "-select_streams", str(int(index)), "-show_entries", "packet=pts_time,dts_time,flags",
                            "-of", "json", path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, **_quiet())
        found = json.loads(r.stdout.decode("utf-8", "replace") or "{}").get("packets", [])
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise FfmpegError("Soubor nejde přečíst: {}".format(e)) from e
    times = [p.get("pts_time", p.get("dts_time")) for p in found]
    return [(None if t in (None, "N/A") else float(t), "D" in p.get("flags", "")) for t, p in zip(times, found)]


def run(args, on_progress=None, cancelled=None, cwd=None):
    """Spusti ffmpeg s danymi argumenty (bez nazvu programu).

    on_progress dostava pocet sekund hotoveho vystupu. cancelled() se kontroluje dvakrat za sekundu.
    Pri zastaveni vyhodi InterruptedError, pri chybe FfmpegError s poslednimi radky vypisu.
    """
    p = subprocess.Popen([_need()[0], "-hide_banner", "-nostdin", "-v", "error", "-nostats", "-progress", "pipe:1"] +
                         list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         cwd=cwd, **_quiet())
    if os.name != "nt":
        try:
            os.setpriority(os.PRIO_PROCESS, p.pid, 5)
        except OSError:
            pass
    said, broken = collections.deque(maxlen=12), []

    def errors():
        for line in p.stderr:
            said.append(line.decode("utf-8", "replace").rstrip())

    def progress():
        for line in p.stdout:
            m = re.match(rb"out_time_us=(\d+)", line)
            if m and on_progress and not broken:
                try:
                    on_progress(int(m.group(1)) / 1e6)
                except Exception as e:
                    broken.append(e)

    readers = [threading.Thread(target=f, daemon=True) for f in (errors, progress)]
    for t in readers:
        t.start()
    stopped = False
    try:
        while True:
            try:
                p.wait(0.5)
                break
            except subprocess.TimeoutExpired:
                if broken or (cancelled and cancelled()):
                    stopped = True
                    break
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        for t in readers:
            t.join(5)
        p.stdout.close()
        p.stderr.close()
    if broken:
        raise broken[0]
    if stopped:
        raise InterruptedError("Zastaveno")
    if p.returncode:
        raise FfmpegOutput("\n".join(said) or "ffmpeg skončil s chybou {}".format(p.returncode))


HDR = {"arib-std-b67", "smpte2084"}


def plain_colors(transfer):
    """Filtr, ktery HDR obraz prevede do beznych barev; bez nej vypada vybledle. Konci carkou, u bezneho videa je prazdny."""
    if transfer not in HDR:
        return ""
    return ("zscale=tin={}:pin=bt2020:min=bt2020nc:rin=tv:t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,"
            "tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,").format(transfer)


def can_install():
    return os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64")


def _build():
    """(nazev, sha256) nejstarsi nabizene stabilni verze: NVENC v novejsich chce i novejsi ovladac karty."""
    with urllib.request.urlopen(BUILDS + "checksums.sha256", timeout=30) as r:
        text = r.read(1 << 20).decode("utf-8", "replace")
    found = sorted((int(a), int(b), name, sha) for sha, name, a, b in _BUILD.findall(text))
    if not found:
        raise FfmpegError("Nenašel jsem verzi ffmpegu ke stažení")
    return found[0][2:]


def install(job):
    """Stahne ffmpeg do cache/ffmpeg. Volat az po souhlasu cloveka.

    job je dict: plni se bytes a size, nastavenim cancel se stahovani zastavi (InterruptedError).
    """
    os.makedirs(DIR, exist_ok=True)
    part = os.path.join(DIR, "download.{}.part".format(int(time.time() * 1000)))
    try:
        name, want = _build()
        sha = hashlib.sha256()
        with urllib.request.urlopen(BUILDS + name, timeout=60) as r, open(part, "wb") as f:
            job.update(bytes=0, size=int(r.headers.get("Content-Length") or 0))
            while True:
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                if job.get("cancel"):
                    raise InterruptedError("Zastaveno")
                f.write(chunk)
                sha.update(chunk)
                job["bytes"] += len(chunk)
        if sha.hexdigest() != want:
            raise FfmpegError("Stažený ffmpeg je poškozený, zkus to znovu")
        with zipfile.ZipFile(part) as z:
            # ze ZIPu se berou jen dva programy a jmeno ciloveho souboru je pevne
            inside = {os.path.basename(n): n for n in z.namelist() if n.endswith(("/bin/ffmpeg.exe", "/bin/ffprobe.exe"))}
            if len(inside) != 2:
                raise FfmpegError("Stažený ffmpeg je poškozený, zkus to znovu")
            for exe in ("ffprobe.exe", "ffmpeg.exe"):
                path = os.path.join(DIR, exe)
                with z.open(inside[exe]) as src, open(path + ".part", "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                os.replace(path + ".part", path)
    except (OSError, zipfile.BadZipFile) as e:
        if isinstance(e, InterruptedError):
            raise
        raise FfmpegError("Stažení ffmpegu se nepovedlo: {}".format(e)) from e
    finally:
        for f in os.listdir(DIR):
            if f.endswith(".part"):
                try:
                    os.remove(os.path.join(DIR, f))
                except OSError:
                    pass
