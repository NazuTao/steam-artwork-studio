"""Gestion de medios: subida, analisis, frames y previews.

Se apoya en Pillow para imagenes/GIF y en FFmpeg/FFprobe para video y para
extraer frames concretos. Todos los archivos se guardan con nombres generados
por la app; nunca se usa el nombre original como ruta.
"""
from __future__ import annotations

import bisect
import json
import math
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from .config import (
    ASSETS_DIR,
    BACKGROUND_EXTENSIONS,
    CACHE_DIR,
    MAIN_EXTENSIONS,
    MAX_IMAGE_PIXELS,
    UPLOAD_DIR,
    VIDEO_PREVIEW_MAX_EDGE,
    VIDEO_PREVIEW_MAX_SECONDS,
)

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

ID_RE = re.compile(r"^[a-f0-9]{12}$")


class ApiError(Exception):
    """Error controlado que el servidor convierte en JSON."""

    def __init__(self, message: str, status: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


# ---------------------------------------------------------------------------
# Utilidades generales
# ---------------------------------------------------------------------------

def new_id() -> str:
    return uuid.uuid4().hex[:12]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_id(value: str, what: str = "recurso") -> str:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise ApiError(f"Identificador de {what} inválido.", 400)
    return value


def ffmpeg_bin() -> str | None:
    return shutil.which("ffmpeg")


def ffprobe_bin() -> str | None:
    return shutil.which("ffprobe")


def require_ffmpeg() -> tuple[str, str]:
    ffmpeg, ffprobe = ffmpeg_bin(), ffprobe_bin()
    if not ffmpeg or not ffprobe:
        raise ApiError(
            "FFmpeg/FFprobe no están instalados o no están en el PATH. "
            "Instálalos (por ejemplo con: winget install Gyan.FFmpeg) y reinicia la app.",
            503,
            "ffmpeg_missing",
        )
    return ffmpeg, ffprobe


def clean_display_name(filename: str | None) -> str:
    raw = (filename or "archivo").replace("\\", "/").split("/")[-1].strip()
    raw = secure_filename(raw) or "archivo"
    return raw[:120]


def media_dir(media_id: str) -> Path:
    validate_id(media_id, "media")
    return UPLOAD_DIR / media_id


def load_meta(media_id: str) -> dict[str, Any]:
    directory = media_dir(media_id)
    meta_path = directory / "meta.json"
    if not meta_path.exists():
        raise ApiError("El archivo ya no existe en el servidor.", 404, "not_found")
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # pragma: no cover - defensivo
        raise ApiError("No se pudo leer la metadata del archivo.", 500) from exc


def save_meta(meta: dict[str, Any]) -> None:
    directory = media_dir(meta["id"])
    (directory / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def public_media(meta: dict[str, Any]) -> dict[str, Any]:
    """Vista publica (JSON) de un medio, con URLs listas para el navegador."""
    mid = meta["id"]
    return {
        "id": mid,
        "role": meta.get("role", "main"),
        "kind": meta.get("kind", "image"),
        "filename": meta.get("filename", "archivo"),
        "format": meta.get("format", ""),
        "width": int(meta.get("width", 0)),
        "height": int(meta.get("height", 0)),
        "fileSize": int(meta.get("fileSize", 0)),
        "animated": bool(meta.get("animated", False)),
        "frameCount": int(meta.get("frameCount", 1)),
        "duration": float(meta.get("duration", 0.0)),
        "fps": float(meta.get("fps", 0.0)),
        "hasAlpha": bool(meta.get("hasAlpha", False)),
        "previewMime": meta.get("previewMime", ""),
        "durationMs": int(round(float(meta.get("duration", 0.0)) * 1000)),
        "previewUrl": f"/api/media/{mid}/preview?v={meta.get('version', '1')}",
        "proxyUrl": f"/api/media/{mid}/proxy?v={meta.get('version', '1')}" if meta.get("proxy") else "",
        "stillUrl": f"/api/media/{mid}/still?frame=0&v={meta.get('version', '1')}",
        "stillFrameUrl": f"/api/media/{mid}/still?frame={{frame}}&v={meta.get('version', '1')}",
        "stillTimeUrl": f"/api/media/{mid}/still?t={{t}}&v={meta.get('version', '1')}",
    }


def _pix_fmt_has_alpha(pix_fmt: str | None) -> bool:
    """True si el formato de pixel del video puede llevar canal alfa (p. ej. yuva420p, rgba)."""
    value = (pix_fmt or "").lower()
    return value.startswith(("yuva", "rgba", "bgra", "argb", "abgr", "ya8", "ya16", "gbrap"))


def _image_has_alpha(im: Image.Image) -> bool:
    try:
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        low, _high = alpha.getextrema()
        return low < 250
    except Exception:
        return False


def _probe_video(path: Path) -> dict[str, Any]:
    _ffmpeg, ffprobe = require_ffmpeg()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise ApiError("El archivo de video no es válido o está dañado.", 422, "invalid_video")
    try:
        data = json.loads(proc.stdout or "{}")
    except ValueError as exc:
        raise ApiError("No se pudo leer la información del video.", 422) from exc
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    if not streams:
        raise ApiError("El archivo no contiene una pista de video.", 422, "invalid_video")
    stream = streams[0]
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    rotation = 0.0
    for side in stream.get("side_data_list", []) or []:
        if "rotation" in side:
            try:
                rotation = float(side["rotation"])
            except (TypeError, ValueError):
                pass
    if not rotation and stream.get("tags", {}).get("rotate"):
        try:
            rotation = float(stream["tags"]["rotate"])
        except (TypeError, ValueError):
            pass
    if int(abs(rotation)) % 180 == 90:
        width, height = height, width
    if width <= 0 or height <= 0:
        raise ApiError("El video no tiene dimensiones válidas.", 422, "invalid_video")

    def _fraction(value: Any) -> float:
        if not value:
            return 0.0
        text = str(value)
        try:
            if "/" in text:
                num, den = text.split("/", 1)
                den_f = float(den)
                return float(num) / den_f if den_f else 0.0
            return float(text)
        except (TypeError, ValueError, ZeroDivisionError):
            return 0.0

    fps = _fraction(stream.get("avg_frame_rate")) or _fraction(stream.get("r_frame_rate")) or 30.0
    fmt = data.get("format", {}) or {}
    duration = 0.0
    for candidate in (fmt.get("duration"), stream.get("duration")):
        try:
            duration = float(candidate)
            if duration > 0:
                break
        except (TypeError, ValueError):
            continue
    if duration <= 0:
        duration = 1.0
    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "codec": stream.get("codec_name", ""),
        "pixFmt": stream.get("pix_fmt", ""),
        "hasAudio": has_audio,
    }


def _make_video_preview(src: Path, dst: Path) -> None:
    ffmpeg, _ffprobe = require_ffmpeg()
    vf = (
        f"fps=30,scale={VIDEO_PREVIEW_MAX_EDGE}:{VIDEO_PREVIEW_MAX_EDGE}:"
        "force_original_aspect_ratio=decrease:force_divisible_by=2"
    )
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        str(src),
        "-t",
        f"{VIDEO_PREVIEW_MAX_SECONDS:.2f}",
        "-vf",
        vf,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "25",
        "-g",
        "30",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        detail = (proc.stderr or "").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo preparar la vista previa del video ({detail[0]}).", 422, "video_preview_failed")


def _make_animation_proxy(src: Path, dst: Path, meta: dict[str, Any]) -> bool:
    """MP4 ligero de un GIF/WebP animado para que el navegador no pida frame a frame.

    Solo afecta a la vista previa; el export sigue usando el original. Devuelve
    False si no se pudo crear (la interfaz usa entonces los frames sueltos).
    """
    ffmpeg = ffmpeg_bin()
    if not ffmpeg:
        return False
    edge = VIDEO_PREVIEW_MAX_EDGE if meta.get("role") == "background" else 1280
    scale = (
        f"scale='min({edge},iw)':'min({edge},ih)':"
        "force_original_aspect_ratio=decrease:force_divisible_by=2"
    )
    encode = [
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-g", "30",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst),
    ]
    base = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    try:
        if meta.get("format") == "GIF":
            cmd = [*base, "-i", str(src), "-vf", f"fps=30,{scale}", *encode]
            subprocess.run(cmd, capture_output=True, timeout=600, check=True)
        else:
            # WebP animado: lo decodifica Pillow y se envia como frames crudos.
            size = f"{meta['width']}x{meta['height']}"
            cmd = [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                "-pix_fmt", "rgb24", "-s", size, "-framerate", "30", "-i", "pipe:0",
                "-vf", scale, *encode,
            ]
            reader = GifReader(src, list(meta.get("durationsMs") or [100]))
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            try:
                last, raw = -1, b""
                for i in range(max(1, math.ceil(reader.total_ms * 30 / 1000))):
                    idx = reader.index_at_time(i / 30)
                    if idx != last:
                        last, raw = idx, reader.frame_at_index(idx).convert("RGB").tobytes()
                    proc.stdin.write(raw)
                proc.stdin.close()
                if proc.wait(timeout=600) != 0:
                    return False
            finally:
                reader.close()
                if proc.poll() is None:
                    proc.kill()
    except (OSError, subprocess.SubprocessError):
        return False
    return dst.exists() and dst.stat().st_size > 0


def _analyze_stored_file(path: Path, ext: str, display_name: str, role: str) -> dict[str, Any]:
    """Analiza un archivo ya colocado en data/uploads/<id>/original.<ext>."""
    mid = path.parent.name
    base = {
        "id": mid,
        "role": role,
        "filename": display_name,
        "ext": ext,
        "fileSize": path.stat().st_size,
        "version": str(int(time.time())),
        "createdAt": utc_now(),
    }

    if ext in {".mp4", ".webm"}:
        probe = _probe_video(path)
        has_alpha = _pix_fmt_has_alpha(probe.get("pixFmt"))
        if has_alpha and ext == ".webm":
            # El WebM con alfa se sirve tal cual como preview: recodificarlo a
            # H.264 perderia la transparencia que el navegador si sabe mostrar.
            preview_name = path.name
            preview_mime = "video/webm"
            preview_duration = float(probe["duration"])
        else:
            preview_name = "preview.mp4"
            preview_mime = "video/mp4"
            preview_duration = min(float(probe["duration"]), VIDEO_PREVIEW_MAX_SECONDS)
            _make_video_preview(path, path.parent / preview_name)
        meta = {
            **base,
            "kind": "video",
            "format": probe["codec"].upper() or ext.lstrip(".").upper(),
            "width": probe["width"],
            "height": probe["height"],
            "animated": True,
            "frameCount": 0,
            "duration": float(probe["duration"]),
            "fps": float(probe["fps"]),
            "hasAlpha": has_alpha,
            "original": path.name,
            "preview": preview_name,
            "previewMime": preview_mime,
            "previewDuration": preview_duration,
            "hasAudio": bool(probe["hasAudio"]),
            "durationsMs": [],
        }
        save_meta(meta)
        return meta

    # Imagen / GIF
    if ext not in MAIN_EXTENSIONS and ext not in BACKGROUND_EXTENSIONS:
        raise ApiError("Formato de imagen no soportado.", 415, "unsupported_format")
    try:
        with Image.open(path) as im:
            fmt = (im.format or "").upper()
            if fmt not in {"PNG", "JPEG", "GIF", "WEBP"}:
                raise ApiError("Formato de imagen no soportado.", 415, "unsupported_format")
            if fmt == "WEBP" and role != "background":
                raise ApiError("Usa PNG, JPG, GIF, MP4 o WebM como render principal.", 415, "unsupported_format")
            n_frames = int(getattr(im, "n_frames", 1) or 1)
            if n_frames > 3000:
                raise ApiError("La imagen animada tiene demasiados frames (máximo 3000).", 422, "gif_too_long")
            is_gif = fmt == "GIF"
            # GIF y WebP animados se tratan igual: imagenes animadas (kind "gif").
            is_animated_img = fmt in {"GIF", "WEBP"} and n_frames > 1
            if is_animated_img:
                durations: list[int] = []
                for i in range(n_frames):
                    im.seek(i)
                    d = im.info.get("duration", 100)
                    try:
                        d = int(round(float(d)))
                    except (TypeError, ValueError):
                        d = 100
                    durations.append(max(20, d))
                im.seek(0)
                width, height = im.size
                total_ms = int(sum(durations))
                first = im.convert("RGBA")
                has_alpha = _image_has_alpha(first)
                meta = {
                    **base,
                    "kind": "gif",
                    "format": fmt,
                    "width": int(width),
                    "height": int(height),
                    "animated": True,
                    "frameCount": n_frames,
                    "duration": total_ms / 1000.0,
                    "fps": float(n_frames / (total_ms / 1000.0)) if total_ms else 10.0,
                    "hasAlpha": has_alpha,
                    "original": path.name,
                    "preview": path.name,
                    "previewMime": "image/gif" if fmt == "GIF" else "image/webp",
                    "durationsMs": durations,
                }
            else:
                im.seek(0)
                frame = ImageOps.exif_transpose(im.copy())
                width, height = frame.size
                rgba = frame.convert("RGBA")
                has_alpha = _image_has_alpha(rgba)
                if is_gif:
                    # GIF de un solo frame: se trata como imagen fija.
                    out_name = "still_source.png"
                    rgba.save(path.parent / out_name, "PNG", optimize=True)
                    preview_name = out_name
                    preview_mime = "image/png"
                    kind = "image"
                    original_name = out_name
                    fmt_public = "GIF"
                else:
                    preview_name = path.name
                    preview_mime = {
                        "PNG": "image/png",
                        "JPEG": "image/jpeg",
                        "WEBP": "image/webp",
                    }.get(fmt, "application/octet-stream")
                    kind = "image"
                    original_name = path.name
                    fmt_public = fmt
                meta = {
                    **base,
                    "kind": kind,
                    "format": fmt_public,
                    "width": int(width),
                    "height": int(height),
                    "animated": False,
                    "frameCount": 1,
                    "duration": 0.0,
                    "fps": 0.0,
                    "hasAlpha": has_alpha,
                    "original": original_name,
                    "preview": preview_name,
                    "previewMime": preview_mime,
                    "durationsMs": [],
                }
    except ApiError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ApiError("La imagen no es válida o está dañada.", 422, "invalid_image") from exc
    # Con transparencia no hay proxy (H.264 la perderia).
    if meta["animated"] and not meta["hasAlpha"]:
        if _make_animation_proxy(path, path.parent / "proxy.mp4", meta):
            meta["proxy"] = "proxy.mp4"
    save_meta(meta)
    return meta


def _read_and_store(
    file_storage: FileStorage,
    role: str,
    allowed: set[str],
) -> dict[str, Any]:
    if file_storage is None or not file_storage.filename:
        raise ApiError("No se recibió ningún archivo.", 400, "missing_file")
    display_name = clean_display_name(file_storage.filename)
    ext = Path(display_name).suffix.lower()
    if ext not in allowed:
        allowed_txt = ", ".join(sorted(e.lstrip(".").upper() for e in allowed))
        raise ApiError(f"Formato no permitido. Usa: {allowed_txt}.", 415, "unsupported_format")
    if ext in {".mp4", ".webm"}:
        require_ffmpeg()
    mid = new_id()
    directory = UPLOAD_DIR / mid
    directory.mkdir(parents=True, exist_ok=False)
    destination = directory / f"original{ext}"
    try:
        file_storage.save(destination)
        if destination.stat().st_size == 0:
            raise ApiError("El archivo está vacío.", 422, "empty_file")
        return _analyze_stored_file(destination, ext, display_name, role)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def save_main_upload(file_storage: FileStorage) -> dict[str, Any]:
    return _read_and_store(file_storage, "main", MAIN_EXTENSIONS)


def save_background_upload(file_storage: FileStorage) -> dict[str, Any]:
    meta = _read_and_store(file_storage, "background", BACKGROUND_EXTENSIONS)
    return meta


def import_demo(kind: str) -> dict[str, Any]:
    """Crea un medio principal a partir de los assets demo incluidos."""
    files = {
        "static": ("demo_static.png", "Demo_NeonHorizon.png"),
        "animated": ("demo_anim.gif", "Demo_NeonLoop.gif"),
    }
    if kind not in files:
        raise ApiError("Demo no encontrada.", 404, "not_found")
    source_name, display_name = files[kind]
    source = ASSETS_DIR / source_name
    if not source.exists():
        raise ApiError(
            "Los assets demo no existen. Ejecuta: python scripts/build_demo.py",
            500,
            "demo_missing",
        )
    mid = new_id()
    directory = UPLOAD_DIR / mid
    directory.mkdir(parents=True, exist_ok=False)
    ext = source.suffix.lower()
    destination = directory / f"original{ext}"
    try:
        shutil.copyfile(source, destination)
        return _analyze_stored_file(destination, ext, display_name, "main")
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


# ---------------------------------------------------------------------------
# GIF / frames
# ---------------------------------------------------------------------------

class GifReader:
    """Lector secuencial de GIF o WebP animado que devuelve frames RGBA compuestos."""

    def __init__(self, path: Path, durations_ms: list[int]):
        self.path = Path(path)
        self.n = max(1, len(durations_ms))
        durations = [max(20, int(d or 100)) for d in durations_ms] or [100]
        self.starts_ms: list[int] = []
        acc = 0
        for d in durations:
            self.starts_ms.append(acc)
            acc += d
        self.total_ms = max(acc, 20)
        self._im: Image.Image | None = None
        self._pos = -1

    def frame_at_index(self, index: int) -> Image.Image:
        index = max(0, min(self.n - 1, int(index)))
        if self._im is None:
            self._im = Image.open(self.path)
        if self._pos < 0 or index < self._pos:
            self._im.seek(0)
            self._pos = 0
        while self._pos < index:
            self._im.seek(self._pos + 1)
            self._pos += 1
        return self._im.convert("RGBA").copy()

    def index_at_time(self, t_seconds: float, wrap: bool = False, loop: bool = True) -> int:
        t_ms = max(0, int(round(t_seconds * 1000.0)))
        if wrap and loop:
            t_ms %= self.total_ms
        if t_ms >= self.total_ms and not loop:
            t_ms = self.total_ms - 1
        idx = bisect.bisect_right(self.starts_ms, t_ms) - 1
        return max(0, min(self.n - 1, idx))

    def frame_at_time(self, t_seconds: float, wrap: bool = False, loop: bool = True) -> Image.Image:
        return self.frame_at_index(self.index_at_time(t_seconds, wrap=wrap, loop=loop))

    def close(self) -> None:
        if self._im is not None:
            try:
                self._im.close()
            finally:
                self._im = None


def get_gif_reader(meta: dict[str, Any]) -> GifReader:
    directory = media_dir(meta["id"])
    return GifReader(directory / meta["original"], list(meta.get("durationsMs") or [100]))


def load_static_rgba(meta: dict[str, Any]) -> Image.Image:
    """Carga un PNG/JPG/WEBP (o el primer frame de un GIF) como RGBA."""
    directory = media_dir(meta["id"])
    with Image.open(directory / meta["original"]) as im:
        im.seek(0)
        if meta.get("kind") == "gif":
            return im.convert("RGBA")
        return ImageOps.exif_transpose(im).convert("RGBA")


def _gif_single_frame(meta: dict[str, Any], index: int) -> Image.Image:
    directory = media_dir(meta["id"])
    n = max(1, int(meta.get("frameCount", 1)))
    index = max(0, min(n - 1, index))
    with Image.open(directory / meta["original"]) as im:
        if meta.get("kind") != "gif":
            return ImageOps.exif_transpose(im).convert("RGBA")
        im.seek(index)
        return im.convert("RGBA").copy()


def video_frame_png(meta: dict[str, Any], t_seconds: float, target: tuple[int, int] | None = None) -> bytes:
    """Extrae un frame de video (a tamano original o escalado) como PNG."""
    ffmpeg, _ffprobe = require_ffmpeg()
    directory = media_dir(meta["id"])
    src = directory / meta["original"]
    t = max(0.0, min(float(meta.get("duration", 0.0)) - 0.03 if meta.get("duration") else 0.0, float(t_seconds)))
    vf = []
    if target:
        vf.append(f"scale={target[0]}:{target[1]}:flags=lanczos")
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
    ]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-f", "image2pipe", "-vcodec", "png", "-"]
    proc = subprocess.run(cmd, capture_output=True, timeout=120)
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["error desconocido"]
        raise ApiError(f"No se pudo extraer el frame del video ({err[0]}).", 422, "video_frame_failed")
    return proc.stdout


