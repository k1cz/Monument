# -*- coding: utf-8 -*-
"""
Vstup pro telefon: Android appka (android-app/) se pres nej pta Studia na to, co sama neumi, na hledani podle obsahu, na opravu fotky, na
nalezeni popredi (nove pozadi si slozi sama), na sestrihy a na zmenseni videi, a ma s nim spolecne nazvy a hlavni fotky vyletu a znacky
lidi na fotkach. Zmenit muze jen ty, ulozit do Monumentu novou opravenou kopii, nechat v pocitaci slozit novy sestrih a stahnout hotove
sestrihy i svou novou verzi (app_apk.py). Zmensene video vymeni za original jen po jednom a na vyslovny pokyn. Velke video, ktere Monument
z telefonu nevezme, od nej prevezme a ulozi (phone_videos.py).

Stranku Studia tenhle vstup neposkytuje (tu mimo pocitac pousti jen web_access.py). Je to oddeleny server v mistni siti; vychozi stav je vypnuto a
zapina ho clovek v Nastaveni. Umi jen adresy z POSTS, nic jineho ze Studia se pres nej ven nedostane.

  spojeni   jen TLS; certifikat si Studio vytvori samo a telefon si jeho klic zapamatuje z QR kodu
  sparovani QR kod nese jednorazove heslo na dve minuty; telefon za nej dostane vlastni klic
  klice     na disku je jen jejich otisk, kazdy telefon jde odpojit zvlast
  rozsah    telefon muze mit jen upravy vlastnich fotek (treba detsky): z knihovny Monumentu pak nedostane nic, ani otisk zarizeni
"""
import hashlib, hmac, ipaddress, json, os, secrets, socket, ssl, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ai_search
import app_apk
import approve
import backup_check
import best_year
import photo_rule
import smart_albums
import date_finder
import ffmpeg_tool
import find_people
import highlights
import motion_store
import people_ages
import people_births
import people_hidden
import people_marks
import people_match
import photo_dates
import photo_edit
import photo_kinds
import phone_videos
import photo_repair
import photo_turns
import qr_code
import qwen_edit
import stamps
import tls_cert
import updates
import video_compress
import work

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(APP_DIR, "phones.json")             # git oba soubory ignoruje
CERT = os.path.join(APP_DIR, "phone_link.pem")
PORT = 8788
CODE_LIFE = 120         # jak dlouho plati kod (s)
MOST_PHONES = 20
MOST_AT_ONCE = 16       # spojeni najednou
MOST_FROM_ONE = 4       # a z jedne adresy, aby jeden pocitac v siti nezabral vsechna
ASK_LIFE = 15           # za jak dlouho musi byt dotaz cely precteny (s), i kdyz chodi po bajtech
MOST_BODY = 4096
MOST_TRIPS = 1 << 18     # telefon posila vsechny sve volby u vyletu najednou
MOST_FILM = 1 << 18      # vsechny polozky, ze kterych se sestrih vybira
MOST_MARKS = 1 << 20     # telo dotazu se znackami lidi
MOST_EDIT = 1 << 20     # tahy stetcem pres celou fotku
MOST_SMALL = 200        # originalu v jednom dotazu, jestli jsou v Monumentu zmensene
MOST_VIDEOS = 100       # ke zmenseni jednim pokynem
MOST_PIECE = 4 << 20    # kousek videa pro prehravac
MOST_HITS = 1000
FILM_SECONDS = 20, 600
HOME = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8")]


class LinkError(ValueError):
    status = 400


class NotAllowed(LinkError):
    status = 403


class OtherDevice(LinkError):
    status = 409


class OtherVersion(LinkError):
    status = 409


def _hash(key):
    return hashlib.sha256(key.encode("ascii", "replace")).hexdigest()


class Link:
    BROKEN = "Soubor phones.json je poškozený, připojení telefonu je vypnuté"
    FAILED = "Připojení telefonu se nepodařilo zapnout: {}"
    CLOSED = "Nejdřív připojení telefonu zapni"
    FULL = "Telefonů už je připojených moc, nějaký nejdřív odpoj"
    NAME, LIFE = "Telefon", CODE_LIFE

    def __init__(self, app, port=PORT, bind="", file=None):
        self.app, self.port, self.bind, self.file = app, port, bind, file or FILE
        self.lock, self.server, self.error, self.code = threading.RLock(), None, None, None
        self.edits = False      # kod na obrazovce je pro telefon, ktery smi jen upravovat fotky
        self.broken, data = False, {}
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError
        except FileNotFoundError:
            pass
        except ValueError:          # nikoho nepoustet a soubor neprepsat
            data = {}
            self.broken, self.error = True, self.BROKEN
        self.on, self.phones = bool(data.get("on")), data.get("phones") or []

    def _save(self):
        self.app.write_atomic(self.file, json.dumps({"on": self.on, "phones": self.phones}))

    def _server(self, address, context):
        return Server(address, Handler, self, context)

    # ------- zapnuti -------
    def start(self, tries=1):
        """Rozbehne server, kdyz je zapnuty. Chyba neshodi Studio, ukaze se v Nastaveni. Po restartu muze port chvili drzet jeste predchozi
        proces, proto tries."""
        for left in reversed(range(tries)):
            self._start()
            if not self.error or self.broken or not left:
                return
            time.sleep(0.5)

    def _start(self):
        with self.lock:
            if not self.on or self.server or self.broken:
                return
            try:
                tls_cert.ensure(CERT)
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                context.options |= ssl.OP_NO_RENEGOTIATION
                context.load_cert_chain(CERT)
                self.server = self._server((self.bind, self.port), context)
                self.port = self.server.server_address[1]
                self.error = None
            except OSError as e:    # i ssl.SSLError
                self.error = self.FAILED.format(e)
                return
            threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        with self.lock:
            server, self.server, self.code = self.server, None, None
        if server:
            server.shutdown()
            server.server_close()

    def switch(self, on):
        if self.broken:
            raise LinkError(self.error)
        with self.lock:
            self.on = bool(on)
            self._save()
        if on:
            self.start()
            if self.error:
                with self.lock:
                    self.on = False
                    self._save()
                raise LinkError(self.error)
        else:
            self.stop()

    def status(self):
        with self.lock:
            return {"on": self.on and self.server is not None, "error": self.error,
                    "phones": [{k: p.get(k) for k in ("id", "name", "added", "seen", "edits")} for p in self.phones]}

    # ------- parovani -------
    def _hosts(self):
        return self.app.local_ips()

    def _new_secret(self):
        """Jednorazove heslo a adresy pocitace. Drzi se jen v pameti a dalsi zrusi to predchozi."""
        if not self.server:
            raise LinkError(self.CLOSED)
        hosts = self._hosts()
        if not hosts:
            raise LinkError("Tento počítač není v žádné místní síti")
        if len(self.phones) >= MOST_PHONES:
            raise LinkError(self.FULL)
        secret = secrets.token_urlsafe(24)
        self.code = (secret, time.monotonic() + self.LIFE)
        return secret, hosts

    def new_code(self, edits=False):
        """QR kod pro appku. Heslo v nem plati jednou a dve minuty. S edits bude telefon smet jen upravovat vlastni fotky."""
        with self.lock:
            secret, hosts = self._new_secret()
            self.edits = bool(edits)
            text = "homephotos-studio:" + json.dumps({"hosts": hosts[:4], "port": self.port, "key": tls_cert.fingerprint(CERT),
                                                      "code": secret}, separators=(",", ":"))
        return ["".join(map(str, row)) for row in qr_code.matrix(text.encode("utf-8"))]

    def pair(self, code, name):
        with self.lock:
            secret, until = self.code or ("", 0)
            if not secret or time.monotonic() > until or not hmac.compare_digest(str(code).encode("utf-8", "replace"), secret.encode()):
                return None
            self.code = None
            key = secrets.token_urlsafe(32)
            clean = " ".join("".join(c for c in str(name) if c.isprintable()).split())[:40]
            self.phones.append({"id": secrets.token_hex(4), "name": clean or self.NAME, "hash": _hash(key), "added": int(time.time()), "seen": None,
                                **({"edits": True} if self.edits else {})})
            self._save()
        return key

    def drop(self, pid):
        with self.lock:
            self.phones = [p for p in self.phones if p["id"] != pid]
            self._save()

    def limit(self, pid, edits):
        """Prepne telefon mezi plnym pristupem a jen upravami."""
        with self.lock:
            for p in self.phones:
                if p["id"] == pid:
                    p["edits"] = bool(edits)
            self._save()

    def only_edits(self, key):
        """Smi telefon s timhle klicem jen upravovat vlastni fotky? Neznamy taky vic nesmi."""
        want = _hash(key)
        with self.lock:
            return next((bool(p.get("edits")) for p in self.phones if hmac.compare_digest(p["hash"], want)), True)

    def knows(self, key):
        """Id telefonu s timhle klicem, nebo None."""
        want = _hash(key)
        with self.lock:
            phone = next((p for p in self.phones if hmac.compare_digest(p["hash"], want)), None)
            if not phone:
                return None
            now = int(time.time())
            if now - (phone["seen"] or 0) > 3600:       # na disk staci jednou za hodinu
                phone["seen"] = now
                self._save()
            return phone["id"]

    def serial(self):
        """Otisk serioveho cisla: appka podle nej pozna, ze Studio patri ke stejnemu Monumentu."""
        s = str(self.app.CONFIG.get("serial") or "").strip()
        return hashlib.sha256(s.encode("utf-8")).hexdigest() if s else ""


