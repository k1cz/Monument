# -*- coding: utf-8 -*-
"""
Porozumeni ceskemu dotazu: "Anicka ve 3 letech na plazi" -> clovek, jeho vek a to, co ma byt na fotce.

Tenhle soubor jen cte text. Zna sklonovani jmen, domacke podoby, preklepy, psani bez hacku a carek, vek slovem i cislem, obdobi a mista
z knihovny. Nehada potichu: u kazde casti rekne, ze ktereho kusu dotazu je (at = od, do ve znacich), takze ji clovek muze odebrat nebo zmenit,
a na cem si jisty neni, vrati jen jako otazku (hints). Cemu nerozumi, zustane v "content" a hleda se podle obrazu a textu.
Co je v uvozovkach, je vzdycky obsah. Fotky podle vysledku vybira find_people.py.
"""
import calendar
import datetime
import re
import unicodedata


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s).lower() if not unicodedata.combining(c))


def words(s):
    return re.findall(r"[^\W_]+", fold(s))


# ======================= tvary slov =======================
SOFT = "szcjr"          # po techhle je koncove e bezne (Tomase, Lukasi), jinde jen osloveni (Jane, Petre)
GIRLS = {"dagmar", "ester", "miriam", "karin", "ingrid", "nikol", "carmen", "elen", "ellen", "iris", "rut", "isabel", "izabel", "karmen", "margaret"}
SPECIAL = {"deti": ("det", "detem", "detmi", "detech"), "rodice": ("rodicu", "rodicum", "rodici", "rodicich"), "dite": ("ditete", "diteti", "ditetem"),
           "pritel": ("prateli", "pratele"), "pratele": ("pratel", "pratelum", "prateli", "pratelich"), "kun": ("kone", "koni", "konich", "konem"),
           "pes": ("psi", "psu", "psum", "psech")}


def forms(w):
    """{tvar: 1 bezny, 2 vzacny nebo dvojznacny} k prvnimu padu bez hacku a carek."""
    out = {}

    def add(stem, ends, rank=1):
        for e in ends.split():
            out.setdefault(stem + e.replace("-", ""), rank)
    last, stem = w[-1:], w[:-1]
    if len(w) < 2:
        return {w: 1}
    if w in GIRLS:
        add(w, "y e i u o")
    elif last == "a":
        add(stem, "y i e u o ou ovi am ach ami")
        soft = {"k": "c", "h": "z", "g": "z"}.get(stem[-1:])
        if stem.endswith("ch"):
            add(stem[:-2] + "s", "e")
        elif soft:
            add(stem[:-1] + soft, "e")
    elif last == "e":
        add(stem, "i u im ich emi ete eti etem")
    elif last in "iy":
        add(w, "ho mu m")
        add(stem, "eho emu em ou e a ych ymi")
    elif last in "ou":
        add(stem, "a u e ovi em")
    else:
        for s in [w] + ([w[:-2] + last] if w[-2] == "e" and len(w) > 2 else []):        # Marek -> Marka
            add(s, "a ovi em" + (" e i" if last in SOFT else "") + (" i" if last in "lnt" else ""))
            add(s, "u e i y", 2)
            if s is not w or last in "kg":
                add(s, "u")
    for f in SPECIAL.get(w, ()):
        out[f] = 1
    out[w] = 0
    return out


# domacke podoby; kazdy radek jsou podoby tehoz jmena
SAME = [row.split() for row in """
anna anicka andulka anca ancka anca andula aninka anicek
jan honza honzik jenda jenik honzicek jenicek
jana janicka janca
josef pepa pepik pepicek jozka joza jozef
jakub kuba kubik kubicek
petr peta petrik petulka pitrs
petra petruska peta petulka petka
tomas tom tomik tomasek
matej matejka mata matejicek
matyas maty matysek matyasek
vojtech vojta vojtik vojtisek
ondrej ondra ondrasek
lukas luky lukasek luki
martin martinek
martina maja martinka
marie maruska marenka majka majda manka mana marijanka
katerina katka kata kacka kaca kacenka katuska
tereza terka terezka teri
eliska eli elis elisek
veronika verca verka veruska nika
barbora bara baruska barca borka
lucie lucka lucinka luca
alzbeta bety betka betuska eliza
karolina kaja karolinka
karel kaja karlik karlicek
frantisek franta fanda frantik
antonin tonda tonik toncek
jiri jirka jirik jura jiricek
jaroslav jarda jara
miroslav mirek mira
vaclav vasek vena vasik
vladimir vlada vladik
zdenek zdenda zdenecek
stanislav standa stanik
ladislav lada ladik
michal misa misak michalek
michaela misa misicka
daniel dan danek danecek
daniela dana danca danicka
david davidek dejv
filip fila filipek
adam adamek ada
stepan stepa stepanek
simon simi simonek
dominik domca dominicek
radek radecek rada
pavel pavlik pavlicek
pavla pavlinka pavlina
hana hanka hanicka
helena helca helenka
ivana iva ivanka ivca
eva evicka evca evka evinka
zuzana zuzka zuza zuzanka
monika moni monca
kristyna tyna kika kristynka tynka
natalie naty natalka
adela adelka ada
sofie sofinka zofie zofka
magdalena magda majda
alena alenka ala
lenka lenicka
jitka jitunka
viktorie viki viktorka
viktor viki vik viktorek
ema emma emicka
amalie amalka ama
rozalie rozalka roza
julie julinka julca
nikola niki nikolka
alexandr alex sasa
alexandra alex sasa
sebastian seba
samuel sam samik samko
robert robik
roman romca romanek
milan milanek
marek marecek
""".strip().split("\n")]

