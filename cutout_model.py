# -*- coding: utf-8 -*-
"""
Sit BiRefNet, ktera na fotce najde popredi (lidi, zvirata, veci). Jen vypocet, bez casti pro uceni, aby pro ni nebylo
potreba instalovat dalsi baliky ani poustet kod stazeny z internetu. Vysledky jsou stejne jako u puvodniho kodu.

Prevzato a zkraceno z https://github.com/ZhengPeng7/BiRefNet (MIT, Copyright (c) 2024 ZhengPeng),
paterni sit Swin Transformer z https://github.com/microsoft/Swin-Transformer (MIT, Copyright (c) Microsoft Corporation).
Uplne zneni licence MIT je v souboru LICENSE.
"""
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.ops import deform_conv2d

WINDOW = 12
CHANNELS = [3072, 1536, 768, 384]


def resize(x, like):
    return F.interpolate(x, size=like.shape[2:], mode="bilinear", align_corners=True)


# ======================= Swin-L =======================
def windows(x):
    b, h, w, c = x.shape
    return x.view(b, h // WINDOW, WINDOW, w // WINDOW, WINDOW, c).transpose(2, 3).reshape(-1, WINDOW * WINDOW, c)


class Mlp(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.fc1, self.fc2 = nn.Linear(dim, 4 * dim), nn.Linear(4 * dim, dim)

    def forward(self, x):
        return self.fc2(F.gelu(self.fc1(x)))


class Attention(nn.Module):
    def __init__(self, dim, heads):
        super().__init__()
        self.heads = heads
        self.relative_position_bias_table = nn.Parameter(torch.zeros((2 * WINDOW - 1) ** 2, heads))
        self.register_buffer("relative_position_index", torch.zeros(WINDOW ** 2, WINDOW ** 2, dtype=torch.long))
        self.qkv, self.proj = nn.Linear(dim, 3 * dim), nn.Linear(dim, dim)

    def forward(self, x, mask):
        b, n, c = x.shape
        bias = self.relative_position_bias_table[self.relative_position_index.view(-1)].view(n, n, -1).permute(2, 0, 1)
        q, k, v = self.qkv(x).reshape(b, n, 3, self.heads, c // self.heads).permute(2, 0, 3, 1, 4)
        if mask is None:
            out = F.scaled_dot_product_attention(q, k, v, bias[None].to(q.dtype))
        else:
            # po castech: maska pro vsechna okna najednou by u velke fotky zabrala stovky MB
            out = torch.cat([F.scaled_dot_product_attention(q[i:i + 64], k[i:i + 64], v[i:i + 64],
                                                            (bias[None] + mask[i:i + 64, None]).to(q.dtype))
                             for i in range(0, b, 64)])
        return self.proj(out.transpose(1, 2).reshape(b, n, c))


class Block(nn.Module):
    def __init__(self, dim, heads, shift):
        super().__init__()
        self.shift = shift
        self.norm1, self.attn = nn.LayerNorm(dim), Attention(dim, heads)
        self.norm2, self.mlp = nn.LayerNorm(dim), Mlp(dim)

    def forward(self, x, mask):
        _, h, w, c = x.shape
        y = F.pad(self.norm1(x), (0, 0, 0, -w % WINDOW, 0, -h % WINDOW))
        hp, wp = y.shape[1:3]
        if self.shift:
            y = torch.roll(y, (-self.shift, -self.shift), (1, 2))
        y = self.attn(windows(y), mask if self.shift else None)
        y = y.view(1, hp // WINDOW, wp // WINDOW, WINDOW, WINDOW, c).transpose(2, 3).reshape(1, hp, wp, c)
        if self.shift:
            y = torch.roll(y, (self.shift, self.shift), (1, 2))
        x = x + y[:, :h, :w]
        return x + self.mlp(self.norm2(x))


class Merge(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.reduction, self.norm = nn.Linear(4 * dim, 2 * dim, bias=False), nn.LayerNorm(4 * dim)

    def forward(self, x):
        x = F.pad(x, (0, 0, 0, x.shape[2] % 2, 0, x.shape[1] % 2))
        x = torch.cat([x[:, 0::2, 0::2], x[:, 1::2, 0::2], x[:, 0::2, 1::2], x[:, 1::2, 1::2]], -1)
        return self.reduction(self.norm(x))


class Stage(nn.Module):
    def __init__(self, dim, depth, heads, last):
        super().__init__()
        self.blocks = nn.ModuleList([Block(dim, heads, i % 2 * (WINDOW // 2)) for i in range(depth)])
        self.downsample = None if last else Merge(dim)

    def forward(self, x):
        # okna posunuta pres okraj spoji mista, ktera spolu nesousedi; maska jim nedovoli se ovlivnit
        h, w = (n + -n % WINDOW for n in x.shape[1:3])
        part, n = torch.zeros((1, h, w, 1), device=x.device), 0
        cuts = (slice(0, -WINDOW), slice(-WINDOW, -(WINDOW // 2)), slice(-(WINDOW // 2), None))
        for a in cuts:
            for b in cuts:
                part[:, a, b] = n
                n += 1
        part = windows(part)[..., 0]
        mask = (part[:, None] != part[:, :, None]) * -100.0
        for block in self.blocks:
            x = block(x, mask)
        return x


class Patches(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.proj, self.norm = nn.Conv2d(3, dim, 4, 4), nn.LayerNorm(dim)

    def forward(self, x):
        return self.norm(self.proj(x).permute(0, 2, 3, 1))


class Swin(nn.Module):
    def __init__(self, dim=192, depths=(2, 2, 18, 2), heads=(6, 12, 24, 48)):
        super().__init__()
        self.patch_embed = Patches(dim)
        self.layers = nn.ModuleList([Stage(dim << i, d, h, i == 3) for i, (d, h) in enumerate(zip(depths, heads))])
        for i in range(4):
            self.add_module("norm{}".format(i), nn.LayerNorm(dim << i))

    def forward(self, x):
        x, out = self.patch_embed(x), []
        for i, layer in enumerate(self.layers):
            x = layer(x)
            out.append(getattr(self, "norm{}".format(i))(x).permute(0, 3, 1, 2))
            if layer.downsample:
                x = layer.downsample(x)
        return out


# ======================= dekoder =======================
class Deformable(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.pad = size // 2
        self.offset_conv = nn.Conv2d(64, 2 * size * size, size, padding=self.pad)
        self.modulator_conv = nn.Conv2d(64, size * size, size, padding=self.pad)
        self.regular_conv = nn.Conv2d(64, 256, size, padding=self.pad, bias=False)

    def forward(self, x):
        return deform_conv2d(x, self.offset_conv(x), self.regular_conv.weight, padding=self.pad,
                             mask=2 * torch.sigmoid(self.modulator_conv(x)))


class Branch(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.atrous_conv, self.bn = Deformable(size), nn.BatchNorm2d(256)

    def forward(self, x):
        return F.relu(self.bn(self.atrous_conv(x)))


class Pyramid(nn.Module):
    def __init__(self):
        super().__init__()
        self.aspp1 = Branch(1)
        self.aspp_deforms = nn.ModuleList([Branch(n) for n in (1, 3, 7)])
        self.global_avg_pool = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Conv2d(64, 256, 1, bias=False), nn.BatchNorm2d(256), nn.ReLU())
        self.conv1, self.bn1 = nn.Conv2d(256 * 5, 64, 1, bias=False), nn.BatchNorm2d(64)

    def forward(self, x):
        parts = [self.aspp1(x)] + [m(x) for m in self.aspp_deforms]
        parts.append(self.global_avg_pool(x).expand_as(parts[0]))
        return F.relu(self.bn1(self.conv1(torch.cat(parts, 1))))


class DecoderBlock(nn.Module):
    def __init__(self, inside, out):
        super().__init__()
        self.conv_in, self.bn_in = nn.Conv2d(inside, 64, 3, padding=1), nn.BatchNorm2d(64)
        self.dec_att = Pyramid()
        self.conv_out, self.bn_out = nn.Conv2d(64, out, 3, padding=1), nn.BatchNorm2d(out)

    def forward(self, x):
        return self.bn_out(self.conv_out(self.dec_att(F.relu(self.bn_in(self.conv_in(x))))))


class Lateral(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.conv = nn.Conv2d(n, n, 1)

    def forward(self, x):
        return self.conv(x)


class Convs(nn.Module):
    def __init__(self, inside, out):
        super().__init__()
        self.conv1, self.conv_out = nn.Conv2d(inside, 64, 3, padding=1), nn.Conv2d(64, out, 3, padding=1)

    def forward(self, x):
        return self.conv_out(self.conv1(x))


class Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        a, b, c, d = CHANNELS
        for n, inside, out in ((5, 3 << 10, a), (4, 3 << 8, a), (3, 3 << 6, b), (2, 3 << 4, c), (1, 3, d)):
            self.add_module("ipt_blk{}".format(n), Convs(inside, out // 8))
        for n, inside, out in ((4, a + a // 8, b), (3, b + a // 8, c), (2, c + b // 8, d), (1, d + c // 8, d // 2)):
            self.add_module("decoder_block{}".format(n), DecoderBlock(inside, out))
        for n, size in ((4, b), (3, c), (2, d)):
            self.add_module("lateral_block{}".format(n), Lateral(size))
            self.add_module("gdt_convs_{}".format(n), nn.Sequential(nn.Conv2d(size, 16, 3, padding=1), nn.BatchNorm2d(16), nn.ReLU()))
            self.add_module("gdt_convs_attn_{}".format(n), nn.Sequential(nn.Conv2d(16, 1, 1)))
        self.conv_out1 = nn.Sequential(nn.Conv2d(d // 2 + d // 8, 1, 1))

    def picture(self, n, image, x):
        """Prida ke vstupu x puvodni obrazek poskladany po dlazdicich do kanalu."""
        k = image.shape[-1] // x.shape[-1]
        b, c, h, w = image.shape
        tiles = image.view(b, c, k, h // k, k, w // k).permute(0, 1, 2, 4, 3, 5).reshape(b, c * k * k, h // k, w // k)
        return torch.cat((x, getattr(self, "ipt_blk{}".format(n))(tiles)), 1)

    def forward(self, image, levels):
        x = levels[3]
        for n in (4, 3, 2):
            p = getattr(self, "decoder_block{}".format(n))(self.picture(n + 1, image, x))
            p = p * getattr(self, "gdt_convs_attn_{}".format(n))(getattr(self, "gdt_convs_{}".format(n))(p)).sigmoid()
            side = levels[n - 2]
            x = resize(p, side) + getattr(self, "lateral_block{}".format(n))(side)
        x = resize(self.decoder_block1(self.picture(2, image, x)), image)
        return self.conv_out1(self.picture(1, image, x))


class BiRefNet(nn.Module):
    """Vstup 1x3xHxW (strany delitelne 32, normovane jako ImageNet), vystup 1x1xHxW: 0 pozadi, 1 popredi."""

    def __init__(self):
        super().__init__()
        self.bb = Swin()
        self.squeeze_module = nn.Sequential(DecoderBlock(sum(CHANNELS), CHANNELS[0]))
        self.decoder = Decoder()

    def load(self, weights):
        """Nacte vahy; casti, ktere slouzily jen uceni, se vynechaji."""
        mine = set(self.state_dict())
        self.load_state_dict({k: v for k, v in weights.items() if k in mine})
        return self

    def forward(self, image):
        half = self.bb(F.interpolate(image, scale_factor=0.5, mode="bilinear", align_corners=True))
        levels = [torch.cat((x, resize(y, x)), 1) for x, y in zip(self.bb(image), half)]
        del half
        last = levels[3]
        levels[3] = self.squeeze_module(torch.cat([resize(x, last) for x in levels[:3]] + [last], 1))
        return self.decoder(image, levels).sigmoid()
