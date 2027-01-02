# -*- coding: utf-8 -*-
"""
Chytra alba: album je pravidlo (viz photo_rule.py) a fotky do nej pribyvaji samy.

Pravidla jsou jen tady ve smart.json, do Monumentu se z nich samo nic nezapisuje. U alba se krome pravidla pamatuje, co z nej clovek
rucne vyradil ("out"), vybrany obal a nejvyssi cislo polozky v knihovne pri poslednim otevreni ("seen"), podle ktereho se pozna, co pribylo.
"""
import json, os, threading

import photo_rule
from smart_albums_page import JS        # noqa: F401, bere si ho monument_studio.py

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "smart.json")       # git ho ignoruje, jsou v nem jmena
LOCK = threading.Lock()
MOST, MOST_IDS = 200, 20000


class SmartError(ValueError):
    pass


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if type(data["next"]) is not int or not all(type(a["id"]) is int and isinstance(a["name"], str) and isinstance(a["rule"], dict) and
                                                    isinstance(a["out"], list) and type(a["seen"]) is int for a in data["albums"]):
            raise ValueError
        return data
    except FileNotFoundError:
        return {"next": 1, "albums": []}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise SmartError("Soubor smart.json je poškozený, chytrá alba teď nejde načíst") from e


def _save(app, data):
    app.write_atomic(FILE, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _one(data, p):
    a = next((a for a in data["albums"] if a["id"] == p.get("id")), None)
    if not a:
        raise SmartError("Tohle chytré album už tu není")
    return a


def _newest(app):
    with app.LOCK:
        return max((i["id"] for i in app.view_library()["items"]), default=0) if app.CAT else 0


def _name(data, p, me=None):
    name = p.get("name")
    name = " ".join(name.split())[:100] if isinstance(name, str) else ""
    if not name:
        raise SmartError("Chybí název alba")
    if any(a["name"].casefold() == name.casefold() and a["id"] != me for a in data["albums"]):
        raise SmartError("Chytré album s tímhle názvem už máš")
    return name


def _view(app, a, full=True):
    """Album i s tim, co v nem prave je. full = i cisla fotek."""
    try:
        got = photo_rule.find(app, a["rule"])
    except photo_rule.RuleError as e:       # pravidlo z novejsi verze Studia; ostatni alba kvuli nemu nesmi zmizet
        got = {"ids": [], "waiting": "rule", "unborn": [], "gone": [], "error": str(e)}
    out = set(a["out"])
    ids = [i for i in got["ids"] if i not in out]
    cover = a.get("cover")
    v = {"id": a["id"], "name": a["name"], "rule": a["rule"], "n": len(ids), "cover": cover if cover in ids else ids[0] if ids else None,
         "new": sum(i > a["seen"] for i in ids), "out": len(out.intersection(got["ids"])), "waiting": got["waiting"], "unborn": got["unborn"], "gone": got["gone"]}
    return dict(v, ids=ids) if full else v


def _ids(p):
    ids = p.get("ids")
    if not isinstance(ids, list) or not 0 < len(ids) <= MOST_IDS or not all(type(i) is int and i > 0 for i in ids):
        raise SmartError("Nejsou vybrané žádné položky")
    return ids


def act(app, p):
    """Spolecne pro stranku Studia i telefon. {"do": ...}

    list               {"albums": [...]}, s "brief": true bez cisel fotek
    open   id          album; co v nem pribylo, se tim bere jako videne
    try    rule        co by do pravidla patrilo, nic se neulozi
    save   name, rule, id (jen pri zmene)
    remove id
    out    id, ids     tyhle fotky do alba nepatri; back id [, ids] je vrati, bez ids vsechny
    cover  id, photo"""
    do = p.get("do")
    if do == "try":
        return photo_rule.find(app, p.get("rule"))
    with LOCK:
        data = _load()
        if do == "list":
            albums = [dict(a) for a in data["albums"]]
        elif do == "save":
            rule = photo_rule.clean(app, p.get("rule"))
            if not rule:
                raise SmartError("Pravidlo je prázdné, patřila by do něj celá knihovna")
            a = _one(data, p) if p.get("id") is not None else None
            name = _name(data, p, a and a["id"])
            if a:
                if a["rule"] != rule:       # co do noveho pravidla pribude, neni "nove" v knihovne
                    a["seen"] = _newest(app)
                a.update(name=name, rule=rule)
            else:
                if len(data["albums"]) >= MOST:
                    raise SmartError("Víc chytrých alb už se sem nevejde")
                a = {"id": data["next"], "name": name, "rule": rule, "out": [], "seen": _newest(app)}
                data["next"] += 1
                data["albums"].append(a)
        elif do in ("open", "remove", "out", "back", "cover"):
            a = _one(data, p)
            if do == "remove":
                data["albums"].remove(a)
            elif do == "out":
                a["out"] = list(dict.fromkeys(a["out"] + _ids(p)))
            elif do == "back":
                again = set(_ids(p)) if p.get("ids") is not None else set(a["out"])
                a["out"] = [i for i in a["out"] if i not in again]
            elif do == "cover":
                if type(p.get("photo")) is not int:
                    raise SmartError("Nejsou vybrané žádné položky")
                a["cover"] = p["photo"]
        else:
            raise SmartError("Neznámá akce")
        if do == "open":
            view, top = _view(app, a), _newest(app)
            if top > a["seen"]:
                a["seen"] = top
                _save(app, data)
            return view
        if do != "list":
            _save(app, data)
    if do == "list":        # vybirani uz zamek nepotrebuje
        return {"albums": [_view(app, a, not p.get("brief")) for a in albums]}
    return {"ok": True} if do == "remove" else _view(app, a)


def replace(app, old, new):
    """Fotku nahradila jina (viz file_fix.py): vyrazena zustane vyrazena a obal obalem."""
    with LOCK:
        data, found = _load(), False
        for a in data["albums"]:
            if old in a["out"]:
                a["out"], found = [new if i == old else i for i in a["out"]], True
            if a.get("cover") == old:
                a["cover"], found = new, True
        if found:
            _save(app, data)


def move(app, old, new):
    """Lide se sloucili, pravidla maji mluvit o tom, kdo zustal."""
    with LOCK:
        data, found = _load(), False
        for a in data["albums"]:
            if (set(old) - {new}) & set(photo_rule.people(a["rule"])):
                a["rule"], found = photo_rule.move_people(a["rule"], old, new), True
        if found:
            _save(app, data)


def post(app, path, p):
    return act(app, p) if path == "/api/smart" else None
