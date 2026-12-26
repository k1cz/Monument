# -*- coding: utf-8 -*-
"""
Sit FLUX.2 klein 4B (Black Forest Labs, Apache 2.0), ktera prekresli fotku podle textoveho zadani. Jen vypocet, spousti ho
edit_worker.py v ai-env. Zapsane podle referencniho kodu autoru (github.com/black-forest-labs/flux2, Apache 2.0) bez dalsich
knihoven a jen to, co je potreba k uprave jedne fotky.

Vahy maji pres 7 GB a karta 8 GB, proto se na kartu stehuji po blocich: stream() da kazdy blok na kartu tesne pred jeho
vypoctem a hned po nem ho zase pusti. Vysledek je stejny, jako kdyby se tam vesel cely model.
"""
import math

import torch
import torch.nn.functional as F
from torch import nn

WIDTH, HEADS, AXIS = 3072, 24, 32
STEPS = 4               # tolik kroku ma destilovany model
CELL = 16               # jeden bod site = 16 x 16 bodu fotky
TILE, LAP = 64, 16      # dekoder: velikost a prekryv dlazdice v bodech site


def stream(blocks, device):
    """Bloky zustanou v RAM a na kartu jde vzdy jen ten, ktery se prave pocita."""
    def load(m, *_):
        m.kept = [(p, p.data) for p in m.parameters()]
        for p, data in m.kept:
            p.data = data.to(device, non_blocking=True)

    def free(m, *_):
        for p, data in m.kept:
            p.data = data
        m.kept = None
    for b in blocks:
        b.register_forward_pre_hook(load)
        b.register_forward_hook(free)


# ======================= prekresleni =======================
def linear(a, b):
    return nn.Linear(a, b, bias=False)


def plain_norm(x):
    return F.layer_norm(x, x.shape[-1:], eps=1e-6)


def positions(t, h, w, n):
    """Poloha kazdeho bodu site (obrazek, radek, sloupec, poradi slova) jako uhly pro otaceni."""
    ids = torch.cartesian_prod(*(torch.arange(k) if k else torch.tensor([t]) for k in (0, h, w, n))).double()
    freq = 1 / 2000 ** (torch.arange(0, AXIS, 2).double() / AXIS)
    a = (ids[..., None] * freq).flatten(1).float()
    return torch.stack((a.cos(), a.sin()), -1)


def turn(x, pe):
    a, b = x.float().unflatten(-1, (-1, 2)).unbind(-1)
    cos, sin = pe.unbind(-1)
    return torch.stack((a * cos - b * sin, a * sin + b * cos), -1).flatten(-2).to(x)


