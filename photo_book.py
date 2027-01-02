# -*- coding: utf-8 -*-
"""
Fotokniha: vybrane fotky rozlozene na stranky a z nich PDF pro tisk.

create()  vybere fotky (stejne jako nejlepsi roku), rozdeli je do kapitol a na stranky
look()    spocita, kde na strance co lezi a jaky ma popisek; stranky samy drzi jen fotky a to, co clovek zmenil
photo()   da fotku pro tisk: mensi verzi, kdyz na policko staci, jinak original po castech; jednu po druhe
page()    prida do PDF hotovou stranku od prohlizece (photo_book_page.py), ten kresli nahled i tisk stejnym kodem
Rozdelane knihy lezi v books.json. Do Monumentu se odsud nic nezapisuje.
"""
import json, math, os, re, shutil, struct, tempfile, threading, time

import best_year
import collage
import highlights
import people_births
import photo_edit
import photo_turns
from pdf_write import Pdf
from photo_book_page import JS

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "books.json")     # git ho ignoruje
FORMATS = {"a4l": (297, 210), "a4p": (210, 297), "sq21": (210, 210), "sq30": (300, 300)}
COLORS = ("#ffffff", "#f6f1e7", "#161616")
BLEED = 3.0                     # mm, obvykly pozadavek tiskaren
MARGIN, GAP, HEAD, NOTE = 11.0, 3.5, 14.0, 9.0      # mm: okraj, mezera mezi fotkami, misto na nadpis a na popisek
DENSITY = {1: (1.7, 3), 2: (2.8, 5), 3: (4.5, 8)}   # kolik fotek na stranku v prumeru a nejvys
MOST, MOST_SOURCE, MOST_BOOKS = 300, 6000, 100
ON_PAGE = 12
CROP_FULL = 0.13                # tolik se smi z fotky oriznout, aby sama zabrala celou stranku
FS = 2000                       # delsi strana mensi verze fotky (px)
ENOUGH = 0.73                   # mensi verze staci, kdyz vyjde aspon na 220 dpi misto 300
PAUSE = 0.5                     # s klidu pro Monument mezi fotkami
CACHE_MOST = 1 << 30            # kolik smi na disku zabrat fotky nactene pro tisk
HEADER = 192 << 10              # kde v souboru fotky nejdal byva barevny profil
MOST_PAGE = 400 << 20
IDLE = 1800                     # s; kdyz prohlizec tak dlouho neposle stranku, tvorba PDF uz nebezi

LOCK = threading.RLock()        # books.json
READ = threading.Lock()         # z Monumentu se cte jedna fotka naraz
MAKING = threading.RLock()
JOB = None                      # prave vznikajici PDF


class BookError(ValueError):
    pass


class Silent(Exception):
    """Monument ted neodpovida, ma se to zkusit pozdeji."""


# ======================= pamet =======================
def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not (isinstance(data["next"], int) and all(isinstance(b["pages"], list) and isinstance(b["id"], int) for b in data["books"])):
            raise ValueError
        return data
    except FileNotFoundError:
        return {"next": 1, "books": []}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise BookError("Soubor books.json je poškozený, fotoknihy teď nejde měnit") from e


