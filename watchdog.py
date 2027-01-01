# -*- coding: utf-8 -*-
"""
Hlidac Monumentu: kdyz zarizeni prestane odpovidat nebo nevidi svuj disk, Studio se ho prestane na cokoli ptat.

Vsechny dotazy jdou pres dev_open, a ten se nejdriv zepta gate(). Stavy:
  ok       nic se nedeje
  suspect  nekolik dotazu za sebou bez odpovedi; nove chvili cekaji, hlidac se zarizeni sam jednou zepta
  down     potvrzeny vypadek: dotazy se hned odmitaji, zkousi se jen jeden lehky dotaz, cim dal rideji
  check    zarizeni se ozvalo. Jedna odpoved nestaci (2026-12-24 se po ni do 10 s zaseklo znovu), musi jich byt rada za
           sebou a musi jit precist original z disku
Po navratu do ok plati jeste obvykle cekani DeviceHealth (10 minut), nez zacne dlouha prace na pozadi.

Historie vypadku je v guard.json (git ho ignoruje) i s tim, co se delo tesne pred nimi; pricina zaseknuti neni znama.
"""
import collections, gzip, io, json, os, random, re, socket, ssl, subprocess, threading, time, urllib.error, urllib.parse
from datetime import timezone
from email.utils import parsedate_to_datetime

import safe_file
import studio_log

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(APP_DIR, "guard.json")
TICK = 3
FAILS = 3               # tolik nezdaru za sebou je podezreni
STALE = 15              # dotaz na cteni bez odpovedi tak dlouho (s) taky
AGAIN = 60              # podezreni kvuli pomalemu dotazu nejvys jednou za tolik sekund
CLEARED = 600           # kdyz se podezreni v teto dobe potreti opakuje, je to vypadek, i kdyz lehky dotaz projde
WAITS = (30, 60, 120, 300)      # mezery mezi zkouskami behem vypadku
CHECK = 20              # a kdyz se zarizeni ozvalo
GOOD = 120              # tak dlouho musi odpovidat; po kazdem dalsim vypadku v RECENT dvakrat dele, nejvys GOOD_MAX
GOOD_MAX, RECENT = 3600, 7200
STORAGE = 600           # jak casto (s) zkusit, jestli jde cist z disku, kdyz je vse v poradku
SAMPLE = 3              # kolik ruznych originalu musi nejit precist
CONNECT, ANSWER = 5, 10         # cekani lehkeho dotazu (s)
BEFORE = 600            # z jake doby pred vypadkem se uklada, co se delo
SLEPT = 120             # delsi mezera mezi tiky = pocitac spal
MOST = 200              # vypadku v historii
NO_DISK = re.compile(r"no volumes? (is |are )?available", re.I)         # odpoved zarizeni z 2027-01-01


class DevicePaused(urllib.error.URLError):
    """Studio se zarizeni neptalo, hlidac ho nechava v klidu."""
    def __str__(self):
        return str(self.reason)


TEXT = {"storage": "Monument nevidí svůj disk, Studio ho teď nechává v klidu",
        "silent": "Monument neodpovídá, Studio ho teď nechává v klidu"}


def text_of(raw, headers):
    if (headers.get("Content-Encoding") or "").lower() == "gzip":
        try:
            raw = gzip.decompress(raw)
        except (OSError, EOFError, ValueError):
            pass
    return raw[:4096].decode("utf-8", "replace")