class Scale(nn.Module):
    def __init__(self):
        super().__init__()
        self.scale = nn.Parameter(torch.empty(WIDTH // HEADS))

    def forward(self, x):
        return (x.float() * torch.rsqrt(x.float().square().mean(-1, keepdim=True) + 1e-6)).to(x) * self.scale


class Norm(nn.Module):
    def __init__(self):
        super().__init__()
        self.query_norm, self.key_norm = Scale(), Scale()


def heads(qkv, norm):
    q, k, v = qkv.unflatten(-1, (3, HEADS, -1)).permute(2, 0, 3, 1, 4)
    return norm.query_norm(q), norm.key_norm(k), v


def attend(q, k, v, pe):
    return F.scaled_dot_product_attention(turn(q, pe), turn(k, pe), v).transpose(1, 2).flatten(2)


def gated(x):
    a, b = x.chunk(2, -1)
    return F.silu(a) * b


class Attention(nn.Module):
    def __init__(self):
        super().__init__()
        self.qkv, self.norm, self.proj = linear(WIDTH, 3 * WIDTH), Norm(), linear(WIDTH, WIDTH)


class Gated(nn.Module):
    def forward(self, x):
        return gated(x)


def mlp():
    return nn.Sequential(linear(WIDTH, 6 * WIDTH), Gated(), linear(3 * WIDTH, WIDTH))


class Double(nn.Module):
    def __init__(self):
        super().__init__()
        self.img_attn, self.img_mlp, self.txt_attn, self.txt_mlp = Attention(), mlp(), Attention(), mlp()

    def forward(self, img, txt, pe, mod_img, mod_txt):
        parts = [heads(a.qkv((1 + m[1]) * plain_norm(x) + m[0]), a.norm)
                 for x, a, m in ((txt, self.txt_attn, mod_txt), (img, self.img_attn, mod_img))]
        out = attend(*(torch.cat(p, 2) for p in zip(*parts)), pe)
        n = txt.shape[1]
        img = img + mod_img[2] * self.img_attn.proj(out[:, n:])
        img = img + mod_img[5] * self.img_mlp((1 + mod_img[4]) * plain_norm(img) + mod_img[3])
        txt = txt + mod_txt[2] * self.txt_attn.proj(out[:, :n])
        txt = txt + mod_txt[5] * self.txt_mlp((1 + mod_txt[4]) * plain_norm(txt) + mod_txt[3])
        return img, txt


class Single(nn.Module):
    def __init__(self):
        super().__init__()
        self.linear1, self.linear2, self.norm = linear(WIDTH, 9 * WIDTH), linear(4 * WIDTH, WIDTH), Norm()

    def forward(self, x, pe, mod):
        qkv, wide = self.linear1((1 + mod[1]) * plain_norm(x) + mod[0]).split((3 * WIDTH, 6 * WIDTH), -1)
        return x + mod[2] * self.linear2(torch.cat((attend(*heads(qkv, self.norm), pe), gated(wide)), -1))


class Time(nn.Module):
    def __init__(self):
        super().__init__()
        self.in_layer, self.out_layer = linear(256, WIDTH), linear(WIDTH, WIDTH)

    def forward(self, t):
        a = 1000 * t * torch.exp(-math.log(10000) * torch.arange(128, dtype=torch.float32) / 128)
        w = self.in_layer.weight
        return self.out_layer(F.silu(self.in_layer(torch.cat((a.cos(), a.sin()))[None].to(w))))


class Modulation(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.n, self.lin = n, linear(WIDTH, n * WIDTH)

    def forward(self, vec):
        return self.lin(F.silu(vec))[:, None].chunk(self.n, -1)


class Last(nn.Module):
    def __init__(self):
        super().__init__()
        self.linear, self.adaLN_modulation = linear(WIDTH, 128), nn.Sequential(nn.SiLU(), linear(WIDTH, 2 * WIDTH))

    def forward(self, x, vec):
        shift, scale = self.adaLN_modulation(vec)[:, None].chunk(2, -1)
        return self.linear((1 + scale) * plain_norm(x) + shift)


class Painter(nn.Module):
    def __init__(self):
        super().__init__()
        self.img_in, self.txt_in, self.time_in = linear(128, WIDTH), linear(7680, WIDTH), Time()
        self.double_blocks = nn.ModuleList(Double() for _ in range(5))
        self.single_blocks = nn.ModuleList(Single() for _ in range(20))
        self.double_stream_modulation_img, self.double_stream_modulation_txt = Modulation(6), Modulation(6)
        self.single_stream_modulation, self.final_layer = Modulation(3), Last()

    def forward(self, x, text, pe, t, step=lambda: None):
        vec = self.time_in(torch.tensor(t))
        img, txt = self.img_in(x), self.txt_in(text)
        mods = self.double_stream_modulation_img(vec), self.double_stream_modulation_txt(vec)
        for b in self.double_blocks:
            img, txt = b(img, txt, pe, *mods)
            step()
        n, mod = txt.shape[1], self.single_stream_modulation(vec)
        x = torch.cat((txt, img), 1)
        for b in self.single_blocks:
            x = b(x, pe, mod)
            step()
        return self.final_layer(x[:, n:], vec)


def schedule(points):
    """Podil sumu v jednotlivych krocich; u vetsiho obrazku zustava sum dele."""
    if points > 4300:
        mu = .00016927 * points + .45666666
    else:
        slow, fast = .00016927 * points + .45666666, 8.73809524e-05 * points + 1.89833333
        mu = slow + (fast - slow) * (200 - STEPS) / 190
    return [math.exp(mu) / (math.exp(mu) + n / (STEPS - n)) if n < STEPS else 0. for n in range(STEPS + 1)]


def paint(net, text, photo, seed, step=lambda: None):
    """text = popis zadani z jazykoveho modelu, photo = zakodovana fotka (1, 128, h, w); vrati zakodovany vysledek."""
    h, w = photo.shape[-2:]
    pack = lambda z: z.flatten(2).transpose(1, 2)
    x = pack(torch.randn(photo.shape, generator=torch.Generator().manual_seed(seed), dtype=torch.float32)).to(photo)
    ref, n = pack(photo), h * w
    pe = torch.cat((positions(0, 1, 1, text.shape[1]), positions(0, h, w, 1), positions(10, h, w, 1))).to(photo.device)
    times = schedule(n)
    for t, after in zip(times, times[1:]):
        x = x + (after - t) * net(torch.cat((x, ref), 1), text, pe, t, step)[:, :n]
    return x.transpose(1, 2).unflatten(2, (h, w))


# ======================= fotka <-> body site =======================
def conv(a, b, k=3, stride=1):
    return nn.Conv2d(a, b, k, stride, k // 2 if stride == 1 else 0)


def group(n):
    return nn.GroupNorm(32, n, 1e-6)


class Res(nn.Module):
    def __init__(self, a, b):
        super().__init__()
        self.norm1, self.conv1, self.norm2, self.conv2 = group(a), conv(a, b), group(b), conv(b, b)
        self.conv_shortcut = conv(a, b, 1) if a != b else nn.Identity()

    def forward(self, x):
        return self.conv_shortcut(x) + self.conv2(F.silu(self.norm2(self.conv1(F.silu(self.norm1(x))))))


class Look(nn.Module):
    def __init__(self):
        super().__init__()
        self.group_norm, self.to_out = group(512), nn.ModuleList([nn.Linear(512, 512)])
        self.to_q, self.to_k, self.to_v = nn.Linear(512, 512), nn.Linear(512, 512), nn.Linear(512, 512)

    def forward(self, x):
        y = self.group_norm(x).flatten(2).transpose(1, 2)
        y = self.to_out[0](F.scaled_dot_product_attention(*(f(y)[:, None] for f in (self.to_q, self.to_k, self.to_v)))[:, 0])
        return x + y.transpose(1, 2).view_as(x)


class Middle(nn.Module):
    def __init__(self):
        super().__init__()
        self.resnets, self.attentions = nn.ModuleList([Res(512, 512), Res(512, 512)]), nn.ModuleList([Look()])

    def forward(self, x):
        return self.resnets[1](self.attentions[0](self.resnets[0](x)))


class Resize(nn.Module):
    def __init__(self, n, up):
        super().__init__()
        self.up, self.conv = up, conv(n, n, 3, 1 if up else 2)

    def forward(self, x):
        return self.conv(F.interpolate(x, scale_factor=2., mode="nearest") if self.up else F.pad(x, (0, 1, 0, 1)))


class Level(nn.Module):
    def __init__(self, a, b, n, up, last):
        super().__init__()
        self.resnets = nn.ModuleList(Res(a if i == 0 else b, b) for i in range(n))
        self.sampler = "upsamplers" if up else "downsamplers"
        setattr(self, self.sampler, nn.ModuleList([] if last else [Resize(b, up)]))

    def forward(self, x):
        for m in (*self.resnets, *getattr(self, self.sampler)):
            x = m(x)
        return x


class Half(nn.Module):
    """Koder (up=False) nebo dekoder (up=True)."""
    def __init__(self, up):
        super().__init__()
        sizes = (512, 512, 256, 128) if up else (128, 256, 512, 512)
        self.conv_in = conv(32, 512) if up else conv(3, 128)
        levels = nn.ModuleList(Level(sizes[max(0, i - 1)], b, 3 if up else 2, up, i == 3) for i, b in enumerate(sizes))
        self.up, self.mid_block = up, Middle()
        setattr(self, "up_blocks" if up else "down_blocks", levels)
        self.conv_norm_out, self.conv_out = group(sizes[-1]), conv(sizes[-1], 3 if up else 64)

    def forward(self, x):
        x = self.conv_in(x)
        for m in (self.mid_block, *self.up_blocks) if self.up else (*self.down_blocks, self.mid_block):
            x = m(x)
        return self.conv_out(F.silu(self.conv_norm_out(x)))


class Codec(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder, self.decoder = Half(False), Half(True)
        self.quant_conv, self.post_quant_conv, self.bn = conv(64, 64, 1), conv(32, 32, 1), nn.BatchNorm2d(128, affine=False)

    def scale(self):
        return (self.bn.running_var + 1e-4).sqrt()[:, None, None], self.bn.running_mean[:, None, None]

    def encode(self, x):
        """x = fotka (1, 3, H, W) v rozsahu -1 az 1, strany delitelne CELL"""
        s, m = self.scale()
        return (F.pixel_unshuffle(self.quant_conv(self.encoder(x)).chunk(2, 1)[0], 2) - m) / s

    def decode(self, z, tiled=True):
        """Vetsi obrazek po dlazdicich, ktere se v prekryvu plynule prolnou, jinak by se na kartu nevesel."""
        s, m = self.scale()
        z = z * s + m
        one = lambda part: self.decoder(self.post_quant_conv(F.pixel_shuffle(part, 2)))
        h, w = z.shape[-2:]
        if not tiled or max(h, w) <= TILE + LAP:
            return one(z).float().cpu()

        def starts(n):
            k = max(1, math.ceil((n - LAP) / (TILE - LAP)))
            return [round(i * (n - TILE) / (k - 1)) if k > 1 else 0 for i in range(k)]

        def ramp(n, a, size):       # vaha dlazdice: na kraji obrazku plna, jinde nabiha
            c = torch.arange(size * CELL) + .5
            up = torch.ones(size * CELL) if a == 0 else (c / (LAP * CELL)).clamp(max=1)
            down = torch.ones(size * CELL) if a + size >= n else ((size * CELL - c) / (LAP * CELL)).clamp(max=1)
            return torch.minimum(up, down)
        out, total = torch.zeros(1, 3, h * CELL, w * CELL), torch.zeros(1, 1, h * CELL, w * CELL)
        for y in starts(h):
            for x in starts(w):
                part = z[..., y:y + TILE, x:x + TILE]
                a, b = part.shape[-2:]
                k = ramp(h, y, a)[:, None] * ramp(w, x, b)
                here = (..., slice(y * CELL, (y + a) * CELL), slice(x * CELL, (x + b) * CELL))
                out[here] += one(part).float().cpu() * k
                total[here] += k
        return out / total


def fill(net, weights, device=None, kind=None):
    """Vlozi vahy do site vytvorene na zarizeni meta; sedet musi kazda. Bez device zustanou v RAM (v souboru)."""
    net.load_state_dict(weights, assign=True)
    return (net if device is None else net.to(device, kind)).eval().requires_grad_(False)
