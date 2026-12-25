# -*- coding: utf-8 -*-
"""
Spousti Studio jako podrizeny proces, aby se umelo samo aktualizovat.

Proces, ktery drzi okno, ma tenhle kod nactany v pameti. Kdyz Studio skonci s kodem AGAIN, spoustec prevezme
novou verzi z gitu, znovu ho spusti a pocka, jestli nabehne. Kdyz ne, vrati predchozi verzi. Proto tu nesmi byt nic,
co zavisi na ostatnich souborech Studia: ty muze mit nova verze rozbite. Spoustec sam se vymeni az pri dalsim otevreni
okna, dohoda s updates.py (kody a cache/update.json) proto musi zustat srozumitelna i starsi verzi.

  cache/update.json   want = co ma spoustec udelat, last = jak to dopadlo, bad = verze, ktere nenabehly nebo je clovek vratil
"""
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(APP_DIR, "cache", "update.json")
AGAIN = 75              # navratovy kod "prevezmi verzi z want a spust me znovu"
INSIDE = "STUDIO_LAUNCHER"      # promenna prostredi, podle ktere Studio pozna, ze bezi pod spoustecem
AFTER = "STUDIO_RESTARTED"      # a ze jde o restart, tedy nema otevirat dalsi okno prohlizece
HEALTH_URL = "http://127.0.0.1:8787/api/status"
START_LIMIT = 180       # do kdy musi nova verze zacit odpovidat (s)
START_CALM = 5          # a jak dlouho pak jeste musi vydrzet
BRANCH = "main"


class GitError(Exception):
    pass


# ------- stav -------
def load():
    try:
        with open(STATE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def store(**change):
    """Zmeni udaje ve stavu; None udaj smaze."""
    data = dict(load(), **change)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in data.items() if v is not None}, f, ensure_ascii=False)
    for wait in (0.05, 0.2, 0.8, None):     # na Windows selze, kdyz ma soubor zrovna otevreny nekdo jiny
        try:
            return os.replace(STATE + ".tmp", STATE)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


# ------- git -------
def find_git():
    """git z PATH, jinak z obvyklych mist: nektere programy (Fork, GitHub Desktop) si nesou vlastni."""
    found = shutil.which("git")
    if found or os.name != "nt":
        return found
    local, places = os.environ.get("LOCALAPPDATA", ""), []
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), local and os.path.join(local, "Programs")):
        if root:
            places.append(os.path.join(root, "Git", "cmd", "git.exe"))
    if local:
        for tail in (("Fork", "gitInstance", "*", "cmd"), ("GitHubDesktop", "app-*", "resources", "app", "git", "cmd")):
            places += sorted(glob.glob(os.path.join(glob.escape(local), *tail, "git.exe")), reverse=True)
    return next((p for p in places if os.path.isfile(p)), None)


def git(*args, **kw):
    """Vystup prikazu; na nic se nepta a chybu vyhodi jako GitError s poslednim radkem, ktery git rekl."""
    program = find_git()
    if not program:
        raise GitError("Na počítači chybí program Git")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", LC_ALL="C")
    try:
        r = subprocess.run([program, "-C", APP_DIR] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, env=env, timeout=kw.get("timeout", 120),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitError("Git neodpověděl: {}".format(type(e).__name__)) from e
    if r.returncode:
        said = [x for x in r.stderr.decode("utf-8", "replace").splitlines() if x.strip()]
        raise GitError(" ".join(said[:6])[:500] or "git {}: {}".format(args[0], r.returncode))
    return r.stdout.decode("utf-8", "replace").strip("\r\n")     # strip() by vzal i oddelovace \x1e a \x1f


def head():
    return git("rev-parse", "HEAD")


def move(want):
    """Prevezme zadanou verzi. Mistni zmeny nikdy neprepise: v tom pripade git odmitne a zustane, co bylo."""
    if git("symbolic-ref", "--short", "HEAD") != BRANCH:
        raise GitError("Složka Studia není na větvi main")
    if want["do"] == "update":
        git("merge", "--ff-only", want["to"])
    else:
        git("reset", "--keep", want["to"])


# ------- proces Studia -------
def spawn(restarted):
    env = dict(os.environ, **{INSIDE: "1"})
    env.pop(AFTER, None)
    if restarted:
        env[AFTER] = "1"
    return subprocess.Popen([sys.executable, os.path.join(APP_DIR, "monument_studio.py")] + sys.argv[1:], cwd=APP_DIR, env=env)


def answers():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(HEALTH_URL, timeout=5) as r:
            return r.status == 200 and "build" in json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError):
        return False


def healthy(child):
    """Nabehlo Studio? Pozna se podle toho, ze zacne odpovidat a chvili vydrzi."""
    end = time.monotonic() + START_LIMIT
    while time.monotonic() < end and child.poll() is None:
        if answers():
            try:
                child.wait(START_CALM)
            except subprocess.TimeoutExpired:
                return True
            break
        time.sleep(0.5)
    return child.poll() == 0        # clovek ho mezitim sam ukoncil


def switch():
    """Prevezme verzi z want a vrati bezici Studio. Kdyz nova verze nenabehne, vrati predchozi."""
    state = load()
    want, bad = state.get("want") or {}, state.get("bad") or []
    last = {k: want.get(k) for k in ("do", "from", "to")}
    last["at"] = time.time()
    try:
        move(want)
    except (GitError, KeyError) as e:
        print("The update did not go through:", e)
        store(want=None, last=dict(last, result="error", error=str(e)))
        return spawn(True)
    print("Starting version {}".format(want["to"][:7]))
    child = spawn(True)
    if healthy(child):
        if want["do"] == "back":
            bad = [want["from"]] + bad
        store(want=None, last=dict(last, result="ok"), bad=list(dict.fromkeys(b for b in bad if b != want["to"]))[:20])
        return child
    print("This version did not start, going back to {}".format(want["from"][:7]))
    if child.poll() is None:
        child.kill()
        child.wait()
    error = None
    try:
        move({"do": "back", "to": want["from"]})
    except GitError as e:
        error = str(e)
        print("Going back failed:", e)
    store(want=None, last=dict(last, result="failed", error=error), bad=list(dict.fromkeys([want["to"]] + bad))[:20])
    return spawn(True)


def run():
    """Drzi Studio v behu, dokud ho clovek neukonci. Vrati navratovy kod pro okno."""
    signal.signal(signal.SIGINT, lambda *_: None)       # Ctrl+C dostane i Studio a ukonci se samo
    if load().get("want"):      # okno nekdo zavrel uprostred aktualizace
        store(want=None)
    child = spawn(False)
    while True:
        code = child.wait()
        if code != AGAIN:
            return code
        child = switch()


def wanted():
    """Ma se Studio spustit pres spoustec? Ne, kdyz uz pod nim bezi nebo je zabalene do exe."""
    return not os.environ.get(INSIDE) and not getattr(sys, "frozen", False)
