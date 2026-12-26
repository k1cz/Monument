# -*- coding: utf-8 -*-
"""
Domalovani zacmaranych mist fotky v plnem rozliseni. Jen vypocet, spousti ho edit_worker.py v ai-env.

Sit LaMa umi klidne navazat na okoli, ale jen u der velkych kolem sta bodu; ve velke dire udela rozmazanou sed. Proto:
1. fotka se kolem diry zmensi tak, aby dira byla mala, a sit ji domaluje,
2. vysledek se po oktavach zvetsuje zpatky a chybejici jemna kresba se pokazde prenese z podobneho mista teze fotky
   (hledani jako PatchMatch). Ostrost i zrno jsou tak skutecne, nic si je nevymysli.
Body mimo diru se nikdy nemeni.
"""
import numpy as np
import torch
import torch.nn.functional as F

HOLE = 180          # na nejvys tolik bodu se zmensi tloustka diry, nez ji dostane sit
CORE = 512          # delsi diry (draty) se domalovavaji po kusech
AROUND = 192        # okoli diry, ktere sit vidi
SOURCE = 1024       # z tak sirokeho okoli diry se bere jemna kresba (v bodech fotky, kvuli pameti karty)
GRID = 512          # na tak velke mrizce se hledaji jednotlive diry a jejich tloustka
REACH = (-4, -2, 0, 2, 4)       # body, podle kterych se porovnava okoli dvou mist
CROWD = .5          # jak moc se vyhybat mistum, ktera uz jsou pouzita vickrat
BATCH = 1 << 18
NET_BYTES = 2000    # pamet na bod obrazku, ktery dostane sit
FINE_BYTES = 200    # pamet na bod okoli pri hledani jemne kresby


def grow(m, n=1):
    """Rozsiri True o n bodu do vsech stran (dvourozmerne pole numpy)."""
    for _ in range(n):
        p = np.pad(m, 1)
        m = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return m


