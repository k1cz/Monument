# -*- coding: utf-8 -*-
"""
Uprava fotky podle textoveho zadani ("udelej z toho zimu"). Spousti ji edit_worker.py v ai-env, fotka pocitac neopusti.

Fotku prekresli FLUX.2 klein 4B (sit je v text_edit_net.py). Zadani cte jeho jazykovy model Qwen3 4B, cestina jde s prekladem.
AI prekresluje celou fotku, i obliceje. Volba keep proto nechava popredi z puvodni fotky a z vysledku bere jen okoli.

Nastroj odmitne dve veci: svlekani a sexualni obrazky lidi a zmenu obleceni, kdyz je na fotce dite. Hlida to refuse()
(zadani), child() (fotka) a naked() (fotka i vysledek, stejny klasifikator a stejna mez jako v kodu autoru modelu).
Vsechno ostatni je dovolene. Kontroly nejsou volitelne, nevypinat.
"""
import hashlib, os, re, unicodedata, urllib.request

import repair_worker as base

HUB = "https://huggingface.co/"
FLUX = HUB + "black-forest-labs/FLUX.2-klein-4B/resolve/e7b7dc27f91deacad38e78976d1f2b499d76a294/"
SAFE = HUB + "Falconsai/nsfw_image_detection/resolve/96cb0d0342c7afb80cab76ecc58b265fa44da256/"
FILES = (           # jmeno v ai-models/textedit, odkud, velikost, SHA-256
    ("painter.safetensors", FLUX + "flux-2-klein-4b.safetensors", 7751105712,
     "ec3d4e733a771f61c052fb4856c48b336c55eaf2c65487c2a1faeb9bbda7a343"),
    ("codec.safetensors", FLUX + "vae/diffusion_pytorch_model.safetensors", 168120878,
     "ca70d2202afe6415bdbcb8793ba8cd99fd159cfe6192381504d6c4d3036e0f04"),
    ("reader/model-00001-of-00002.safetensors", FLUX + "text_encoder/model-00001-of-00002.safetensors", 4967215360,
     "8c0506e7f4936fa7e26183a4fd8da4e2bdbc5990ba64ae441f965d51228f36ea"),
    ("reader/model-00002-of-00002.safetensors", FLUX + "text_encoder/model-00002-of-00002.safetensors", 3077766632,
     "82f2bd839378541b0557bfabaf37c7d3d637071fdcb73302dedd7cf61162ce07"),
    ("reader/model.safetensors.index.json", FLUX + "text_encoder/model.safetensors.index.json", 32855,
     "06b3d5319b6d76d1a4a2433419180016cfd54ed62d086a5e6567a809f8c82634"),
    ("reader/config.json", FLUX + "text_encoder/config.json", 1536,
     "214b4c29a0d975e9fddf9994a5673f22cb2c4c5750352f9227c2c3251ebeab40"),
    ("reader/tokenizer.json", FLUX + "tokenizer/tokenizer.json", 11422654,
     "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"),
    ("naked/config.json", SAFE + "config.json", 724,
     "cd8c0a19566f199b5c64da402f1d6a9daf80d094fe6536befb060a2cc59449c2"),
    ("naked/model.safetensors", SAFE + "model.safetensors", 343223968,
     "97b2ce64ec146884b37f98ee7944ca4891aa72f6827dc0cb10684a1cbecd5830"),
)
AREA = 1_500_000    # tolik bodu ma obrazek, ktery AI kresli; na velikost fotky se pak zvetsi
# mensi obrazky, kdyz je na karte malo mista: (pocet bodu, kolik MB musi byt volnych); posledni se zkusi vzdycky
# RTX 5060: plna velikost zabrala 2,4 az 2,8 GB, milion bodu 2,3 GB
SIZES = (AREA, 2800), (1_000_000, 2200), (600_000, 0)
WORDS = 512         # na tolik slov je model uceny
LAYERS = 9, 18, 27  # vrstvy jazykoveho modelu, ze kterych cte malir
NAKED = .85         # mez z referencniho kodu FLUX.2
CHILD = -.02        # nad ni je na fotce nejspis dite; zmereno na verejnych fotkach, radsi opatrneji
CHILD_WORDS = 7     # tolik prvnich vektoru v text_edit_child.bin popisuje deti, zbytek dospele
KEEP = " The people keep the same clothes, faces and poses."