def get_still_png(meta: dict[str, Any], frame: int | None = None, t: float | None = None) -> bytes:
    """Devuelve un frame estatico en PNG (con cache en disco)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    mid = meta["id"]
    kind = meta.get("kind")
    cache_key = ""
    if kind == "video":
        t_clamped = max(0.0, min(float(meta.get("duration", 0.0)), float(t or 0.0)))
        cache_key = f"{mid}_v_{int(round(t_clamped * 1000)):09d}.png"
    elif kind == "gif":
        if t is not None:
            try:
                t_clamped = max(0.0, float(t))
            except (TypeError, ValueError):
                t_clamped = 0.0
            reader = get_gif_reader(meta)
            idx = reader.index_at_time(t_clamped, wrap=True)
            cache_key = f"{mid}_g_{idx:05d}.png"
        else:
            idx = max(0, min(int(meta.get("frameCount", 1)) - 1, int(frame or 0)))
            cache_key = f"{mid}_g_{idx:05d}.png"
    else:
        cache_key = f"{mid}_img.png"
    cache_path = CACHE_DIR / cache_key
    if cache_path.exists():
        return cache_path.read_bytes()

    if kind == "video":
        data = video_frame_png(meta, float(t or 0.0))
    elif kind == "gif":
        if t is not None:
            reader = get_gif_reader(meta)
            im = reader.frame_at_time(float(t), wrap=True)
            reader.close()
        else:
            im = _gif_single_frame(meta, int(frame or 0))
        buf = BytesIO()
        im.save(buf, "PNG", compress_level=1)
        data = buf.getvalue()
    else:
        im = load_static_rgba(meta)
        buf = BytesIO()
        im.save(buf, "PNG", compress_level=1)
        data = buf.getvalue()
    cache_path.write_bytes(data)
    return data


def media_file_path(meta: dict[str, Any], which: str = "preview") -> tuple[Path, str]:
    directory = media_dir(meta["id"])
    if which == "preview":
        name = meta.get("preview") or meta["original"]
        mime = meta.get("previewMime") or "application/octet-stream"
    else:
        name = meta["original"]
        mime = meta.get("previewMime") or "application/octet-stream"
    return directory / name, mime


# ---------------------------------------------------------------------------
# Limpieza de cache
# ---------------------------------------------------------------------------

def clear_media_cache(media_id: str) -> None:
    if not CACHE_DIR.exists():
        return
    for item in CACHE_DIR.glob(f"{media_id}_*"):
        try:
            item.unlink()
        except OSError:
            pass


def _unused() -> None:  # pragma: no cover - mantiene math importado para futuros usos
    _ = math.pi