# ------- co telefon smi -------
def _status(link, p):
    st = ai_search.status()
    # podle qwen telefon pozna, ze si pro upravy textem smi vybrat i druhy model; je to pocet GB, ktere se k nemu jeste stahnou
    return {"version": 1, "device": link.serial(), "monument": link.app.WATCH.phone(), "search": {"describe": st["installed"], "done": st["done"]}, "qwen": qwen_edit.size()}


def _monument(link, p):
    """Telefon hlasi, ze Monument odmitl jeho fotku, protoze nevidi disk."""
    _same_device(link, p)
    if p.get("refused") is not True:
        raise LinkError("Neznámá zpráva")
    link.app.WATCH.told()
    return {"monument": link.app.WATCH.phone()}


def _find(link, p):
    text, years = ai_search.split_years(_query(p))
    found = ai_search.find_text(text)       # telefonu staci cisla fotek, precteny text zustava v pocitaci
    return {"text": [{"id": i["id"]} for i in found["text"]], "speech": [{"id": i["id"], "t": i["t"]} for i in found["speech"]], "years": years}


def _look(link, p):
    hits = ai_search.find_look(_query(p), str(p.get("lang") or "")[:5])
    return {"hits": [h for h in hits if h[1] >= ai_search.LOOK_FLOOR][:MOST_HITS]}


ASK_PART = ("kind", "at", "word", "ids", "alts", "not", "guess", "from", "to", "of", "n", "months", "days", "name", "value", "people", "unborn")


def _ask(link, p):
    """Hledani vetou (viz find_people.py): do "find" vrati hned, jak Studio dotaz pochopilo a co odpovida, do "look" pozdeji podobu obrazu.

    Cisla znaku v "at" a "word" jsou kodove body Unicode v dotazu "q" z odpovedi. Prazdne "parts" = hledat postaru pres /link/find."""
    _same_device(link, p)
    q, do, app = _query(p), p.get("do"), link.app
    if not app.CAT or app.NEEDS_FULL:
        return {"failed": "empty"}
    if do == "look":
        return find_people.look(app, q, str(p.get("lang") or "")[:5])
    if do != "find":
        raise LinkError("Neznámá akce")
    v = find_people.find(app, q)
    out = {k: v[k] for k in ("q", "content", "hints", "ids", "named", "rule") if k in v}
    out["parts"] = [{k: x[k] for k in ASK_PART if k in x} for x in v["parts"]]
    if "text" in v:         # precteny text zustava v pocitaci
        out.update(text=[{"id": r["id"]} for r in v["text"]], speech=[{"id": r["id"], "t": r["t"]} for r in v["speech"]])
    return out


def _nicks(link, p):
    """Prezdivky lidi (radky [osoba, [prezdivky], cas]): vezme ty z telefonu a vrati vsechny, novejsi plati."""
    mine, rows = _same_device(link, p), p.get("nicks")
    if not isinstance(rows, list):
        raise LinkError("Chybí seznam")
    try:
        return {"device": mine, "nicks": find_people.share(link.app, rows)}
    except find_people.FindError as e:
        raise LinkError(str(e)) from e


def _same_device(link, p):
    """Cisla fotek z jineho Monumentu by tu znamenala jine fotky."""
    mine = link.serial()
    if mine and p.get("device") != mine:
        raise OtherDevice("Jiné zařízení")
    return mine


def _trips(link, p):
    """Nazvy a fotky vyletu: vezme ty z telefonu a vrati vsechny."""
    mine, rows = _same_device(link, p), p.get("trips")
    if not isinstance(rows, list):
        raise LinkError("Chybí seznam")
    return {"device": mine, "trips": link.app.share_trips(rows)}


def _marks(link, p):
    """Znacky "na fotce je i": vezme ty z telefonu a vrati vsechny, novejsi plati."""
    mine, rows = _same_device(link, p), p.get("marks")
    if not isinstance(rows, list):
        raise LinkError("Chybí seznam")
    return {"device": mine, "marks": people_marks.share(link.app, rows)}


