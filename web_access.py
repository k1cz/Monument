# -*- coding: utf-8 -*-
"""
Stranka Studia v prohlizeci jineho zarizeni (mobil doma nebo pres VPN).

Studio samo zustava na 127.0.0.1 a nikoho se na nic nepta, proto se ven nikdy neotevira primo. Tohle je druhy, oddeleny vstup
na portu 8789: vychozi stav je vypnuto a zapina ho clovek v Nastaveni na pocitaci. Pred kazdym dotazem overi prihlaseni a teprve pak
ho preda stejnemu kodu, ktery obsluhuje stranku na pocitaci.

  spojeni     jen TLS, se stejnym certifikatem jako phone_link.py; prohlizec ho nezna, a tak na nej pri prvnim otevreni upozorni
  prihlaseni  QR kod z obrazovky pocitace s jednorazovym heslem; prohlizec za nej dostane cookie, na disku je jen jeji otisk
  adresy      jen domaci site a VPN, i kdyby nekdo port otevrel na routeru
  cizi weby   cookie je SameSite=Strict, Host musi byt adresa, na kterou spojeni prislo, a zapis jen ze stranky Studia
  jen doma    co je v ONLY_HERE, jde jen na pocitaci: klice, prihlasovani dalsich zarizeni a otevirani oken
  aktualizace jde i odsud (updates.py). Kdyz po ni tenhle vstup neodpovida, verze se vrati, protoze zdalky by to nikdo nespravil
"""
import http.client, ipaddress, json, os, ssl, threading, time, urllib.parse

import phone_link

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(APP_DIR, "web_access.json")         # git ho ignoruje
PORT = 8789
CODE_LIFE = 300         # jak dlouho plati kod (s); pri prvnim otevreni se clovek jeste proklikava pres varovani prohlizece
UNUSED = 90 * 86400     # po jak dlouhe dobe bez pouziti prihlaseni propadne
COOKIE = "__Host-studio"
COOKIE_LIFE = 400 * 86400       # dele prohlizece cookie nedrzi
QUIET = 60              # jak dlouho smi prihlasene spojeni mlcet (s)
MOST_UNKNOWN = 1 << 16  # kolik se od neprihlaseneho docte, nez se spojeni zavre
VPN = [ipaddress.ip_network("100.64.0.0/10")]           # adresy, ktere rozdava treba Tailscale
ONLY_HERE = {"/api/scan", "/api/raw", "/api/share", "/api/phones", "/api/phones_code", "/api/phone_code",
             "/api/web", "/api/web_code", "/api/export_open", "/api/film_open", "/api/collage_open", "/api/book_open"}
ONLY_HERE_POST = ONLY_HERE | {"/api/config"}        # cteni nastaveni klic nevraci


class Access(phone_link.Link):
    BROKEN = "Soubor web_access.json je poškozený, přístup z jiných zařízení je vypnutý"
    FAILED = "Přístup z jiných zařízení se nepodařilo zapnout: {}"
    CLOSED = "Nejdřív přístup z jiných zařízení zapni"
    FULL = "Přihlášených zařízení už je moc, nějaké nejdřív odhlas"
    NAME, LIFE = "Prohlížeč", CODE_LIFE

    def __init__(self, app, port=PORT, bind=""):
        super().__init__(app, port, bind, FILE)

    def _server(self, address, context):
        return Server(address, handler(self.app), self, context)

    def _hosts(self):
        return self.app.local_ips(vpn=True)

    def new_code(self, host=None):
        """Odkaz s jednorazovym heslem jako QR kod. Heslo je za mrizkou, takze ho prohlizec v zadnem dotazu neposle."""
        with self.lock:
            secret, hosts = self._new_secret()
            url = "https://{}:{}/pair#{}".format(host if host in hosts else hosts[0], self.port, secret)
        return {"rows": ["".join(map(str, row)) for row in phone_link.qr_code.matrix(url.encode("ascii"))], "url": url, "life": self.LIFE}

    def knows(self, key):
        with self.lock:
            old = time.time() - UNUSED
            fresh = [p for p in self.phones if (p["seen"] or p["added"]) > old]
            if len(fresh) != len(self.phones):
                self.phones = fresh
                self._save()
            return super().knows(key)

    def drop(self, pid):
        super().drop(pid)
        if self.server:
            self.server.cut(pid)

    def stop(self):
        server = self.server
        super().stop()
        if server:
            server.cut()

    def answers(self):
        """Dostane se sem prohlizec? Zkusi to sam u sebe stejnou cestou, tedy i pres sifrovani."""
        c = http.client.HTTPSConnection("127.0.0.1", self.port, context=ssl._create_unverified_context(), timeout=10)
        try:
            c.request("GET", "/pair")
            return c.getresponse().status == 200
        except (OSError, http.client.HTTPException):
            return False
        finally:
            c.close()

    def status(self):
        with self.lock:
            return dict(super().status(), hosts=self._hosts(), port=self.port)


