"""Genera los assets demo (PNG estatico + GIF animado) sin dependencias externas.

Uso: python scripts/build_demo.py
Salida: assets/demo_static.png y assets/demo_anim.gif
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


def gradient_rows(w: int, h: int, stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    """Gradiente vertical por filas. stops = [(posicion 0..1, color), ...]"""
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    stops = sorted(stops, key=lambda s: s[0])
    for y in range(h):
        p = y / max(1, h - 1)
        left = stops[0]
        right = stops[-1]
        for i in range(len(stops) - 1):
            if stops[i][0] <= p <= stops[i + 1][0]:
                left, right = stops[i], stops[i + 1]
                break
        span = max(1e-6, right[0] - left[0])
        col = lerp(left[1], right[1], (p - left[0]) / span)
        draw.line([(0, y), (w, y)], fill=col)
    return img


def star_field(w: int, h: int, count: int, seed: int) -> list[tuple[float, float, float, float]]:
    rng = random.Random(seed)
    stars = []
    for _ in range(count):
        x = rng.uniform(0, w)
        y = rng.uniform(0, h)
        r = rng.choice([1.0, 1.2, 1.5, 1.8, 2.2, 2.8])
        phase = rng.uniform(0, math.tau)
        stars.append((x, y, r, phase))
    return stars


def draw_stars(draw: ImageDraw.ImageDraw, stars, t: float, max_y: float) -> None:
    for x, y, r, phase in stars:
        if y > max_y:
            continue
        tw = 0.55 + 0.45 * math.sin(t + phase)
        c = int(150 + 100 * tw)
        a = 110 + int(145 * tw)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(c, c, 255, a))
        if r > 2.5 and tw > 0.8:
            draw.line((x - r * 3, y, x + r * 3, y), fill=(210, 225, 255, a // 2), width=1)
            draw.line((x, y - r * 3, x, y + r * 3), fill=(210, 225, 255, a // 2), width=1)


def draw_sun(layer: Image.Image, cx: float, cy: float, radius: float, phase: float = 0.0, stripes: int = 7) -> None:
    """Sol synthwave con degradado y franjas horizontales."""
    w, h = layer.size
    sun = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sun)
    box = (cx - radius, cy - radius, cx + radius, cy + radius)
    top = (255, 240, 140)
    bottom = (255, 62, 140)
    for y in range(int(cy - radius), int(cy + radius) + 1):
        p = (y - (cy - radius)) / (2 * radius)
        col = lerp(top, bottom, max(0.0, min(1.0, p)))
        half = math.sqrt(max(0.0, radius * radius - (y - cy) ** 2))
        d.line([(cx - half, y), (cx + half, y)], fill=(*col, 255))
    # Halo + sol en una capa aparte; las franjas se recortan de esa capa para
    # que dejen ver el cielo que queda debajo.
    halo = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse(box, fill=(255, 90, 150, 110))
    halo = halo.filter(ImageFilter.GaussianBlur(radius * 0.22))
    combo = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    combo.alpha_composite(halo)
    combo.alpha_composite(sun)
    cut = ImageDraw.Draw(combo)
    for k in range(stripes):
        p = (k + 0.75 + phase * 0.35) / stripes
        y = cy + radius * 0.12 + p * radius * 0.86
        thickness = 2 + k * 3.4
        cut.rectangle((cx - radius - 3, y, cx + radius + 3, y + thickness), fill=(0, 0, 0, 0))
    layer.alpha_composite(combo)


def mountain_range(w: int, base_y: float, seed: int, amplitude: float, step: int = 90) -> list[tuple[float, float]]:
    rng = random.Random(seed)
    pts: list[tuple[float, float]] = [(-40, base_y + 80)]
    x = -40.0
    while x < w + step:
        y = base_y - rng.uniform(amplitude * 0.25, amplitude)
        pts.append((x, y))
        x += rng.uniform(step * 0.55, step * 1.25)
        pts.append((x, base_y - rng.uniform(0, amplitude * 0.25)))
        x += rng.uniform(step * 0.3, step * 0.7)
    pts.append((w + 40, base_y + 80))
    return pts


def draw_scene(
    w: int,
    h: int,
    horizon: int,
    sun_cx: float,
    sun_cy: float,
    sun_r: float,
    phase: float = 0.0,
    seed: int = 7,
    figure: bool = True,
    stars_count: int = 130,
) -> Image.Image:
    # Cielo
    sky = gradient_rows(
        w,
        horizon + 2,
        [
            (0.0, (4, 6, 30)),
            (0.38, (18, 14, 66)),
            (0.66, (72, 24, 112)),
            (0.86, (190, 44, 112)),
            (1.0, (255, 110, 118)),
        ],
    )
    canvas = Image.new("RGBA", (w, h), (7, 7, 28, 255))
    canvas.paste(sky, (0, 0))

    stars = star_field(w, horizon * 0.8, stars_count, seed)
    star_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_stars(ImageDraw.Draw(star_layer), stars, phase, horizon * 0.82)
    canvas.alpha_composite(star_layer)

    # Sol
    draw_sun(canvas, sun_cx, sun_cy + math.sin(phase * 0.8) * sun_r * 0.035, sun_r, phase=phase)

    # Montañas lejanas
    far = mountain_range(w, horizon, seed + 1, h * 0.11, step=w // 13)
    far_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(far_layer)
    fd.polygon(far + [(w + 40, horizon + 40), (-40, horizon + 40)], fill=(41, 22, 86, 255))
    # brillo magenta en la cresta
    fd.line(far[1:-1], fill=(255, 92, 163, 120), width=max(2, w // 520))
    far_layer = far_layer.filter(ImageFilter.GaussianBlur(0.6))
    canvas.alpha_composite(far_layer)

    near = mountain_range(w, horizon + 2, seed + 5, h * 0.065, step=w // 16)
    nd = ImageDraw.Draw(canvas)
    nd.polygon(near + [(w + 40, horizon + 40), (-40, horizon + 40)], fill=(15, 10, 43, 255))

    # Agua
    water_h = h - horizon
    water = gradient_rows(
        w,
        water_h,
        [
            (0.0, (122, 36, 112)),
            (0.12, (64, 22, 86)),
            (0.45, (24, 14, 62)),
            (1.0, (6, 7, 28)),
        ],
    ).convert("RGBA")
    canvas.paste(water, (0, horizon))

    # Reflejo del sol
    refl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rd = ImageDraw.Draw(refl)
    rng = random.Random(seed + 11)
    y = horizon + 4
    k = 0
    while y < h:
        p = (y - horizon) / max(1, water_h)
        half = sun_r * (0.22 + 0.85 * p)
        jitter = math.sin(phase * 2 + k * 1.7) * sun_r * 0.05
        shimmer = rng.uniform(0.55, 1.0)
        col = lerp((255, 210, 120), (255, 86, 160), min(1.0, p * 1.3 + 0.1))
        alpha = int((130 - 90 * p) * shimmer)
        gap = max(2, int(3 + p * h * 0.02))
        for seg in range(4):
            if rng.random() < 0.3:
                continue
            cx = sun_cx + jitter + rng.uniform(-half, half) * 0.55
            half_seg = half * rng.uniform(0.25, 0.65)
            rd.rounded_rectangle(
                (cx - half_seg, y, cx + half_seg, y + gap),
                radius=gap // 2,
                fill=(*col, alpha),
            )
        y += gap + max(2, int(3 + p * 8))
        k += 1
    refl = refl.filter(ImageFilter.GaussianBlur(max(0.8, w / 1400)))
    canvas.alpha_composite(refl)

    # Rejilla neón en perspectiva
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    vp_x, vp_y = sun_cx, horizon + 1
    line_w = max(2, w // 560)
    bottom_y = h + 2
    for i in range(-10, 11):
        x_bottom = sun_cx + i * w * 0.115
        gd.line([(vp_x, vp_y), (x_bottom, bottom_y)], fill=(71, 232, 255, 175), width=line_w)
    bands = 11
    for k in range(bands):
        f = (k + (phase * 0.55) % 1.0) / bands
        yy = horizon + (h - horizon) * (f ** 1.9) * 1.08
        if yy <= horizon + 2 or yy > h + 2:
            continue
        fade = (yy - horizon) / water_h
        gd.line([(0, yy), (w, yy)], fill=(255, 82, 196, int(110 + 95 * fade)), width=line_w)
    glow = grid.filter(ImageFilter.GaussianBlur(max(2.0, w / 300)))
    canvas.alpha_composite(glow)
    canvas.alpha_composite(grid.filter(ImageFilter.GaussianBlur(0.4)))

    # Partículas flotantes
    part = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pd = ImageDraw.Draw(part)
    prng = random.Random(seed + 23)
    for i in range(26):
        bx = prng.uniform(0, w)
        by = prng.uniform(horizon * 0.35, h * 0.95)
        speed = prng.uniform(0.4, 1.4)
        drift = (phase * speed + i * 0.37) % 1.0
        px = bx + math.sin(phase + i) * 18 + drift * 60
        py = by - ((phase * 0.35 * speed + i * 0.13) % 1.0) * 110
        r = prng.uniform(1.5, 4.2)
        alpha = int(90 + 130 * (0.5 + 0.5 * math.sin(phase * 2 + i)))
        color = (255, 110, 200, alpha) if i % 3 else (110, 240, 255, alpha)
        pd.ellipse((px - r, py - r, px + r, py + r), fill=color)
    pglow = part.filter(ImageFilter.GaussianBlur(5))
    canvas.alpha_composite(pglow)
    canvas.alpha_composite(part)

    # Acantilado y figura
    if figure:
        cliff = [
            (w * 0.56, h),
            (w * 0.61, horizon + h * 0.075),
            (w * 0.69, horizon + h * 0.045),
            (w * 0.76, horizon + h * 0.07),
            (w * 0.83, horizon + h * 0.055),
            (w + 4, horizon + h * 0.095),
            (w + 4, h),
        ]
        cd = ImageDraw.Draw(canvas)
        cd.polygon(cliff, fill=(7, 5, 23, 255))
        # borde iluminado
        cd.line(cliff[1:-2], fill=(255, 95, 180, 110), width=max(2, w // 600))

        fx = w * 0.70
        fy = horizon + h * 0.052  # pies
        scale = h / 700.0
        ink = (5, 4, 18, 255)
        # piernas
        cd.rounded_rectangle((fx - 13 * scale, fy - 46 * scale, fx - 2 * scale, fy), radius=3 * scale, fill=ink)
        cd.rounded_rectangle((fx + 3 * scale, fy - 46 * scale, fx + 14 * scale, fy), radius=3 * scale, fill=ink)
        # abrigo
        cd.polygon(
            [
                (fx - 21 * scale, fy - 112 * scale),
                (fx + 19 * scale, fy - 112 * scale),
                (fx + 27 * scale, fy - 43 * scale),
                (fx - 25 * scale, fy - 43 * scale),
            ],
            fill=ink,
        )
        # cabeza
        cd.ellipse((fx - 15 * scale, fy - 145 * scale, fx + 15 * scale, fy - 110 * scale), fill=ink)
        # bufanda
        wave = math.sin(phase * 2.0) * 7 * scale
        cd.line(
            [
                (fx + 6 * scale, fy - 114 * scale),
                (fx + 40 * scale, fy - 104 * scale + wave),
                (fx + 70 * scale, fy - 116 * scale - wave * 0.6),
            ],
            fill=(255, 86, 170, 255),
            width=max(2, int(7 * scale)),
            joint="curve",
        )
        # farolillo
        lx = fx + 33 * scale
        ly = fy - 62 * scale + math.sin(phase * 2.4) * 3 * scale
        glow_col = (95, 236, 255)
        lg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        lgd = ImageDraw.Draw(lg)
        r = (40 + 6 * math.sin(phase * 3)) * scale
        lgd.ellipse((lx - r, ly - r, lx + r, ly + r), fill=(*glow_col, 120))
        lg = lg.filter(ImageFilter.GaussianBlur(16 * scale))
        canvas.alpha_composite(lg)
        cd = ImageDraw.Draw(canvas)
        cd.line([(fx + 18 * scale, fy - 102 * scale), (fx + 26 * scale, fy - 78 * scale), (lx, ly - 12 * scale)], fill=ink, width=max(2, int(5 * scale)))
        rr = 7 * scale
        cd.rounded_rectangle((lx - rr, ly - rr, lx + rr, ly + rr), radius=2 * scale, fill=(220, 252, 255, 255))
        cd.rectangle((lx - rr, ly - rr, lx + rr, ly - rr + 2 * scale), fill=ink)

    # Viñeta suave
    vignette = Image.new("L", (w, h), 0)
    vd = ImageDraw.Draw(vignette)
    vd.ellipse((-w * 0.25, -h * 0.25, w * 1.25, h * 1.25), fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(w * 0.08))
    dark = Image.new("RGBA", (w, h), (2, 2, 12, 90))
    canvas = Image.composite(canvas, Image.alpha_composite(canvas, dark), vignette)
    return canvas.convert("RGB")


def build_static() -> Path:
    img = draw_scene(
        1600,
        1200,
        horizon=760,
        sun_cx=800,
        sun_cy=612,
        sun_r=260,
        phase=0.65,
        seed=7,
        figure=True,
        stars_count=170,
    )
    out = ASSETS / "demo_static.png"
    img.save(out, "PNG", optimize=True)
    print(f"[demo] {out.name}: {img.size[0]}x{img.size[1]} ({out.stat().st_size / 1_000_000:.2f} MB)")
    return out


def build_animated() -> Path:
    w, h, horizon = 900, 700, 430
    frames: list[Image.Image] = []
    count = 24
    duration_ms = 90
    for i in range(count):
        phase = i / count * math.tau
        frames.append(
            draw_scene(
                w,
                h,
                horizon=horizon,
                sun_cx=450,
                sun_cy=340,
                sun_r=148,
                phase=phase,
                seed=21,
                figure=True,
                stars_count=70,
            )
        )
    # Paleta global de 128 colores para que el GIF sea ligero y coherente.
    palette_src = frames[0].quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pal_frames = [f.quantize(palette=palette_src, dither=Image.Dither.FLOYDSTEINBERG) for f in frames]
    out = ASSETS / "demo_anim.gif"
    pal_frames[0].save(
        out,
        "GIF",
        save_all=True,
        append_images=pal_frames[1:],
        duration=duration_ms,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"[demo] {out.name}: {w}x{h}, {count} frames, {duration_ms} ms/frame ({out.stat().st_size / 1_000_000:.2f} MB)")
    return out


if __name__ == "__main__":
    build_static()
    build_animated()
