# -*- coding: utf-8 -*-
"""
Aktualizace Studia: zjisti, ze je na GitHubu novejsi verze a co je v ni nove, a po potvrzeni se restartuje.

Novou verzi prevezme az spoustec (studio_launcher.py), kdyz Studio skonci. Tady se resi, aby restart nic neutnul:
  1. pocka se na praci, ktera by zacala od nuly (export, sestrih, oprava fotky),
  2. fronty prestanou brat dalsi polozky (may_start se pta na held()) a nove pozadavky se odmitaji,
  3. pocka se, az dobehne rozdelana polozka a vsechny pozadavky. Fronty jsou na disku a po restartu pokracuji.

Aktualizovat jde ze stranky Studia, i z prohlizece prihlaseneho pres web_access.py; Android appka k tomu adresu nema. Stejnou cestou jde
Studio restartovat bez zmeny verze (do = restart).
"""
import contextlib
import os
import sys
import threading
import time

import ai_search
import photo_book
import photo_edit
import photo_repair
import photo_turns
import studio_launcher as launcher
import studio_log

CHECK_EVERY = 1800      # po kolika sekundach se ptat GitHubu
SHOWN = 30              # kolik zmen vypsat
ASIDE = ("android-app/", "android-patch/", "docs/", "tests/", "README.md", "LICENSE", ".git")    # Studia se netyka
UPSTREAM = "refs/remotes/origin/" + launcher.BRANCH


class UpdateError(ValueError):
    pass


class Held(UpdateError):
    def __init__(self):
        super().__init__("Studio se právě aktualizuje, zkus to za chvíli")


# ------- zastaveni prace pred restartem -------
_hold = threading.Event()
_lock = threading.RLock()
_working = 0


def held():
    return _hold.is_set()


@contextlib.contextmanager
def working():
    """Obaluje kazdy pozadavek, ktery muze neco menit. Restart na nej pocka; jakmile se na restart ceka, dalsi neprojde."""
    global _working
    with _lock:
        if held():
            raise Held()
        _working += 1
    try:
        yield
    finally:
        with _lock:
            _working -= 1


def _turner():
    try:
        return photo_turns.turner(_app)
    except photo_turns.TurnError:       # poskozeny turns.json, otaceni nebezi
        return None


def long_jobs():
    """Prace, ktera se po restartu neumi navazat, takze se ceka, az skonci."""
    out = []
    if any(not j["finished"] for j in list(_app.EXPORT_JOBS.values())):
        out.append("export")
    films, repair = _app.get_films(), photo_repair.JOB
    if films.running():
        out.append("film")
    if repair and repair["phase"] not in ("done", "error", "cancelled"):
        out.append("repair")
    if photo_edit.cutting():
        out.append("edit")
    if photo_book.making():
        out.append("book")
    turner = _turner()
    if films.setup["running"] or _app.FFMPEG_JOB.get("running") or turner and turner.heif["busy"]:
        out.append("install")
    return out


def short_jobs():
    """Co se jeste dokoncuje, kdyz uz se nic noveho nezacina."""
    out, turner = [], _turner()
    if turner:
        with turner.lock:
            if turner.now is not None:
                out.append("turn")
    for name, queue in (("copy", _app.copy_to_me.copier(_app)), ("fix", _app.file_fix.fixer(_app)), ("compress", _app.get_compress())):
        with queue.lock:
            if queue.now:
                out.append(name)
    if _app.get_backup().busy.locked():
        out.append("backup")
    if _working:
        out.append("ask")
    return out


def _stop_work():
    with _lock:
        _hold.set()
    _app.get_backup().pause()
    ai_search.hold(True)
    turner = _turner()
    if turner:
        turner.scan_stop()


def _resume_work():
    _hold.clear()
    _app.get_backup().unpause()
    ai_search.hold(False)


# ------- co je noveho -------
def aside(path):
    return path.startswith(ASIDE)


def changes(old, new):
    """[{text, app}] od nejnovejsi; za jednu zmenu se bere jeden slouceny pull request. app = Studia se netyka."""
    raw = launcher.git("log", "--first-parent", "-m", "--name-only", "--format=%x1e%s%x1f%b%x1f", "{}..{}".format(old, new))
    out = []
    for part in raw.split("\x1e")[1:]:
        subject, body, files = part.split("\x1f", 2)
        names = [f for f in files.split("\n") if f.strip()]
        title = next((x.strip() for x in body.split("\n") if x.strip()), "") if subject.startswith("Merge pull request") else ""
        out.append({"text": (title or subject)[:200], "app": bool(names) and all(map(aside, names))})
    return out