NAMES = {f for row in SAME for w in row if len(w) > 2 for f in forms(w)}

ROLES = set("dcera syn manzel manzelka maminka mamka mama tatinek tata tatka babicka babi deda dedecek teta strejda stryc bratr sestra vnuk vnucka neter "
            "synovec bratranec sestrenice svagr svagrova tchan tchyne zet snacha prababicka pradeda kmotr kmotra dcerka synek deda".split())
# obycejna slova, ktera vypadaji jako jmeno nebo obec; platne az s velkym pismenem
COMMON = set("kvety kvetu kvetem kvete lev lva lvem lvi jaro jara jare ruze ruzi ruzich maly mala male malou most mostu mostem moste tabor tabore taboru hora hory hore "
             "horach horou lom lomu brod les lesa lese lesy pisek pisku piskem louka louky louce zahrada zahrady zahrade park parku centrum dub dubu vila ves vesnice namesti "
             "hrad hradu hrade zamek zamku reka reky rece skala skaly sama sami samo dana dane bila bile cerna cerne stara stare nova nove dolni horni radnice kolo kola kole "
             "sport mlyn mlyna studanka lhota sad sadu luka bor boru chata chate domek dum dome skola skole vitr sira raj raji svetla svetle hranice doly kout vrch "
             "koupani pole bazen bazenu".split())
FILLER = set("fotka fotky fotek fotkach fotku fotografie fotografii obrazek obrazky snimek snimky ukaz ukazat ukazte najdi najit hledej hledat chci kde kdyz kdy jak je jsou "
             "byl byla bylo byli byly mi ji jim mu ho spolu spolecne dohromady vsechny vsechno vsech prosim".split())
PREP = set("v ve na s se z ze u do o od pri pred za po nad pod k ke ku bez".split())
CASED = set("bez od do u z ze s se k ke vedle".split())
JOIN = {"a", "i", "nebo", "anebo", "ci", "plus", "-"}

# ======================= cisla, vek a obdobi =======================
NUMBERS = {}
for _n, _row in enumerate("""nula nul
jeden jedna jedno jednoho jednom jedne jednim jednu
dva dve dvou dvema
tri trech trem tremi
ctyri ctyrech ctyrem ctyr
pet peti
sest sesti
sedm sedmi
osm osmi
devet deviti
deset deseti
jedenact jedenacti
dvanact dvanacti
trinact trinacti
ctrnact ctrnacti
patnact patnacti
sestnact sestnacti
sedmnact sedmnacti
osmnact osmnacti
devatenact devatenacti
dvacet dvaceti""".split("\n")):
    NUMBERS.update((_w, _n) for _w in _row.split())
for _n, _w in enumerate("tricet ctyricet padesat sedesat sedmdesat osmdesat devadesat".split(), 3):
    NUMBERS[_w] = NUMBERS[_w + "i"] = 10 * _n
STEMS = {"jedno": 1, "dvou": 2, "tri": 3, "ctyr": 4, "roc": 1}
STEMS.update((w, n) for w, n in NUMBERS.items() if n >= 5 and w.endswith("i"))
ORDINALS = {}
for _n, _row in enumerate("prvn druh tret ctvrt pat sest sedm osm devat desat jedenact dvanact trinact ctrnact patnact sestnact sedmnact osmnact devatenact dvacat".split(), 1):
    for _e in "i e y ych ich im ym imi ymi".split():
        ORDINALS[_row + _e] = _n