class Watchdog:
    def __init__(self, app):
        self.app, self.cond, self.wake = app, threading.Condition(threading.RLock()), threading.Event()
        self.on, self.me = False, None          # bez start() (testy, pomocne procesy) nic nehlida
        self.s = {"events": [], "notify": True, "fresh": False}
        self.state, self.event = "ok", None
        self.calls, self.open = collections.deque(maxlen=3000), {}
        self.did = {}                           # fronta -> kdy naposledy pracovala
        self.started = self.ticked = time.time()
        self._clean()
        self.last_ok, self.cleared, self.asked_stale = None, [], None
        self.next, self.tries, self.good_since, self.clock = 0, 0, None, None
        self.storage_at, self.storage_off = time.monotonic(), False
        self.saw_disk = False

    def _clean(self):
        self.fails, self.first_fail, self.why, self.slow = 0, None, "", False

    # ---- start a ulozeni ----
    def start(self):
        try:
            with open(FILE, encoding="utf-8") as f:
                self.s.update(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            print("Could not load guard.json, the outage history starts again:", e)
        self.on = True
        last = self.s["events"][-1] if self.s["events"] else None
        if last and not last["end"]:            # Studio se behem vypadku restartovalo
            self.event, self.state = last, "down"
            self.app.HEALTH.hold(True)
        threading.Thread(target=self._loop, daemon=True).start()

    def save(self):
        del self.s["events"][:-MOST]
        try:
            safe_file.write(FILE, json.dumps(self.s, ensure_ascii=False))
        except OSError as e:
            print("Watchdog:", e)

    # ---- dotazy Studia ----
    def mine(self):
        return threading.current_thread() is self.me

    def holds(self):
        return self.on and self.state in ("down", "check")

    def gate(self):
        """Smi se ted zarizeni nekdo na neco zeptat? Behem podezreni pocka, pri vypadku vyhodi DevicePaused."""
        if not self.on or self.mine():
            return
        with self.cond:
            self.cond.wait_for(lambda: self.state != "suspect", 60)
            if self.state != "ok":
                raise DevicePaused(TEXT["storage" if self.event and self.event["kind"] == "storage" else "silent"])

    def wait(self, stop):
        """Pro dlouhou praci, ktera uz bezi: pocka, az vypadek skonci a zarizeni bude chvili v poradku. False = nic se nedeje."""
        if not self.holds():
            return False
        while self.holds() or not self.app.ai_search.settled():
            if stop():
                raise InterruptedError
            time.sleep(1)
        return True

    def begin(self, what, method, size):
        call = {"at": time.time(), "mono": time.monotonic(), "what": what, "method": method, "sent": size, "mine": self.mine()}
        with self.cond:
            self.open[id(call)] = call
        return call

    def end(self, call, status, size=0):
        with self.cond:
            self.open.pop(id(call), None)
            self.calls.append((call["at"], call["what"], status, call["sent"] + size))

    def note(self, ok, why="", sure=False):
        """Vysledek dotazu: dopadl odpovedi, nebo tichem. sure = odpoved zacala a nedosla, zarizeni se hned overi."""
        if not self.on or self.mine():
            return
        with self.cond:
            if self.state != "ok":
                return
            if ok:
                self.last_ok = time.time()
                return self._clean()
            self.fails, self.why = self.fails + 1, str(why)[:200] or self.why
            self.first_fail = self.first_fail or time.time()
            if sure or self.fails >= FAILS:
                self.slow, self.state = self.fails < FAILS, "suspect"
                self.wake.set()

    def heard(self, text):
        """Odpoved zarizeni; kdyz rika, ze nema disk, je to vypadek hned."""
        if self.on and NO_DISK.search(text or ""):
            with self.cond:
                if self.state in ("ok", "suspect"):
                    self._trip("storage", "storage", text.strip()[:200])
                elif self.event and self.mine():
                    self.event["kind"] = "storage"
            return True
        return False

    def told(self):
        """Telefon poslal fotku primo do Monumentu a ten mu odpovedel, ze nema disk. Studio by o tom samo nevedelo."""
        if not self.on:
            return
        with self.cond:
            if self.state in ("ok", "suspect"):
                self._trip("storage", "storage", "A phone was refused: no volume available")
            elif self.state == "check":
                self._down("storage")
            else:
                self.event["kind"] = "storage"

    def http_error(self, e):
        """Precte telo chyby a vrati stejnou chybu, ze ktere si ho volajici precte znovu."""
        raw = e.read()
        e.close()
        self.heard(text_of(raw, e.headers))
        return urllib.error.HTTPError(e.url, e.code, e.msg, e.headers, io.BytesIO(raw))

    # ---- zkousky ----
    def light(self):
        """Jeden lehky dotaz po krocich: (kam az dosel, o kolik sekund jdou hodiny zarizeni jinak). "ok" = odpovedelo."""
        u, stage, sock = urllib.parse.urlsplit(self.app.dev_url("v2/device/version")), "network", None
        try:
            sock = socket.create_connection((u.hostname, u.port), CONNECT)
            sock.settimeout(ANSWER)
            if u.scheme == "https":
                stage = "tls"
                sock = self.app.SSL_CTX.wrap_socket(sock, server_hostname=u.hostname)
            stage = "http"
            until = time.monotonic() + ANSWER
            sock.sendall("GET {} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\nX-Monument-Client-Type: android\r\n\r\n".format(
                u.path, u.netloc).encode("ascii"))
            raw = b""
            while b"\r\n\r\n" not in raw and len(raw) < 16384 and time.monotonic() < until:
                part = sock.recv(4096)
                if not part:
                    break
                raw += part
            head = raw.partition(b"\r\n\r\n")[0].decode("latin-1")
            m = re.match(r"HTTP/1\.\d (\d+)", head)
            if not m:
                return "http", None
            date, off = re.search(r"(?im)^date: *(.+?)\r?$", head), None
            if date:
                try:
                    off = round(parsedate_to_datetime(date[1]).replace(tzinfo=timezone.utc).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError):
                    pass
            return ("error" if int(m[1]) >= 500 else "ok"), off
        except ConnectionRefusedError:
            return "refused", None
        except (OSError, ssl.SSLError, ValueError):
            return stage, None
        finally:
            if sock:
                sock.close()

    def sample(self):
        app = self.app
        with app.LOCK:
            rows = app.CAT.tables["content"] if app.CAT and not app.NEEDS_FULL else {}
            ids = random.sample(list(rows), min(len(rows), 50))
            return [i for i in ids if rows[i].get("type") == 1 and not rows[i].get("deleted_at")][:SAMPLE]

    def disk(self):
        """Jde cist z disku? Precte prvni bajt nahodnych originalu. True, False, "silent", nebo None, kdyz to nejde zjistit."""
        bad = 0
        ids = [] if self.storage_off else self.sample()
        for cid in ids:
            try:
                with self.app.dev_open(self.app.image_path(cid, "orig"), extra_headers={"Range": "bytes=0-0"}, timeout=15) as r:
                    if r.read(1):
                        return True
                bad += 1
            except urllib.error.HTTPError as e:
                with e:
                    if self.heard(text_of(e.read(), e.headers)):
                        return False
                if e.code in (401, 403):
                    return None
                if e.code in (502, 503, 504):
                    return "silent"
                bad += 1
            except Exception:
                return "silent"
        return False if bad == SAMPLE else None

    # ---- co se delo ----
    def working(self):
        """Ktere fronty ted se zarizenim neco delaji."""
        import night
        app, n = self.app, night.NIGHT
        turner, fixer = (n.turner(), n.fixer()) if n else (None, None)
        copier, compress, backup = app.copy_to_me.COPIER, app.COMPRESS, app.BACKUP
        phases = [x["phase"] for x in list(compress.now.values())] if compress else []
        return [k for k, on in (
            ("sync", app.SYNC.get("running")), ("index", app.ai_search.running()), ("backup", backup and backup.busy.locked()),
            ("compress", any(p not in night.OFFLINE for p in phases)), ("turn", turner and turner.now is not None),
            ("fix", fixer and fixer.now), ("copy", copier and copier.now),
            ("export", any(not j["finished"] for j in list(app.EXPORT_JOBS.values())))) if on]

    def watch(self):
        now = time.time()
        for k in self.working():
            self.did[k] = now

    def before(self, start):
        """Poslednich BEFORE sekund pred vypadkem: pocty dotazu, co pracovalo a co zustalo bez odpovedi."""
        with self.cond:
            calls, waiting = list(self.calls), [c for c in self.open.values() if not c["mine"]]
        kinds = {}
        for at, what, status, size in calls:
            if start - BEFORE <= at:
                k = kinds.setdefault(what, [0, 0, 0])
                k[0] += 1
                k[1] += status in (0, 502, 503, 504)
                k[2] += size
        now = time.time()
        return {"works": sorted(k for k, at in self.did.items() if at >= start - BEFORE), "uptime": round(start - self.started),
                "calls": [[k] + v for k, v in sorted(kinds.items(), key=lambda x: (-x[1][2], -x[1][0]))[:12]],
                "open": [[c["what"], round(now - c["at"])] for c in waiting][:12]}

    def arrived(self, events):
        """Kolik souboru pribylo v Monumentu tesne pred kazdym vypadkem, odkudkoli (i z mobilu). Katalog ho zna az zpetne."""
        out = {e["start"]: [0, 0] for e in events}
        with self.app.LOCK:
            rows = list(self.app.CAT.tables["content"].values()) if self.app.CAT else []
        first = min(out, default=0) - BEFORE
        for r in rows:
            at = r.get("stored_at") or 0
            if at >= first:
                for start, n in out.items():
                    if start - BEFORE <= at <= start + 60:
                        n[0] += 1
                        n[1] += r.get("filesize") or 0
        return out

    # ---- prechody (se zamkem) ----
    def _trip(self, kind, stage, why):
        start = self.first_fail or time.time()
        try:
            self.watch()
            before = self.before(start)
        except Exception as e:          # zaznam nesmi zabranit pozastaveni
            print("Watchdog:", repr(e))
            before = {"works": [], "uptime": 0, "calls": [], "open": []}
        self.event = {"start": round(start), "last_ok": self.last_ok and round(self.last_ok), "end": None, "kind": kind, "why": why,
                      "stages": [[round(time.time()), stage]], "clock": None, "relapses": 0, "forced": False, "before": before}
        self.s["events"].append(self.event)
        self.state, self.tries, self.next = "down", 0, time.monotonic() + WAITS[0]
        self.app.HEALTH.hold(True)
        self._clean()
        self.save()
        self.cond.notify_all()
        self.wake.set()
        studio_log.note("guard", "Monument paused: {} at {}, {}; before: {}".format(kind, stage, why, json.dumps(before)))
        self._tell(True)

    def _stage(self, stage):
        if self.event["stages"][-1][1] != stage:
            self.event["stages"].append([round(time.time()), stage])
            del self.event["stages"][1:-60]
            self.save()

    def _down(self, stage):
        """Zkouska neprosla."""
        with self.cond:
            if self.state == "check":
                self.event["relapses"] += 1
                self.tries = 0
                studio_log.note("guard", "Monument stopped again while being checked: {}".format(stage))
            if stage == "storage":
                self.event["kind"] = "storage"
            self.state, self.good_since = "down", None
            self.next = time.monotonic() + WAITS[min(self.tries, len(WAITS) - 1)]
            self.tries += 1
            self._stage(stage)

    def release(self, forced=False):
        with self.cond:
            if self.state not in ("down", "check"):
                return
            e = self.event
            e.update(end=round(time.time()), forced=forced)
            e["stages"].append([e["end"], "forced" if forced else "well"])
            self.s["fresh"] = not forced
            self.state, self.event, self.good_since, self.cleared = "ok", None, None, []
            self.storage_at = time.monotonic()
            self.last_ok = None if forced else time.time()
            self.app.HEALTH.hold(False)
            self.save()
            self.cond.notify_all()
            studio_log.note("guard", "Monument released after {} s{}".format(e["end"] - e["start"], ", forced" if forced else ""))
        if not forced:
            self._tell(False, e)

    def need(self):
        """Jak dlouho ma ted zarizeni bez chyby odpovidat, nez se Studio vrati k praci."""
        n = sum(bool(e["end"]) and e["end"] > time.time() - RECENT for e in self.s["events"])
        return min(GOOD * 2 ** n, GOOD_MAX)

    def reset(self):
        """Nastavena jina adresa: o novem zarizeni se nic nevi."""
        with self.cond:
            if self.holds():
                self.release(True)
            self._clean()
            self.storage_off, self.last_ok = False, None

    # ---- hlidani ----
    def _loop(self):
        self.me = threading.current_thread()
        while True:
            self.wake.wait(TICK)
            self.wake.clear()
            try:
                self.tick()
            except Exception as e:
                studio_log.note("guard", "Failed: {!r}".format(e), "tick")
                print("Watchdog:", repr(e))
                if self.state == "suspect":     # dotazy na nas cekaji
                    with self.cond:
                        self.state = "ok"
                        self._clean()
                        self.cond.notify_all()

    def tick(self):
        now, wall = time.monotonic(), time.time()
        slept, self.ticked = wall - self.ticked > SLEPT, wall
        if not (self.app.CONFIG["clid"] and self.app.CONFIG["auth"]):
            return
        if self.state == "ok":
            self.watch()
            if slept:                   # po probuzeni pocitace se teprve rozbiha sit
                with self.cond:
                    self._clean()
                    self.storage_at = now
                return
            with self.cond:
                old = [c for c in self.open.values() if c["method"] == "GET" and not c["mine"] and now - c["mono"] > STALE]
                if old and (self.asked_stale is None or now - self.asked_stale > AGAIN) and self.state == "ok" and \
                        (self.last_ok or 0) < max(c["at"] for c in old):
                    self.asked_stale, self.slow, self.state = now, True, "suspect"
                    self.first_fail = self.first_fail or min(c["at"] for c in old)
                    self.why = self.why or "{}: no answer for {:.0f} s".format(old[0]["what"], now - old[0]["mono"])
        if self.state == "suspect":
            return self.verify(now)
        if self.state == "ok":
            if now - self.storage_at >= STORAGE:
                self.storage_at, disk = now, self.disk()
                with self.cond:
                    if disk is False and self.state == "ok":
                        self._trip("storage", "storage", "Originals cannot be read")
                if disk == "silent" and self.state == "ok":
                    self.verify(now)
            return
        if now >= self.next:
            self.probe()

    def verify(self, now):
        """Podezreni: je to vypadek, nebo jen pomaly dotaz?"""
        stage, off = self.light()
        disk = self.disk() if stage == "ok" else None
        if disk == "silent":
            stage = "read"
        elif disk is False:
            stage = "storage"
        with self.cond:
            if self.state not in ("ok", "suspect"):
                return
            self.cleared = [t for t in self.cleared if now - t < CLEARED]
            if stage == "ok" and not self.slow and len(self.cleared) >= 2:
                stage = "answers"
            if stage == "ok":
                if not self.slow:
                    self.cleared.append(now)
                studio_log.note("guard", "Monument answers the watchdog, going on ({})".format(self.why), "cleared")
                self.state, self.last_ok = "ok", time.time()
                self._clean()
                self.cond.notify_all()
                return
            kind = "storage" if stage == "storage" else "network" if stage == "network" else "silent"
            self._trip(kind, stage, self.why)
            self.event["clock"] = off

    def probe(self):
        stage, off = self.light()
        if stage != "ok":
            return self._down(stage)
        now, first = time.monotonic(), self.good_since is None
        moved = off is not None and self.clock is not None and abs(off - self.clock) > 120
        if off is not None:
            self.clock = off
        need = self.need()
        done = not first and not moved and now - self.good_since >= need
        if first or done or not self.saw_disk:
            disk = self.disk()
            if disk in (False, "silent"):
                return self._down("storage" if disk is False else "read")
            self.saw_disk = disk is True or self.storage_off
        with self.cond:
            if self.state not in ("down", "check"):     # mezitim to clovek pustil
                return
            if off is not None and (self.event["clock"] is None or abs(off) > abs(self.event["clock"])):
                self.event["clock"] = off
            if done:
                return self.release()
            if first or moved:          # po skoku hodin se zarizeni zaseklo uz dvakrat, pocita se znovu
                self.good_since = now
            self.state, self.next = "check", now + CHECK
            self._stage("ok")

    # ---- upozorneni ----
    def _tell(self, down, e=None):
        if not self.s["notify"]:
            return
        kind = (e or self.event)["kind"]
        if not down:
            kind = "well"
        threading.Thread(target=notify, args=(kind,), daemon=True).start()

    # ---- stranka a telefon ----
    def brief(self):
        """Do prubezneho dotazu stranky. None = vse v poradku a neni co hlasit."""
        with self.cond:
            if self.holds():
                e, now = self.event, time.monotonic()
                return {"state": self.state, "kind": e["kind"], "stage": e["stages"][-1][1], "since": e["start"], "relapses": e["relapses"],
                        "next": max(0, round(self.next - now)), "good": round(now - self.good_since) if self.good_since is not None else 0,
                        "need": self.need(), "works": e["before"]["works"]}
            if self.s["fresh"] and self.s["events"]:
                e = self.s["events"][-1]
                return {"state": "ok", "kind": e["kind"], "since": e["start"], "end": e["end"]}

    def phone(self):
        """Pro mobilni aplikaci: jen jestli je Monument v poradku."""
        b = self.brief()
        return {"state": b["state"], "kind": b["kind"], "since": b["since"]} if b and b["state"] != "ok" else {"state": "ok"}

    def status(self):
        with self.cond:
            events = json.loads(json.dumps(self.s["events"][::-1]))
            out = {"now": self.brief(), "notify": self.s["notify"], "windows": os.name == "nt"}
        came = self.arrived(events)
        return dict(out, events=[dict(e, arrived=came[e["start"]]) for e in events])


# Text upozorneni ve Windows: cesky v ceskych Windows, jinak anglicky.
SAY = {"cs": {"silent": ("Monument neodpovídá", "Studio všechno pozastavilo a občas zkusí, jestli už odpovídá."),
              "network": ("Monument není v síti", "Studio všechno pozastavilo a občas zkusí, jestli už odpovídá."),
              "storage": ("Monument nevidí svůj disk", "Studio všechno pozastavilo. Nic do něj teď nenahrávej, ani z mobilu."),
              "well": ("Monument zase odpovídá", "Studio s ním začne znovu pracovat.")},
       "en": {"silent": ("The Monument does not answer", "Studio has paused everything and checks now and then."),
              "network": ("The Monument is not on the network", "Studio has paused everything and checks now and then."),
              "storage": ("The Monument cannot see its disk", "Studio has paused everything. Do not upload to it now, not even from the phone."),
              "well": ("The Monument answers again", "Studio will start working with it again.")}}
# Texty jdou pres promenne prostredi, do prikazu se nic nevklada.
BALLOON = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$n=New-Object System.Windows.Forms.NotifyIcon;"
           "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
           "$n.ShowBalloonTip(20000,$env:GUARD_TITLE,$env:GUARD_TEXT,'None');Start-Sleep 20;$n.Dispose()")