def _hidden(link, p):
    """Odmitnuti "tuhle skupinu neznam": zapise zmeny z telefonu [oblicej, plati (0/1)] a vrati vsechno, co se nema nabizet."""
    mine, rows = _same_device(link, p), p.get("faces")
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 2 and all(type(v) is int for v in r) and r[0] > 0 for r in rows):
        raise LinkError("Chybí seznam")
    for on in (1, 0):
        faces = [f for f, v in rows if v == on]
        if faces:
            try:
                people_hidden.put(link.app, faces, people_hidden.NOBODY, bool(on))
            except people_hidden.HiddenError as e:
                raise LinkError(str(e)) from e
    return {"device": mine, "faces": [list(pair) for pair in people_hidden.shown(link.app)]}


# Proc oprava nejde, tak, aby to appka umela rict vlastnimi slovy; na ostatni staci "failed".
REPAIR_TROUBLE = {
    "Lokální AI není nainstalovaná": "no_ai",
    "Ještě se opravuje jiná fotka": "busy",
    "Tahle oprava už tu není, spusť ji znovu": "gone",
    "Výsledek by byl moc velký, zvol menší zvětšení": "large",
    "Tenhle formát fotky neumím opravit": "format",
    "Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.": "memory",
    "Kopie se už ukládá": "saving",
    "Zařízení kopii nepřijalo": "refused",
}


def _trouble(text):
    return REPAIR_TROUBLE.get(text, "failed")


def _repair(link, p):
    """Totez co okno Oprava fotky ve Studiu. Do slozky v pocitaci telefon ukladat nesmi."""
    do, app = p.get("do"), link.app
    try:
        if do in ("info", "start"):
            _same_device(link, p)
            if type(p.get("id")) is not int:
                raise LinkError("Chybí fotka")
            if do == "info":
                return {k: v for k, v in photo_repair.info(app, p["id"]).items() if k != "installer"}
            return photo_repair.start(app, {k: p.get(k) for k in ("id", "mode", "scale", "revive", "lighten")})
        job = str(p.get("job") or "")
        if do == "status":
            st = json.loads(json.dumps(photo_repair.get(app, "/api/repair_status", {"job": job})[1]))
            return dict(st, error=_trouble(st["error"]) if st["error"] else None)
        if do == "stop":
            return photo_repair.cancel(job)
        if do == "picture":
            return photo_repair.get(app, "/api/repair_image", {"job": job, "kind": p.get("kind")})[1]
        if do == "save":
            strength = p.get("strength")
            if type(strength) is not int or not 0 <= strength <= 100:
                raise LinkError("Neplatná síla opravy")
            return {"new": bool(photo_repair.save(app, {"job": job, "to": "monument", "strength": strength, "lang": p.get("lang")})["new"])}
    except photo_repair.RepairError as e:
        return {"failed": _trouble(str(e))}
    raise LinkError("Neznámá akce")


# Totez pro upravy fotky.
CUTOUT_TROUBLE = {
    "Tahle úprava už tu není, otevři fotku znovu": "gone",
    "Tenhle formát fotky neumím upravit": "format",
    "Surová data (DNG) Studio upravit neumí": "format",
}


def _cutout(link, p):
    """Kde je na fotce popredi. Maska je PNG (bila = popredi) a sedi na fotku tak, jak ji ukazuje Monument; pozadi si appka vymeni sama."""
    do, app = p.get("do"), link.app
    try:
        if do == "start":
            _same_device(link, p)
            if type(p.get("id")) is not int:
                raise LinkError("Chybí fotka")
            if not photo_edit.ai_ready():
                return {"failed": "no_ai"}
            return {"job": photo_edit.start(app, {"id": p["id"]}, phone=True, people=True)["job"]}
        job = photo_edit.find(str(p.get("job") or ""), phone=True)
        if do == "stop":
            return photo_edit.close(job["id"])
        if do == "status":
            now = job["load"] if job["load"]["phase"] != "done" else job["cut"] or {"phase": "wait"}
            return {"phase": now["phase"], "part": now.get("part", 0), "error": CUTOUT_TROUBLE.get(now["error"], "failed") if now.get("error") else None}
        if do == "mask":
            return photo_edit.picture(job, "mask")[1]
    except photo_edit.EditError as e:
        return {"failed": CUTOUT_TROUBLE.get(str(e), "failed")}
    raise LinkError("Neznámá akce")


EDIT_TROUBLE = dict(CUTOUT_TROUBLE, **{
    "Lokální AI není nainstalovaná": "no_ai",
    "Fotky HEIC umí Studio upravit, až když je nainstalovaná místní AI": "no_ai",
    "Fotka je moc velká": "large",
    "Počkej, až doběhne předchozí výpočet": "busy",
    "Nejdřív začmárej, co má zmizet": "empty",
    "Nejdřív něco namaluj": "empty",
    "Napiš, co jsi namaloval. Na fotce je nejspíš dítě a bez popisu to neudělám.": "describe",
    "Lidé v místě malby jsou málo oblečení, tady to proměnit neumím.": "bare",
    "Začmárané je skoro všechno, není podle čeho domalovat zbytek": "much",
    "Nejdřív napiš, co se má na fotce změnit": "empty",
    "Zadání je moc dlouhé, zkus ho zkrátit": "long",
    "Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří": "naked",
    "Tohle neudělám: na fotce je nejspíš dítě a oblečení dětí tenhle nástroj nemění": "child",
    "Lidé na fotce jsou málo oblečení, překreslit je neumím. Zapni Nechat lidi a popředí, jak jsou.": "bare",
    "Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.": "memory",
    "Model se nepodařilo stáhnout z internetu": "download",
    "Model se nepodařilo stáhnout z internetu. Zkus to znovu, naváže se tam, kde to skončilo.": "download",
})
EDIT_STEPS = "load", "cut", "erase", "stamps", "redraw", "color", "paint"