DECADES = {"padesat": 1950, "sedesat": 1960, "sedmdesat": 1970, "osmdesat": 1980, "devadesat": 1990}


def _alt(ws):
    return "(?:" + "|".join(sorted(ws, key=len, reverse=True)) + ")"


_Y = r"(?:letech|letem|letum|lety|leta|let|rocich|rokem|rokum|roky|roku|roce|rok|r)"
_M = r"(?:mesicich|mesicem|mesicum|mesice|mesicu|mesici|mesic|mes)"
_UNITS = "letech rocich rokem mesicich mesicem mesice mesicu mesici mesic".split()
_N = r"(?:\d{1,3}(?:,\d)?\.?|" + _alt(NUMBERS) + ")"
_YEAR = r"(?:18[5-9]\d|19\d\d|20\d\d)"
MONTHS = {}
for _n, _row in enumerate("""leden ledna lednu lednem ledne
unor unora unoru unorem
brezen brezna breznu breznem
duben dubna dubnu dubnem
kveten kvetna kvetnu kvetnem
cerven cervna cervnu cervnem
cervenec cervence cervenci cervencem
srpen srpna srpnu srpnem
zari
rijen rijna rijnu rijnem
listopad listopadu listopadem
prosinec prosince prosinci prosincem""".split("\n"), 1):
    MONTHS.update((_w, _n) for _w in _row.split())
SEASONS = {"jar": [3, 4, 5], "let": [6, 7, 8], "pod": [9, 10, 11], "zim": [12, 1, 2]}
STAGES = [(r"novorozen\w*", 0, 0), (r"mimin\w*|kojen\w*", 0, 11), (r"batol\w*", 12, 35), (r"mal[aeyi]|malinka|malinky|malicka|malicky", 0, 71), (r"dit[ei]\w*|det[iem]\w*|holcicka|holka|kluk", 0, 179),
          (r"skola[ck]\w*", 72, 179), (r"pubert\w*", 144, 215), (r"dospel\w*", 216, None)]


def _num(w):
    w = w.rstrip(".")
    return NUMBERS[w] if w in NUMBERS else float(w.replace(",", ".")) if "," in w else int(w)


def _months(n, unit):
    """Cele ukoncene mesice (od, do) pro "ve 3 letech" ci "v 6 mesicich"; pulrok ma okoli, na mesic presne ho nikdo nemysli."""
    if unit[0] == "m":
        return int(n), int(n)
    return (int(n) * 12, int(n) * 12 + 11) if n == int(n) else (int(n * 12) - 1, int(n * 12) + 1)


def _year(a, b=None):
    return {"from": "{:04d}-01-01".format(a), "to": "{:04d}-12-31".format(b or a)}


def _month(y, m):
    return {"from": "{:04d}-{:02d}-01".format(y, m), "to": "{:04d}-{:02d}-{:02d}".format(y, m, calendar.monthrange(y, m)[1])}