def trouble(restart=False):
    """Proc aktualizovat nejde, nebo None. Samotnemu restartu nevadi, ze jsou ve slozce mistni zmeny."""
    if not os.environ.get(launcher.INSIDE):
        return "Spusť Studio přes run.bat, jinak se neumí samo restartovat"
    if not launcher.find_git():
        return "Na počítači chybí program Git"
    try:
        if launcher.git("symbolic-ref", "--short", "-q", "HEAD") != launcher.BRANCH:
            return "Složka Studia není na větvi main"
        if restart:
            return None
        if launcher.git("status", "--porcelain", "--untracked-files=no"):
            return "Ve složce Studia jsou ručně změněné soubory, aktualizace by je mohla přepsat"
        if launcher.git("rev-list", "-1", UPSTREAM + "..HEAD"):
            return "Ve složce Studia jsou změny, které nejsou na GitHubu"
    except launcher.GitError as e:
        return "Složka Studia není stažená přes Git ({})".format(e)
    return None


class Updater:
    def __init__(self):
        self.lock, self.checking = threading.RLock(), threading.Lock()
        self.running = None         # verze, ktera prave bezi; na disku uz muze byt jina
        self.known = {"to": None, "changes": [], "ai": False, "why": None, "error": None, "checked": None}
        self.phase, self.waits, self.stop = None, [], False

    def check(self):
        """Zepta se GitHubu. Stahne se jen do gitu, soubory Studia se nezmeni."""
        with self.checking:
            why = trouble()
            if why and not launcher.find_git():
                self.known = dict(self.known, why=why)
                return
            try:
                launcher.git("fetch", "--no-tags", "origin", "+refs/heads/{}:{}".format(launcher.BRANCH, UPSTREAM))
                why = trouble()
                to = launcher.git("rev-parse", UPSTREAM)
                new = changes(self.running, to) if self.running and to != self.running else []
                ai = bool(new and launcher.git("diff", "--name-only", self.running, to, "--", "requirements-ai.txt"))
                self.known = {"to": to, "changes": new, "ai": ai, "why": why, "error": None, "checked": time.time()}
            except launcher.GitError as e:
                studio_log.note("update", "Check failed: {}".format(e), "check")
                self.known = dict(self.known, why=why, error=str(e))

    def offer(self):
        """Ma se nova verze sama pripominat? Ne, kdyz se tyka jen appky, nebo uz jednou nenabehla."""
        k = self.known
        return bool(not k["why"] and any(not c["app"] for c in k["changes"]) and k["to"] not in (launcher.load().get("bad") or []))

    def previous(self):
        """Verze, na kterou se jde vratit: ta, ze ktere se naposledy aktualizovalo."""
        state = launcher.load()
        last = state.get("last") or {}
        if last.get("do") == "restart":     # restart o moznost vratit se nepripravi
            last = state.get("before") or {}
        good = last.get("do") == "update" and last.get("result") == "ok" and last.get("to") == self.running
        return last["from"] if good else None

    def status(self):
        state, k = launcher.load(), self.known
        return {"version": (self.running or "")[:7], "to": (k["to"] or "")[:7], "changes": k["changes"][:SHOWN], "count": len(k["changes"]),
                "why": k["why"], "restart": bool(os.environ.get(launcher.INSIDE)), "error": k["error"], "checked": k["checked"], "ai": k["ai"] and ai_search.ai_env.ai_ready(),
                "offer": self.offer(), "bad": bool(k["to"] and k["to"] in (state.get("bad") or [])), "back": (self.previous() or "")[:7],
                "last": {x: (state.get("last") or {}).get(x) for x in ("do", "at", "result", "error")},
                # want smaze spoustec, az pozna, jak start nove verze dopadl
                "phase": self.phase or ("restarting" if state.get("want") else None), "waits": self.waits}

    # ---- restart ----
    def begin(self, do):
        with self.lock:
            if self.phase:
                raise UpdateError("Aktualizace už probíhá")
            why = trouble(do == "restart")
            if why:
                raise UpdateError(why)
            to = self._head() if do == "restart" else self.previous() if do == "back" else self.known["to"] if self.known["changes"] else None
            if not to:
                raise UpdateError("Není na co přejít, zkontroluj nové verze znovu")
            self.phase, self.waits, self.stop = "waiting", [], False
        want = {"do": do, "from": self.running or to, "to": to}
        if _app.web_access.access(_app).server:     # nova verze musi odpovidat i jinym zarizenim, viz main()
            want["web"] = True
        threading.Thread(target=self._restart, args=(want,), daemon=True).start()

    @staticmethod
    def _head():
        """Verze, ktera je ve slozce; git reset na ni pri restartu nic nezmeni."""
        try:
            return launcher.head()
        except launcher.GitError as e:
            raise UpdateError(str(e)) from e

    def cancel(self):
        self.stop = True

    def _until(self, jobs, calm):
        """Pocka, az jobs() nic nevrati, a to calm-krat za sebou. False = clovek si to rozmyslel."""
        quiet = 0
        while quiet < calm:
            if self.stop:
                return False
            self.waits = jobs()
            quiet = 0 if self.waits else quiet + 1
            time.sleep(0.5)
        return not self.stop

    def _restart(self, want):
        try:
            while True:
                if not self._until(long_jobs, 1):
                    return
                _stop_work()
                if not long_jobs():         # nic dlouheho se mezitim nezacalo
                    break
                _resume_work()
            self.phase = "finishing"
            # dvakrat klid: fronta, ktera se zeptala may_start tesne pred zastavenim, se mezitim ukaze
            if self._until(short_jobs, 3):
                state = launcher.load()
                last = state.get("last") or {}
                launcher.store(want=want, before=state.get("before") if last.get("do") == "restart" else last)
                self.phase = "restarting"
                studio_log.note("update", "Restarting: {} {} -> {}".format(want["do"], want["from"][:7], want["to"][:7]))
                time.sleep(1.5)             # at to stranka jeste stihne ukazat
                leave()
        except Exception as e:
            studio_log.note("update", "Restart failed: {!r}".format(e))
            self.known = dict(self.known, error=str(e))
        finally:
            try:
                if held():
                    _resume_work()
            finally:
                self.phase, self.waits = None, []

    def follow(self):
        while True:
            try:
                self.check()
            except Exception as e:
                studio_log.note("update", "Check failed: {!r}".format(e), "check")
            time.sleep(CHECK_EVERY)