def holes(mask):
    """Jednotlive diry jako (tloustka, x0, y0, x1, y1) v bodech fotky, od nejmensi."""
    H, W = mask.shape
    k = max(1, -(-max(H, W) // GRID))
    small = np.pad(mask, ((0, -H % k), (0, -W % k))).reshape(-(-H // k), k, -(-W // k), k).any((1, 3))
    left, out = small.copy(), []
    while left.any():
        y, x = np.argwhere(left)[0]
        part, stack = np.zeros_like(small), [(y, x)]
        left[y, x], part[y, x] = False, True
        while stack:
            y, x = stack.pop()
            for b in range(max(0, y - 1), min(len(small), y + 2)):
                for a in range(max(0, x - 1), min(small.shape[1], x + 2)):
                    if left[b, a]:
                        left[b, a], part[b, a] = False, True
                        stack.append((b, a))
        ys, xs = np.nonzero(part)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        deep, inside = 0, np.pad(part[y0:y1, x0:x1], 1)
        # za okrajem fotky zadne okoli neni, dira u kraje je tedy jakoby dvakrat tlustsi
        inside[0] |= y0 == 0
        inside[-1] |= y1 == len(small)
        inside[:, 0] |= x0 == 0
        inside[:, -1] |= x1 == small.shape[1]
        edge = [y0 == 0, y1 == len(small), x0 == 0, x1 == small.shape[1]]
        while inside[1:-1, 1:-1].any() and deep < GRID:
            inside = ~grow(~inside)
            inside[0], inside[-1], inside[:, 0], inside[:, -1] = (np.full_like(r, e) for r, e in
                                                                  zip((inside[0], inside[-1], inside[:, 0], inside[:, -1]), edge))
            deep += 1
        thick = 2 * deep * k if k > 1 or deep > 1 else 1
        out.append((thick, int(x0) * k, int(y0) * k, min(W, int(x1) * k), min(H, int(y1) * k)))
    return sorted(out)


def pieces(mask):
    """Kusy prace jako (kolikrat zmensit na pulku, vyrez pro sit, cast, ktera se z nej vezme)."""
    H, W = mask.shape
    out = []
    for thick, x0, y0, x1, y1 in holes(mask):
        n = max(0, int(np.ceil(np.log2(thick / HOLE))))
        core, pad, unit = CORE << n, AROUND << n, 8 << n
        cut = lambda a, b: [(a + (b - a) * i // c, a + (b - a) * (i + 1) // c) for c in [-(-(b - a) // core)] for i in range(c)]
        for a, b in cut(y0, y1):
            for c, d in cut(x0, x1):
                if mask[a:b, c:d].any():
                    box = [max(0, c - pad), max(0, a - pad), min(W, d + pad), min(H, b + pad)]
                    out.append((n, unit, box, (c, a, d, b)))
    return out


def fill(image, mask, model, progress=lambda part: None):
    """image uint8 HxWx3, mask bool HxW; vrati novou fotku. model(obrazek 0..1, dira) je sit LaMa."""
    image, left = image.copy(), mask.copy()
    todo = pieces(mask)
    for i, (n, unit, (x0, y0, x1, y1), (a, b, c, d)) in enumerate(todo):
        part = image[y0:y1, x0:x1]
        done, (wx, wy) = restore(part, left[y0:y1, x0:x1], (a - x0, b - y0, c - x0, d - y0), n, unit, model)
        here = np.zeros(part.shape[:2], bool)
        here[b - y0:d - y0, a - x0:c - x0] = True
        here &= left[y0:y1, x0:x1]
        inside = here[wy:wy + len(done), wx:wx + done.shape[1]]
        part[wy:wy + len(done), wx:wx + done.shape[1]][inside] = done[inside]
        left[y0:y1, x0:x1] &= ~here
        progress((i + 1) / len(todo))
    return image


def window(box, W, H, n):
    """Okoli kusu (x0, y0, x1, y1), ve kterem se hleda jemna kresba, zarovnane na body zmensene fotky."""
    k = 1 << n
    x0, y0, x1, y1 = box
    return (max(0, x0 - SOURCE) // k * k, max(0, y0 - SOURCE) // k * k,
            min(W, -(-(x1 + SOURCE) // k) * k), min(H, -(-(y1 + SOURCE) // k) * k))


def memory(mask):
    """Kolik MB pameti karty bude pro diry potreba (zmereno na procesoru a zaokrouhleno nahoru)."""
    need = 0
    for n, unit, (x0, y0, x1, y1), (a, b, c, d) in pieces(mask):
        u, v, w, z = window((a - x0, b - y0, c - x0, d - y0), x1 - x0, y1 - y0, n)
        need = max(need, ((x1 - x0) >> n) * ((y1 - y0) >> n) * NET_BYTES, (w - u) * (z - v) * FINE_BYTES * (n > 0))
    return 600 + (need >> 20)


def restore(part, hole, box, n, unit, model):
    """Domaluje diru v kusu fotky; vrati okoli diry a jeho polohu v kusu."""
    H, W = hole.shape
    dev = model.device
    x = torch.from_numpy(part.copy()).permute(2, 0, 1)[None].float() / 255
    m = torch.from_numpy(hole.copy())[None, None].float()
    size = (0, -W % unit, 0, -H % unit)
    x, m = F.pad(x, size, mode="replicate"), F.pad(m, size, mode="replicate")
    levels = [(x, m)]
    for _ in range(n):          # zmensuje se jen z bodu mimo diru, jinak by barva mazane veci prosakla do okoli
        x, m = levels[-1]
        w = F.avg_pool2d(1 - m, 2)
        levels.append((F.avg_pool2d(x * (1 - m), 2) / w.clamp(min=.01), (w < .5).float()))
    x0, y0, x1, y1 = window(box, *levels[0][0].shape[:1:-1], n)
    cut = lambda t, k: t[..., y0 >> k:y1 >> k, x0 >> k:x1 >> k]
    x, m = levels.pop()
    out, where = cut(model(x.to(dev), m.to(dev)), n), None
    while levels:
        k = len(levels) - 1
        x, m = levels.pop()
        out, where = sharpen(out, cut(x, k).to(dev), cut(m, k).to(dev), where)
    out = (out[0].permute(1, 2, 0).clamp(0, 1) * 255).round().byte().cpu().numpy()
    return out[:H - y0, :W - x0], (x0, y0)


def double(x):
    return F.interpolate(x, scale_factor=2, mode="bicubic", align_corners=False)


def sharpen(low, x, m, where):
    """Zvetsi low na dvojnasobek a v dire mu doplni jemnou kresbu z podobnych mist x mimo diru."""
    H, W = x.shape[-2:]
    rough = double(low)
    known = x * (1 - m) + rough * m
    soft = double(F.avg_pool2d(known, 2))           # znama cast fotky bez jemne kresby, tedy totez, co je rough v dire
    guide = (soft * (1 - m) + rough * m)[0]
    ok = F.max_pool2d(m, 2 * REACH[-1] + 1, 1, REACH[-1])[0, 0] == 0
    e = REACH[-1]
    ok[:e] = ok[-e:] = False
    ok[:, :e] = ok[:, -e:] = False
    ys, xs = torch.nonzero(m[0, 0] > 0, as_tuple=True)
    if not ok.any() or not len(ys):
        return known, None
    spots = torch.nonzero(ok)
    index = torch.full((H, W), -1, device=x.device)
    index[ys, xs] = torch.arange(len(ys), device=x.device)
    rnd = torch.Generator(x.device).manual_seed(1)
    pick = lambda k: spots[torch.randint(len(spots), (k,), generator=rnd, device=x.device)]
    flat, offs = guide.reshape(3, -1), torch.tensor([(b, a) for b in REACH for a in REACH], device=x.device)

    def cost(i, to):
        """Rozdil okoli bodu diry i a mist to; nepovolena mista stoji nekonecno."""
        res = []
        for s in range(0, len(i), BATCH):
            q, p = to[s:s + BATCH], i[s:s + BATCH]
            good = (q[:, 0] >= 0) & (q[:, 0] < H) & (q[:, 1] >= 0) & (q[:, 1] < W)
            q = torch.where(good[:, None], q, 0)
            good &= ok[q[:, 0], q[:, 1]]
            total = torch.zeros(len(q), device=x.device)
            for b, a in offs.tolist():
                u = (ys[p] + b).clamp(0, H - 1) * W + (xs[p] + a).clamp(0, W - 1)
                v = (q[:, 0] + b).clamp(0, H - 1) * W + (q[:, 1] + a).clamp(0, W - 1)
                total += ((flat[:, u] - flat[:, v]) ** 2).sum(0)
            res.append(torch.where(good, total, torch.inf))
        return torch.cat(res)
    every = torch.arange(len(ys), device=x.device)
    best = pick(len(ys))
    price = cost(every, best)

    share = max(1., 2 * len(ys) / len(spots))
    crowd = None

    def count():
        """Kolikrat se ktere misto uz pouziva. Bez toho by v hladke plose (nebe) vsechny body sahly po tomtez miste a zrno by zmizelo."""
        nonlocal crowd
        used = torch.zeros(H * W, device=x.device).index_add_(0, best[:, 0] * W + best[:, 1], torch.ones(len(best), device=x.device))
        crowd = (F.avg_pool2d(used.view(1, 1, H, W), 5, 1, 2)[0, 0] / share - 1).clamp(min=0) * CROWD * price.median()

    def offer(to):
        nonlocal best, price
        c = cost(every, to)
        at = torch.where(c.isfinite()[:, None], to, 0)
        better = c + crowd[at[:, 0], at[:, 1]] < price + crowd[best[:, 0], best[:, 1]]
        best, price = torch.where(better[:, None], to, best), torch.where(better, c, price)
    count()
    if where is not None:       # mista nalezena o oktavu niz
        old = where[(ys // 2).clamp(max=where.shape[0] - 1), (xs // 2).clamp(max=where.shape[1] - 1)]
        offer(torch.where(old[:, :1] >= 0, old * 2 + torch.stack((ys % 2, xs % 2), 1), best))
    far = max(H, W)
    for step in (8, 4, 2, 1, 2, 1) if where is None else (2, 1, 1):
        count()
        for b, a in ((0, step), (0, -step), (step, 0), (-step, 0)):
            j = index[(ys + b).clamp(0, H - 1), (xs + a).clamp(0, W - 1)]
            offer(torch.where((j >= 0)[:, None], best[j] - torch.tensor([b, a], device=x.device), best))
        r = far // 4 if where is None else 8
        while r >= 1:
            count()
            offer(best + torch.randint(-r, r + 1, best.shape, generator=rnd, device=x.device))
            r //= 4
    fine = (x - soft)[0]
    out = known.clone()
    out[0, :, ys, xs] = guide[:, ys, xs] + fine[:, best[:, 0], best[:, 1]]
    field = torch.full((H, W, 2), -1, device=x.device)
    field[ys, xs] = best
    return out.clamp(0, 1), field
