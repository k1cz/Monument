# -*- coding: utf-8 -*-
"""
Ke schvaleni: na jednom miste vsechno, co ceka na potvrzeni clovekem.

Videa, opravene soubory a obliceje zna stranka sama (/api/compress, /api/filefix, katalog). Tady se k nim jen doplni jasne
navrhy data a otoceni. Cte se z pameti Studia a z indexu na disku, zarizeni se na nic nepta. Potvrzuje se stejnymi adresami
jako na strankach jednotlivych druhu, takze tu plati i jejich pojistky.
"""
import json

import photo_dates
import photo_turns
import stamps
from approve_page import JS


def dates(app):
    clear = photo_dates.clear_cases(app)
    rows, bad, *_ = photo_dates.view(app)
    sure = {x["id"] for x in clear}
    return {"clear": clear, "other": sum(i not in sure and not photo_dates.held(rows[i]) for i in bad)}


def turns(app):
    o = photo_turns.turner(app).overview()
    return {"clear": o["clear"], "other": len(o["flip"]) + len(o["unsure"])}


def overview(app):
    """Kdyz jeden druh nejde zjistit (poskozeny soubor, nestazeny katalog), ostatni se ukazou."""
    out = {}
    for name, read in (("dates", dates), ("turns", turns)):
        try:
            out[name] = read(app)
        except (photo_dates.DateError, photo_turns.TurnError) as e:
            out[name] = {"clear": [], "other": 0, "error": str(e)}
    out["stamps"] = len(stamps.lists(app)["stamps"]) if app.CAT else 0
    return out


def get(app, path):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/approve.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/approve":
        return "application/json", overview(app)
    return None