def _edit(link, p):
    """Upravy, ktere pocita AI: popredi, guma, zmena textem, barvy a malba. Telefon dostane jen masku nebo zaplaty a fotku si slozi a ulozi sam."""
    do, app = p.get("do"), link.app
    try:
        if do == "open":        # fotka z Monumentu, nebo jen z telefonu, ten ji pak posle pres /link/edit_part
            mine = "id" not in p
            if not mine:
                _same_device(link, p)
            if type(p.get("size" if mine else "id")) is not int or mine and not isinstance(p.get("name"), str):
                raise LinkError("Chybí fotka")
            if not photo_edit.ai_ready():
                return {"failed": "no_ai"}
            return photo_edit.receive(app, p["name"], p["size"]) if mine else {"job": photo_edit.start(app, {"id": p["id"]}, phone=True)["job"]}
        job = photo_edit.find(str(p.get("job") or ""), phone=True)
        if do == "close":
            return photo_edit.close(job["id"])
        if do == "stop":
            return photo_edit.stop(job)
        if do == "cut":
            return photo_edit.cut(job, p.get("after"))
        if do == "erase":
            return photo_edit.erase(job, p.get("strokes"), p.get("after"))
        if do == "stamps":
            return photo_edit.stamps(app, job, p.get("after"))
        if do == "redraw":
            return photo_edit.redraw(job, p.get("text"), p.get("keep"), p.get("after"), p.get("model"))
        if do == "color":
            return photo_edit.color(job, p.get("after"))
        if do == "paint":
            return photo_edit.paint(job, p.get("strokes"), p.get("text"), p.get("after"))
        if do == "status" and p.get("step") in EDIT_STEPS:
            now = dict(job[p["step"]] or {"phase": "stopped"})
            if now.get("error"):
                now["error"] = EDIT_TROUBLE.get(now["error"], "failed")
            return now
        if do in ("mask", "patch"):
            return photo_edit.picture(job, do, p.get("n"))[1]
    except photo_edit.EditError as e:
        return {"failed": EDIT_TROUBLE.get(str(e), "failed")}
    raise LinkError("Neznámá akce")


def _edit_part(link, job, start, raw):
    try:
        return photo_edit.part(photo_edit.find(job, phone=True), start, raw)
    except photo_edit.EditError as e:
        return {"failed": EDIT_TROUBLE.get(str(e), "failed")}


# Totez pro sestrihy.
FILM_TROUBLE = {
    "Chybí program ffmpeg": "no_ffmpeg",
    "Katalog ještě není stažený": "catalog",
    "Na sestřih je tu málo fotek": "few",
    "Ještě se skládá předchozí sestřih": "busy",
    "Na disku není dost místa": "space",
    "Do složky nejde zapisovat": "folder",
    "Tenhle disk tu není": "folder",
    "Zařízení přestalo odpovídat, zkus to později": "silent",
    "Ze zařízení se nepodařilo načíst dost fotek": "silent",
}


class File:
    """Odpoved, ktera se posila po castech ze souboru od pozice start."""

    def __init__(self, path, start, size, kind):
        self.path, self.start, self.size, self.kind = path, start, size, kind


def _film_key(path):
    """Cislo hotoveho filmu; cestu v pocitaci telefon nevidi a jiny soubor nez film si rict nemuze."""
    st = os.stat(path)
    return hashlib.sha256("{}|{}|{}".format(path, st.st_size, int(st.st_mtime)).encode("utf-8", "replace")).hexdigest()[:24], st.st_size


def _films(app):
    out = []
    for f in app.get_films().films():
        try:
            key, size = _film_key(f["path"])
        except OSError:         # mezitim smazany
            continue
        out.append(({"key": key, "name": f["name"], "cover": f["cover"], "seconds": round(f["seconds"]), "made": f["made"], "size": size}, f["path"]))
    return out


def _film(link, p):
    """Totez co okno Sestrih ve Studiu. Slozku telefon nevybira, uklada se tam, kde je posledni sestrih."""
    do, app = p.get("do"), link.app
    try:
        if do == "file":
            film, path = next(((f, path) for f, path in _films(app) if f["key"] == p.get("key")), (None, None))
            if not film:
                return {"failed": "gone"}
            start = p.get("from", 0)
            if type(start) is not int or not 0 <= start < film["size"]:
                raise LinkError("Neplatná pozice")
            return File(path, start, film["size"], "video/mp4")
        if do == "stop":
            job = app.get_films().job
            if job and job["id"] == p.get("job"):
                job["cancel"] = True
            return {}
        _same_device(link, p)
        if do == "state":
            films, job = app.get_films(), app.get_films().job
            ready = _films(app)
            return {"ready": bool(ffmpeg_tool.find()), "song": films.music(), "films": [f for f, _ in ready], "job": job and {
                "job": job["id"], "phase": job["phase"], "done": job["done"], "total": job["total"], "skipped": len(job["skipped"]),
                "finished": job["finished"], "cancelled": job["cancel"], "error": FILM_TROUBLE.get(job["error"], "failed") if job["error"] else None,
                "film": next((f["key"] for f, path in ready if path == job["path"]), None)}}
        if do not in ("plan", "start"):
            raise LinkError("Neznámá akce")
        what = {"lang": str(p.get("lang") or "")[:5]}
        if type(p.get("year")) is int and 1800 < p["year"] < 3000:
            what.update(year=p["year"], others=False)       # cizi fotky do roku nepatri, stejne jako ve Studiu
        else:
            what["ids"] = _numbers(p.get("ids"))
        if do == "plan":
            seconds = p.get("seconds")
            if type(seconds) is not int or not FILM_SECONDS[0] <= seconds <= FILM_SECONDS[1]:
                raise LinkError("Neplatná délka")
            plan = app.film_plan(dict(what, seconds=seconds, clips=bool(p.get("clips")), skip=_numbers(p.get("skip") or [])))
            return {k: plan[k] for k in ("picks", "of", "seconds")}
        if "year" in what:
            raise LinkError("Chybí výběr")
        made = _films(app)
        folder = os.path.dirname(made[0][1]) if made else app.film_status()["dir"]
        return app.film_start(dict(what, dir=folder, music=bool(p.get("music")), texts=bool(p.get("texts")),
                                   **{k: _line(p.get(k)) for k in ("title", "subtitle")}))
    except (highlights.FilmError, app.OpError) as e:
        return {"failed": FILM_TROUBLE.get(str(e), "failed")}


