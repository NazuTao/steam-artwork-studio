"""Configuracion central de Steam Artwork Studio.

Todos los limites de Steam estan codificados aqui y se exponen al frontend a
traves de /api/config para que la UI y el exportador hablen siempre del mismo
sitio.
"""
from __future__ import annotations

import os
import shutil
from collections import OrderedDict
from pathlib import Path

APP_NAME = "Steam Artwork Studio"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
ASSETS_DIR = BASE_DIR / "assets"
DATA_DIR = Path(os.environ.get("SAS_DATA_DIR", str(BASE_DIR / "data"))).resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
BORDER_DIR = DATA_DIR / "borders"
EXPORT_DIR = DATA_DIR / "exports"
CACHE_DIR = DATA_DIR / "cache"

# Limites de Steam (hardcoded). Usamos 5.000.000 bytes como tope estricto,
# que queda por debajo de 5 MiB y de cualquier lectura de "5 MB".
MAX_ARTWORK_BYTES = 5_000_000
MAX_UPLOAD_BYTES = 512 * 1024 * 1024          # video grande permitido
MAX_BORDER_ZIP_BYTES = 60 * 1024 * 1024
MAX_BORDER_PAGE_BYTES = 30 * 1024 * 1024
MAX_BORDER_PAGES = 90
MAX_IMAGE_PIXELS = 90_000_000

# Los GIF animados se exportan con un maximo de 10 s. La base de muestreo es
# el fps objetivo (10 por defecto, hasta 20) y la compresion adaptativa baja
# fps/colores/duracion (o solo colores, segun la prioridad) hasta entrar en 5 MB.
MAX_ANIM_SECONDS = 10.0
BASE_ANIM_FPS = 10
MAX_GIF_FPS = 20
GIF_FPS_OPTIONS = (10, 15, 20)
# Prioridad de compresion: calidad (colores primero), equilibrado o fps (fluidez primero).
GIF_PRIORITIES = ("quality", "balanced", "fps")
MIN_ANIM_FPS = 1
MAX_ZOOM = 4.0
SAFE_INSET_RATIO = 0.08

# Geometria de recorte del fondo (logica de steam.design / sapic).
# El perfil de Steam coloca el fondo centrado y los showcases en estas
# coordenadas para un fondo de 1920x1080. Cada plantilla de artwork recorta esa
# zona del fondo en vez de "cubrir" el lienzo entero, para que el resultado
# coincida con lo que muestra Steam.
#   - Middle: x 495, 506 px de ancho
#   - Right:  x 1010, 100 px de ancho (hueco de 9 px entre ambos, como Steam)
#   - Featured: x 495, 630 px de ancho
#   - Split: la zona Featured completa (630 px), de la que se recortan sus dos
#     slots; asi el Middle y el Right caen donde los pone Steam.
# Todas empiezan en y = 256 (bajo la cabecera del perfil) y llegan hasta el
# borde inferior del fondo.
BG_ART_REF_WIDTH = 1920.0
BG_ART_REF_HEIGHT = 1080.0

# Tamano de la vista previa de video que se sirve al navegador (los exports
# usan siempre el archivo original).
VIDEO_PREVIEW_MAX_EDGE = 960
VIDEO_PREVIEW_MAX_SECONDS = 15.0