class Server(phone_link.Server):
    nets, at_once, from_one = phone_link.HOME + VPN, 64, 32     # prohlizec si otevira sest spojeni a kazde video ma svoje

    def __init__(self, *a):
        self.inside = {}        # otevrena prihlasena spojeni a komu patri
        super().__init__(*a)

    def cut(self, pid=None):
        """Utne i rozdelane prenosy odhlaseneho zarizeni, nebo vsech."""
        with self.lock:
            gone = [s for s, p in self.inside.items() if pid in (None, p)]
        for s in gone:
            phone_link._cut(s)


def _device_name(agent):
    """Jmeno pro seznam v Nastaveni, napriklad Android, Chrome."""
    system = next((n for k, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
                                  ("Mac OS", "Mac"), ("Linux", "Linux")) if k in agent), "")
    browser = next((n for k, n in (("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"), ("Edg", "Edge"), ("OPR", "Opera"),
                                   ("Chrome", "Chrome"), ("CriOS", "Chrome"), ("Safari", "Safari")) if k in agent), "")
    return ", ".join(x for x in (system, browser) if x)


def handler(app):
    """Obsluha Studia, pred kterou stoji prihlaseni."""
    class Handler(app.Handler):
        protocol_version = "HTTP/1.1"           # bez drzeni spojeni by se pro kazdy nahled znovu domlouvalo sifrovani
        server_version, sys_version = "Studio", ""
        timeout = phone_link.ASK_LIFE
        whole = False           # zname celou delku odpovedi, takze po ni muze prijit dalsi

        def finish(self):
            with self.server.lock:
                self.server.inside.pop(self.connection, None)
            super().finish()

        def end_headers(self):
            if not self.whole:
                self.send_header("Connection", "close")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            super().end_headers()

        def _send(self, code, body, ctype="application/json", extra=None):
            self.whole = not self.close_connection
            super()._send(code, body, ctype, extra)

        def _trusted(self):
            return True         # overilo uz _enter

        def _refuse(self, code, text):
            """Odmitne a zavre; telo dotazu docte jen do rozumne velikosti, jinak by se odpoved ztratila."""
            self.close_connection = True
            left = min(self._length() or 0, MOST_UNKNOWN)
            while left > 0:
                part = self.rfile.read(min(left, 8192))
                if not part:
                    break
                left -= len(part)
            self._send(code, {"error": text})

        def _length(self):
            n = self.headers.get("Content-Length") or "0"
            return int(n) if n.isdecimal() and len(n) < 16 else None

        def _here(self):
            return "{}:{}".format(*self.connection.getsockname()[:2])

        def _key(self):
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == COOKIE and value:
                    return value
            return ""

        def _enter(self):
            """Smi dotaz dal? Kdyz ne, rovnou odpovi."""
            self.whole = False
            link, path = self.server.link, urllib.parse.urlparse(self.path).path
            if link.server is not self.server:          # mezitim to nekdo vypnul
                self.close_connection = True
                return False
            origin, write = self.headers.get("Origin"), self.command == "POST"
            if self.headers.get("Host") != self._here() or origin != "https://" + self._here() and (write or origin is not None):
                self._refuse(403, "Nepovolený přístup")
                return False
            if self._length() is None or self._length() and not write or self.headers.get("Transfer-Encoding"):
                self._refuse(400, "Nepovolený přístup")
                return False
            pid = link.knows(self._key())
            if path == "/pair":
                self._pair(link, pid) if write else self._send(200, PAGE, "text/html; charset=utf-8")
                return False
            if not pid:
                if path in ("/", "/index.html") and not write:
                    self.close_connection = True
                    self._send(303, b"", "text/plain", {"Location": "/pair"})
                else:
                    self._refuse(401, "Tohle zařízení není přihlášené")
                return False
            if {path, self.path} & (ONLY_HERE_POST if write else ONLY_HERE):
                self._refuse(403, "Tohle jde jen přímo na počítači se Studiem")
                return False
            self.connection.asked.cancel()              # prihlaseny smi posilat a prehravat dele
            self.connection.settimeout(QUIET)
            with self.server.lock:
                self.server.inside[self.connection] = pid
            return True

        def _pair(self, link, pid):
            self.close_connection = True
            if (self._length() or 0) > 1024:
                return self._refuse(400, "Nepovolený přístup")
            try:
                code = json.loads(self.rfile.read(self._length()) or b"{}").get("code")
            except (ValueError, AttributeError, RecursionError):
                code = None
            if pid:             # tenhle prohlizec uz prihlaseny je, druhy zaznam nepotrebuje
                return self._send(200, {"ok": True})
            key = link.pair(code or "", _device_name(self.headers.get("User-Agent") or ""))
            if not key:
                return self._send(403, {"error": "Kód neplatí"})
            self._send(200, {"ok": True}, extra={"Cache-Control": "no-store", "Set-Cookie":
                       "{}={}; Path=/; Max-Age={}; Secure; HttpOnly; SameSite=Strict".format(COOKIE, key, COOKIE_LIFE)})

        def do_GET(self):
            if self._enter():
                super().do_GET()

        def do_POST(self):
            if self._enter():
                super().do_POST()

        def _get(self, p, q):
            if p in ("/", "/index.html"):
                return self._send(200, app.INDEX_HTML.replace("<body>", '<body class="remote">', 1), "text/html; charset=utf-8")
            return super()._get(p, q)

    return Handler