# Totez pro zmenseni videi; chyby s dalsim textem za dvojteckou se poznaji podle zacatku.
COMPRESS_TROUBLE = {
    "Zmenšit jde jen video z knihovny": "library",
    "Zmenšit jde jen vlastní videa": "own",
    "Video je upravené v mobilu, úprava by se ztratila": "edited",
    "Video už je v jiném stavu, obnov stránku": "state",
    "Převedené video už na disku není, spusť převod znovu": "gone",
    "Na počítači chybí program ffmpeg": "no_ffmpeg",
    "Grafická karta převod videa neumí, nebo potřebuje novější ovladač": "no_gpu",
    "Na disku není dost místa": "space",
    "Prokládané video ze starší kamery neumím zmenšit bez ztráty kvality": "interlaced",
    "Video je natočené v Logu, zůstává v původní podobě": "log",
    "Originál se mezitím změnil, spusť převod znovu": "changed",
    "Stejné video už leží v koši Monumentu, nejdřív ho tam obnov nebo smaž": "trash",
    "Zařízení nové video nepřijalo jako samostatný soubor": "refused",
    "Monument nové video po nahrání zahodil, originál zůstal": "refused",
    "Monument velké video po nahrání zahodil, originál zůstal. V Nastavení zapni síťovou složku, přes ni projde.": "refused",
    "Kopírování na síťový disk Monumentu se nepovedlo": "silent",
    "Monument video ze složky QuickImport nezařadil do knihovny": "refused",
    "Video už je zkomprimované": "state",
    "Zařízení nové video ani po hodině nezařadilo do knihovny": "refused",
    "Video v Monumentu se liší od převedeného, originál zůstal na místě": "differs",
    "Originál se nepodařilo stáhnout": "silent",
    "Stažený originál nemá správnou velikost": "silent",
    "Nahrané video se nepodařilo ověřit": "silent",
}
# Presnejsi duvod pro appku 0.51 a novejsi, starsi zna jen ty nahore.
COMPRESS_REASON = {
    "Původní soubor je useknutý, část videa v něm chybí": "cut",
    "Program ffmpeg na tomhle videu skončil chybou, originál zůstává": "broken",
    "Převedené video je poškozené": "broken",
    "Obraz se převodem pokazil, originál zůstává beze změny": "ruin",
    "V převedeném videu chybí snímky": "frames",
    "V převedeném videu chybí zvuk": "unlike",
    "Převedené video má jinou délku než originál": "unlike",
    "Převedené video má jiné rozlišení než originál": "unlike",
    "Převedené video ztratilo HDR": "unlike",
    "Převedené video ztratilo polohu": "unlike",
    "Monument velké video po nahrání zahodil, originál zůstal. V Nastavení zapni síťovou složku, přes ni projde.": "folder",
    "Monument video ze složky QuickImport nezařadil do knihovny": "unfiled",
}


def _compress_reason(text):
    return next((why for known, why in COMPRESS_REASON.items() if text.startswith(known)), None)


def _compress_trouble(text):
    return COMPRESS_TROUBLE.get(text) or COMPRESS_TROUBLE.get(text.split(":")[0], "failed")


def _compress(link, p):
    """Totez co stranka Komprese videi. Original jde do kose jen u videi, ktera clovek v telefonu potvrdil; appka je posila po jednom."""
    do, app = p.get("do"), link.app
    _same_device(link, p)
    c = app.get_compress()
    try:
        if do == "state":
            st = app.compress_status()
            keep = ("id", "new_id", "name", "state", "size", "new_size", "score", "losses", "lost", "pictures", "halted")
            return dict({k: st[k] for k in ("ffmpeg", "gpu", "resting", "settling", "now", "past")},
                        jobs=[dict({k: j.get(k) for k in keep}, error=_compress_trouble(j["error"]) if j.get("error") else None,
                                   reason=_compress_reason(j["error"]) if j.get("error") else None) for j in st["jobs"]])
        if do == "add":
            ids = _numbers(p.get("ids"))
            if not 0 < len(ids) <= MOST_VIDEOS:
                raise LinkError("Špatný počet videí")
            video_compress.action(c, {"action": "add", "ids": ids, "quality": p.get("quality")})
            return {}
        if do == "log":
            ids = _numbers(p.get("ids"))
            if not 0 < len(ids) <= MOST_VIDEOS:
                raise LinkError("Špatný počet videí")
            return c.log_videos(ids)
        if do in ("discard", "retry") and "ids" in p:       # vic najednou; ktere uz je v jinem stavu, se vynecha
            ids, was = _numbers(p["ids"]), p.get("state")
            if not 0 < len(ids) <= MOST_VIDEOS or not isinstance(was, str) or not was:
                raise LinkError("Špatný počet videí")
            video_compress.action(c, {"action": do, "ids": ids, "state": was})
            return {}
        cid = _numbers([p.get("id")])[0]
        if do in ("replace", "discard", "retry", "undo", "accept_loss"):
            video_compress.action(c, {"action": do, "ids": [cid]})
            return {}
        if do == "picture":
            path = c.picture(cid, _numbers([p.get("n")])[0], bool(p.get("after")))
            if not path:
                return {"failed": "gone"}
            with open(path, "rb") as f:
                return f.read()
        if do == "file":
            path, start = c.output(cid), p.get("from", 0)
            if not path:
                return {"failed": "gone"}
            size = os.path.getsize(path)
            if type(start) is not int or not 0 <= start < size:
                raise LinkError("Neplatná pozice")
            return File(path, start, min(size, start + MOST_PIECE), "video/mp4")     # prehravac si rika o kousky
    except (video_compress.CompressError, app.OpError) as e:
        return {"failed": _compress_trouble(str(e))}
    raise LinkError("Neznámá akce")


def _video(link, p):
    """Velke video z telefonu, nebo kterykoli soubor, kdyz si to tak telefon zvoli. Ulozil by se uzivateli, pod kterym bezi Studio, proto musi byt v telefonu tentyz."""
    _same_device(link, p)
    app, name = link.app, p.get("name")
    if not isinstance(name, str) or not phone_videos.size_ok(p.get("size")) or not phone_videos.sum_ok(p.get("sha1")):
        raise LinkError("Chybí video")
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
    if me is None:
        return {"failed": "catalog"}
    if p.get("user") != me:
        return {"failed": "user"}
    return phone_videos.videos(app).offer(name, p["size"], p["sha1"], me if p.get("small") is True else None,
                                          p["taken"] if type(p.get("taken")) is int and 0 < p["taken"] < 1 << 33 else 0)


def _small(link, p):
    """Ktere z originalu v telefonu jsou v Monumentu jen zmensene, hned od nahrani nebo po vymene tady ve Studiu.

    Jen dvojice, ktere zapsalo Studio, a jen dokud zmensena verze v katalogu je. Otisk je SHA-1 obsahu nebo SHA-1 z "nazev.velikost".
    """
    _same_device(link, p)
    app, files = link.app, p.get("files")
    if not isinstance(files, list) or len(files) > MOST_SMALL or \
            any(not isinstance(f, dict) or not phone_videos.sum_ok(f.get("sha1")) or not phone_videos.size_ok(f.get("size")) for f in files):
        raise LinkError("Chybí video")
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
    if me is None:
        return {"failed": "catalog"}
    if p.get("user") != me:
        return {"failed": "user"}
    found, videos, swapped = [], phone_videos.videos(app), app.get_compress().originals(app.CAT.tables["content"].get)
    for f in files:
        got = videos.small(f["sha1"], f["size"], me) or videos.swapped(swapped.get(f["sha1"]), f["size"], me)
        if got:
            found.append(dict(got, original=f["sha1"]))
    return {"found": found}


def _numbers(ids):
    if not isinstance(ids, list) or any(type(i) is not int for i in ids):
        raise LinkError("Chybí fotky")
    return ids


def _line(text):
    """Text do obrazu a do nazvu souboru: jeden radek bez ridicich znaku."""
    text = text if isinstance(text, str) else ""
    return "".join(c for c in text if c.isprintable() and not "\ud800" <= c <= "\udfff").strip()[:80]