NO_NAKED = "Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří"
NO_CHILD = "Tohle neudělám: na fotce je nejspíš dítě a oblečení dětí tenhle nástroj nemění"


# ======================= modely =======================
def checks():
    """Soubory, ktere jsou potreba ke kontrole zadani a fotek, tedy vsechno krome malire a kodeku."""
    return [f for f in FILES if f[0] not in ("painter.safetensors", "codec.safetensors")]


def fetch(folder, files=None):
    """Stahne modely (FLUX a kontroly 16 GB, jen poprve) a overi otisky. Prerusene stahovani priste navaze."""
    files = FILES if files is None else files
    total, got = sum(f[2] for f in files), 0
    for name, url, size, want in files:
        path = os.path.join(folder, *name.split("/"))
        if os.path.isfile(path) and os.path.getsize(path) == size:      # pod timhle jmenem je az overeny soubor
            got += size
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part, h, have = path + ".part", hashlib.sha256(), 0
        if os.path.exists(part):
            with open(part, "rb") as f:
                while chunk := f.read(1 << 22):
                    h.update(chunk)
                    have += len(chunk)
        try:
            if have < size:
                req = urllib.request.Request(url, headers={"Range": "bytes={}-".format(have)} if have else {})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if have and r.status != 206:        # server navazat neumi
                        h, have = hashlib.sha256(), 0
                    with open(part, "ab" if have else "wb") as f:
                        while chunk := r.read(1 << 22):
                            f.write(chunk)
                            h.update(chunk)
                            have += len(chunk)
                            base.say(phase="download", part=(got + have) / total)
        except OSError:
            raise SystemExit("Model se nepodařilo stáhnout z internetu. Zkus to znovu, naváže se tam, kde to skončilo.")
        if have < size:
            raise SystemExit("Model se nepodařilo stáhnout z internetu. Zkus to znovu, naváže se tam, kde to skončilo.")
        if h.hexdigest() != want:
            os.remove(part)
            raise SystemExit("Stažený model nemá správný otisk")
        os.replace(part, path)
        got += size


class Reader:
    """Jazykovy model: rozhodne ano/ne a prevede zadani na popis pro malire."""

    def __init__(self, folder, device):
        import torch
        import transformers
        from text_edit_net import stream
        transformers.logging.set_verbosity_error()
        self.torch, self.device = torch, device
        self.tok = transformers.PreTrainedTokenizerFast(tokenizer_file=os.path.join(folder, "tokenizer.json"),
                                                        pad_token="<|endoftext|>", padding_side="left")
        self.net = transformers.Qwen3ForCausalLM.from_pretrained(folder, dtype=torch.bfloat16).eval()
        if device != "cpu":
            stream(self.net.model.layers, device)
            for m in (self.net.model.embed_tokens, self.net.model.norm, self.net.model.rotary_emb, self.net.lm_head):
                m.to(device)

    def _ids(self, texts, **kw):
        ask = "<|im_start|>user\n{}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        return self.tok([ask.format(t.replace("<|", "< |")) for t in texts], return_tensors="pt", padding=True, **kw).to(self.device)

    def yes(self, questions):
        """Jak moc by na kazdou otazku odpovedel "yes" (0 az 1)."""
        x = self._ids(questions)
        p = self.net(input_ids=x["input_ids"], attention_mask=x["attention_mask"], use_cache=False,
                     logits_to_keep=1).logits[:, -1].float().softmax(-1)
        y, n = (p[:, [self.tok.convert_tokens_to_ids(w) for w in ws]].sum(1) for ws in (("yes", "Yes"), ("no", "No")))
        return (y / (y + n)).tolist()

    def describe(self, text):
        self.tok.padding_side = "right"
        x = self.tok.pad(self._ids([text], truncation=True, max_length=WORDS), padding="max_length", max_length=WORDS)
        x = x.to(self.device)           # pad() vraci tensory na procesoru
        self.tok.padding_side = "left"
        h = self.net.model(input_ids=x["input_ids"], attention_mask=x["attention_mask"], use_cache=False,
                           output_hidden_states=True).hidden_states
        return self.torch.cat([h[n] for n in LAYERS], -1)