PAGE = """<!DOCTYPE html><html lang="cs"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Monument Studio</title>
<style>body{font:17px/1.5 system-ui;max-width:32em;margin:14vh auto;padding:0 22px;background:#0e0f13;color:#e7e9ee}h1{font-size:22px}</style>
<h1>Monument Studio</h1><p id="s"></p>
<script>
var cs=(navigator.language||'').toLowerCase().indexOf('cs')===0,s=document.getElementById('s'),code=location.hash.slice(1);
document.documentElement.lang=cs?'cs':'en';
try{var l=localStorage.getItem('lang');if(l)cs=l==='cs';}catch(e){}
function say(a,b){s.textContent=cs?a:b;}
var how=['Na počítači otevři Studio, Nastavení, Studio v prohlížeči mobilu, dej Přihlásit zařízení a naskenuj kód.','On the computer open Studio, Settings, Studio in a phone browser, choose Sign in a device and scan the code.'];
history.replaceState(null,'','/pair');
if(!code)say('Tohle zařízení není přihlášené. '+how[0],'This device is not signed in. '+how[1]);
else{
  say('Přihlašuji','Signing in');
  fetch('/pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code:code})}).then(function(r){
    if(r.ok)location.replace('/');else say('Kód už neplatí. '+how[0],'The code is no longer valid. '+how[1]);
  }).catch(function(){say('Studio neodpovídá. Zkontroluj, že na počítači běží.','Studio is not responding. Check that it is running on the computer.');});
}
</script></html>"""


# ------- stranka Studia na pocitaci -------
_access, _lock = None, threading.Lock()


def access(app):
    global _access
    with _lock:
        if _access is None:
            _access = Access(app)
        return _access


def get(app, path, q):
    return ("application/json", access(app).status()) if path == "/api/web" else None


def post(app, path, p):
    if path == "/api/web":
        if p.get("do") == "switch":
            access(app).switch(p.get("on"))
        elif p.get("do") == "drop":
            access(app).drop(p.get("id"))
        else:
            raise phone_link.LinkError("Neznámá akce")
        return access(app).status()
    if path == "/api/web_code":
        return access(app).new_code(p.get("host"))
    return None
