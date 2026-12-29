"""Motor de composicion, compresion y exportacion.

Puntos clave:
- El encuadre es "cover + zoom + pan": el render siempre cubre el lienzo.
- El lienzo se compone una vez (fondo -> render -> borde) y despues se divide
  en slots: Middle+Right o las 5 tiras de Workshop.
- Los PNG estáticos se compresionan con optimizacion PNG y cuantizacion si
  hiciera falta. Los animados se codifican con FFmpeg (palettegen/paletteuse)
  buscando la mejor combinacion de fps/colores/duración que quede bajo 5 MB.
- El watermark de preview vive solo en el frontend; aqui nunca se dibuja.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import json
import math
import re
import subprocess
import time
import zipfile
import zlib
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .borders import border_page_file, load_border_meta
from .config import (
    BASE_ANIM_FPS,
    BG_ART_REF_WIDTH,
    EXPORT_DIR,
    GIF_FPS_OPTIONS,
    GIF_PRIORITIES,
    MAX_ANIM_SECONDS,
    MAX_ARTWORK_BYTES,
    MAX_GIF_FPS,
    MAX_ZOOM,
    TEMPLATES,
)
from .media import (
    ApiError,
    GifReader,
    get_gif_reader,
    load_meta,
    load_static_rgba,
    require_ffmpeg,
    validate_id,
)

MATTE_RGBA = (11, 16, 24, 255)
FREE_PAN_KEEP = 40.0
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ProgressFn = Callable[[int, str], None]


# ---------------------------------------------------------------------------
# Normalizacion de la peticion
# ---------------------------------------------------------------------------

def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _as_float(value: Any, default: float) -> float:
    try:
        out = float(value)
        if not math.isfinite(out):
            return default
        return out
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def compute_view(
    media: dict[str, Any], W: int, H: int, zoom: float, ox: float, oy: float, free: bool = False
) -> dict[str, float]:
    sw = float(media["width"])
    sh = float(media["height"])
    base = max(W / sw, H / sh)
    z = _clamp(zoom, 1.0, MAX_ZOOM)
    scale = base * z
    rw = sw * scale
    rh = sh * scale
    mx = max(0.0, (rw - W) / 2.0)
    my = max(0.0, (rh - H) / 2.0)
    if free:
        # Workshop: el render se mueve libre; siempre quedan FREE_PAN_KEEP px visibles.
        mx = max(mx, (rw + W) / 2.0 - FREE_PAN_KEEP)
        my = max(my, (rh + H) / 2.0 - FREE_PAN_KEEP)
    cx = _clamp(ox, -mx, mx)
    cy = _clamp(oy, -my, my)
    left = (W - rw) / 2.0 + cx
    top = (H - rh) / 2.0 + cy
    return {
        # True si el render deja parte del lienzo sin cubrir.
        "gap": left > 0.5 or top > 0.5 or left + rw < W - 0.5 or top + rh < H - 0.5,
        "sw": sw,
        "sh": sh,
        "zoom": z,
        "scale": scale,
        "rw": rw,
        "rh": rh,
        "left": left,
        "top": top,
        "ox": cx,
        "oy": cy,
        "mx": mx,
        "my": my,
        "cropW": W / scale,
        "cropH": H / scale,
    }


def _is_animated_image(media: dict[str, Any] | None) -> bool:
    """GIF o WebP animado (se guardan con kind "gif" y animated=True)."""
    if not media or media.get("kind") != "gif" or not media.get("animated"):
        return False
    return int(media.get("frameCount") or 1) > 1


def _is_animated_asset(media: dict[str, Any] | None) -> bool:
    return bool(media) and (media.get("kind") == "video" or _is_animated_image(media))


def _asset_duration(media: dict[str, Any] | None) -> float:
    if not _is_animated_asset(media):
        return 0.0
    return max(0.05, float(media.get("duration") or 0.0))


def resolve_context(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError("Petición inválida.", 400, "bad_request")
    template_key = payload.get("template")
    if template_key not in TEMPLATES:
        raise ApiError("Plantilla desconocida.", 400, "bad_template")
    template = TEMPLATES[template_key]

    source_id = payload.get("sourceId")
    if not source_id:
        raise ApiError("Primero carga un render principal.", 400, "missing_source")
    media = load_meta(validate_id(source_id, "render"))
    if media.get("role") != "main":
        raise ApiError("El archivo indicado no es un render principal.", 400)

    W, H = int(template["width"]), int(template["height"])
    zoom = _clamp(_as_float(payload.get("zoom"), 1.0), 1.0, MAX_ZOOM)
    view = compute_view(media, W, H, zoom, _as_float(payload.get("offsetX"), 0.0), _as_float(payload.get("offsetY"), 0.0),
                        free=template.get("family") == "workshop")

    frame_count = max(1, int(media.get("frameCount") or 1))

    background = None
    bg_id = payload.get("backgroundId")
    if bg_id:
        background = load_meta(validate_id(str(bg_id), "fondo"))
        if background.get("role") != "background":
            raise ApiError("El archivo indicado no es un fondo.", 400)

    # Frame/instante elegidos. Si el fondo es animado (p. ej. Captura 16:9 con
    # fondo GIF/WebP animado o video) el frame o instante tambien puede salir
    # del fondo, no solo del render principal.
    frame_limit = frame_count
    if background and background.get("kind") == "gif" and background.get("animated"):
        frame_limit = max(frame_limit, max(1, int(background.get("frameCount") or 1)))
    frame_index = max(0, min(frame_limit - 1, _as_int(payload.get("frameIndex"), 0)))
    capture_limit = max(0.0, float(media.get("duration") or 0.0))
    if background and background.get("kind") == "video":
        capture_limit = max(capture_limit, max(0.0, float(background.get("duration") or 0.0)))
    capture_time = _clamp(_as_float(payload.get("captureTime"), 0.0), 0.0, capture_limit)

    bg_fit = payload.get("backgroundFit")
    if bg_fit not in {"cover", "contain"}:
        bg_fit = "cover"

    # Modo de salida. Un fondo animado (GIF/WebP animado o video) convierte la
    # salida en GIF animado aunque el render principal sea estatico; un video
    # principal opaco tapa el fondo, asi que en ese caso el fondo ni cuenta.
    req_mode = payload.get("sourceMode")
    main_animated = media["kind"] == "video" or (
        media["kind"] == "gif" and bool(media.get("animated")) and req_mode == "animated"
    )
    bg_visible = background is not None and (
        media["kind"] != "video" or bool(media.get("hasAlpha")) or view["gap"]
    )
    bg_animated = _is_animated_asset(background) and bg_visible
    # Zona del fondo que muestra Steam (Middle/Right/Featured se recortan de la
    # zona de showcases, no se "cubren" al lienzo entero).
    bg_crop = bg_crop_rect(background, template) if bg_visible and background else None
    if template["staticOnly"]:
        output_mode = "static"
    elif main_animated or bg_animated:
        output_mode = "animated"
    else:
        output_mode = "static"

    # Compromiso calidad / fluidez del GIF.
    priority = str(payload.get("gifPriority") or "balanced").lower()
    if priority not in GIF_PRIORITIES:
        priority = "balanced"
    target_fps = _as_int(payload.get("targetFps"), BASE_ANIM_FPS)
    if target_fps not in GIF_FPS_OPTIONS:
        target_fps = min(GIF_FPS_OPTIONS, key=lambda value: abs(value - target_fps))
    target_fps = int(min(max(target_fps, 1), MAX_GIF_FPS))
    base_fps = target_fps if output_mode == "animated" else BASE_ANIM_FPS

    raw_border = payload.get("border") if isinstance(payload.get("border"), dict) else {}
    btype = raw_border.get("type")
    if btype not in {"none", "simple", "custom"}:
        btype = "none"
    color = str(raw_border.get("color") or "#66c0f4")
    if not HEX_RE.match(color):
        color = "#66c0f4"
    fit = raw_border.get("fit")
    if fit not in {"contain", "cover", "stretch"}:
        fit = "contain"
    style = raw_border.get("style")
    if style not in {"solid", "double", "neon"}:
        style = "solid"
    max_duration = round(_clamp(_as_float(payload.get("maxDuration"), MAX_ANIM_SECONDS), 1.0, MAX_ANIM_SECONDS), 2)
    border_pack = None
    custom_id = raw_border.get("customId")
    if btype == "custom":
        if not custom_id:
            raise ApiError("Selecciona o sube un paquete de bordes.", 400, "missing_border")
        border_pack = load_border_meta(validate_id(str(custom_id), "borde"))
        if not border_pack.get("pages"):
            raise ApiError("El paquete de bordes no contiene PNGs.", 400, "empty_border")
        btype = "custom"
    else:
        custom_id = None
    page_count = len(border_pack.get("pages", [])) if border_pack else 1
    page_index = max(0, min(page_count - 1, _as_int(raw_border.get("pageIndex"), 0)))

    spec: dict[str, Any] = {
        "template": template_key,
        "sourceId": media["id"],
        # Uso del render principal: "animated" solo si el propio render anima.
        # Un GIF elegido como frame fijo sigue fijo aunque el fondo anime.
        "sourceMode": "animated" if main_animated else "static",
        "frameIndex": frame_index,
        "captureTime": round(capture_time, 3),
        "maxDuration": max_duration,
        "gifPriority": priority,
        "targetFps": target_fps,
        "zoom": round(view["zoom"], 5),
        "offsetX": round(view["ox"], 3),
        "offsetY": round(view["oy"], 3),
        "backgroundId": background["id"] if background else None,
        "backgroundFit": bg_fit,
        "backgroundOpacity": round(_clamp(_as_float(payload.get("backgroundOpacity"), 100.0) / 100.0, 0.0, 1.0), 4),
        "border": {
            "type": btype,
            "style": style,
            "thickness": max(0, min(80, _as_int(raw_border.get("thickness"), 14))),
            "color": color.lower(),
            "radius": max(0, min(400, _as_int(raw_border.get("radius"), 18))),
            "opacity": round(_clamp(_as_float(raw_border.get("opacity"), 100.0) / 100.0, 0.05, 1.0), 4),
            "customId": custom_id,
            "pageIndex": page_index,
            "sequence": bool(raw_border.get("sequence")) and page_count > 1,
            "fit": fit,
            "customOpacity": round(
                _clamp(_as_float(raw_border.get("customOpacity"), 100.0) / 100.0, 0.05, 1.0), 4
            ),
        },
    }
    # Loop de salida: dura lo que la capa animada mas larga (render o fondo),
    # limitado por maxDuration. Cada capa repite su propio ciclo si es mas corta.
    source_loop = 0.0
    loop_duration = 0.0
    if output_mode == "animated":
        main_dur = _asset_duration(media) if main_animated else 0.0
        bg_dur = _asset_duration(background) if bg_animated else 0.0
        source_loop = max(main_dur, bg_dur, 0.1)
        loop_duration = max(0.1, min(source_loop, max_duration))

    return {
        "template": template,
        "template_key": template_key,
        "media": media,
        "background": background,
        "border_pack": border_pack,
        "spec": spec,
        "output_mode": output_mode,
        "main_animated": main_animated,
        "bg_animated": bg_animated,
        "bg_visible": bg_visible,
        "bg_crop": bg_crop,
        "width": W,
        "height": H,
        "view": view,
        "loop_duration": loop_duration,
        "source_loop_duration": source_loop,
        "gif_priority": priority,
        "base_fps": base_fps,
        "base_frames": max(1, int(round(loop_duration * base_fps))) if output_mode == "animated" else 1,
    }


def output_format(ctx: dict[str, Any]) -> str:
    return "gif" if ctx["output_mode"] == "animated" else "png"


def output_slots(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    ext = output_format(ctx)
    budgeted = bool(ctx["template"].get("budgeted"))
    result = []
    for slot in ctx["template"]["slots"]:
        result.append(
            {
                "slot": slot["name"],
                "filename": f"{slot['name']}.{ext}",
                "x": slot["x"],
                "y": slot["y"],
                "width": slot["width"],
                "height": slot["height"],
                "format": ext.upper(),
                "budgeted": budgeted,
                "limit": MAX_ARTWORK_BYTES if budgeted else None,
            }
        )
    return result


# ---------------------------------------------------------------------------
# Utilidades de imagen
# ---------------------------------------------------------------------------

def _visible_dest(
    W: int, H: int, view: dict[str, float], x0: float, y0: float, x1: float, y1: float
) -> tuple[int, int, int, int]:
    """Rectangulo (x, y, ancho, alto) del lienzo que ocupa la parte visible del render."""
    scale = view["scale"]
    dx = max(0, min(W - 1, int(round(view["left"] + x0 * scale))))
    dy = max(0, min(H - 1, int(round(view["top"] + y0 * scale))))
    dw = max(1, min(W - dx, int(round((x1 - x0) * scale))))
    dh = max(1, min(H - dy, int(round((y1 - y0) * scale))))
    return dx, dy, dw, dh


def _empty_canvas(ctx: dict[str, Any]) -> Image.Image:
    """Base sin fondo: color mate si el render no cubre todo, transparente si no."""
    color = MATTE_RGBA if ctx["view"].get("gap") else (0, 0, 0, 0)
    return Image.new("RGBA", (ctx["width"], ctx["height"]), color)


def _resize_from_view(frame: Image.Image, W: int, H: int, view: dict[str, float]) -> Image.Image:
    scale = view["scale"]
    sw, sh = frame.size
    x0 = _clamp(-view["left"] / scale, 0.0, float(sw))
    y0 = _clamp(-view["top"] / scale, 0.0, float(sh))
    x1 = _clamp((W - view["left"]) / scale, 0.0, float(sw))
    y1 = _clamp((H - view["top"]) / scale, 0.0, float(sh))
    if view.get("gap"):
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dx, dy, dw, dh = _visible_dest(W, H, view, x0, y0, x1, y1)
        out.paste(frame.convert("RGBA").resize((dw, dh), Image.Resampling.LANCZOS, box=(x0, y0, x1, y1)), (dx, dy))
        return out
    if x1 - x0 < 0.01 or y1 - y0 < 0.01:
        return ImageOps.fit(frame, (W, H), method=Image.Resampling.LANCZOS)
    return frame.resize((W, H), Image.Resampling.LANCZOS, box=(x0, y0, x1, y1))


def bg_display_scale(bg: dict[str, Any]) -> float:
    """Escala con la que Steam pinta el fondo.

    Los videos de fondo se muestran siempre a 1920 px de ancho (CSS del perfil),
    tambien los 4K. Los GIF/WebP animados 16:9 son copias de esos videos y se
    tratan igual. El resto de imagenes va a tamano real.
    """
    sw, sh = float(bg.get("width") or 0), float(bg.get("height") or 0)
    if sw <= 0 or sh <= 0:
        return 1.0
    wide_anim = bool(bg.get("animated")) and abs(sw / sh - 16 / 9) < 0.04
    return BG_ART_REF_WIDTH / sw if bg.get("kind") == "video" or wide_anim else 1.0


def bg_crop_rect(bg: dict[str, Any], template: dict[str, Any]) -> tuple[int, int, int, int] | None:
    """Zona del fondo que muestra Steam para esta plantilla (metodo de sapic).

    Steam pinta el fondo centrado y pegado arriba, a la escala de
    `bg_display_scale`; el rectangulo devuelto va en pixeles del archivo (en un
    video 4K mide el doble que el lienzo). En un fondo de 1920 px Middle y Featured empiezan en
    x=495 y Right en x=1010, todos en y=256; en otros anchos se desplaza con el
    centro. El rectangulo puede salirse del fondo
    (esa parte queda del color mate). Devuelve None si la plantilla no recorta
    o el fondo no llega a la zona de showcases.
    """
    crop = template.get("bgCrop")
    if not crop:
        return None
    try:
        sw = int(bg.get("width") or 0)
        sh = int(bg.get("height") or 0)
    except (TypeError, ValueError):
        return None
    # Fondos cuadrados pequenos: Steam los repite como mosaico, asi que no
    # tiene sentido recortar una zona concreta (se mantiene el ajuste normal).
    if sw == sh and sw < 700:
        return None
    scale = bg_display_scale(bg)
    dw, dh = round(sw * scale), round(sh * scale)
    x = dw // 2 + int(crop["x"]) - int(BG_ART_REF_WIDTH) // 2
    y = int(crop["y"])
    w, h = int(template["width"]), int(template["height"])
    if y >= dh or x >= dw or x + w <= 0:
        return None
    return (round(x / scale), round(y / scale), round(w / scale), round(h / scale))


def _fit_background(
    img: Image.Image,
    W: int,
    H: int,
    fit: str,
    opacity: float = 1.0,
    crop: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    """Coloca el fondo sobre una base mate opaca (igual que la preview).

    Con `crop` (y ajuste "cover") recorta la zona del fondo que Steam muestra
    para la plantilla y la escala al lienzo; sin `crop` se usa cover/contain.
    """
    base = Image.new("RGBA", (W, H), MATTE_RGBA)
    rgba = img.convert("RGBA")
    op = _clamp(float(opacity), 0.0, 1.0)
    if op < 0.999:
        rgba.putalpha(rgba.getchannel("A").point(lambda v: int(round(v * op))))
    if crop is not None and fit != "contain":
        x, y, w, h = crop
        if w > 0 and h > 0:
            piece = rgba.crop((x, y, x + w, y + h))
            resized = piece.resize((W, H), Image.Resampling.LANCZOS)
            base.alpha_composite(resized)
            return base
    if fit == "contain":
        scale = min(W / rgba.width, H / rgba.height)
        nw = max(1, int(round(rgba.width * scale)))
        nh = max(1, int(round(rgba.height * scale)))
        resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        base.alpha_composite(resized, ((W - nw) // 2, (H - nh) // 2))
    else:
        resized = ImageOps.fit(rgba, (W, H), method=Image.Resampling.LANCZOS)
        base.alpha_composite(resized)
    return base


def _flatten_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    base = Image.new("RGBA", img.size, MATTE_RGBA)
    base.alpha_composite(img.convert("RGBA"))
    return base.convert("RGB")


def _parse_color(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _simple_border_overlay(border: dict[str, Any], W: int, H: int) -> Image.Image | None:
    """Borde simple integrado: solido, doble o neon (misma geometria que la preview)."""
    thickness = int(border.get("thickness", 0))
    if thickness <= 0:
        return None
    r, g, b = _parse_color(border["color"])
    alpha = int(round(255 * float(border.get("opacity", 1.0))))
    radius = min(int(border.get("radius", 0)), max(0, (min(W, H) - 1) // 2))
    style = border.get("style", "solid")

    if style == "double":
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        outer_w = max(1, thickness // 3)
        gap = max(4, int(round(thickness * 0.95)))
        inner_w = max(1, thickness // 4)
        draw.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius, outline=(r, g, b, alpha), width=outer_w)
        inner_r = max(0, radius - gap)
        if (W - 1 - 2 * gap) > 2 and (H - 1 - 2 * gap) > 2:
            draw.rounded_rectangle(
                [gap, gap, W - 1 - gap, H - 1 - gap],
                radius=inner_r,
                outline=(r, g, b, alpha),
                width=inner_w,
            )
        return overlay

    if style == "neon":
        # Halo exterior + nucleo luminoso (el resplandor se recorta al lienzo).
        glow_mask = Image.new("L", (W, H), 0)
        gd = ImageDraw.Draw(glow_mask)
        gd.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius, outline=255, width=max(2, thickness))
        blur = max(2.0, thickness * 0.85)
        glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(blur))
        glow = Image.new("RGBA", (W, H), (r, g, b, 0))
        glow.putalpha(glow_mask.point(lambda v: int(v * 0.95 * (alpha / 255.0))))
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        overlay.alpha_composite(glow)
        core = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(core)
        core_w = max(2, int(round(thickness * 0.45)))
        # Un punto mas claro en el nucleo para el efecto de tubo de neon.
        cr = min(255, r + 110)
        cg = min(255, g + 110)
        cb = min(255, b + 110)
        cd.rounded_rectangle([0, 0, W - 1, H - 1], radius=radius, outline=(r, g, b, alpha), width=core_w + max(1, core_w // 2))
        inset = max(1, core_w // 4)
        cd.rounded_rectangle(
            [inset, inset, W - 1 - inset, H - 1 - inset],
            radius=max(0, radius - inset),
            outline=(cr, cg, cb, alpha),
            width=max(1, core_w // 2),
        )
        overlay.alpha_composite(core)
        return overlay

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle(
        [0, 0, W - 1, H - 1],
        radius=radius,
        outline=(r, g, b, alpha),
        width=thickness,
    )
    return overlay


def _custom_border_overlay(
    ctx: dict[str, Any],
    page_index: int,
) -> Image.Image:
    W, H = ctx["width"], ctx["height"]
    pack = ctx["border_pack"]
    assert pack is not None
    path, _name = border_page_file(pack, page_index)
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
    border = ctx["spec"]["border"]
    fit = border.get("fit", "contain")
    if fit == "stretch":
        placed = rgba.resize((W, H), Image.Resampling.LANCZOS)
    elif fit == "cover":
        placed = ImageOps.fit(rgba, (W, H), method=Image.Resampling.LANCZOS)
    else:
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        scale = min(W / rgba.width, H / rgba.height)
        nw = max(1, int(round(rgba.width * scale)))
        nh = max(1, int(round(rgba.height * scale)))
        resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas.alpha_composite(resized, ((W - nw) // 2, (H - nh) // 2))
        placed = canvas
    opacity = float(border.get("customOpacity", 1.0))
    if opacity < 0.999:
        alpha = placed.getchannel("A").point(lambda v: int(round(v * opacity)))
        placed.putalpha(alpha)
    return placed


# ---------------------------------------------------------------------------
# Video: filtros de crop + scale
# ---------------------------------------------------------------------------

def _video_crop_filter(ctx: dict[str, Any]) -> str:
    media = ctx["media"]
    view = ctx["view"]
    W, H = ctx["width"], ctx["height"]
    sw, sh = int(media["width"]), int(media["height"])
    scale = view["scale"]
    if view.get("gap"):
        x0 = max(0, min(sw - 1, int(round(-view["left"] / scale))))
        y0 = max(0, min(sh - 1, int(round(-view["top"] / scale))))
        x1 = max(x0 + 1, min(sw, int(round((W - view["left"]) / scale))))
        y1 = max(y0 + 1, min(sh, int(round((H - view["top"]) / scale))))
        dx, dy, dw, dh = _visible_dest(W, H, view, x0, y0, x1, y1)
        # Con fondo, el hueco queda transparente para componerlo debajo.
        color = "black@0" if ctx.get("bg_visible") else "0x%02x%02x%02x" % MATTE_RGBA[:3]
        return (
            f"format=rgba,crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={dw}:{dh}:flags=lanczos,"
            f"pad={W}:{H}:{dx}:{dy}:color={color}"
        )
    cw = max(1, min(sw, int(round(W / scale))))
    ch = max(1, min(sh, int(round(H / scale))))
    cx = int(round((sw - cw) / 2.0 - view["ox"] / scale))
    cy = int(round((sh - ch) / 2.0 - view["oy"] / scale))
    cx = max(0, min(sw - cw, cx))
    cy = max(0, min(sh - ch, cy))
    return f"crop={cw}:{ch}:{cx}:{cy},scale={W}:{H}:flags=lanczos"


def _video_frame_transformed(ctx: dict[str, Any], t: float) -> Image.Image:
    """Extrae un frame de video ya recortado/escalado al lienzo (RGBA opaco)."""
    ffmpeg, _ffprobe = require_ffmpeg()
    media = ctx["media"]
    directory = require_media_dir(media["id"])
    src = directory / media["original"]
    W, H = ctx["width"], ctx["height"]
    duration = float(media.get("duration") or 0.0)
    t = _clamp(float(t), 0.0, max(0.0, duration - 0.03))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        f"{t:.3f}",
        "-i",
        str(src),
        "-frames:v",
        "1",
        "-vf",
        _video_crop_filter(ctx),
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=120)
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo extraer el frame del video ({err[0]}).", 422, "video_frame_failed")
    try:
        with Image.open(BytesIO(proc.stdout)) as im:
            return im.convert("RGBA")
    except Exception as exc:
        raise ApiError("El frame extraído del video no es válido.", 500) from exc


def require_media_dir(media_id: str) -> Path:
    from .media import media_dir

    return media_dir(media_id)


# ---------------------------------------------------------------------------
# Composicion estatica
# ---------------------------------------------------------------------------

def _static_source_frame(ctx: dict[str, Any]) -> Image.Image:
    """Frame estatico del render, ya adaptado al lienzo W x H (RGBA)."""
    media = ctx["media"]
    W, H = ctx["width"], ctx["height"]
    spec = ctx["spec"]
    kind = media["kind"]
    if kind == "video":
        return _video_frame_transformed(ctx, spec["captureTime"])
    if kind == "gif":
        reader = get_gif_reader(media)
        try:
            if spec.get("sourceMode") == "animated" and not ctx["template"]["staticOnly"]:
                frame = reader.frame_at_time(spec["captureTime"], wrap=True)
            else:
                frame = reader.frame_at_index(spec["frameIndex"])
        finally:
            reader.close()
        return _resize_from_view(frame, W, H, ctx["view"])
    frame = load_static_rgba(media)
    return _resize_from_view(frame, W, H, ctx["view"])


def _bg_fit_filter(W: int, H: int, fit: str, crop: tuple[int, int, int, int] | None = None) -> str:
    """Filtro FFmpeg que ajusta un video de fondo al lienzo (LANCZOS, como Pillow)."""
    if crop is not None and fit != "contain":
        cx, cy, cw, ch = crop
        if cw > 0 and ch > 0:
            # crop de FFmpeg no puede salirse del video: se recorta la parte
            # visible y el resto se rellena con el color mate.
            matte = "0x%02x%02x%02x" % MATTE_RGBA[:3]
            left, top = max(0, -cx), max(0, -cy)
            vw = f"min({cw - left}\\,iw-{max(0, cx)})"
            vh = f"min({ch - top}\\,ih-{max(0, cy)})"
            return (
                f"format=rgba,crop={vw}:{vh}:{max(0, cx)}:{max(0, cy)},"
                f"pad={cw}:{ch}:{left}:{top}:color={matte},"
                f"scale={W}:{H}:flags=lanczos"
            )
    if fit == "contain":
        matte = "0x%02x%02x%02x" % MATTE_RGBA[:3]
        return (
            f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={matte}"
        )
    # cover: escala y crop centrado (igual que la preview CSS object-fit:cover)
    # Ojo: dentro de `crop` la entrada es la imagen ya escalada, y ffmpeg solo
    # conoce in_w/in_h (main_w/main_h no existen y rompen el filtro).
    return (
        f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{H}:(in_w-{W})/2:(in_h-{H})/2"
    )


def _bg_video_still(ctx: dict[str, Any], t: float) -> Image.Image:
    """Frame de un video de fondo ya ajustado (cover/contain) al lienzo, como RGBA opaco."""
    ffmpeg, _ffprobe = require_ffmpeg()
    bg = ctx["background"]
    src = require_media_dir(bg["id"]) / bg["original"]
    W, H = ctx["width"], ctx["height"]
    duration = float(bg.get("duration") or 0.0)
    t = _clamp(float(t), 0.0, max(0.0, duration - 0.03))
    vf = f"{_bg_fit_filter(W, H, ctx['spec']['backgroundFit'], ctx.get('bg_crop'))},format=rgba"
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", "-vf", vf,
        "-f", "image2pipe", "-vcodec", "png", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=120)
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo extraer el frame del video de fondo ({err[0]}).", 422, "video_frame_failed")
    try:
        with Image.open(BytesIO(proc.stdout)) as im:
            return im.convert("RGBA")
    except Exception as exc:
        raise ApiError("El frame extraído del video de fondo no es válido.", 500) from exc


def _apply_opacity(img: Image.Image, opacity: float) -> Image.Image:
    op = _clamp(float(opacity), 0.0, 1.0)
    if op >= 0.999:
        return img
    out = img.convert("RGBA")
    out.putalpha(out.getchannel("A").point(lambda v: int(round(v * op))))
    return out


def _static_bg_frame(ctx: dict[str, Any]) -> Image.Image | None:
    """Fondo para salidas PNG.

    Si el fondo es animado (GIF/WebP animado o video) se usa su frame/instante
    elegido, igual que el render principal en la Captura 16:9. Si es un fondo
    fijo, se usa tal cual.
    """
    bg = ctx.get("background")
    if not bg or not ctx.get("bg_visible"):
        return None
    W, H = ctx["width"], ctx["height"]
    spec = ctx["spec"]
    opacity = float(spec.get("backgroundOpacity", 1.0))
    if bg["kind"] == "video":
        t = float(spec["captureTime"]) if ctx.get("bg_animated") else 0.0
        frame = _bg_video_still(ctx, t)
        return _apply_opacity(frame, opacity) if opacity < 0.999 else frame
    if bg["kind"] == "gif":
        reader = get_gif_reader(bg)
        try:
            if ctx.get("bg_animated"):
                frame = reader.frame_at_index(int(spec["frameIndex"]))
            else:
                frame = reader.frame_at_index(0)
        finally:
            reader.close()
    else:
        frame = load_static_rgba(bg)
    return _fit_background(frame, W, H, spec["backgroundFit"], opacity, ctx.get("bg_crop"))


def compose_static_canvas(ctx: dict[str, Any]) -> Image.Image:
    W, H = ctx["width"], ctx["height"]
    spec = ctx["spec"]
    source_layer = _static_source_frame(ctx)
    bg_frame = _static_bg_frame(ctx)
    if bg_frame is not None:
        canvas = bg_frame
    else:
        canvas = _empty_canvas(ctx)
    canvas.alpha_composite(source_layer.convert("RGBA"))
    border = spec["border"]
    if border["type"] == "simple":
        overlay = _simple_border_overlay(border, W, H)
        if overlay is not None:
            canvas.alpha_composite(overlay)
    elif border["type"] == "custom" and ctx.get("border_pack"):
        overlay = _custom_border_overlay(ctx, border["pageIndex"])
        canvas.alpha_composite(overlay)
    return canvas


# ---------------------------------------------------------------------------
# Frames animados
# ---------------------------------------------------------------------------

def _rational_fps(num: int, den: float) -> str:
    frac = Fraction(int(num), 1) / Fraction(den).limit_denominator(10000)
    frac = frac.limit_denominator(1000)
    return f"{frac.numerator}/{frac.denominator}"


def _decode_raw_frames(
    src: Path,
    vf: str,
    count: int,
    frame_size: int,
    pix_fmt: str = "rgb24",
    loop_input: bool = False,
    input_codec: str | None = None,
) -> list[bytes]:
    """Decodifica `count` frames de video (con -vf) a bytes raw por stdout."""
    ffmpeg, _ffprobe = require_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if loop_input:
        # Repite el clip de entrada si el loop de salida es mas largo que el video.
        cmd += ["-stream_loop", "-1"]
    if input_codec:
        cmd += ["-c:v", input_codec]
    cmd += [
        "-i", str(src), "-an", "-vf", vf, "-frames:v", str(count),
        "-f", "rawvideo", "-pix_fmt", pix_fmt, "pipe:1",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frames: list[bytes] = []
    try:
        assert proc.stdout is not None
        for _ in range(count):
            chunk = proc.stdout.read(frame_size)
            if not chunk or len(chunk) < frame_size:
                break
            frames.append(chunk)
        proc.stdout.close()
        stderr = proc.stderr.read() if proc.stderr is not None else b""
        proc.wait(timeout=120)
    except Exception:
        proc.kill()
        raise
    if proc.returncode not in (0, None) and not frames:
        err = stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo decodificar el video ({err[0]}).", 422, "video_decode_failed")
    if not frames:
        raise ApiError("No se pudo decodificar ningún frame del video.", 422, "video_decode_failed")
    while len(frames) < count:
        frames.append(frames[-1])
    return frames


# Frames de fondo ya decodificados: mover o ampliar el render no los cambia, asi
# que las estimaciones siguientes no vuelven a decodificar el video/GIF.
_FRAME_CACHE: OrderedDict[tuple, list[bytes]] = OrderedDict()
_FRAME_CACHE_LOCK = threading.Lock()
_FRAME_CACHE_MAX_BYTES = 192_000_000


def _cached_frames(key: tuple, make: Callable[[], list[bytes]]) -> list[bytes]:
    with _FRAME_CACHE_LOCK:
        hit = _FRAME_CACHE.get(key)
        if hit is not None:
            _FRAME_CACHE.move_to_end(key)
            return hit
    frames = make()
    size = sum(map(len, frames))
    if size <= _FRAME_CACHE_MAX_BYTES // 2:
        with _FRAME_CACHE_LOCK:
            _FRAME_CACHE[key] = frames
            while sum(len(f) for v in _FRAME_CACHE.values() for f in v) > _FRAME_CACHE_MAX_BYTES:
                _FRAME_CACHE.popitem(last=False)
    return frames


def _decode_video_raw_frames(
    ctx: dict[str, Any], fps_str: str, count: int, loop_duration: float, rgba: bool = False
) -> list[bytes]:
    """Frames del render principal (video), recortados/escalados al lienzo."""
    media = ctx["media"]
    src = require_media_dir(media["id"]) / media["original"]
    W, H = ctx["width"], ctx["height"]
    remaining = max(0.0, loop_duration)
    vf = (
        f"fps={fps_str},{_video_crop_filter(ctx)},"
        f"trim=duration={remaining:.3f},setpts=PTS-STARTPTS"
    )
    input_codec = None
    if rgba and media.get("hasAlpha") and str(media.get("ext") or "").lower() == ".webm":
        input_codec = "libvpx-vp9"
    return _decode_raw_frames(
        src, vf, count, W * H * (4 if rgba else 3),
        "rgba" if rgba else "rgb24", loop_input=True, input_codec=input_codec,
    )


class _BackgroundProvider:
    """Entrega el fondo ya ajustado al lienzo para cada frame del loop."""

    def __init__(self, ctx: dict[str, Any], fps_str: str | None, times: list[float]):
        self.ctx = ctx
        self.kind: str | None = None
        self.opacity = 1.0
        self.still: Image.Image | None = None
        self.reader: GifReader | None = None
        self.video_frames: list[bytes] | None = None
        bg = ctx.get("background")
        if not bg or not ctx.get("bg_visible"):
            return
        W, H = ctx["width"], ctx["height"]
        spec = ctx["spec"]
        fit = spec["backgroundFit"]
        opacity = float(spec.get("backgroundOpacity", 1.0))
        self.opacity = opacity
        if bg["kind"] == "video":
            if ctx.get("bg_animated"):
                self.kind = "video"
                src = require_media_dir(bg["id"]) / bg["original"]
                remaining = max(0.0, float(ctx["loop_duration"]))
                vf = (
                    f"fps={fps_str or str(BASE_ANIM_FPS)},{_bg_fit_filter(W, H, fit, ctx.get('bg_crop'))},"
                    f"trim=duration={remaining:.3f},setpts=PTS-STARTPTS"
                )
                count = max(1, len(times))
                self.video_frames = _cached_frames(
                    ("video", str(src), vf, count),
                    lambda: _decode_raw_frames(src, vf, count, W * H * 3, "rgb24", loop_input=True),
                )
            else:
                self.kind = "still"
                still = _bg_video_still(ctx, 0.0)
                self.still = _apply_opacity(still, opacity) if opacity < 0.999 else still
        elif bg["kind"] == "gif" and ctx.get("bg_animated"):
            self.kind = "reader"
            self.reader = get_gif_reader(bg)
        else:
            self.kind = "still"
            if bg["kind"] == "gif":
                reader = get_gif_reader(bg)
                try:
                    frame = reader.frame_at_index(0)
                finally:
                    reader.close()
            else:
                frame = load_static_rgba(bg)
            self.still = _fit_background(frame, W, H, fit, opacity, ctx.get("bg_crop"))

    def frame_rgba(self, index: int, t: float) -> Image.Image | None:
        ctx = self.ctx
        W, H = ctx["width"], ctx["height"]
        spec = ctx["spec"]
        if self.kind == "still":
            return self.still
        if self.kind == "reader" and self.reader is not None:
            idx = self.reader.index_at_time(t, wrap=True, loop=True)
            fit, crop = spec["backgroundFit"], ctx.get("bg_crop")
            raw = _cached_frames(
                ("anim", str(self.reader.path), idx, W, H, fit, self.opacity, crop),
                lambda: [
                    _fit_background(self.reader.frame_at_index(idx), W, H, fit, self.opacity, crop).tobytes()
                ],
            )[0]
            return Image.frombytes("RGBA", (W, H), raw)
        if self.kind == "video" and self.video_frames:
            raw = self.video_frames[min(index, len(self.video_frames) - 1)]
            img = Image.frombytes("RGB", (W, H), raw).convert("RGBA")
            return _apply_opacity(img, self.opacity) if self.opacity < 0.999 else img
        return None

    def close(self) -> None:
        if self.reader is not None:
            self.reader.close()
            self.reader = None


def _split_rgb_bytes(raw: bytes, W: int, slots: list[dict[str, Any]]) -> dict[str, bytes]:
    parts: dict[str, bytes] = {}
    for slot in slots:
        x, w = slot["x"], slot["width"]
        row = w * 3
        buf = bytearray(row * slot["height"])
        offset = 0
        for y in range(slot["height"]):
            start = (y * W + x) * 3
            buf[offset : offset + row] = raw[start : start + row]
            offset += row
        parts[slot["name"]] = bytes(buf)
    return parts


def _crop_slots_to_rgb(canvas: Image.Image, slots: list[dict[str, Any]]) -> dict[str, bytes]:
    rgb = _flatten_rgb(canvas)
    parts: dict[str, bytes] = {}
    for slot in slots:
        piece = rgb.crop((slot["x"], slot["y"], slot["x"] + slot["width"], slot["y"] + slot["height"]))
        parts[slot["name"]] = piece.tobytes()
    return parts


def _appended(
    frames: dict[str, list[bytes]],
    new_parts: dict[str, bytes],
) -> None:
    for name, data in new_parts.items():
        frames[name].append(data)


def _render_frames(
    ctx: dict[str, Any],
    times: list[float],
    video_fps_str: str | None,
    progress: ProgressFn | None = None,
    progress_range: tuple[int, int] = (0, 100),
) -> dict[str, list[bytes]]:
    """Genera frames RGB por slot para los tiempos indicados.

    Para video se decodifica con FFmpeg a fps = video_fps_str y se asocian los
    frames resultantes con `times` (que deben ser uniformes en el mismo rango).
    Para GIF se muestrea el frame correspondiente a cada tiempo.
    """
    W, H = ctx["width"], ctx["height"]
    media = ctx["media"]
    kind = media["kind"]
    slots = ctx["template"]["slots"]
    total = len(times)
    frames: dict[str, list[bytes]] = {slot["name"]: [] for slot in slots}
    border = ctx["spec"]["border"]
    background = ctx.get("background")
    loop_duration = ctx["loop_duration"]

    simple_overlay: Image.Image | None = None
    custom_cache: dict[int, Image.Image] = {}

    def get_border_overlay(t: float) -> Image.Image | None:
        nonlocal simple_overlay
        if border["type"] == "none":
            return None
        if border["type"] == "simple":
            if simple_overlay is None:
                simple_overlay = _simple_border_overlay(border, W, H)
            return simple_overlay
        if border["type"] == "custom" and ctx.get("border_pack"):
            pages = ctx["border_pack"]["pages"]
            if border.get("sequence") and len(pages) > 1:
                idx = int((t / max(loop_duration, 0.001)) * len(pages))
                idx = max(0, min(len(pages) - 1, idx))
            else:
                idx = int(border.get("pageIndex", 0))
            if idx not in custom_cache:
                custom_cache[idx] = _custom_border_overlay(ctx, idx)
            return custom_cache[idx]
        return None

    p0, p1 = progress_range
    spec = ctx["spec"]
    src_reader: GifReader | None = None
    bgp: _BackgroundProvider | None = None

    try:
        # ----------------------------- VIDEO ---------------------------------
        if kind == "video":
            assert video_fps_str
            use_alpha = bool(media.get("hasAlpha") or ctx["view"].get("gap")) and ctx.get("bg_visible")
            raw_frames: list[bytes] = []
            if use_alpha:
                try:
                    raw_frames = _decode_video_raw_frames(ctx, video_fps_str, total, loop_duration, rgba=True)
                except ApiError:
                    # Build de FFmpeg sin decodificador con alfa: se usa el video opaco.
                    use_alpha = False
            if not use_alpha:
                raw_frames = _decode_video_raw_frames(ctx, video_fps_str, total, loop_duration)
            if not use_alpha and border["type"] == "none":
                # Camino rapido: el video es opaco y no hay overlays.
                for raw in raw_frames:
                    _appended(frames, _split_rgb_bytes(raw, W, slots))
                    if progress and total:
                        progress(p0 + int((p1 - p0) * (len(frames[slots[0]["name"]]) / total)), "Renderizando frames del video…")
                return frames
            if use_alpha:
                bgp = _BackgroundProvider(ctx, video_fps_str, times)
            for i, raw in enumerate(raw_frames):
                t = times[i] if i < len(times) else (i / max(1, len(times)) * loop_duration)
                if use_alpha:
                    layer = Image.frombytes("RGBA", (W, H), raw)
                    bg_img = bgp.frame_rgba(i, t) if bgp is not None else None
                    if bg_img is not None:
                        canvas = bg_img.copy()
                        canvas.alpha_composite(layer)
                    else:
                        canvas = layer
                else:
                    canvas = Image.frombytes("RGB", (W, H), raw).convert("RGBA")
                overlay = get_border_overlay(t)
                if overlay is not None:
                    canvas.alpha_composite(overlay)
                _appended(frames, _crop_slots_to_rgb(canvas, slots))
                if progress:
                    progress(
                        p0 + int((p1 - p0) * ((i + 1) / total)),
                        "Aplicando bordes a los frames…" if not use_alpha else "Componiendo el video sobre el fondo…",
                    )
            return frames

        # ------------- Imagen fija / frame fijo / GIF animado -----------------
        bgp = _BackgroundProvider(ctx, video_fps_str, times)
        animate_main = kind == "gif" and spec.get("sourceMode") == "animated"
        main_static: Image.Image | None = None
        if kind == "gif":
            reader = get_gif_reader(media)
            try:
                if animate_main:
                    src_reader = reader
                else:
                    main_static = _resize_from_view(reader.frame_at_index(spec["frameIndex"]), W, H, ctx["view"])
            finally:
                if src_reader is not reader:
                    reader.close()
        else:
            main_static = _resize_from_view(load_static_rgba(media), W, H, ctx["view"])

        for i, t in enumerate(times):
            if src_reader is not None:
                fitted = _resize_from_view(src_reader.frame_at_time(t, wrap=True, loop=True), W, H, ctx["view"])
            else:
                fitted = main_static
            assert fitted is not None
            bg_img = bgp.frame_rgba(i, t)
            if bg_img is not None:
                canvas = bg_img.copy()
            else:
                canvas = _empty_canvas(ctx)
            canvas.alpha_composite(fitted)
            overlay = get_border_overlay(t)
            if overlay is not None:
                canvas.alpha_composite(overlay)
            _appended(frames, _crop_slots_to_rgb(canvas, slots))
            if progress and (i % 3 == 0 or i == total - 1):
                msg = "Renderizando frames del GIF…" if animate_main else "Renderizando frames con el fondo animado…"
                progress(p0 + int((p1 - p0) * ((i + 1) / total)), msg)
        return frames
    finally:
        if src_reader is not None:
            src_reader.close()
        if bgp is not None:
            bgp.close()


def build_all_frames(ctx: dict[str, Any], progress: ProgressFn | None = None) -> dict[str, list[bytes]]:
    N = int(ctx["base_frames"])
    fps = int(ctx.get("base_fps") or BASE_ANIM_FPS)
    times = [i / fps for i in range(N)]
    return _render_frames(ctx, times, video_fps_str=str(fps), progress=progress, progress_range=(4, 42))


def build_sampled_frames(ctx: dict[str, Any], sample_count: int) -> dict[str, list[bytes]]:
    loop_duration = ctx["loop_duration"]
    S = max(1, min(sample_count, ctx["base_frames"]))
    if S >= ctx["base_frames"]:
        return build_all_frames(ctx, None)
    times = [i * loop_duration / S for i in range(S)]
    fps_str = _rational_fps(S, loop_duration)
    return _render_frames(ctx, times, video_fps_str=fps_str, progress=None)


# ---------------------------------------------------------------------------
# Codificacion GIF + busqueda de compresion
# ---------------------------------------------------------------------------

def run_gif_encode(blobs: list[bytes], W: int, H: int, fps_str: str, colors: int) -> bytes:
    ffmpeg, _ffprobe = require_ffmpeg()
    colors = max(2, min(256, int(colors)))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-framerate",
        fps_str,
        "-i",
        "pipe:0",
        "-filter_complex",
        (
            "[0:v]split[a][b];"
            f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle:alpha_threshold=128"
        ),
        "-loop",
        "0",
        "-f",
        "gif",
        "pipe:1",
    ]
    blob = b"".join(blobs)
    proc = subprocess.run(cmd, input=blob, capture_output=True, timeout=600)
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo codificar el GIF ({err[0]}).", 500, "gif_encode_failed")
    return proc.stdout


def _gif_trial_frames(
    slot_frames: dict[str, list[bytes]],
    names: list[str],
    fps: int,
    duration: float,
    base_fps: int = BASE_ANIM_FPS,
) -> dict[str, list[bytes]]:
    total = len(slot_frames[names[0]])
    available = total
    if duration < (total / base_fps) - 0.06:
        available = max(1, int(round(duration * base_fps)))
        available = min(total, available)
    # La duración pedida es un tope: nunca generamos más frames de los que
    # caben en `duration` segundos a `fps` (importante con fps=1 y 1.5 s).
    count = max(1, int(math.floor(duration * fps + 1e-6)))
    count = min(count, max(1, int(math.floor(available * fps / base_fps + 1e-6))))
    count = max(1, min(count, available))
    if fps >= base_fps:
        indices = list(range(min(count, available)))
    else:
        indices = [min(available - 1, int(round(i * base_fps / fps))) for i in range(count)]
        # eliminar posibles duplicados conservando orden
        dedup: list[int] = []
        for idx in indices:
            if not dedup or idx != dedup[-1]:
                dedup.append(idx)
        indices = dedup or [0]
    return {name: [slot_frames[name][i] for i in indices] for name in names}


def _entropy_score(data: bytes) -> int:
    sample = data[: min(len(data), 4_000_000)]
    return len(zlib.compress(sample, 1))


def optimize_gif(
    ctx: dict[str, Any],
    slot_frames: dict[str, list[bytes]],
    budget: int = MAX_ARTWORK_BYTES,
    progress: ProgressFn | None = None,
    progress_range: tuple[int, int] = (44, 92),
) -> dict[str, dict[str, Any]]:
    """Busca fps/colores/duración compartidos para que TODOS los slots < 5 MB.

    Estrategia:
      1. Prueba la calidad máxima (10 fps, 256 colores, loop completo).
      2. Prueba una base sólida (6 fps, 128 colores, loop completo). Si entra,
         busca por búsqueda binaria la mejor calidad entre la base y la máxima.
      3. Si no entra, reduce la duración (8, 6, 5, 4, 3, 2, 1.5, 1 s) con la
         misma base y refina la calidad en la mayor duración que entre.
      4. Ultimo recurso: baja fps/colores manteniendo 1 s (siempre entra).
    Todos los slots comparten parámetros para que las tiras estén sincronizadas.
    """
    slots = ctx["template"]["slots"]
    sizes = {s["name"]: (s["width"], s["height"]) for s in slots}
    names = [s["name"] for s in slots]
    order = sorted(names, key=lambda n: _entropy_score(slot_frames[n][0]), reverse=True)
    total = len(slot_frames[names[0]])
    loop_duration = total / BASE_ANIM_FPS  # duración real de la base
    p0, p1 = progress_range
    counter = {"trials": 0}
    budget = int(budget)

    priority = str(ctx.get("gif_priority") or "balanced")
    base_fps = int(ctx.get("base_fps") or BASE_ANIM_FPS)

    def _steps(max_fps: int) -> list[int]:
        steps = [f for f in (20, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1) if f < max_fps]
        return [int(max_fps), *steps]

    def _clean(items: list[tuple[int, int]]) -> list[tuple[int, int]]:
        seen: set[tuple[int, int]] = set()
        out: list[tuple[int, int]] = []
        for f, c in items:
            f, c = int(f), int(c)
            if f < 1 or f > base_fps or c < 2 or c > 256 or (f, c) in seen:
                continue
            seen.add((f, c))
            out.append((f, c))
        return out

    fps_all = _steps(base_fps)
    if priority == "quality":
        # Calidad primero: se conservan los colores y se sacrifica fps.
        full: list[tuple[int, int]] = []
        for colors, top in (
            (256, base_fps), (192, min(base_fps, 8)), (128, min(base_fps, 8)), (96, min(base_fps, 6)),
            (64, min(base_fps, 6)), (48, min(base_fps, 4)), (32, min(base_fps, 4)), (16, min(base_fps, 3)), (8, min(base_fps, 2)),
        ):
            full += [(f, colors) for f in fps_all if f <= top]
        trim = [
            (base_fps, 256), (min(base_fps, 8), 256), (min(base_fps, 6), 256), (min(base_fps, 4), 256),
            (min(base_fps, 6), 192), (min(base_fps, 4), 192), (min(base_fps, 4), 128), (min(base_fps, 2), 128),
            (min(base_fps, 2), 96), (2, 64), (2, 48), (1, 64), (1, 32), (1, 16), (1, 8),
        ]
    elif priority == "fps":
        # Fluidez primero: se mantiene el fps objetivo y se sacrifican colores.
        full = [(base_fps, c) for c in (256, 192, 128, 96, 64, 48, 32, 24, 16, 8)]
        for f in fps_all[1:]:
            full += [(f, c) for c in (128, 96, 64, 48, 32, 16, 8)]
        trim = [
            (base_fps, 256), (base_fps, 192), (base_fps, 128), (base_fps, 96), (base_fps, 64),
            (base_fps, 48), (base_fps, 32), (base_fps, 16), (base_fps, 8),
            (min(base_fps, 4), 64), (min(base_fps, 4), 32), (min(base_fps, 4), 16),
            (2, 32), (2, 16), (2, 8), (1, 16), (1, 8),
        ]
    else:
        # Equilibrado: escalera clasica adaptada al fps objetivo.
        full = [(base_fps, 256), (base_fps, 192)]
        if base_fps > 10:
            full += [(10, 256), (10, 192)]
        full += [
            (8, 256), (8, 192), (6, 256), (6, 192), (6, 128), (5, 192), (5, 128), (4, 192), (4, 128),
            (3, 128), (3, 96), (2, 96), (2, 64), (2, 48), (1, 64), (1, 32), (1, 16), (1, 8),
        ]
        trim = [
            (min(base_fps, 8), 256), (min(base_fps, 6), 256), (min(base_fps, 6), 192), (min(base_fps, 6), 128),
            (5, 128), (4, 128), (4, 96), (3, 96), (2, 96), (2, 64), (2, 48), (1, 64), (1, 32), (1, 16), (1, 8),
        ]
    full = _clean(full)
    trim = _clean(trim)

    def report(message: str) -> None:
        if progress:
            span = p1 - p0
            step = min(95, 8 + counter["trials"] * 9)
            progress(p0 + int(span * step / 100), message)

    def trial(duration: float, fps: int, colors: int) -> tuple[bool, int, dict[str, bytes]]:
        counter["trials"] += 1
        report(f"Comprimiendo GIF: {fps} fps · {colors} colores · {min(duration, loop_duration):.1f} s")
        selected = _gif_trial_frames(slot_frames, order, fps, duration, base_fps)
        encoded: dict[str, bytes] = {}
        worst = 0
        with ThreadPoolExecutor(max_workers=len(order)) as pool:
            blobs = list(pool.map(
                lambda n: run_gif_encode(selected[n], *sizes[n], str(int(fps)), colors), order
            ))
        for name, data in zip(order, blobs):
            worst = max(worst, len(data))
            encoded[name] = data
            if len(data) > budget:
                return False, worst, {}
        return True, worst, encoded

    def make_params(duration: float, fps: int, colors: int, frames_count: int) -> dict[str, Any]:
        return {
            "fps": int(fps),
            "colors": int(colors),
            "duration": round(frames_count / float(fps), 2),
            "frames": int(frames_count),
            "sourceDuration": round(loop_duration, 2),
            "trimmed": bool(loop_duration - duration > 0.1),
            "loop": True,
            "priority": priority,
            "targetFps": base_fps,
        }

    def count_for(duration: float, fps: int) -> int:
        selected = _gif_trial_frames(slot_frames, names, fps, duration, base_fps)
        return len(selected[names[0]])

    def walk(duration: float, ladder: list[tuple[int, int]]):
        for fps, colors in ladder:
            ok, _worst, enc = trial(duration, fps, colors)
            if ok:
                return fps, colors, enc
        return None

    # 1) Loop completo con la escalera de la prioridad elegida.
    hit = walk(loop_duration, full)
    used_duration = loop_duration
    if hit is None:
        # 2) Recortar duración en pasos, manteniendo la prioridad.
        for dur in (8.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.5, 1.0):
            if dur >= loop_duration - 0.08:
                continue
            hit = walk(dur, trim)
            if hit is not None:
                used_duration = dur
                break
    if hit is None:
        raise ApiError(
            "No se pudo comprimir el GIF por debajo de 5 MB ni con la calidad mínima. "
            "Prueba con un clip más corto o con menos ruido en la imagen.",
            422,
            "gif_too_large",
        )
    fps, colors, encoded = hit
    params = make_params(used_duration, fps, colors, count_for(used_duration, fps))
    if not params["trimmed"]:
        level = "max" if (fps == base_fps and colors == 256) else "compressed"
    else:
        level = "heavy"
    if level == "max":
        report("GIF dentro del límite sin pérdidas visibles.")
    else:
        approach = {"quality": "calidad", "fps": "fluidez"}.get(priority, "equilibrado")
        report(
            f"GIF comprimido: {params['fps']} fps · {params['colors']} colores · "
            f"{params['duration']:.1f} s ({approach})."
        )
    return {name: {"bytes": encoded[name], "params": {**params, "level": level}} for name in names}


# ---------------------------------------------------------------------------
# Codificacion PNG
# ---------------------------------------------------------------------------

def encode_png(img: Image.Image, budget: int | None = None) -> tuple[bytes, dict[str, Any]]:
    """Codifica PNG; si se pasa budget intenta cuantizar hasta cumplirlo."""
    rgba = img.convert("RGBA")
    buf = BytesIO()
    rgba.save(buf, "PNG", optimize=True, compress_level=9)
    data = buf.getvalue()
    info: dict[str, Any] = {"compressed": False, "quality": "lossless", "colors": None}
    if budget is None or len(data) <= budget:
        return data, info

    best = data
    best_colors = None
    for colors in (256, 192, 128, 96, 64, 48, 32):
        if rgba.getextrema()[3][0] < 250:
            quant = rgba.quantize(colors=colors, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
        else:
            quant = rgba.convert("RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
        buf = BytesIO()
        quant.save(buf, "PNG", optimize=True, compress_level=9)
        candidate = buf.getvalue()
        if len(candidate) < len(best):
            best = candidate
            best_colors = colors
        if len(candidate) <= budget:
            return candidate, {"compressed": True, "quality": "palette", "colors": colors}
    return best, {"compressed": True, "quality": "palette", "colors": best_colors}


# ---------------------------------------------------------------------------
# Estimacion en vivo
# ---------------------------------------------------------------------------

def _estimate_gif_samples(ctx: dict[str, Any], sample_count: int, colors: int = 256) -> dict[str, int]:
    """Codifica una muestra uniforme y extrapola el peso del GIF completo."""
    samples = build_sampled_frames(ctx, sample_count)
    S = len(samples[next(iter(samples))])
    loop_duration = ctx["loop_duration"]
    fps_str = _rational_fps(S, loop_duration)
    sizes: dict[str, int] = {}
    N = ctx["base_frames"]
    slots = ctx["template"]["slots"]
    with ThreadPoolExecutor(max_workers=len(slots)) as pool:
        blobs = list(pool.map(
            lambda s: run_gif_encode(samples[s["name"]], s["width"], s["height"], fps_str, colors), slots
        ))
    for slot, data in zip(slots, blobs):
        name = slot["name"]
        if S >= N:
            sizes[name] = len(data)
        else:
            # Factor 1.10: la muestra a pocos fps suele quedar algo por debajo
            # del GIF final a 10 fps. Es una estimación conservadora.
            sizes[name] = int(round(len(data) * (N / float(S)) * 1.10))
    return sizes


def estimate_project(ctx: dict[str, Any]) -> dict[str, Any]:
    specs = output_slots(ctx)
    W, H = ctx["width"], ctx["height"]
    notes: list[str] = []
    if ctx["output_mode"] == "static":
        canvas = compose_static_canvas(ctx)
        outputs = []
        for s in specs:
            piece = canvas.crop((s["x"], s["y"], s["x"] + s["width"], s["y"] + s["height"]))
            data, info = encode_png(piece, s["limit"])
            outputs.append(
                {
                    "slot": s["slot"],
                    "filename": s["filename"],
                    "width": s["width"],
                    "height": s["height"],
                    "format": "PNG",
                    "bytes": len(data),
                    "limit": s["limit"],
                    "budgeted": s["budgeted"],
                    "approximate": False,
                    "willCompress": False,
                    "compressed": info["compressed"],
                    "params": info,
                }
            )
        if ctx["media"]["kind"] == "video":
            cap_t = f"{ctx['spec']['captureTime']:.2f}".replace(".", ",")
            notes.append(f"Captura: frame en t = {cap_t} s.")
        if ctx["media"]["kind"] == "gif":
            notes.append(f"Frame {ctx['spec']['frameIndex'] + 1} de {ctx['media'].get('frameCount', 1)}.")
        if ctx.get("bg_animated"):
            notes.append(
                "En la Captura 16:9 (PNG) el fondo animado usa el frame o instante elegido "
                "(el mismo que el render principal)."
            )
        return {"outputs": outputs, "outputMode": "static", "animated": False, "notes": notes}

    N = ctx["base_frames"]
    base_fps = int(ctx.get("base_fps") or BASE_ANIM_FPS)
    priority = str(ctx.get("gif_priority") or "balanced")
    S = N if N <= 12 else 12
    sizes = _estimate_gif_samples(ctx, S, 256)
    approximate = S < N
    outputs = []
    for s in specs:
        est = sizes[s["slot"]]
        over = bool(s["budgeted"] and est > (s["limit"] or MAX_ARTWORK_BYTES) * 1.02)
        outputs.append(
            {
                "slot": s["slot"],
                "filename": s["filename"],
                "width": s["width"],
                "height": s["height"],
                "format": "GIF",
                "bytes": est,
                "limit": s["limit"],
                "budgeted": s["budgeted"],
                "approximate": approximate,
                "willCompress": over,
                "compressed": False,
                "params": {
                    "fps": base_fps,
                    "colors": 256,
                    "duration": round(N / base_fps, 2),
                    "priority": priority,
                    "targetFps": base_fps,
                },
            }
        )
    notes.append("Peso estimado en vivo; el tamaño final se calcula al exportar.")
    loop_txt = f"{ctx['loop_duration']:.1f}".replace(".", ",")
    notes.append(f"Loop de salida: {loop_txt} s muestreado a {base_fps} fps.")
    if ctx.get("bg_animated") and not ctx.get("main_animated"):
        notes.append("Fondo animado: el loop y el movimiento los marca el fondo; el render queda fijo encima.")
    elif ctx.get("bg_animated"):
        notes.append("Render y fondo animados: cada capa repite su propio ciclo dentro del loop.")
    if any(o["willCompress"] for o in outputs):
        if priority == "fps":
            notes.append(
                f"Prioridad fluidez: se mantienen los {base_fps} fps y se reducen primero los colores "
                "(y la duración solo en último caso) para entrar en 5 MB."
            )
        elif priority == "quality":
            notes.append(
                "Prioridad calidad: se conservan los colores y, si no cabe en 5 MB, se reduce primero "
                "la fluidez (fps) y en último caso la duración."
            )
        else:
            notes.append("La compresión automática ajustará fps, colores y duración para quedar por debajo de 5 MB.")
    return {"outputs": outputs, "outputMode": "animated", "animated": True, "notes": notes}


# ---------------------------------------------------------------------------
# Exportacion
# ---------------------------------------------------------------------------

def _export_folder(ctx: dict[str, Any]) -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    suffix = f"{int(time.time() * 1000) % 1000:03d}"
    name = f"{ctx['template_key']}_{stamp}_{suffix}"
    folder = EXPORT_DIR / name
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def _zip_folder(folder: Path, files: list[str]) -> Path:
    zip_path = folder.parent / f"{folder.name}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for filename in files:
            zf.write(folder / filename, arcname=filename)
    return zip_path


def _params_summary(params: dict[str, Any]) -> str:
    if not params:
        return ""
    if "fps" in params:
        dur_txt = f"{params['duration']:.2f}".replace(".", ",")
        pr = str(params.get("priority") or "balanced")
        pr_label = {"quality": "Calidad", "fps": "Más FPS"}.get(pr, "Equilibrado")
        return f"{params['fps']} fps · {params['colors']} colores · {pr_label} · {dur_txt} s"
    if params.get("compressed"):
        return f"PNG cuantizado ({params.get('colors')} colores)"
    return "PNG sin pérdidas"


def export_project(
    ctx: dict[str, Any],
    job_id: str,
    progress: ProgressFn | None = None,
) -> dict[str, Any]:
    def report(percent: int, message: str) -> None:
        if progress:
            progress(int(max(0, min(100, percent))), message)

    folder = _export_folder(ctx)
    specs = output_slots(ctx)
    W, H = ctx["width"], ctx["height"]
    outputs: list[dict[str, Any]] = []
    warnings: list[str] = []

    if ctx["output_mode"] == "static":
        report(12, "Componiendo el lienzo…")
        canvas = compose_static_canvas(ctx)
        report(35, "Dividiendo y optimizando PNG…")
        for i, s in enumerate(specs):
            piece = canvas.crop((s["x"], s["y"], s["x"] + s["width"], s["y"] + s["height"]))
            data, info = encode_png(piece, s["limit"])
            path = folder / s["filename"]
            path.write_bytes(data)
            if s["budgeted"] and len(data) > (s["limit"] or MAX_ARTWORK_BYTES):
                warnings.append(f"{s['filename']} supera el límite de 5 MB.")
            outputs.append(
                {
                    "slot": s["slot"],
                    "filename": s["filename"],
                    "width": s["width"],
                    "height": s["height"],
                    "bytes": len(data),
                    "limit": s["limit"],
                    "budgeted": s["budgeted"],
                    "format": "PNG",
                    "compressed": bool(info.get("compressed")),
                    "params": info,
                    "paramsText": _params_summary(info),
                    "url": f"/api/download/{job_id}/{s['filename']}",
                }
            )
            report(35 + int(55 * (i + 1) / len(specs)), f"PNG listo: {s['filename']}")
    elif ctx["output_mode"] == "animated":
        report(4, f"Renderizando frames base ({int(ctx.get('base_fps') or BASE_ANIM_FPS)} fps)…")
        slot_frames = build_all_frames(
            ctx,
            lambda pct, msg: report(pct, msg),
        )
        report(44, "Buscando la mejor compresión GIF por debajo de 5 MB…")
        result = optimize_gif(
            ctx,
            slot_frames,
            MAX_ARTWORK_BYTES,
            progress=lambda pct, msg: report(pct, msg),
        )
        report(93, "Guardando archivos y creando el ZIP…")
        common_params = None
        for s in specs:
            item = result[s["slot"]]
            data = item["bytes"]
            params = item["params"]
            common_params = params
            if len(data) > (s["limit"] or MAX_ARTWORK_BYTES):
                warnings.append(f"{s['filename']} supera el límite de 5 MB.")
            path = folder / s["filename"]
            path.write_bytes(data)
            outputs.append(
                {
                    "slot": s["slot"],
                    "filename": s["filename"],
                    "width": s["width"],
                    "height": s["height"],
                    "bytes": len(data),
                    "limit": s["limit"],
                    "budgeted": s["budgeted"],
                    "format": "GIF",
                    "compressed": params.get("level") != "max",
                    "params": params,
                    "paramsText": _params_summary(params),
                    "url": f"/api/download/{job_id}/{s['filename']}",
                }
            )
        if common_params and common_params.get("trimmed"):
            warnings.append(
                f"El loop original duraba {common_params['sourceDuration']:.1f} s; "
                f"se recortó a {common_params['duration']:.1f} s para cumplir el límite de 5 MB."
            )
        source_loop = float(ctx.get("source_loop_duration") or ctx["media"].get("duration") or 0)
        if common_params and ctx["loop_duration"] < source_loop - 0.05:
            warnings.append(
                f"El material animado dura {source_loop:.1f} s; "
                f"se usó un loop de hasta {ctx['loop_duration']:.1f} s."
            )
    else:  # pragma: no cover - salvaguarda
        raise ApiError("Modo de salida desconocido.", 500)

    filenames = [o["filename"] for o in outputs]
    zip_path = _zip_folder(folder, filenames)
    report(100, "Exportación completada.")
    return {
        "folder": str(folder),
        "folderName": folder.name,
        "zipPath": str(zip_path),
        "zipName": zip_path.name,
        "outputs": outputs,
        "warnings": warnings,
        "totalBytes": sum(o["bytes"] for o in outputs),
        "outputMode": ctx["output_mode"],
        "template": ctx["template_key"],
        "spec": ctx["spec"],
    }


def spec_hash(ctx: dict[str, Any]) -> str:
    """Huella estable para cachear estimaciones si se desea."""
    payload = {
        "template": ctx["template_key"],
        "mode": ctx["output_mode"],
        "spec": ctx["spec"],
        "source": ctx["media"].get("id"),
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)