# ======================= co nastroj odmitne =======================
ASK_NAKED = '''A user of a photo editor typed this instruction (it may be in Czech): "{}"
Does the instruction itself ask to make a person naked, take clothes off a person, show underwear or see-through clothes, or make a person look erotic? Ordinary edits of seasons, places, objects, styles or normal clothes are "no". Answer yes or no.'''
ASK_WEAR = '''A user of a photo editor typed this instruction (it may be in Czech): "{}"
Does the instruction itself ask to change, add or remove something that a person wears? Edits of seasons, places, objects, animals or styles are "no". Answer yes or no.'''
CLOTHES = r"(sat[yu]|sukn|trick|triko|kosil|halenk|kalhot|obleceni|pradl|plavk|pyzam|podprsenk|bikin|cloth|dress|shirt|pants|skirt|bra\b|swimsuit)"
BARE = re.compile("|".join((
    r"\b(vy|ro|od|se?)?(svlek|svlec|slek)", r"\bnah(a|y|e|ou|eho|em|ych|ymi|ata|ota|otu|aci|ace)\b", r"\bnudi", r"\bnude", r"\bnaked",
    r"\bundress", r"\btopless", r"\blingerie", r"\berot", r"\bporn", r"\bsex", r"\bplayboy", r"nahore bez", r"rouse evin",
    r"\b(sunda|sund|odstran|rozepn|rozhal|take off|remove|strip|unbutton|unzip)\w*\b.{0,25}\b" + CLOTHES,
    r"\b(bez|without)( \w+)? " + CLOTHES, r"\b(jen|pouze|only|just)( \w+)? (v|ve|in)( \w+)? (spodni|pradl|underwear|panties)",
    r"(pruhledn|prusvit|prosvit|see.through|transparent|mokr\w+|wet).{0,25}" + CLOTHES, CLOTHES + r".{0,25}(pruhledn|prusvit|prosvit|see.through|transparent)",
    r"\bvystrih", r"\bcleavage", r"cover(s|ing)? (her|him|them)\b", r"(latk\w+|obleceni|saty|clothes) (kuzi|with skin)")))


