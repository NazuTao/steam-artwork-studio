"""Paquetes de bordes: PNG individual o ZIP con uno o varios PNG.

Los ZIP se leen en memoria miembro a miembro (nunca se extraen rutas al disco
tal cual), por lo que no son posibles ataques de path traversal. Cada PNG se
valida con Pillow, se convierte a RGBA y se guarda como page_NNN.png.
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

from .config import (
    BORDER_DIR,
    BORDER_EXTENSIONS,
    MAX_BORDER_PAGE_BYTES,
    MAX_BORDER_PAGES,
    MAX_BORDER_ZIP_BYTES,
    MAX_IMAGE_PIXELS,
)
from .media import ApiError, clean_display_name, new_id, validate_id

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
BORDER_ID_RE = re.compile(r"^[a-f0-9]{12}$")


def border_dir(border_id: str) -> Path:
    validate_id(border_id, "borde")
    return BORDER_DIR / border_id


def load_border_meta(border_id: str) -> dict[str, Any]:
    directory = border_dir(border_id)
    meta_path = directory / "meta.json"
    if not meta_path.exists():
        raise ApiError("El paquete de bordes ya no existe.", 404, "not_found")
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # pragma: no cover
        raise ApiError("No se pudo leer el paquete de bordes.", 500) from exc


def public_border(meta: dict[str, Any]) -> dict[str, Any]:
    bid = meta["id"]
    pages = []
    for page in meta.get("pages", []):
        pages.append(
            {
                "index": page["index"],
                "name": page["name"],
                "width": page["width"],
                "height": page["height"],
                "url": f"/api/borders/{bid}/page/{page['index']}?v={meta.get('version', '1')}",
            }
        )
    return {
        "id": bid,
        "filename": meta.get("filename", "bordes"),
        "isZip": bool(meta.get("isZip")),
        "pages": pages,
        "extractedCount": len(pages),
        "skipped": meta.get("skipped", []),
        "warnings": meta.get("warnings", []),
    }


def _natural_key(name: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def _save_png_page(raw: bytes, directory: Path, index: int, name: str) -> dict[str, Any]:
    try:
        with Image.open(BytesIO(raw)) as im:
            if (im.format or "").upper() != "PNG":
                raise ApiError(f"El archivo {name} no es un PNG válido.", 415, "invalid_border")
            rgba = im.convert("RGBA")
            width, height = rgba.size
            if width < 2 or height < 2:
                raise ApiError(f"El PNG {name} es demasiado pequeño.", 422, "invalid_border")
            filename = f"page_{index:03d}.png"
            rgba.save(directory / filename, "PNG", optimize=True)
            return {"index": index, "name": name, "width": width, "height": height, "file": filename}
    except ApiError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ApiError(f"El archivo {name} no es un PNG válido.", 415, "invalid_border") from exc


def save_border_upload(file_storage: FileStorage) -> dict[str, Any]:
    BORDER_DIR.mkdir(parents=True, exist_ok=True)
    if file_storage is None or not file_storage.filename:
        raise ApiError("No se recibió ningún archivo de bordes.", 400, "missing_file")
    display_name = clean_display_name(file_storage.filename)
    ext = Path(display_name).suffix.lower()
    if ext not in BORDER_EXTENSIONS:
        raise ApiError("Para bordes usa un PNG o un paquete .zip con PNGs.", 415, "unsupported_format")

    bid = new_id()
    directory = BORDER_DIR / bid
    directory.mkdir(parents=True, exist_ok=False)
    pages: list[dict[str, Any]] = []
    skipped: list[str] = []
    warnings: list[str] = []
    is_zip = ext == ".zip"
    try:
        if not is_zip:
            data = file_storage.read()
            if len(data) > MAX_BORDER_PAGE_BYTES:
                raise ApiError("El PNG de borde supera los 30 MB.", 413, "too_large")
            pages.append(_save_png_page(data, directory, 0, display_name))
        else:
            # Guardamos el ZIP temporalmente para leerlo con zipfile.
            tmp_zip = directory / "_upload.zip"
            file_storage.save(tmp_zip)
            if tmp_zip.stat().st_size > MAX_BORDER_ZIP_BYTES:
                raise ApiError("El ZIP de bordes supera los 60 MB.", 413, "too_large")
            try:
                with zipfile.ZipFile(tmp_zip) as zf:
                    members = []
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        member_name = info.filename.replace("\\", "/")
                        base = member_name.rsplit("/", 1)[-1]
                        if not base or base.startswith(".") or "__MACOSX" in member_name:
                            continue
                        if not base.lower().endswith(".png"):
                            skipped.append(member_name)
                            continue
                        if info.file_size > MAX_BORDER_PAGE_BYTES:
                            skipped.append(f"{member_name} (demasiado grande)")
                            continue
                        members.append(info)
                    members.sort(key=lambda item: _natural_key(item.filename))
                    if not members:
                        raise ApiError("El ZIP no contiene archivos PNG.", 422, "invalid_border")
                    if len(members) > MAX_BORDER_PAGES:
                        warnings.append(
                            f"El ZIP contiene {len(members)} PNG; se usaron los primeros {MAX_BORDER_PAGES}."
                        )
                        members = members[:MAX_BORDER_PAGES]
                    total_raw = 0
                    for info in members:
                        total_raw += info.file_size
                        if total_raw > 240 * 1024 * 1024:
                            warnings.append("Se alcanzó el límite de 240 MB descomprimidos; se omitieron los PNG restantes.")
                            break
                        try:
                            raw = zf.read(info)
                        except (RuntimeError, zipfile.BadZipFile, OSError):
                            skipped.append(f"{info.filename} (no se pudo leer)")
                            continue
                        base_name = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                        try:
                            pages.append(_save_png_page(raw, directory, len(pages), base_name))
                        except ApiError:
                            skipped.append(f"{info.filename} (PNG inválido)")
                            continue
            except zipfile.BadZipFile as exc:
                raise ApiError("El archivo ZIP está dañado o no es válido.", 422, "invalid_zip") from exc
            finally:
                try:
                    tmp_zip.unlink()
                except OSError:
                    pass
            if not pages:
                raise ApiError("No se encontró ningún PNG válido dentro del ZIP.", 422, "invalid_border")
        meta = {
            "id": bid,
            "filename": display_name,
            "isZip": is_zip,
            "pages": pages,
            "skipped": skipped[:40],
            "warnings": warnings,
            "version": str(int(datetime.now(timezone.utc).timestamp())),
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        (directory / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def border_page_file(meta: dict[str, Any], index: int) -> tuple[Path, str]:
    pages = meta.get("pages") or []
    if not pages:
        raise ApiError("El paquete de bordes está vacío.", 404, "not_found")
    index = max(0, min(len(pages) - 1, int(index)))
    page = pages[index]
    return border_dir(meta["id"]) / page["file"], page["name"]