def _patterns():
    """[(vyraz, funkce(shoda, dnesek) -> cast nebo None)] v poradi, v jakem se zkousi."""
    rows = []

    def rule(pattern, fn):
        rows.append((re.compile(r"(?<!\S)(?:" + pattern + r")(?!\S)"), fn))

    def age(a, b, **kw):
        return None if (a or 0) > 1320 or b is not None and b < (a or 0) else dict({"kind": "age", "from": a, "to": b}, **kw)
    rule(r"(?:ve? )?(?P<t>[5-9])0\. letech?|(?:ve? )?(?P<s>" + _alt(DECADES) + r")ych letech?", lambda m, d: dict(_year(*(lambda a: (a, a + 9))(1900 + 10 * int(m["t"]) if m["t"] else DECADES[m["s"]])), kind="date"))
    # pred 3 lety neni vek, ale kdy
    rule(r"pred (?P<n>" + _N + r") (?:lety|roky|rokem)", lambda m, d: age(0, _num(m["n"]) * 12 - 1) if m["n"].endswith(".") else
         dict(_year(d.year - int(_num(m["n"]))), kind="date"))
    rule(r"pred rokem", lambda m, d: dict(_year(d.year - 1), kind="date"))

    def ago(m, d):
        k = d.year * 12 + d.month - 1 - (int(_num(m["n"])) if m["n"] else 1)
        return dict(_month(k // 12, k % 12 + 1), kind="date")
    rule(r"pred (?:(?P<n>" + _N + r") )?(?:mesici|mesicem)", ago)
    rule(r"minuly mesic|minuleho mesice|(?P<n>\b\B)", ago)
    # narozeniny
    rule(r"(?:(?:na|o|k|v den) )?(?P<n>\d{1,3}\.?|" + _alt(ORDINALS) + r") narozenin\w*",
         lambda m, d: {"kind": "birthday", "n": ORDINALS[m["n"]] if m["n"] in ORDINALS else int(m["n"].rstrip("."))})

    # vek
    def span(m, d):
        a, b, u = _num(m["a"]), _num(m["b"]), m["u"] or ""
        ua = m["ua"] or u
        return age(_months(a, ua)[0], _months(b, u)[1]) if (a, ua[:1] != "m") < (b, True) else None
    rule(r"(?:ve? veku )?(?:(?:od|mezi|ve?) )?(?P<a>" + _N + r")(?: (?P<ua>" + _Y + "|" + _M + r"))? (?:-|do|a|az) (?P<b>" + _N + r") (?P<u>" + _Y + "|" + _M + ")", span)
    rule(r"(?:ve? veku )?(?P<w>do|pod|mladsi nez|od|nad|starsi nez) (?P<n>" + _N + r") (?P<u>" + _Y + "|" + _M + ")",
         lambda m, d: age(0, _months(_num(m["n"]), m["u"])[0] - 1) if m["w"] in ("do", "pod", "mladsi nez") else age(_months(_num(m["n"]), m["u"])[0], None))
    rule(r"(?:(?:ve?|veku) )*rok(?:u|ce|em)? a pul|(?:(?:ve?|veku) )*roce a pul|(?:ve? )?puldruh\w+ rok[ue]?", lambda m, d: age(17, 19))
    rule(r"(?:(?:ve?|veku) )*(?P<n>" + _N + r") a pul(?: " + _Y + ")?", lambda m, d: age(*_months(_num(m["n"]) + .5, "r")))
    rule(r"(?:(?:ve?|veku) )*pul (?:roku|roce)|(?:ve? )?pulro(?:ku|ce)", lambda m, d: age(5, 7))
    rule(r"(?:ve? )?pulrocni\w*|pulleta\w*", lambda m, d: age(5, 7, adj=True))
    rule(r"(?P<v>ve? )?(?:veku )?(?P<n>" + _N + r") (?P<u>" + _Y + "|" + _M + r")(?: star\w+)?", lambda m, d: age(*_months(_num(m["n"]), m["u"]), **({} if m["v"] else {"bare": True})))
    rule(r"ve? (?:roce|roku)(?! " + _YEAR + ")", lambda m, d: age(12, 23))
    rule(r"(?P<n>\d{1,3}) ?-? ?(?P<u>let|rocn|mesicn)(?:y|a|e|i|eho|iho|ou|emu|imu|em|im|ym|ymi|ych)", lambda m, d: age(*_months(int(m["n"]), m["u"]), adj=True))
    rule(r"(?P<n>" + _alt(STEMS) + r")(?P<u>let|rocn|mesicn)(?:y|a|e|i|eho|iho|ou|emu|imu|em|im|ym|ymi|ych)", lambda m, d: age(*_months(STEMS[m["n"]], m["u"]), adj=True))
    rule(r"rocni(?:ho|mu|m)?", lambda m, d: age(12, 23, adj=True))
    rule(r"ve? (?:\d{1,2}|" + _alt(NUMBERS) + r") tyd\w+|po (?:narozeni|porodu)", lambda m, d: age(0, 0 if m[0].startswith("po") else 2))
    rule(r"v (?P<s>puberte|detstvi|dospelosti)", lambda m, d: {"p": age(144, 215), "d": age(0, 179)}[m["s"][0]] if m["s"] != "dospelosti" else age(216, None))
    for pattern, a, b in STAGES:
        rule(r"(?:jako|coby) (?:(?:jeste )?mal\w+ )?(?:" + pattern + r")(?: (?:holk|holcick|kluk|kluc|dit)\w*)?", lambda m, d, a=a, b=b: age(a, b, stage=True))

    # kdy
    def when(**kw):
        return dict(kw, kind="date")
    y = "(?P<y>" + _YEAR + ")"
    rule(r"(?:(?:od|mezi|ve?) )?(?:(?:roku|rokem|roky|lety|letech|roce) )?(?P<a>" + _YEAR + r") (?:-|do|az|a) (?:(?:roku|rokem) )?(?P<b>" + _YEAR + ")",
         lambda m, d: None if int(m["a"]) > int(m["b"]) or m[0].startswith(_YEAR) and " a " in m[0] else when(**_year(int(m["a"]), int(m["b"]))))
    rule(r"(?P<w>od|po|do|pred) (?:(?:roku|roce|rokem) )?" + y, lambda m, d: when(**{"od": {"from": m["y"] + "-01-01"}, "po": {"from": str(int(m["y"]) + 1) + "-01-01"},
                                                                                  "do": {"to": m["y"] + "-12-31"}, "pred": {"to": str(int(m["y"]) - 1) + "-12-31"}}[m["w"]]))

    def month(m, d):
        k = MONTHS[m["m"]]
        day = m["d"] and int(m["d"].rstrip("."))
        if day and day > calendar.monthrange(int(m["y"] or 2024), k)[1]:
            return None
        if day and m["y"]:
            one = "{}-{:02d}-{:02d}".format(m["y"], k, day)
            return when(**{"from": one, "to": one})
        if day:
            return when(days=["{:02d}-{:02d}".format(k, day)] * 2)
        return when(**_month(int(m["y"]), k)) if m["y"] else when(months=[k])
    rule(r"(?:ve? )?(?:(?P<d>\d{1,2}\.) )?(?P<m>" + _alt(MONTHS) + r")(?: (?:roku )?" + y + ")?", month)
    rule(r"(?:ve? )?(?:(?:roce|roku|rok|r) )?" + y, lambda m, d: when(**_year(int(m["y"]))))
    for pattern, back in ((r"letos|tento rok|tenhle rok", 0), (r"v?loni|minuly rok|minuleho roku", 1), (r"predloni", 2)):
        rule(pattern, lambda m, d, back=back: when(**_year(d.year - back)))
    rule(r"(?:tento|tenhle) mesic", lambda m, d: when(**_month(d.year, d.month)))
    for pattern, a, b in ((r"dnes", 0, 0), (r"vcera", 1, 1), (r"(?:minuly|posledni) tyden", 7, 0)):
        rule(pattern, lambda m, d, a=a, b=b: when(**{"from": (d - datetime.timedelta(a)).isoformat(), "to": (d - datetime.timedelta(b)).isoformat()}))
    rule(r"(?:v (?P<a>let|zim)e|na (?P<b>jar)e|na (?P<c>pod)zim)", lambda m, d: when(months=SEASONS[m["a"] or m["b"] or m["c"]]))
    rule(r"(?P<a>leto|zima|jaro|podzim)(?= (?:" + _YEAR + r"|loni|vloni|letos|predloni))", lambda m, d: when(months=SEASONS[m["a"][:3]]))
    rule(r"(?:(?:na|o) )?vanoc(?:e|ich)|(?:(?:na|o) )?vanocnich svatcich", lambda m, d: when(days=["12-22", "12-27"]))
    rule(r"(?:na )?stedry den", lambda m, d: when(days=["12-24", "12-24"]))
    rule(r"na silvestra", lambda m, d: when(days=["12-31", "01-01"]))
    rule(r"vide(?:o|a|i|u|em|ich|im)", lambda m, d: {"kind": "type", "value": "video"})
    rule(r"(?:v )?oblibene|oblibenych", lambda m, d: {"kind": "fav"})
    return rows


PATTERNS = _patterns()


def _near(a, b, most=1):
    """Lisi se slova nejvys o tolik preklepu (pismeno navic, chybi, jine, prohozena dve sousedni)?"""
    if abs(len(a) - len(b)) > most:
        return False
    two, one = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            v = min(one[j] + 1, row[-1] + 1, one[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                v = min(v, two[j - 2] + 1)
            row.append(v)
        if min(row) > most:
            return False
        two, one = one, row
    return one[-1] <= most


# ======================= co je v knihovne =======================
def _place_key(w):
    """Praha, Praze i Prahou na stejny klic."""
    w = re.sub(r"(?:ami|ach|ich|ech|ych|ymi|ou|em|um|emu|eho|ym|[aeiouy])$", "", w) if len(w) > 3 else w
    return w[:-1] + {"g": "z", "h": "z", "k": "c"}.get(w[-1:], w[-1:])


class World:
    """Lide, mista a stitky pripravene k hledani v dotazu.

    people: [{"id", "name", "nicks": [prezdivky], "n": kolik ma fotek}], places: {nazev: cokoliv}, tags: [nazvy]"""

    def __init__(self, people, places=(), tags=()):
        self.people = {p["id"]: p for p in people}
        self.tags = {f for t in tags for w in words(t) for f in forms(w)}
        self.single = {}        # tvar slova -> [(osoba, cislo slova ve jmene, poradi)]
        self.whole = {}         # cela prezdivka po slovech -> [osoba]
        for p in people:
            name = words(p["name"])
            for i, w in enumerate(name):
                if len(w) < 2:
                    continue
                for f, rank in forms(w).items():
                    self._add(f, p["id"], i, rank)
                for row in SAME:
                    if w in row:
                        for other in row:
                            for f, rank in forms(other).items() if other != w else ():
                                self._add(f, p["id"], i, 3 + rank)
            for nick in p.get("nicks") or ():
                ws = words(nick)
                if len(ws) == 1:
                    for f, rank in forms(ws[0]).items():
                        self._add(f, p["id"], -1, rank and rank - .5)
                elif ws:
                    self.whole.setdefault(len(ws), []).append((p["id"], [forms(w) for w in ws]))
        self.places = {}        # klic prvniho slova -> [(klice slov, slova, nazev, hodnota)]
        for name, value in dict(places).items():
            ws = words(name)
            keys = [{_place_key(f) for f in forms(w)} | {_place_key(w)} for w in ws]
            for k in keys[0] if keys else ():
                self.places.setdefault(k, []).append((keys, ws, name, value))

    def _add(self, form, pid, i, rank):
        if len(form) > 1:
            self.single.setdefault(form, []).append((pid, i, rank))

    def exact(self, ws):
        """Jeden clovek, ktery se jmenuje presne takhle."""
        got = [i for i, p in self.people.items() if words(p["name"]) == ws]
        return got[0] if len(got) == 1 else None


class _Token:
    def __init__(self, m, q):
        raw = m.group(0)
        self.s, self.e, self.quoted = m.start(), m.end(), raw[0] in '"„“'
        self.raw, self.f = raw.strip('"„“”'), fold(raw.strip('"„“”'))
        self.cap, self.part = raw[:1].isupper(), None
        self.glued = m.start() > 0 and q[m.start() - 1].isdigit()
        if self.quoted:
            self.f, self.part = "\x00", -1      # do zadneho vyrazu nezapadne


def _person(world, tokens, i, loose):
    """Kdo je od slova i: (kolik slov, {osoba: poradi}) nebo None. Cim nizsi poradi, tim jistejsi."""
    ok = [t.part is None and not t.f[0].isdigit() and t.f not in FILLER | PREP | JOIN for t in tokens[i:i + 4]]
    for k, rows in sorted(world.whole.items(), reverse=True):
        got = {pid: 0 for pid, ws in rows if i + k <= len(tokens) and all(tokens[i + j].part is None and tokens[i + j].f in f for j, f in enumerate(ws))}
        if got:
            return k, got
    for k in (4, 3, 2, 1):
        if len(ok) < k or not all(ok[:k]):
            continue
        rows = [world.single.get(t.f, []) for t in tokens[i:i + k]]
        best = {}
        for pid, at, rank in rows[0]:
            if k == 1:
                best[pid] = min(best.get(pid, 99), rank)
                continue
            used, total = {at}, rank
            for more in rows[1:]:
                hit = min(((r, a) for p, a, r in more if p == pid and a >= 0 and a not in used), default=None)
                if at < 0 or hit is None:
                    break
                used.add(hit[1])
                total += hit[0]
            else:
                best[pid] = min(best.get(pid, 99), total)
        if best:
            return k, best
    t = tokens[i]
    if loose and ok[0] and len(t.f) >= 4 and t.f not in world.tags and t.f not in COMMON:
        most = 2 if len(t.f) >= 8 else 1
        best = {}
        for form, rows in world.single.items():
            if len(form) >= 4 and (form[0] == t.f[0] or sorted(form[:2]) == sorted(t.f[:2])) and _near(t.f, form, most):
                for pid, _, rank in rows:
                    best[pid] = min(best.get(pid, 99), 6 + rank)
        if best:
            return 1, best
    return None


def understand(q, world, today=None):
    """{"parts": [...], "content": zbytek dotazu, "hints": [...]}; cislo znaku v "at" a "word" je v puvodnim dotazu.

    Casti: person {ids, alts, not}, age {from, to: ukoncene mesice, of}, birthday {n, of}, date {from, to | months | days}, place {name, value},
    type {value}, fav. "of" je cislo casti s clovekem, None = kdokoli."""
    today = today or datetime.date.today()
    parts, hints, blank = [], [], q

    def put(part, tokens):
        part["at"] = part["word"] = [tokens[0].s, tokens[-1].e]
        parts.append(part)
        for t in tokens:
            t.part = part
        return part
    # data cislicemi drive nez slova: tecky a lomitka by se ztratily
    for pattern, order in ((r"(?<!\d)(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})(?!\d)", (3, 2, 1)), (r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", (1, 2, 3)),
                           (r"(?<!\d)(\d{1,2})[./] ?(\d{4})(?!\d)", (2, 1)), (r"(?<!\d)(\d{4})-(\d{2})(?!\d)", (1, 2))):
        for m in re.finditer(pattern, blank):
            n = [int(m[k]) for k in order]
            try:
                day = datetime.date(*(n + [1])[:3])
            except ValueError:
                continue
            if not 1850 <= day.year <= today.year + 1:
                continue
            at = [m.start(), m.end()]
            parts.append(dict({"from": day.isoformat(), "to": day.isoformat()} if len(n) == 3 else _month(*n), kind="date", at=at, word=at))
            blank = blank[:m.start()] + " " * (m.end() - m.start()) + blank[m.end():]
    tokens = [_Token(m, q) for m in re.finditer(r'"[^"]*"?|„[^“”"]*[“”"]?|\d+,\d(?!\d)|\d+\.?(?!\d)|[^\W\d_]+|(?<=\d) ?[-–] ?(?=\d)', blank) if m.group(0).strip('"„“” ')]
    for t in tokens:
        if t.f.strip() in ("-", "–"):
            t.f = "-"
    for a, b in zip(tokens, tokens[1:]):        # "3 letch"
        if (a.f[0].isdigit() or a.f in NUMBERS) and len(b.f) >= 5 and not re.fullmatch(_Y + "|" + _M, b.f):
            b.f = next((u for u in _UNITS if u[0] == b.f[0] and _near(b.f, u)), b.f)
    text, starts = "", []
    for t in tokens:
        starts.append(len(text))
        text += t.f + " "
    for pattern, make in PATTERNS:
        for m in pattern.finditer(text):
            hit = [t for t, s in zip(tokens, starts) if m.start() <= s < m.end()]
            if hit and all(t.part is None for t in hit):
                part = make(m, today)
                if part:
                    if part.pop("bare", False):
                        if hit[-1].glued:
                            part["adj"] = True
                        else:
                            part["bare"] = True
                    put(part, hit)
    # lide
    for loose in (False, True):
        for i, t in enumerate(tokens):
            if t.part is not None:
                continue
            got = _person(world, tokens, i, loose)
            if not got:
                continue
            k, ranks = got
            run = tokens[i:i + k]
            if k == 1 and i and tokens[i - 1].part is None and tokens[i - 1].f in CASED and max(ranks.values()) > 0:
                ranks = {p: r or 1.2 for p, r in ranks.items()}     # "bez Petra" je Petr, ne Petra
            best = min(ranks.values())
            ids = sorted((p for p, r in ranks.items() if r == best), key=lambda p: -world.people[p].get("n", 0))
            one = world.exact([x.f for x in run])
            if one in ids:
                ids = [one]
            alts = [p for p in sorted(ranks, key=lambda p: (ranks[p], -world.people[p].get("n", 0))) if p not in ids][:8]
            guess = best >= 6
            shaky = k == 1 and best > 0 and not t.cap and (t.f in COMMON or t.f in world.tags)
            if guess:
                shaky = not t.cap and not (any(p["kind"] in ("age", "birthday") for p in parts) and not any(p["kind"] == "person" for p in parts))
                if len(t.f) < 5 and shaky or any(h["at"][0] == t.s for h in hints):
                    continue
            if shaky and any(h["at"][0] == t.s for h in hints):
                continue
            if shaky:
                hints.append({"kind": "person", "ids": ids[:3], "at": [run[0].s, run[-1].e]})
                continue
            put(dict({"kind": "person", "ids": ids, "alts": alts}, **({"guess": True} if guess else {})), run)
    people = sorted((p for p in parts if p["kind"] == "person"), key=lambda p: p["at"][0])
    # "Eva nebo Petr" je jedna cast, "bez Petra" vylucuje
    at = {id(t.part): n for n, t in reversed(list(enumerate(tokens))) if isinstance(t.part, dict)}
    for p in people:
        n = at[id(p)]
        before = tokens[n - 1] if n else None
        if before and before.part is None and before.f == "bez":
            p["not"], before.part = True, p
    for a, b in zip(people, people[1:]):
        last = max(n for n, t in enumerate(tokens) if t.part is a)
        if at[id(b)] == last + 2 and tokens[last + 1].part is None and tokens[last + 1].f in ("nebo", "anebo", "ci") and not a.get("not"):
            b["ids"] = list(dict.fromkeys(a["ids"] + b["ids"]))
            b["alts"], b["either"] = [], True
            for t in tokens[at[id(a)]:at[id(b)]]:
                t.part = b
            parts.remove(a)
            at[id(b)] = at[id(a)]
            b["word"] = [a["word"][0], b["word"][1]]
            b["at"] = list(b["word"])
    people = [p for p in people if any(p is x for x in parts)]
    near = [p for p in people if not p.get("not")]
    # "kdyz byla Eva mala", "kdyz ji byly 3"
    told = next((n for n, t in enumerate(tokens) if t.part is None and t.f in ("kdyz", "jak")), None)
    if near and told is not None and not any(p["kind"] == "age" for p in parts):
        for n, t in enumerate(tokens[told:], told):
            if t.part is None and n - told <= 6 and any(x.f.startswith("byl") for x in tokens[told:n]):
                number = re.fullmatch(_N, t.f)
                stage = next(((a, b) for pattern, a, b in STAGES if re.fullmatch(pattern, t.f)), None)
                if stage or number and not t.f.endswith("."):
                    a, b = stage or _months(_num(t.f), "r")
                    put({"kind": "age", "from": a, "to": b}, [t])
                    break
    for n, t in enumerate(tokens[1:], 1):       # "mala Eva"
        if re.fullmatch(r"mal(?:a|y|e|eho|emu|ou|ym)", tokens[n - 1].f) and tokens[n - 1].part is None and any(t.part is p for p in near) and t is not tokens[n - 1]:
            put({"kind": "age", "from": 0, "to": 71, "adj": True}, [tokens[n - 1]])
    # vek patri cloveku pred nim, pridavne jmeno tomu za nim
    for p in [p for p in parts if p["kind"] in ("age", "birthday")]:
        adj, bare, stage = (p.pop(k, False) for k in ("adj", "bare", "stage"))
        if not near and (adj or bare or stage):
            parts.remove(p)                     # "trilete dite", "3 roky prace": bez cloveka je to popis
            for t in tokens:
                if t.part is p:
                    t.part = None
            continue
        after = [x for x in near if x["at"][0] > p["at"][0]]
        before = [x for x in near if x["at"][0] < p["at"][0]]
        order = (after[:1] + before[::-1]) if adj else (before[::-1] + after[:1])
        p["of"] = order[0] if order else None
    # mista
    for i, t in enumerate(tokens):
        if t.part is not None or t.quoted or t.f[0].isdigit():
            continue
        hit = None
        for keys, ws, name, value in world.places.get(_place_key(t.f), ()):
            run = tokens[i:i + len(ws)]
            if len(run) < len(ws) or any(x.part is not None or _place_key(x.f) not in k for x, k in zip(run, keys)):
                continue
            plain = [x.f for x in run] == ws
            led = i and tokens[i - 1].part is None and tokens[i - 1].f in PREP
            if len(ws) == 1 and (len(t.f) < 3 or not t.cap and (not (plain or led) or t.f in COMMON or t.f in world.tags or ws[0] in COMMON or t.f in FILLER | PREP)):
                continue
            if hit is None or (len(ws), plain) > hit[0]:
                hit = (len(ws), plain), run, name, value
        if hit:
            put({"kind": "place", "name": hit[2], "value": hit[3]}, hit[1])
    # kdo je "dcera"?
    asked = {f: w for w in ROLES for f in forms(w)}
    for t in tokens:
        if t.part is None and t.f in asked and not any(h["at"][0] == t.s for h in hints):
            hints.append({"kind": "role", "word": asked[t.f], "at": [t.s, t.e]})
        elif t.part is None and t.cap and t.f in NAMES and t.f not in COMMON and t.f not in world.tags:
            hints.append({"kind": "role", "word": t.raw, "at": [t.s, t.e]})
    # zbytek je obsah; predlozka patri k tomu, co je za ni
    left = []
    for n, t in enumerate(tokens):
        if t.part not in (None, -1) or t.part is None and (t.f in FILLER and (people or parts) or not left and t.f in JOIN):
            continue
        after = tokens[n + 1] if n + 1 < len(tokens) else None
        if t.part is None and t.f in PREP | JOIN and (after is None or isinstance(after.part, dict)):
            if t.f in PREP and after is not None:
                after.part["at"] = [min(t.s, after.part["at"][0]), after.part["at"][1]]
            continue
        left.append(t)
    while left and left[-1].part is None and left[-1].f in PREP | JOIN:
        left.pop()
    parts.sort(key=lambda p: p["at"][0])
    for p in parts:
        if "of" in p:
            p["of"] = next((n for n, x in enumerate(parts) if x is p["of"]), None)
    return {"parts": parts, "content": " ".join(t.raw for t in left) if parts else q.strip(), "hints": hints}