def _app(link, p):
    """Nejnovejsi verze appky, ktera je na tomto pocitaci. Jestli je novejsi nez nainstalovana, si telefon porovna sam."""
    return {"app": app_apk.newest()[1]}


def _app_file(link, p):
    """APK od pozice from. Telefon posila otisk, aby po vymene souboru nenavazal na jinou verzi."""
    path, info = app_apk.newest()
    start = p.get("from", 0)
    if not info or p.get("sha256") != info["sha256"]:
        raise OtherVersion("Tahle verze už tu není")
    if type(start) is not int or not 0 <= start < info["size"]:
        raise LinkError("Neplatná pozice")
    return File(path, start, info["size"], "application/vnd.android.package-archive")


def _query(p):
    q = p.get("q")
    if not isinstance(q, str) or not q.strip():
        raise LinkError("Prázdný dotaz")
    return q[:200]


def _motion(link, p):
    """Ktere fotky uz Studio poznalo jako pohyblive; telefon pak nemusi kvuli znacce cist originaly."""
    _same_device(link, p)
    return {"ids": motion_store.store(link.app).overview()[0]}


def _kinds(link, p):
    """Maluvky, doklady a podobne pro Uklid v appce. WhatsApp a lidi si telefon najde sam ve svem seznamu."""
    _same_device(link, p)
    do, app = p.get("do"), link.app
    if do not in ("state", "start"):
        raise LinkError("Neznámá akce")
    if not app.CAT:
        return {"failed": "empty"}
    if do == "start" and not photo_kinds.status()["busy"] and photo_kinds.view(app)["todo"]:
        photo_kinds.start()
    v = photo_kinds.view(app)
    return {"ready": v["ready"], "busy": v["busy"], "broken": bool(v["error"]), "unread": v["unread"],
            "kinds": {k: v["kinds"][k] for k in photo_kinds.KINDS}}


def _who(link, p):
    """Kdo je nejspis na vybranych oblicejich; bez mistni AI nebo modelu {"ready": false}. Potvrzuje vzdycky clovek v telefonu."""
    _same_device(link, p)
    try:
        got = people_match.matcher(link.app).ask(p.get("faces"))
        return {k: got[k] for k in ("ready", "busy", "seen", "of", "people", "odd") if k in got}
    except people_match.WhoError as e:
        raise LinkError(str(e)) from e


def _person(link, p):
    """Volne obliceje, ktere jsou nejspis tenhle clovek. Potvrzeni posila telefon Monumentu sam, odmitnuti si pamatuje Studio."""
    _same_device(link, p)
    do, m = p.get("do"), people_match.matcher(link.app)
    if do not in (None, "list", "learn", "no", "back"):
        raise LinkError("Neznámá akce")
    try:
        if do in ("no", "back"):
            m.refuse(p.get("person"), p.get("faces"), do == "no")
        return m.person(p.get("person"), do == "learn")
    except people_match.WhoError as e:
        raise LinkError(str(e)) from e


AGE_ITEM = ("person", "face", "ids", "n", "whole", "before", "other", "sure", "odd", "looks", "at", "own", "ref")


def _ages(link, p):
    """Narozeniny (radky [osoba, datum nebo null, cas], novejsi plati), obliceje cloveka a kontrola, jestli k nemu patri.
    Zmenu obliceje posila Monumentu Studio, umi i to, co jeden pozadavek nezvladne (viz people_ages.change)."""
    _same_device(link, p)
    do, app = p.get("do"), link.app
    if do == "born":
        rows = p.get("born", [])
        if not isinstance(rows, list) or len(rows) > MOST_MARKS:
            raise LinkError("Chybí narozeniny")
        try:
            return {"born": people_births.share(app, rows)}
        except people_births.BirthError as e:
            raise LinkError(str(e)) from e
    if do not in ("state", "start", "faces", "photos", "fine", "back", "change"):
        raise LinkError("Neznámá akce")
    if not app.CAT or app.NEEDS_FULL:
        return {"failed": "empty"}
    if do == "change" and app.WATCH.holds():
        return {"failed": "down"}
    try:
        got = people_ages.act(app, p)
    except app.OpError:
        return {"failed": "refused"}
    except (people_ages.AgeError, people_births.BirthError) as e:
        raise LinkError(str(e)) from e
    if do == "change":
        return {"marked": got.get("marked", 0), "late": bool(got.get("warning"))}
    if "items" in got:
        return dict({k: got[k] for k in ("ready", "busy", "why", "done", "of", "people")}, at=got.get("at"),
                    items=[{k: x[k] for k in AGE_ITEM} for x in got["items"]])
    return got


def _stamps(link, p):
    """Fotky s razitkem telefonu. Ktere ma kopii bez nej nebo razitko neni, se pamatuje tady, aby to telefon i Studio vedely stejne."""
    _same_device(link, p)
    do, app = p.get("do"), link.app
    if do == "list":
        if not app.CAT:
            return {"failed": "empty"}
        v = stamps.lists(app)
        return {k: v[k] for k in ("stamps", "stamped", "unread")}
    if do == "mark" and type(p.get("id")) is int and p.get("as") in ("done", "no"):
        try:
            return stamps.mark(app, p["id"], p["as"])
        except ValueError as e:
            raise LinkError(str(e)) from None
    raise LinkError("Neznámá akce")


WORK_KEYS = ("k", "run", "wait", "filing", "part", "done", "total", "why", "until", "eta", "off", "stuck", "left")


def _work(link, p):
    """Co Studio dela a co ceka na Monument, totez co lista dole na jeho strankach."""
    _same_device(link, p)
    return {"down": bool(link.app.WATCH.holds()), "jobs": [{k: j[k] for k in WORK_KEYS if k in j} for j in work.brief(link.app)]}


def _best(link, p):
    """Nejlepsi fotky roku; vyber je spolecny se Studiem. Do zarizeni se tu nic nezapisuje."""
    _same_device(link, p)
    if not link.app.CAT:
        return {"failed": "empty"}
    try:
        v = best_year.change(link.app, {k: p[k] for k in ("do", "year", "count", "videos", "ids", "seen") if k in p})
    except best_year.BestError as e:
        raise LinkError(str(e)) from e
    return {k: v[k] for k in ("year", "ids", "count", "videos", "edited", "of", "fresh") if k in v}


def _smart(link, p):
    """Chytra alba, spolecna se Studiem. Prikazy jsou v smart_albums.act(), do zarizeni se tu nic nezapisuje."""
    _same_device(link, p)
    if not link.app.CAT:
        return {"failed": "empty"}
    try:
        return smart_albums.act(link.app, dict(p, brief=True))
    except (smart_albums.SmartError, photo_rule.RuleError) as e:
        raise LinkError(str(e)) from e