def _save(app, data):
    app.write_atomic(FILE, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _find(data, bid):
    for b in data["books"]:
        if b["id"] == bid:
            return b
    raise BookError("Tahle fotokniha už tu není")


def replace(app, old, new):
    """Fotku nahradila jina (viz file_fix.py), v knihach zustane."""
    with LOCK:
        data, found = load(), False
        for b in data["books"]:
            for ph in [ph for page in b["pages"] for ph in page["ph"]]:
                if ph["id"] == old:
                    ph["id"], found = new, True
                    ph.pop("r", None)           # nova fotka muze byt otocena
            for k in ("src", "out"):
                if old in b[k]:
                    b[k], found = [new if i == old else i for i in b[k]], True
        if found:
            _save(app, data)


def _ids(v, most=MOST_SOURCE):
    if not isinstance(v, list) or not v or not all(type(i) is int for i in v):
        raise BookError("Nejsou vybrané žádné fotky")
    return list(dict.fromkeys(v))[:most]


def _line(v, most=120):
    return "".join(c for c in str(v or "") if c.isprintable() and not "\ud800" <= c <= "\udfff").strip()[:most]


def _share(v):
    return round(min(1.0, max(0.0, float(v))), 4)


def _clean_page(p):
    """Stranka od prohlizece: jen to, co zname."""
    out = {"ph": []}
    for ph in p["ph"][:ON_PAGE]:
        k = {"id": int(ph["id"])}
        if ph.get("r"):
            k["r"] = round(min(5.0, max(0.2, float(ph["r"]))), 4)
        k.update({x: _share(ph[x]) for x in ("px", "py") if ph.get(x) is not None})
        out["ph"].append(k)
    if p.get("v"):
        out["v"] = int(p["v"]) % 1000
    if p.get("head"):
        out["head"] = _line(p["head"], 80)
    if p.get("text") is not None:       # None = popisek se sklada sam, prazdny = zadny
        out["text"] = _line(p["text"], 200)
    if p.get("full") is not None:
        out["full"] = bool(p["full"])
    return out


def _settings(p, b):
    """Volby knihy z pozadavku; co chybi, zustava."""
    if "title" in p:
        b["title"] = _line(p["title"]) or b.get("title") or "Fotokniha"
    if "sub" in p:
        b["sub"] = _line(p["sub"])
    for key, known in (("format", FORMATS), ("bg", COLORS), ("density", DENSITY)):
        if key in p:
            if p[key] not in known:
                raise BookError("Neplatné nastavení fotoknihy")
            b[key] = p[key]
    b.update({k: bool(p[k]) for k in ("notes", "ages") if k in p})
    if p.get("lang") in ("cs", "en"):
        b["lang"] = p["lang"]
    return b


# ======================= texty =======================
MONTHS_OF = "ledna února března dubna května června července srpna září října listopadu prosince".split()


def date_text(a, b, lang="cs"):
    """Den nebo rozmezi dnu, jak se pise v textu."""
    x, y, en = time.gmtime(a), time.gmtime(b), lang == "en"
    names = highlights.MONTHS["en"] if en else MONTHS_OF
    day = lambda t: ("{} {}" if en else "{}. {}").format(t.tm_mday, names[t.tm_mon - 1])
    if x.tm_year != y.tm_year:
        return "{} {} – {} {}".format(day(x), x.tm_year, day(y), y.tm_year)
    if x.tm_mon != y.tm_mon:
        return "{} – {} {}".format(day(x), day(y), y.tm_year)
    if x.tm_mday != y.tm_mday:
        return ("{}–{}" if en else "{}.–{}").format(x.tm_mday, day(y)) + " {}".format(y.tm_year)
    return "{} {}".format(day(x), x.tm_year)


def _unit(n, forms, lang):
    one, few, many, en = forms
    return "{} {}".format(n, en + ("" if n == 1 else "s") if lang == "en" else one if n == 1 else few if 2 <= n <= 4 else many)


def age_text(born, s, lang="cs"):
    """Vek jako na strance Studia; None pred narozenim."""
    if s < born:
        return None
    a, b = time.gmtime(born), time.gmtime(s)
    m = (b.tm_year - a.tm_year) * 12 + b.tm_mon - a.tm_mon
    if b.tm_mday < a.tm_mday and time.gmtime(s + 86400).tm_mon == b.tm_mon:     # narozeni 31. maji v kratsim mesici narozeniny posledni den
        m -= 1
    if m < 1:
        d = int((s - born) // 86400)
        return _unit(d, ("den", "dny", "dní", "day"), lang) if d else "newborn" if lang == "en" else "v den narození"
    if m < 24 and m != 12:
        return _unit(m, ("měsíc", "měsíce", "měsíců", "month"), lang)
    return _unit(m // 12, ("rok", "roky", "let", "year"), lang)


class Facts:
    """Co o fotkach vi katalog; jednou pro cely pozadavek."""

    def __init__(self, app, ids, b):
        want = set(ids)
        with app.LOCK:
            if app.CAT is None:
                raise BookError("Katalog ještě není stažený")
            lib, rows = app.view_library(), app.CAT.tables["content"]
            self.live = {i["id"]: i for i in lib["items"] if i["id"] in want and not i.get("v")}
            self.place = {c: lib["places"][i["p"]]["n"] for c, i in self.live.items() if "p" in i}
            self.size = {c: (rows[c].get("width") or 0, rows[c].get("height") or 0) for c in self.live}
            self.look = {c: app.LOOKS.get(c) for c in self.live}
            faces = {}
            for r in app.CAT.tables["facecontent"].values():
                if r.get("content_id") in self.live and r.get("width"):
                    faces.setdefault(r["content_id"], []).append(tuple((r.get(n) or 0) / 10000 for n in ("posx", "posy", "width", "height")))
            self.box = {c: highlights.face_box(f) for c, f in faces.items()}
            self.people = {}
            if b.get("ages"):
                born = people_births.times(app)
                for p in lib["people"]:
                    if p["id"] in born and (b.get("person") in (None, p["id"])):
                        for i in p["ids"]:
                            if i in self.live:
                                self.people.setdefault(i, []).append((born[p["id"]], p["name"], p["id"]))

    def ratio(self, ph):
        """Pomer stran; presny zmeri prohlizec z nahledu a ulozi ho k fotce."""
        if ph.get("r"):
            return ph["r"]
        w, h = self.size.get(ph["id"], (0, 0))
        look = self.look.get(ph["id"])
        return min(4, max(0.25, look[2] if look else w / h if w and h else 1.5))

    def note(self, b, ids):
        """Popisek stranky: kdy, kde a kolik komu bylo."""
        ids = [i for i in ids if i in self.live]
        when = sorted(self.live[i]["s"] for i in ids if self.live[i]["s"] is not None)
        parts = [date_text(when[0], when[-1], b["lang"])] if when else []
        places = list(dict.fromkeys(self.place[i] for i in ids if i in self.place))
        if places:
            parts.append(", ".join(places[:2]))
        ages = {}
        for i in ids:
            for born, name, pid in self.people.get(i, ()):
                s = self.live[i]["s"]
                text = age_text(born, s, b["lang"]) if s is not None else None
                if text and pid not in ages:
                    ages[pid] = born, text if b.get("person") else "{} {}".format(name, text)
        if ages:
            parts.append(", ".join(x for _, x in sorted(ages.values())[:4]))
        return " · ".join(parts)


# ======================= rozvrzeni =======================
def chapters(shots, lang="cs"):
    """Rozdeli fotky (podle casu) na kapitoly: dny, mesice nebo roky, podle toho, kde vychazi aspon ctyri fotky na jednu."""
    dated, rest = [k for k in shots if k.s is not None], [k for k in shots if k.s is None]
    t = [time.gmtime(k.s) for k in dated]
    years, names = len({x.tm_year for x in t}), highlights.MONTHS.get(lang, highlights.MONTHS["cs"])
    en = lang == "en"
    kinds = ((lambda x: (x.tm_year, x.tm_mon, x.tm_mday),
              lambda x: ("{} {}" if en else "{}. {}").format(x.tm_mday, (names if en else MONTHS_OF)[x.tm_mon - 1]) + (" {}".format(x.tm_year) if years > 1 else "")),
             (lambda x: (x.tm_year, x.tm_mon), lambda x: names[x.tm_mon - 1] + (" {}".format(x.tm_year) if years > 1 else "")),
             (lambda x: x.tm_year, lambda x: str(x.tm_year)))
    for key, name in kinds:
        groups = {}
        for k, x in zip(dated, t):
            groups.setdefault(key(x), (name(x), []))[1].append(k)
        if len(groups) > 1 and len(dated) / len(groups) >= 4:
            out = list(groups.values())
            break
    else:
        out = [("", dated)] if dated else []
    return out + ([("", rest)] if rest else [])


def paginate(shots, density=2, page=1.414):
    """Rozdeli fotky jedne kapitoly na stranky: deli se tam, kde byla v case mezera, a pocty fotek se stridaji."""
    want, most = DENSITY[density]
    n = len(shots)
    gap = [0.0] * (n + 1)
    for i in range(1, n):
        a, b = shots[i - 1].s, shots[i].s
        gap[i] = min(3.0, math.log1p(max(0, b - a) / 1800) / 3) if a is not None and b is not None else 0.0
    best = {(0, 0): (0.0, None)}        # (kolik fotek je hotovo, kolik jich je na posledni strance) -> (cena, odkud)
    for i in range(n):
        for last in range(most + 1):
            if (i, last) not in best:
                continue
            cost = best[i, last][0]
            for k in range(1, min(most, n - i) + 1):
                c = cost + 0.5 * (k - want) ** 2 / want + 0.35 * max(gap[i + 1:i + k], default=0) + 0.5 * (k == last)
                if k == 1:
                    s = shots[i]
                    c += -0.9 * bool(s.fav) + 0.5 * (bool(s.w and s.h) and (s.w > s.h) != (page >= 1))
                if (i + k, k) not in best or c < best[i + k, k][0]:
                    best[i + k, k] = c, (i, last)
    at, out = min((key for key in best if key[0] == n), key=lambda key: best[key][0]), []
    while at[0]:
        before = best[at][1]
        out.append(shots[before[0]:at[0]])
        at = before
    return out[::-1]


def _fit(tree_cells, ratios, x, y, w, h):
    """Policka v podilech plochy prevede na mm. Kdyz by se fotky orezavaly, plocha se radeji trochu zmensi."""
    fx, fy, fw, fh = tree_cells[0]
    real = min(4, max(0.25, ratios[0])) * fh / fw           # pomer stran, pri kterem se neorizne nic
    have = w / h
    to = min(have / 0.72, max(have * 0.72, real))
    W, H = (w, w / to) if to > have else (h * to, h)
    X, Y = x + (w - W) / 2, y + (h - H) / 2
    g = GAP / 2
    out = []
    for a, b, c, d in tree_cells:       # mezera jen mezi fotkami, vnejsi hrany zustanou na okraji
        x0, y0 = X + a * W + g * (a > 1e-6), Y + b * H + g * (b > 1e-6)
        x1, y1 = X + (a + c) * W - g * (a + c < 1 - 1e-6), Y + (b + d) * H - g * (b + d < 1 - 1e-6)
        out.append([round(v, 2) for v in (x0, y0, x1 - x0, y1 - y0)])
    return out


def _whole(r, x, y, w, h):
    """Policko pro celou fotku uprostred plochy."""
    cw, ch = (w, w / r) if r > w / h else (h * r, h)
    return [round(v, 2) for v in (x + (w - cw) / 2, y + (h - ch) / 2, cw, ch)]


def _can_fill(ratio, box, cell):
    return min(ratio / cell, cell / ratio) >= 1 - CROP_FULL and collage.fits(ratio, box, cell)


def _place(b, facts, page, first):
    """Kde na strance co je: {"cells", "texts", "of", "full", "auto", "ph"}; rozmery v mm od rohu ciste strany."""
    W, H = FORMATS[b["format"]]
    ink, soft = ("#f2f2f2", "#b9b9b9") if b["bg"] == "#161616" else ("#1d1d1d", "#6a6a6a")
    ph = [k for k in page["ph"] if k["id"] in facts.live]
    ratios, boxes = [facts.ratio(k) for k in ph], [facts.box.get(k["id"]) for k in ph]
    whole = [-BLEED, -BLEED, W + 2 * BLEED, H + 2 * BLEED]
    out = {"cells": [], "texts": [], "of": 1, "full": False, "auto": "", "box": boxes, "r": [round(r, 4) for r in ratios],
           "px": [max(facts.size[k["id"]]) for k in ph]}
    line = lambda kind, text, y, size, color, width=W - 2 * MARGIN: {"k": kind, "t": text, "x": W / 2, "y": round(y, 2), "w": width, "s": size, "c": color}
    if first:
        big, small = min(W, H) * 0.062, min(W, H) * 0.027
        top = H * 0.74
        if ph:
            area = W + 2 * BLEED, round(top + BLEED, 2)
            if ratios[0] >= 0.6 * area[0] / area[1] and collage.fits(ratios[0], boxes[0], area[0] / area[1]):
                out["cells"] = [[-BLEED, -BLEED, *area]]
            else:               # na vysku, nebo by se nevesly obliceje: cela fotka na stred
                out["cells"] = [_whole(ratios[0], MARGIN, MARGIN, W - 2 * MARGIN, top - MARGIN)]
            middle = (top + H) / 2
        else:
            middle = H / 2
        out["texts"] = [line("title", b["title"], middle - (small * 0.75 if b["sub"] else 0), round(big, 2), ink)]
        if b["sub"]:
            out["texts"].append(line("sub", b["sub"], middle + big * 0.72, round(small, 2), soft))
        return out
    out["auto"] = facts.note(b, [k["id"] for k in ph])
    note = page.get("text")
    note = (out["auto"] if b["notes"] else "") if note is None else note
    head = page.get("head") or ""
    full = len(ph) == 1 and (page["full"] if page.get("full") is not None else not head and _can_fill(ratios[0], boxes[0], W / H))
    if full:
        out.update(full=True, cells=[whole])
        if note:            # pismo na fotce, pod nim prohlizec spodek fotky ztmavi
            out["shade"] = 26.0
            out["texts"] = [line("note", note, H - MARGIN + 2, 3.5, "#ffffff")]
        return out
    y = MARGIN + (HEAD if head else 0)
    bottom = H - MARGIN - (NOTE - 3 if note else 0)
    if head:
        out["texts"].append(line("head", head, MARGIN + 4.5, 7.5, ink))
    if note:
        out["texts"].append(line("note", note, H - MARGIN + 0.5, 3.5, soft))
    if not ph:
        return out
    w, h = W - 2 * MARGIN, bottom - y
    if len(ph) == 1:                    # jedna fotka se neorezava nikdy
        out["cells"] = [_whole(ratios[0], MARGIN, y, w, h)]
        return out
    found = collage.layouts(list(zip(ratios, boxes)), w / h, 24)
    out["of"] = len(found)
    out["cells"] = _fit(found[page.get("v", 0) % len(found)], ratios, MARGIN, y, w, h)
    return out


def look(app, b, pages, at=None):
    """Rozvrzeni stranek; at = kolikata v knize ktera je, prvni je titulni."""
    facts = Facts(app, [k["id"] for p in pages for k in p["ph"]], b)
    return [_place(b, facts, p, int(n) == 0) for p, n in zip(pages, range(len(pages)) if at is None else at)]


# ======================= knihy =======================
def _pages(b, shots):
    w, h = FORMATS[b["format"]]
    out = []
    for name, part in chapters(shots, b["lang"]):
        for n, group in enumerate(paginate(part, b["density"], w / h)):
            page = {"ph": [{"id": k.id} for k in group]}
            if name and not n:
                page["head"] = name
            out.append(page)
    return out


def _cover(shots, wide, blur):
    """Fotka na titulni stranu: oblibena, s lidmi, ostra a pokud mozno na sirku."""
    dated = highlights.timeline(k for k in shots if k.s is not None)
    if not dated:
        return shots[0].id if shots else None
    highlights.rate(dated, blur)
    return max(dated, key=lambda k: (k.score * (1.5 if bool(k.w and k.h and k.w > k.h) == wide else 1), -k.id)).id


def _shots(app, ids, exact=True):
    out = [k for k in app.film_shots({"ids": ids, "exact": exact}) if not k.video]
    return sorted(out, key=lambda k: (k.s is None, k.s or 0, k.id))


def _mine(app, pid):
    with app.LOCK:
        return pid if any(p["id"] == pid for p in app.view_library()["people"]) else None


def create(app, p):
    """Zalozi knihu. ids = z ceho vybirat, count = kolik fotek nejvys; kdyz jich tolik neni, vezmou se vsechny."""
    ids, count = _ids(p.get("ids")), p.get("count", 60)
    if type(count) is not int or not 1 <= count <= MOST:
        raise BookError("Neplatný počet")
    b = _settings(p, {"title": "Fotokniha", "sub": "", "format": "a4l", "bg": "#ffffff", "density": 2, "notes": True, "ages": True, "lang": "cs"})
    b["person"] = _mine(app, p["person"]) if type(p.get("person")) is int else None
    shots = _shots(app, ids)
    if not shots:
        raise BookError("Nejsou vybrané žádné fotky, videa do knihy nejdou")
    if len(shots) > count:
        sane = _shots(app, [k.id for k in shots], False)        # bez snimku obrazovky
        chosen = set(best_year.choose([k for k in sane if k.s is not None], count, False, blur=app.BLUR_LIMIT))
        shots = [k for k in shots if k.id in chosen] or shots[:count]
    when = [k.s for k in shots if k.s is not None]
    if when and "sub" not in p:
        a, z = time.gmtime(when[0]).tm_year, time.gmtime(when[-1]).tm_year
        b["sub"] = "" if b["title"] == str(a) else str(a) if a == z else "{}–{}".format(a, z)
    cover = _cover(shots, FORMATS[b["format"]][0] >= FORMATS[b["format"]][1] * 0.9, app.BLUR_LIMIT)
    b.update(pages=[{"ph": [{"id": cover}]}] + _pages(b, shots), src=ids, out=[], rev=1, at=int(time.time()))
    with LOCK:
        data = load()
        if len(data["books"]) >= MOST_BOOKS:
            raise BookError("Fotoknih už je moc, nějakou nejdřív smaž")
        b["id"], data["next"] = data["next"], data["next"] + 1
        data["books"].append(b)
        _save(app, data)
    return {"id": b["id"]}


def _view(app, b):
    """Kniha pro stranku. Fotky, ktere uz v knihovne nejsou, a tim vznikle prazdne stranky se vynechaji."""
    facts = Facts(app, [k["id"] for p in b["pages"] for k in p["ph"]], dict(b, ages=False))
    pages, lost = [], 0
    for n, p in enumerate(b["pages"]):
        ph = [k for k in p["ph"] if k["id"] in facts.live]
        lost += len(p["ph"]) - len(ph)
        if ph or not n or not p["ph"]:
            pages.append(dict(p, ph=ph))
    b = dict(b, pages=pages)
    return {"book": {k: v for k, v in b.items() if k != "src"}, "looks": look(app, b, pages), "lost": lost, "sizes": FORMATS, "bleed": BLEED}


def brief(app):
    """Seznam knih, posledni nahore."""
    with LOCK:
        books = load()["books"]
    with app.LOCK:
        live = {i["id"] for i in app.view_library()["items"]} if app.CAT else set()
    out = []
    for b in books:
        ids = [k["id"] for p in b["pages"] for k in p["ph"] if k["id"] in live]
        made = b.get("made")
        out.append({"id": b["id"], "title": b["title"], "sub": b["sub"], "pages": len(b["pages"]), "photos": len(set(ids)), "cover": ids[0] if ids else None,
                    "at": b["at"], "made": made and dict(made, name=os.path.basename(made["path"]), here=os.path.isfile(made["path"]), old=made["rev"] != b["rev"])})
    return sorted(out, key=lambda b: -b["at"])


def save(app, p):
    """Ulozi knihu, jak ji ma clovek pred sebou. rev hlida, ze ji mezitim nikdo nezmenil jinde."""
    with LOCK:
        data = load()
        b = _find(data, p.get("id"))
        if p.get("rev") != b["rev"]:
            raise BookError("Fotokniha se mezitím změnila jinde, načti ji znovu")
        try:
            pages = [_clean_page(x) for x in p["pages"]][:2 * MOST] if "pages" in p else b["pages"]
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            raise BookError("Neplatná stránka fotoknihy") from e
        _settings(p, b)
        b["pages"] = pages or [{"ph": []}]
        if "out" in p:
            b["out"] = [i for i in p["out"] if type(i) is int][:MOST_SOURCE]
        b.update(rev=b["rev"] + 1, at=int(time.time()))
        _save(app, data)
        return {"rev": b["rev"]}


def again(app, p):
    """Rozlozi stejne fotky znovu, treba hustsi; uprava stranek se tim zahodi, titulni strana zustane."""
    with LOCK:
        b = _settings(p, dict(_find(load(), p.get("id"))))
    ids = [k["id"] for page in b["pages"][1:] for k in page["ph"]]
    shots = _shots(app, _ids(ids)) if ids else []
    return dict(_view(app, dict(b, pages=b["pages"][:1] + _pages(b, shots))), lost=0)


def add(app, p):
    """Prida fotky do knihy na vlastni stranky, zarazene podle casu. Co uz v ni je, se neopakuje."""
    with LOCK:
        data = load()
        b = _find(data, p.get("book"))
        have = {k["id"] for page in b["pages"][1:] for k in page["ph"]}
        shots = [k for k in _shots(app, _ids(p.get("ids"), MOST)) if k.id not in have]
        if len(have) + len(shots) > 2 * MOST:
            raise BookError("Tolik fotek se do jedné knihy nevejde")
        if shots:
            facts, (w, h) = Facts(app, have, dict(b, ages=False)), FORMATS[b["format"]]
            begins = [min((facts.live[k["id"]]["s"] for k in page["ph"] if k["id"] in facts.live and facts.live[k["id"]]["s"] is not None), default=None) for page in b["pages"]]
            for group in paginate(shots, b["density"], w / h):
                s, at = group[0].s, len(begins)
                if s is not None:       # za posledni stranku, ktera zacina driv
                    at = next((n for n in range(len(begins) - 1, 0, -1) if begins[n] is not None and begins[n] <= s), 0) + 1
                b["pages"].insert(at, {"ph": [{"id": k.id} for k in group]})
                begins.insert(at, s)
            new = {k.id for k in shots}
            b.update(src=list(dict.fromkeys(b["src"] + [k.id for k in shots]))[-MOST_SOURCE:], out=[i for i in b["out"] if i not in new], rev=b["rev"] + 1, at=int(time.time()))
            _save(app, data)
        return {"id": b["id"], "added": len(shots)}


def offer(app, p):
    """Fotky na vymenu: nejdriv ty, ze kterych se kniha sklada, pak ostatni z podobne doby. Nejblizsi v case prvni."""
    with LOCK:
        b = _find(load(), p.get("id"))
    used = {i for i in p.get("used") or () if type(i) is int}
    s = p.get("s") if type(p.get("s")) in (int, float) else None
    with app.LOCK:
        lib, rows = app.view_library(), app.CAT.tables["content"]
        src = set(b["src"])
        photos = [i for i in lib["items"] if not i.get("v") and i["id"] not in used and not app.is_screenshot(rows[i["id"]])]
        hidden = {c for a in lib["albums"] if a["hidden"] for c in a["ids"]}
    far = lambda i: abs(i["s"] - s) if s is not None and i["s"] is not None else 1e12
    out = set(b["out"])
    first = sorted((i for i in photos if i["id"] in src), key=lambda i: (i["id"] in out, far(i), i["id"]))[:48]
    near = sorted((i for i in photos if i["id"] not in src and i["id"] not in hidden and far(i) <= 60 * 86400 and i["u"] == lib["me"]),
                  key=lambda i: (far(i), i["id"]))[:24]
    return {"ids": [i["id"] for i in first], "near": [i["id"] for i in near]}


# ======================= fotky pro tisk =======================
def _folder(app):
    path = os.path.join(app.CACHE_DIR, "book")
    os.makedirs(path, exist_ok=True)
    return path


def _tidy(folder):
    """Fotky nactene pro tisk zustavaji, aby se pri opakovani necetly znovu; nejstarsi se mazou."""
    files = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.startswith("p") and os.path.isfile(path):
            st = os.stat(path)
            files.append((st.st_mtime, st.st_size, path))
    left = sum(f[1] for f in files)
    for _, size, path in sorted(files):
        if left <= CACHE_MOST:
            break
        os.remove(path)
        left -= size


def profile(raw):
    """Useky JPEG s barevnym profilem. Soubor muze byt jen zacatek fotky."""
    out, at = b"", 2
    while raw[:2] == b"\xff\xd8" and at + 4 <= len(raw) and raw[at] == 0xFF and raw[at + 1] != 0xDA:
        end = at + 2 + struct.unpack_from(">H", raw, at + 2)[0]
        if raw[at + 1] == 0xE2 and raw[at + 4:at + 16] == b"ICC_PROFILE\0" and end <= len(raw):
            out += raw[at:end]
        at = end
    return out


class _Work(dict):
    """Rozdelana fotka pro photo_edit.fetch(); zavrena je, jakmile o ni prohlizec nestoji."""
    gone = staticmethod(lambda: False)

    def __getitem__(self, k):
        return self.gone() if k == "closed" else dict.__getitem__(self, k)


def _original(app, c, gone):
    """(soubor, dotocit o) v plne velikosti; None, kdyz ji nejde pouzit a musi stacit mensi verze."""
    with tempfile.TemporaryDirectory(dir=_folder(app)) as tmp:
        job = _Work(dir=tmp, stop=None, busy=0, proc=None, id="")
        job.gone = gone
        try:
            photo_edit.fetch(app, job, c)
        except photo_edit.EditError:        # HEIC bez doplnku, nebo format, ktery prohlizec neumi
            return None
        if job["edited"]:                   # orez nebo filtr z mobilu je jen v mensi verzi
            return None
        with open(os.path.join(tmp, "source.jpg"), "rb") as f:
            return f.read(), job["rotate"]


def _screen(app, c, gone):
    """Mensi verze. Monument z ni vynechava barevny profil, tak se doplni z originalu, jinak by fotky z mobilu vysly mdle."""
    st, hd, raw = app.dev_request(app.image_path(c["id"], "fs"), timeout=60)
    if st == 404:
        raise BookError("Fotku se nepodařilo načíst")
    if st != 200 or not raw or not hd.get("content-type", "").startswith("image/"):     # po zahlceni chodi chvili 400 nebo stranka s chybou
        raise Silent
    if (c.get("filename") or "").lower().endswith((".jpg", ".jpeg")) and not c.get("edited") and raw[:3] == b"\xff\xd8\xff" and not profile(raw):
        with app.open_original(c["id"], 0, HEADER - 1, gone) as r:
            icc = profile(r.read())
        raw = raw[:2] + icc + raw[2:]
    return raw


def photo(app, q, gone):
    """(HTTP stav, telo, typ, hlavicky) fotky, ktera ma mit delsi stranu aspon px bodu."""
    try:
        cid, px = int(q["id"]), float(q["px"])
        c = photo_edit.row(app, cid)
    except (KeyError, ValueError):
        return 404, {"error": "Fotku se nepodařilo načíst"}, "application/json", None
    long, name = max(c.get("width") or 0, c.get("height") or 0), (c.get("filename") or "").lower()
    full = px * ENOUGH > FS and long > FS * 1.1 and not name.endswith(photo_edit.RAW) and (photo_turns.heif_ready() or not name.endswith(photo_turns.HEIF))
    stem = "p{}_{}_{}_".format(cid, c.get("rv") or 0, c.get("filesize") or 0)
    folder = _folder(app)

    def have(kinds):
        for file in os.listdir(folder):
            m = re.fullmatch(re.escape(stem) + "([{}])(\\d+)".format(kinds), file)
            if m:
                path = os.path.join(folder, file)
                with open(path, "rb") as f:
                    raw = f.read()
                os.utime(path)
                return raw, int(m[2]), m[1]

    def keep(kind, raw, turn=0):
        """o = original, f = mensi verze, l = mensi verze, protoze original pouzit nejde a nema se cist znovu"""
        path = os.path.join(folder, stem + kind + str(turn))
        with open(path + ".tmp", "wb") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
        _tidy(folder)
        return raw, turn, kind

    def read():
        if app.WATCH.holds() or app.REST.resting():
            raise Silent
        got = full and _original(app, c, gone)
        if got:
            return keep("o", *got)
        small = have("f")
        return keep("l" if full else "f", small[0] if small else _screen(app, c, gone))
    try:
        found = have("ol" if full else "olf")
        if not found:
            with READ:
                if gone():
                    raise InterruptedError
                found = read()
                time.sleep(PAUSE)
    except BookError as e:
        return 404, {"error": str(e)}, "application/json", None
    except (Silent, OSError):           # i chyby HTTP a zavrene spojeni
        return 503, b"", "text/plain", None
    raw, turn, kind = found
    mime = "image/png" if raw[:4] == b"\x89PNG" else "image/webp" if raw[:4] == b"RIFF" else "image/jpeg"
    return 200, raw, mime, {"Cache-Control": "no-store", "X-Turn": str(turn), "X-Long": str(long), "X-Full": str(int(kind == "o"))}


# ======================= PDF =======================
def making():
    """Prave vznikajici PDF, nebo None."""
    j = JOB
    return j if j and time.time() - j["beat"] < IDLE else None


def _drop():
    global JOB
    with MAKING:
        if JOB:
            JOB["file"].close()
            shutil.rmtree(JOB["dir"], ignore_errors=True)
        JOB = None


def begin(app, p):
    global JOB
    folder = str(p.get("dir") or "").strip()
    if not os.path.isabs(folder):
        raise BookError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
    if app.existing_parent(folder) is None:
        raise BookError("Tenhle disk tu není")
    with LOCK:
        b = _find(load(), p.get("id"))
    if p.get("rev") != b["rev"]:
        raise BookError("Fotokniha se mezitím změnila jinde, načti ji znovu")
    with MAKING:
        if making():
            raise BookError("Jedna fotokniha se právě vytváří")
        _drop()
        tmp = tempfile.mkdtemp(prefix="pdf", dir=_folder(app))
        f = open(os.path.join(tmp, "book.pdf"), "wb")
        JOB = {"id": os.urandom(8).hex(), "book": b["id"], "rev": b["rev"], "title": b["title"], "dir": tmp, "file": f, "folder": os.path.normpath(folder), "total": len(b["pages"]),
               "done": 0, "beat": time.time(), "pdf": Pdf(f, FORMATS[b["format"]], BLEED if p.get("bleed") else 0.0, b["title"])}
        return {"job": JOB["id"]}


def _job(jid):
    if not JOB or JOB["id"] != jid:
        raise BookError("Vytváření PDF se mezitím přerušilo, spusť ho znovu")
    JOB["beat"] = time.time()
    return JOB


def page(q, raw):
    """Jedna stranka: 4 bajty delka popisu, popis v JSON a za nim data obrazku a textu."""
    with MAKING:
        job, n = _job(q.get("job")), int(q.get("n", -1))
        if n < job["done"]:             # prohlizec posila znovu, protoze nedostal odpoved
            return {"done": job["done"]}
        if n != job["done"] or n >= job["total"] or not 4 < len(raw) <= MOST_PAGE:
            raise BookError("Neplatná stránka fotoknihy")
        try:
            at = 4 + struct.unpack_from(">I", raw)[0]
            d = json.loads(raw[4:at].decode("utf-8"))
            images, masks = [], []
            for kind, rows in (("images", images), ("masks", masks)):
                for k in d[kind]:
                    part, at = raw[at:at + k["len"]], at + k["len"]
                    size = [float(k[x]) for x in "xywh"] + [int(k["pw"]), int(k["ph"])]
                    if len(part) != k["len"] or kind == "images" and part[:3] != b"\xff\xd8\xff" or not all(map(math.isfinite, size)) or min(size[4:]) < 1:
                        raise ValueError
                    rows.append(tuple(size) + ((part,) if kind == "images" else (_rgb(k["c"]), part)))
            job["pdf"].page(_rgb(d["bg"]), images, masks)
        except (KeyError, TypeError, ValueError, struct.error) as e:
            raise BookError("Neplatná stránka fotoknihy") from e
        except OSError as e:
            _drop()
            raise BookError("Na disku není dost místa") from e
        job["done"] += 1
        return {"done": job["done"]}


def _rgb(c):
    if not re.fullmatch(r"#[0-9a-f]{6}", c):
        raise ValueError
    return tuple(int(c[k:k + 2], 16) for k in (1, 3, 5))


def finish(app, p):
    with MAKING:
        job = _job(p.get("job"))
        if job["done"] != job["total"]:
            raise BookError("Ve fotoknize ještě chybí stránky")
        try:
            job["pdf"].finish()
            job["file"].close()
            os.makedirs(job["folder"], exist_ok=True)
            path = highlights.free_name(job["folder"], app.safe_folder(job["title"]) or "Fotokniha", ".pdf")
            shutil.copyfile(os.path.join(job["dir"], "book.pdf"), path)
        except OSError as e:
            raise BookError("Do složky nejde zapisovat") from e
        finally:
            _drop()
        made = {"path": path, "size": os.path.getsize(path), "at": int(time.time()), "rev": job["rev"]}
        with LOCK:
            data = load()
            for b in data["books"]:
                if b["id"] == job["book"]:
                    b["made"] = made
                    _save(app, data)
        return dict(made, name=os.path.basename(path), pages=job["total"])


def pdf_of(bid):
    """Cesta k hotovemu PDF knihy; jinou cestu si stranka ani telefon rict nemuze."""
    with LOCK:
        made = _find(load(), bid).get("made")
    if not made or not os.path.isfile(made["path"]):
        raise BookError("PDF už na disku není, vytvoř ho znovu")
    return made["path"]


# ======================= stranka =======================
def act(app, p):
    do = p.get("do")
    if do == "list":
        return {"books": brief(app), "dir": os.path.join(os.path.expanduser("~"), "Documents")}
    if do == "new":
        return create(app, p)
    if do == "open":
        with LOCK:
            b = _find(load(), p.get("id"))
        return _view(app, b)
    if do == "look":
        with LOCK:
            b = _settings(p, dict(_find(load(), p.get("id"))))
        try:
            return {"looks": look(app, b, [_clean_page(x) for x in p["pages"]], p["at"])}
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            raise BookError("Neplatná stránka fotoknihy") from e
    if do == "save":
        return save(app, p)
    if do == "again":
        return again(app, p)
    if do == "add":
        return add(app, p)
    if do == "offer":
        return offer(app, p)
    if do == "delete":          # hotove PDF na disku zustane
        with LOCK:
            data = load()
            data["books"].remove(_find(data, p.get("id")))
            _save(app, data)
        return {"ok": True}
    if do == "pdf":
        return begin(app, p)
    if do == "pdf_done":
        return finish(app, p)
    if do == "pdf_stop":
        with MAKING:
            if JOB and JOB["id"] == p.get("job"):
                _drop()
        return {"ok": True}
    raise BookError("Neznámá akce")


def post(app, path, p):
    if path == "/api/book":
        return act(app, p)
    if path == "/api/book_open":
        made = pdf_of(p.get("id"))
        app.open_folder(os.path.dirname(made) if p.get("folder") else made)
        return {"ok": True}
    return None
