"""The real phone entry of Monument Studio (phone_link.py) with made-up search results.

Prints its port, then answers one line for each line on the input: code, drop, off, on, trips, old or a JSON object {"text": [...], "said": [...],
"look": [[id, score], ...], "years": [...], "device": serial}.
"""
import json, os, sys, tempfile, types

sys.path.insert(0, sys.argv[1])
import monument_studio as ms
import phone_link as pl

folder = tempfile.mkdtemp()
pl.FILE, pl.CERT = os.path.join(folder, "phones.json"), os.path.join(folder, "key.pem")
ms.COVERS_FILE = os.path.join(folder, "covers.json")
data = {"text": [], "said": [], "look": [], "describe": True}
asked = []


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def look(q, lang):
    asked.append([q, lang])
    if not data["describe"]:
        raise RuntimeError("off")
    return [[i, s, 0] for i, s in data["look"]]


pl.ai_search.status = lambda: {"installed": data["describe"], "done": {}}
pl.ai_search.find_text = lambda q: {"text": [{"id": i, "x": ""} for i in data["text"]],
                                    "speech": [{"id": i, "x": "", "t": 1.0} for i in data["said"]]}
pl.ai_search.find_look = look
# nobody listens on the first address, like on a network card the phone cannot reach
app = types.SimpleNamespace(write_atomic=write, CONFIG={"serial": "serial"}, local_ips=lambda: ["127.0.0.2", "127.0.0.1"], share_trips=ms.share_trips)
link = pl.Link(app, 0, "127.0.0.1")
link.switch(True)
texts = []
matrix = pl.qr_code.matrix
pl.qr_code.matrix = lambda raw: texts.append(raw.decode()) or matrix(raw)
print(link.port, flush=True)
for line in sys.stdin:
    line, answer = line.strip(), "ok"
    if line == "code":
        link.new_code()
        answer = texts[-1]
    elif line == "drop":
        for phone in link.status()["phones"]:
            link.drop(phone["id"])
    elif line == "names":
        answer = json.dumps([p["name"] for p in link.phones])
    elif line == "trips":
        answer = json.dumps(ms.trip_choices())
    elif line == "old":         # a version that did not share trips
        del pl.POSTS["/link/trips"]
    elif line == "asked":
        answer = json.dumps(asked)
    elif line in ("on", "off"):
        link.switch(line == "on")
    else:
        new = json.loads(line)
        if "device" in new:
            app.CONFIG["serial"] = new["device"]
        if "trips" in new:      # chosen in Studio
            write(ms.COVERS_FILE, json.dumps({"trips": new.pop("trips")}))
        data.update(new)
    print(answer, flush=True)