def _approve(link, p):
    """Jasne navrhy data a otoceni, po jednom. Zapis je stejny jako ve Studiu, i s jeho pojistkami a vracenim."""
    _same_device(link, p)
    do, app = p.get("do"), link.app
    if not app.CAT or app.NEEDS_FULL:
        return {"failed": "empty"}
    if do == "list":
        v = approve.overview(app)
        dates, turns = v["dates"], v["turns"]
        with app.LOCK:          # u fotky bez data je "old" jen odhad z nazvu
            blank = {x["id"] for x in dates.get("clear", ()) if (app.CAT.tables["content"].get(x["id"], {}).get("taken_at") or 0) <= photo_dates.NO_DATE}
        return {"down": bool(app.WATCH.holds()),
                "dates": [dict({k: x[k] for k in ("id", "s", "ref", "rough", "timed")}, old=None if x["id"] in blank else x["old"]) for x in dates.get("clear", ())],
                "turns": [{k: x[k] for k in ("id", "deg")} for x in turns.get("clear", ())],
                "other": {"dates": dates.get("other", 0), "turns": turns.get("other", 0)}}
    if do not in ("date", "date_ok", "date_back", "turn", "turn_ok", "turn_back"):
        raise LinkError("Neznámá akce")
    cid = _numbers([p.get("id")])[0]
    if do.startswith("date") and app.WATCH.holds():     # otoceni ma frontu, ktera pocka, datum se zapisuje hned
        return {"failed": "down"}
    try:
        if do == "date":
            photo_dates.fix_many(app, {"items": [{"id": cid, "s": p.get("s")}]})
        elif do == "date_ok":
            photo_dates.keep(app, {"ids": [cid]})
        elif do == "date_back":
            if p.get("kept"):
                photo_dates.keep(app, {"ids": [cid], "on": False})
            else:
                photo_dates.undo(app, {"ids": [cid]})
        else:
            photo_turns.post(app, "/api/turns", {"do": "undo", "ids": [cid]} if do == "turn_back" else
                             {"do": "confirm", "turn": [{"id": cid, "deg": p.get("deg")}] if do == "turn" else [], "keep": [cid] if do == "turn_ok" else []})
            if do == "turn_back" and cid in app.file_fix.fixer(app).spinning():     # nova fotka uz vznika, rozhodne se o ni ve Studiu
                return {"failed": "begun"}
    except (photo_dates.DateError, photo_turns.TurnError, app.file_fix.FixError) as e:
        return {"failed": "changed" if str(e).startswith("Návrhy se mezitím") else "refused"}
    return {}


def _series(link, p):
    """Serie fotek bez data: seznam, navrh pro jednu a zapis toho, co clovek v telefonu potvrdil."""
    _same_device(link, p)
    do, app = p.get("do"), link.app
    if not app.CAT or app.NEEDS_FULL:
        return {"failed": "empty"}
    try:
        if do == "list":
            return {"series": [{k: g[k] for k in ("key", "ids", "count", "clock", "why")} for g in date_finder.groups(app)]}
        if do == "look":
            r = date_finder.propose(app, _numbers([p.get("key")])[0])
            per = r.get("period")
            return {"pins": [[x["id"], x["s"]] for x in r["pins"]], "sure": r["sure"], "day": r["day"], "until": r.get("until"), "shift": r["shift"],
                    "period": per and {k: per[k] for k in ("start", "end", "sure", "guess", "near", "days", "refs", "by")}}
        if do in ("keep", "back"):
            photo_dates.keep(app, {"ids": _numbers(p.get("ids")), "on": do == "keep"})
            return {}
        if do != "set":
            raise LinkError("Neznámá akce")
        if app.WATCH.holds():
            return {"failed": "down"}
        return {"left": photo_dates.set_dates(app, {"items": p.get("items")})["failed"]}
    except photo_dates.DateError as e:
        return {"failed": "changed" if do == "look" else "refused"}


def _check(link, p):
    """Vysledek kontroly zaloh, jen ke cteni. Spousti a nastavuje se ve Studiu."""
    _same_device(link, p)
    k = backup_check.checker(link.app)
    if "id" not in p:
        v = k.status()
        return {"ready": v["ready"], "mine": v["mine"], "copies": [dict({x: c[x] for x in ("id", "path", "want", "phase", "waiting", "n", "scanned", "finished", "error")},
                                                                       done=c["job"]["done"], total=c["job"]["total"]) for c in v["copies"]]}
    try:
        c = k.get(p["id"])
    except backup_check.CheckError:
        return {"failed": "gone"}
    if p.get("state") not in backup_check.STATES:
        raise LinkError("Neznámý stav")
    got = k.listing(c, p["state"], p.get("month"))
    return got if "months" in got else {"ids": [x["id"] for x in got["items"]]}


POSTS = {"/link/series": _series, "/link/check": _check, "/link/work": _work, "/link/best": _best, "/link/smart": _smart, "/link/approve": _approve, "/link/who": _who, "/link/person": _person, "/link/ages": _ages, "/link/status": _status, "/link/monument": _monument, "/link/find": _find, "/link/ask": _ask, "/link/nicks": _nicks, "/link/look": _look, "/link/trips": _trips, "/link/repair": _repair, "/link/film": _film,
         "/link/app": _app, "/link/app_file": _app_file, "/link/compress": _compress, "/link/video": _video, "/link/small": _small,
         "/link/marks": _marks, "/link/hidden": _hidden, "/link/cutout": _cutout, "/link/edit": _edit, "/link/motion": _motion, "/link/kinds": _kinds, "/link/stamps": _stamps}
# kusy souboru jako hola data: co s nimi
PARTS = {"/link/video_part": lambda link, video, start, raw: phone_videos.videos(link.app).part(video, start, raw), "/link/edit_part": _edit_part}
MOST = {"/link/trips": MOST_TRIPS, "/link/marks": MOST_MARKS, "/link/hidden": MOST_MARKS, "/link/nicks": MOST_MARKS, "/link/film": MOST_FILM, "/link/best": MOST_FILM, "/link/smart": MOST_FILM, "/link/edit": MOST_EDIT, "/link/small": 1 << 16}


# telefon jen na upravy: vlastni fotka z telefonu a nova verze appky
EDITS = {"/link/status", "/link/app", "/link/app_file", "/link/edit"}
EDITS_PARTS = {"/link/edit_part"}


def _allowed(path, p):
    """Fotka z Monumentu ma cislo (id), fotka z telefonu ne."""
    if path not in EDITS or path == "/link/edit" and "id" in p:
        raise NotAllowed("Tenhle telefon smí jen upravovat vlastní fotky")


def _cut(sock):
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