def notify(kind):
    if os.name != "nt":
        return
    try:
        import ctypes
        czech = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 5
        title, text = SAY["cs" if czech else "en"][kind]
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", BALLOON], creationflags=subprocess.CREATE_NO_WINDOW,
                       env=dict(os.environ, GUARD_TITLE=title, GUARD_TEXT=text), timeout=60)
    except Exception as e:
        print("Notification:", e)


# ======================= HTTP =======================
def get(app, path):
    if path == "/guard.js":
        from watchdog_page import JS
        return "text/javascript; charset=utf-8", JS
    if path == "/api/guard":
        return "application/json", app.WATCH.status()
    return None


def post(app, path, p):
    if path != "/api/guard":
        return None
    w, do = app.WATCH, p.get("do")
    if do == "check":
        w.next = 0
        w.wake.set()
    elif do == "force":             # clovek vi lip, ze je zarizeni v poradku; do restartu Studia se uz disk nezkousi
        w.storage_off = True
        w.release(True)
    elif do == "seen":
        with w.cond:
            w.s["fresh"] = False
            w.save()
    elif do == "notify" and type(p.get("on")) is bool:
        with w.cond:
            w.s["notify"] = p["on"]
            w.save()
    elif do == "test":
        threading.Thread(target=notify, args=("well",), daemon=True).start()
    else:
        raise ValueError("Neznámá akce")
    return w.status()