def leave():
    """Ukonci proces hned: vlakna na pozadi uz nic nedelaji a cekat na otevrena videa v prohlizeci nema smysl."""
    sys.stdout.flush()
    os._exit(launcher.AGAIN)


_app = None
UPDATER = Updater()


def start(app):
    global _app
    _app = app
    if not os.environ.get(launcher.INSIDE):
        UPDATER.known["why"] = trouble()
        return
    try:
        UPDATER.running = launcher.head()
    except launcher.GitError as e:
        UPDATER.known["why"] = "Složka Studia není stažená přes Git ({})".format(e)
        return
    threading.Thread(target=UPDATER.follow, daemon=True).start()


def brief():
    """Do prubezneho dotazu stranky."""
    return {"offer": UPDATER.offer(), "phase": UPDATER.phase}


# ------- HTTP -------
def get(path):
    if path == "/api/update":
        return "application/json", UPDATER.status()
    if path == "/update":
        return "text/html; charset=utf-8", RESCUE
    if path == "/updates.js":
        from updates_page import JS
        return "text/javascript; charset=utf-8", JS
    return None


def post(p):
    do = p.get("do")
    if do == "check":
        UPDATER.check()
    elif do in ("update", "back", "restart"):
        UPDATER.begin(do)
    elif do == "cancel":
        UPDATER.cancel()
    else:
        raise UpdateError("Neznámá akce")
    return UPDATER.status()


# Nouzova stranka na /update: nezavisi na hlavni strance, takze se z ni jde vratit, i kdyz je nova verze hlavni stranky rozbita.
RESCUE = """<!DOCTYPE html><html lang="cs"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Monument Studio</title>
<style>body{font:16px/1.5 system-ui;max-width:34em;margin:12vh auto;padding:0 20px;background:#15171c;color:#e8e8ea}button{font:inherit;padding:8px 16px}</style>
<h1>Monument Studio</h1><p id="s"></p><p><button id="b" hidden>Vrátit předchozí verzi / Go back to the previous version</button></p><p><a href="/" style="color:#9bc1ff">Studio</a></p>
<script>
var s=document.getElementById('s'),b=document.getElementById('b'),at=null,first=true;
function show(){fetch('/api/update').then(function(r){return r.json();}).then(function(u){
  if(first){at=u.last.at;first=false;}
  if(u.last.at!==at){location.href='/';return;}
  s.textContent='Verze / Version: '+u.version+(u.phase?' … '+u.phase+' '+u.waits.join(', '):'')+(u.error?' '+u.error:'');b.hidden=!u.back||!!u.phase;
}).catch(function(){s.textContent='…';}).then(function(){setTimeout(show,1500);});}
b.onclick=function(){b.hidden=true;fetch('/api/update',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"do":"back"}'}).then(function(r){return r.json();}).then(function(r){if(r.error)alert(r.error);});};
show();
</script></html>"""