TEMPLATES = OrderedDict(
    [
        (
            "middle",
            {
                "key": "middle",
                "label": "Artwork Middle",
                "short": "Middle",
                "family": "artwork",
                "kind": "artwork",
                "width": 506,
                "height": 800,
                "budgeted": True,
                "staticOnly": False,
                "hint": "506 x 800 px",
                "bgCrop": {"x": 495, "y": 256, "w": 506},
                "slots": [
                    {"index": 1, "name": "Artwork_Middle", "x": 0, "y": 0, "width": 506, "height": 800}
                ],
            },
        ),
        (
            "right",
            {
                "key": "right",
                "label": "Artwork Right",
                "short": "Right",
                "family": "artwork",
                "kind": "artwork",
                "width": 100,
                "height": 800,
                "budgeted": True,
                "staticOnly": False,
                "hint": "100 x 800 px",
                "bgCrop": {"x": 1010, "y": 256, "w": 100},
                "slots": [
                    {"index": 1, "name": "Artwork_Right", "x": 0, "y": 0, "width": 100, "height": 800}
                ],
            },
        ),
        (
            "split",
            {
                "key": "split",
                "label": "Artwork Middle + Right",
                "short": "Middle + Right",
                "family": "artwork",
                "kind": "artwork",
                "width": 615,
                "height": 800,
                "budgeted": True,
                "staticOnly": False,
                "hint": "506 + 100 px · split automático",
                # Steam deja 9 px entre el Middle (x=495..1001) y el Right
                # (x=1010..1110): el lienzo incluye ese hueco y no se exporta.
                "bgCrop": {"x": 495, "y": 256, "w": 615},
                "slots": [
                    {"index": 1, "name": "Artwork_Middle", "x": 0, "y": 0, "width": 506, "height": 800},
                    {"index": 2, "name": "Artwork_Right", "x": 515, "y": 0, "width": 100, "height": 800},
                ],
            },
        ),
        (
            "featured",
            {
                "key": "featured",
                "label": "Featured Artwork",
                "short": "Featured",
                "family": "artwork",
                "kind": "artwork",
                "width": 630,
                "height": 800,
                "budgeted": True,
                "staticOnly": False,
                "hint": "630 x 800 px",
                "bgCrop": {"x": 495, "y": 256, "w": 630},
                "slots": [
                    {"index": 1, "name": "Featured_Artwork", "x": 0, "y": 0, "width": 630, "height": 800}
                ],
            },
        ),
        (
            "workshop192",
            {
                "key": "workshop192",
                "label": "Workshop 192 (5 tiras)",
                "short": "Workshop 192",
                "family": "workshop",
                "kind": "workshop",
                "width": 960,
                "height": 800,
                "stripWidth": 192,
                "budgeted": True,
                "staticOnly": False,
                "hint": "5 x 192 x 800 px",
                "slots": [
                    {"index": i + 1, "name": f"Workshop_{i + 1}", "x": i * 192, "y": 0, "width": 192, "height": 800}
                    for i in range(5)
                ],
            },
        ),
        (
            "workshop150",
            {
                "key": "workshop150",
                "label": "Workshop 150 (5 tiras)",
                "short": "Workshop 150",
                "family": "workshop",
                "kind": "workshop",
                "width": 750,
                "height": 800,
                "stripWidth": 150,
                "budgeted": True,
                "staticOnly": False,
                "hint": "5 x 150 x 800 px",
                "slots": [
                    {"index": i + 1, "name": f"Workshop_{i + 1}", "x": i * 150, "y": 0, "width": 150, "height": 800}
                    for i in range(5)
                ],
            },
        ),
        (
            "screenshot",
            {
                "key": "screenshot",
                "label": "Captura 16:9",
                "short": "Captura",
                "family": "screenshot",
                "kind": "screenshot",
                "width": 1920,
                "height": 1080,
                "budgeted": False,
                "staticOnly": True,
                "hint": "1920 x 1080 px",
                "slots": [
                    {"index": 1, "name": "Screenshot", "x": 0, "y": 0, "width": 1920, "height": 1080}
                ],
            },
        ),
    ]
)

MAIN_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".mp4", ".webm"}
# El fondo admite imagenes (PNG/JPG/GIF/WebP, tambien animadas) y video MP4/WebM.
BACKGROUND_EXTENSIONS = {".png", ".gif", ".jpg", ".jpeg", ".webp", ".mp4", ".webm"}
BORDER_EXTENSIONS = {".png", ".zip"}

MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".zip": "application/zip",
}

SLOT_FILENAMES = {
    "Artwork_Middle": "Artwork_Middle",
    "Artwork_Right": "Artwork_Right",
    "Featured_Artwork": "Featured_Artwork",
    "Screenshot": "Screenshot",
}


def purge_temp() -> None:
    """Borra subidas, bordes, cache y exportaciones. Nunca DATA_DIR entero."""
    for directory in (UPLOAD_DIR, BORDER_DIR, CACHE_DIR, EXPORT_DIR):
        shutil.rmtree(directory, ignore_errors=True)
    ensure_dirs()


def ensure_dirs() -> None:
    for directory in (DATA_DIR, UPLOAD_DIR, BORDER_DIR, EXPORT_DIR, CACHE_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def public_config() -> dict:
    """Config que consume el frontend (sin rutas internas)."""
    return {
        "appName": APP_NAME,
        "version": APP_VERSION,
        "maxArtworkBytes": MAX_ARTWORK_BYTES,
        "maxUploadBytes": MAX_UPLOAD_BYTES,
        "maxAnimSeconds": MAX_ANIM_SECONDS,
        "baseAnimFps": BASE_ANIM_FPS,
        "maxGifFps": MAX_GIF_FPS,
        "gifFpsOptions": list(GIF_FPS_OPTIONS),
        "gifPriorities": list(GIF_PRIORITIES),
        "backgroundExtensions": sorted(e.lstrip(".") for e in BACKGROUND_EXTENSIONS),
        "maxZoom": MAX_ZOOM,
        "safeInsetRatio": SAFE_INSET_RATIO,
        "templates": list(TEMPLATES.values()),
        "matteColor": "#0b1018",
    }