class Server(ThreadingHTTPServer):
    nets, at_once, from_one = HOME, MOST_AT_ONCE, MOST_FROM_ONE
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, address, handler, link, context):
        self.link, self.context, self.free = link, context, threading.BoundedSemaphore(self.at_once)
        self.lock, self.busy = threading.Lock(), {}
        super().__init__(address, handler)

    def verify_request(self, request, client_address):
        """Jen domaci sit, i kdyby nekdo port otevrel na routeru."""
        ip = ipaddress.ip_address(client_address[0])
        return any(ip in n for n in self.nets)

    def finish_request(self, request, client_address):
        # TLS se domlouva az ve vlakne spojeni, aby mlcici klient nezastavil ostatni
        ip = client_address[0]
        with self.lock:
            if self.busy.get(ip, 0) >= self.from_one or not self.free.acquire(blocking=False):
                return
            self.busy[ip] = self.busy.get(ip, 0) + 1
        late = None
        try:
            request.settimeout(ASK_LIFE)
            with self.context.wrap_socket(request, server_side=True, do_handshake_on_connect=False) as tls:
                tls.asked = late = threading.Timer(ASK_LIFE, _cut, (tls,))
                late.daemon = True
                late.start()
                tls.do_handshake()
                self.RequestHandlerClass(tls, client_address, self)
        except (OSError, ValueError):
            pass
        finally:
            if late:
                late.cancel()
            self.free.release()
            with self.lock:
                self.busy[ip] -= 1
                if not self.busy[ip]:
                    del self.busy[ip]

    def handle_error(self, request, client_address):
        pass


class Handler(BaseHTTPRequestHandler):
    timeout = ASK_LIFE
    server_version, sys_version = "Studio", ""

    def log_message(self, *a):
        pass

    def _send(self, code, data):
        """Data jako JSON, obrazek (bytes) tak, jak je."""
        picture = isinstance(data, bytes)
        raw = data if picture else json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ("image/png" if data[:4] == b"\x89PNG" else "image/jpeg") if picture else "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        for i in range(0, len(raw), 1 << 16):       # casovy limit spojeni plati pro kazdy kus zvlast
            self.wfile.write(raw[i:i + (1 << 16)])

    def _send_file(self, f):
        with open(f.path, "rb") as src:
            src.seek(f.start)
            left = f.size - f.start
            self.send_response(200)
            self.send_header("Content-Type", f.kind)
            self.send_header("Content-Length", str(left))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while left and self.server.link.server is self.server:      # vypnuti pristupu utne i rozdelane stahovani
                part = src.read(min(left, 1 << 16))
                if not part:
                    break
                self.wfile.write(part)
                left -= len(part)

    def do_GET(self):
        # bez prihlaseni jen tolik, aby appka po zmene adresy pocitac zase nasla podle klice
        self._send(200, {"version": 1}) if self.path == "/link/hello" else self._send(404, {})

    def _known(self, link):
        scheme, _, key = (self.headers.get("Authorization") or "").partition(" ")
        return key if scheme == "Bearer" and key and link.knows(key) else None

    def _part(self, link):
        """Kus videa nebo fotky jako hola data. Od neprihlaseneho se nic nedrzi v pameti."""
        if link.server is not self.server:
            return
        try:
            n, start = int(self.headers.get("Content-Length") or 0), int(self.headers.get("X-From") or 0)
        except ValueError:
            n = start = -1
        key = None if self.headers.get("Origin") else self._known(link)
        bad = 401 if not key else 403 if self.path not in EDITS_PARTS and link.only_edits(key) else 400 if not 0 < n <= phone_videos.MOST_PART or start < 0 else 0
        if bad:
            left = min(max(n, 0), phone_videos.MOST_PART)
            while left:             # precist a zahodit, jinak by se odpoved ztratila
                left -= len(self.rfile.read(min(left, 1 << 16))) or left
            return self._send(bad, {})
        self.connection.asked.cancel()          # znamy telefon smi posilat dele; mlceni utne casovy limit spojeni
        raw = self.rfile.read(n)
        if len(raw) != n:
            return
        try:
            with updates.working():
                self._send(200, PARTS[self.path](link, self.headers.get("X-Video") or "", start, raw))
        except updates.Held:
            self._send(503, {})

    def do_POST(self):
        link = self.server.link
        if self.path in PARTS:
            return self._part(link)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        most = MOST.get(self.path, MOST_BODY)
        raw = self.rfile.read(min(max(n, 0), max(most, 1 << 16)))      # i odmitnuty dotaz docist, jinak by se odpoved ztratila
        self.connection.asked.cancel()      # dotaz je cely, odpoved uz muze trvat
        if link.server is not self.server:                  # mezitim to nekdo vypnul
            return
        if not 0 <= n <= most or self.headers.get("Origin"):       # appka Origin neposila, prohlizec ano
            return self._send(400, {})
        try:
            p = json.loads(raw or b"{}")
        except (ValueError, RecursionError):
            p = None
        if not isinstance(p, dict):
            return self._send(400, {})
        if self.path == "/link/pair":
            key = link.pair(p.get("code") or "", p.get("name") or "")
            if not key:
                return self._send(403, {})
            return self._send(200, {"key": key, "device": "" if link.only_edits(key) else link.serial()})
        key = self._known(link)
        if not key:
            return self._send(401, {})
        if self.path not in POSTS:
            return self._send(404, {})
        try:
            few = link.only_edits(key)
            if few:
                _allowed(self.path, p)
            with updates.working():
                answer = POSTS[self.path](link, p)
            if few and self.path == "/link/status":     # otisk zarizeni ani pocet fotek mu nic nejsou
                answer = dict(answer, device="", monument={}, search=dict(answer["search"], done=0), edits=True)
            if link.server is self.server and link.knows(key):      # hledani trva, telefon mohl byt mezitim odpojeny
                self._send_file(answer) if isinstance(answer, File) else self._send(200, answer)
            else:
                self._send(401, {})
        except updates.Held:                # Studio se za chvili restartuje
            self._send(503, {})
        except LinkError as e:
            self._send(e.status, {"error": str(e)})
        except RuntimeError:                # hledani se nepodarilo spustit; proc, to rekne stranka Studia
            self._send(503, {})
        except OSError:
            raise
        except Exception as e:
            print("Phone link:", type(e).__name__)
            self._send(500, {})


# ------- stranka Studia -------
_link = None


def link(app):
    global _link
    if _link is None:
        _link = Link(app)
    return _link


def get(app, path, q):
    return ("application/json", dict(link(app).status(), app=(app_apk.newest()[1] or {}).get("name"))) if path == "/api/phones" else None


def post(app, path, p):
    if path == "/api/phones":
        if p.get("do") == "switch":
            link(app).switch(p.get("on"))
        elif p.get("do") == "drop":
            link(app).drop(p.get("id"))
        elif p.get("do") == "limit":
            link(app).limit(p.get("id"), p.get("on"))
        else:
            raise LinkError("Neznámá akce")
        return link(app).status()
    if path == "/api/phones_code":
        return {"rows": link(app).new_code(p.get("edits") is True)}
    return None