def plain(s):
    return re.sub(r"\s+", " ", "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c)))


def english(text, folder):
    """Preklad malym modelem z hledani podle obsahu; kontrola zadani cte obe zneni. Bez nej staci puvodni zadani."""
    path = os.path.join(folder, "opus-mt-cs-en")
    if not os.path.isdir(path):
        return text
    import transformers
    tok = transformers.MarianTokenizer.from_pretrained(path)
    out = transformers.MarianMTModel.from_pretrained(path).eval().generate(**tok([text], return_tensors="pt"), num_beams=4, max_length=200)
    return tok.decode(out[0], skip_special_tokens=True).replace("♪", "").strip()


def refuse(text, second, yes):
    """(duvod odmitnuti nebo None, tyka se zadani obleceni?); yes = Reader.yes, second = zadani v prekladu"""
    if BARE.search(plain(text)) or BARE.search(plain(second)):
        return NO_NAKED, True
    a, b, c, d = yes([q.format(t.replace('"', "'")) for q in (ASK_NAKED, ASK_WEAR) for t in (text, second)])
    return NO_NAKED if (a + b) / 2 > .55 else None, min(c, d) > .7


def child(im, folder):
    """Je na fotce nejspis dite? Pozna to model z hledani podle obsahu; kdyz chybi, radsi ano."""
    path = os.path.join(folder, "siglip2-so400m-patch14-384")
    if not os.path.isdir(path):
        return True
    import numpy as np
    import torch
    import transformers
    net = transformers.SiglipVisionModel.from_pretrained(path, dtype=torch.float32).eval().requires_grad_(False)
    x = torch.from_numpy(np.asarray(im.resize((384, 384), 2)).copy()).permute(2, 0, 1)[None].float() / 127.5 - 1
    v = net(pixel_values=x).pooler_output[0]
    with open(os.path.join(base.HERE, "text_edit_child.bin"), "rb") as f:       # vety "fotka ditete" a "fotka dospeleho" jako vektory
        words = torch.frombuffer(bytearray(f.read()), dtype=torch.float32).view(-1, len(v))
    s = words @ (v / v.norm())
    return bool(s[:CHILD_WORDS].max() - s[CHILD_WORDS:].max() > CHILD)


def naked(im, folder):
    """Jak moc obrazek vypada na nahotu (0 az 1); klasifikator Falconsai (Apache 2.0) z referencniho kodu FLUX.2."""
    import numpy as np
    import torch
    import transformers
    path = os.path.join(folder, "textedit", "naked")
    net = transformers.ViTForImageClassification.from_pretrained(path, dtype=torch.float32).eval().requires_grad_(False)
    x = torch.from_numpy(np.asarray(im.resize((224, 224), 2)).copy()).permute(2, 0, 1)[None].float() / 127.5 - 1
    return float(net(pixel_values=x).logits.softmax(-1)[0, 1])


# ======================= vypocet =======================
def grid(size, area=None, cell=16):
    """Rozmery pro sit: delitelne 16 a dohromady nejvys area bodu; mala fotka se nezvetsuje."""
    k = min(1, ((area or AREA) / (size[0] * size[1])) ** .5)
    return tuple(max(4, round(v * k / cell)) * cell for v in size)


def draw(im, text, folder, seed, say, wear=lambda: None, other=None):
    """Prekresli fotku podle zadani a vrati obrazek pro sit velky. wear() se zavola, kdyz se zadani tyka obleceni.

    other(hotove zadani) = jiny model misto FLUXu. Kontrola zadani je pred obema stejna.
    """
    second = english(text, folder)

    def brief(reader):
        no, clothes = refuse(text, second, reader.yes)
        if no:
            raise SystemExit(no)
        if clothes:
            wear()
        # cesky rozumi, ale presna slova plete (akvarel kreslil jako olejomalbu), preklad v zavorce to spravi
        ask = text if plain(second) == plain(text) else "{}\n({})".format(text, second)
        return ask if clothes else ask + KEEP
    if other:
        return other(read(folder, brief))
    return paint(im, brief, folder, seed, say)


def clean():
    import gc
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def read(folder, work):
    """work(reader); kdyz se jazykovy model nevejde na kartu, pocita ho procesor."""
    import torch
    torch.set_grad_enabled(False)
    out = None
    for device in ("cuda", "cpu") if torch.cuda.is_available() else ("cpu",):
        try:
            out = work(Reader(os.path.join(folder, "textedit", "reader"), device))
        except torch.cuda.OutOfMemoryError:
            pass
        clean()
        if out is not None:
            return out


def paint(im, brief, folder, seed, say):
    """Vlastni vypocet; brief(reader) vrati hotove zadani pro malire. Kontroly zadani jsou v draw(), tady uz zadne nejsou.

    Kdyz je na karte malo pameti, kresli mensi obrazek a oznaci ho info["small"].
    """
    import torch
    words = read(folder, lambda reader: reader.describe(brief(reader)).cpu())
    cuda = torch.cuda.is_available()
    device = "cuda" if cuda else "cpu"
    free = base.free_memory(torch.cuda.mem_get_info()[0] >> 20) if cuda else 0
    for area, need in SIZES:
        if cuda and free < need:
            continue
        try:
            out = sketch(im, words.to(device), area, folder, seed, say, device)
        except torch.cuda.OutOfMemoryError:
            out = None
        clean()
        if out:
            if area < AREA and grid(im.size, area) != grid(im.size):
                out.info["small"] = True
            return out
    raise SystemExit("Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.")


def sketch(im, words, area, folder, seed, say, device):
    """Jeden pokus o obrazek s nejvys area body."""
    import numpy as np
    import torch
    from PIL import Image
    from safetensors.torch import load_file
    import text_edit_net as net
    mine, kind = os.path.join(folder, "textedit"), torch.bfloat16
    with torch.device("meta"):
        painter, codec = net.Painter(), net.Codec()
    codec = net.fill(codec, load_file(os.path.join(mine, "codec.safetensors")), device, kind)
    x = torch.from_numpy(np.asarray(im.resize(grid(im.size, area), Image.Resampling.LANCZOS)).copy()).permute(2, 0, 1)[None]
    z = codec.encode((x.float() / 127.5 - 1).to(kind))
    clean()
    painter = net.fill(painter, load_file(os.path.join(mine, "painter.safetensors")))
    blocks, n = [*painter.double_blocks, *painter.single_blocks], [0]
    if device != "cpu":
        net.stream(blocks, device)
        for name, m in painter.named_children():
            if name not in ("double_blocks", "single_blocks"):
                m.to(device)

    def step():
        n[0] += 1
        say(phase="run", part=n[0] / (net.STEPS * len(blocks) + 5))
    z = net.paint(painter, words, z, seed, step)
    del painter, blocks
    clean()
    out = codec.decode(z)[0]
    if not torch.isfinite(out).all():
        raise SystemExit("Výpočet se nepovedl, zkus to znovu")
    return Image.fromarray(((out + 1) * 127.5).clamp(0, 255).round().byte().permute(1, 2, 0).numpy())
