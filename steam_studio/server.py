"""Servidor Flask local de Steam Artwork Studio."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request, send_file, send_from_directory

from .borders import border_page_file, load_border_meta, public_border, save_border_upload
from .config import (
    APP_NAME,
    APP_VERSION,
    MAX_UPLOAD_BYTES,
    STATIC_DIR,
    ensure_dirs,
    public_config,
)
from .media import (
    ApiError,
    ffmpeg_bin,
    ffprobe_bin,
    get_still_png,
    import_demo,
    load_meta,
    media_file_path,
    public_media,
    save_background_upload,
    save_main_upload,
    validate_id,
)
from .render import estimate_project, export_project, resolve_context

JOB_ID_RE = re.compile(r"^[a-f0-9]{24}$")
JOBS: dict[str, dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()
MAX_JOBS = 40


def _prune_jobs() -> None:
    with JOBS_LOCK:
        if len(JOBS) <= MAX_JOBS:
            return
        done = [(jid, j) for jid, j in JOBS.items() if j.get("status") in {"done", "error"}]
        done.sort(key=lambda item: item[1].get("created", 0))
        for jid, _job in done[: max(0, len(JOBS) - MAX_JOBS)]:
            JOBS.pop(jid, None)


def _public_job(job_id: str, job: dict[str, Any]) -> dict[str, Any]:
    response: dict[str, Any] = {
        "id": job_id,
        "status": job.get("status", "queued"),
        "progress": int(job.get("progress", 0)),
        "message": job.get("message", ""),
        "createdAt": job.get("created"),
    }
    if job.get("status") == "error":
        response["error"] = job.get("error", "Error al exportar.")
    result = job.get("result")
    if result:
        response["result"] = {
            "folderName": result["folderName"],
            "zipName": result["zipName"],
            "zipUrl": f"/api/download-zip/{job_id}",
            "outputs": result["outputs"],
            "warnings": result["warnings"],
            "totalBytes": result["totalBytes"],
            "outputMode": result["outputMode"],
            "template": result["template"],
        }
    return response


def _set_job(job_id: str, **fields: Any) -> None:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is not None:
            job.update(fields)


ESTIMATE_LOCK = threading.Lock()
ESTIMATE_LATEST = [0]


def _run_export_job(app: Flask, job_id: str, ctx: dict[str, Any]) -> None:
    _set_job(job_id, status="running", progress=1, message="Iniciando exportación…")

    def progress(percent: int, message: str) -> None:
        _set_job(job_id, progress=int(percent), message=message)

    try:
        result = export_project(ctx, job_id, progress)
        _set_job(
            job_id,
            status="done",
            progress=100,
            message="Exportación completada.",
            result=result,
        )
    except ApiError as exc:
        _set_job(job_id, status="error", error=exc.message, message=exc.message)
    except Exception:  # pragma: no cover - se registra para diagnostico
        app.logger.exception("Error inesperado exportando job %s", job_id)
        detail = traceback.format_exc(limit=2).strip().splitlines()[-1]
        _set_job(
            job_id,
            status="error",
            error=f"Error inesperado al exportar: {detail}",
            message="Error inesperado al exportar.",
        )


def create_app() -> Flask:
    ensure_dirs()
    app = Flask(
        __name__,
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 8 * 1024 * 1024
    app.config["JSON_AS_ASCII"] = False
    try:
        app.json.ensure_ascii = False
    except Exception:  # pragma: no cover
        pass

    # ------------------------------------------------------------------ errors
    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError):
        return jsonify({"error": exc.message, "code": exc.code}), exc.status

    @app.errorhandler(413)
    def handle_too_large(_exc):
        limit_mb = int(MAX_UPLOAD_BYTES / (1024 * 1024))
        return jsonify({"error": f"El archivo es demasiado grande (máximo {limit_mb} MB).", "code": "too_large"}), 413

    @app.errorhandler(404)
    def handle_not_found(_exc):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Recurso no encontrado.", "code": "not_found"}), 404
        return send_from_directory(STATIC_DIR, "index.html")

    @app.after_request
    def security_headers(resp: Response):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith("/api/") and resp.mimetype == "application/json":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------------- pages
    @app.get("/")
    def index():
        resp = send_from_directory(STATIC_DIR, "index.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(STATIC_DIR / "img", "favicon.svg", mimetype="image/svg+xml")

    # --------------------------------------------------------------------- api
    @app.get("/api/config")
    def api_config():
        return jsonify(public_config())

    @app.get("/api/health")
    def api_health():
        return jsonify(
            {
                "ok": True,
                "app": APP_NAME,
                "version": APP_VERSION,
                "ffmpeg": bool(ffmpeg_bin()),
                "ffprobe": bool(ffprobe_bin()),
            }
        )

    @app.post("/api/upload/main")
    def api_upload_main():
        file = request.files.get("file")
        meta = save_main_upload(file)
        return jsonify({"media": public_media(meta)}), 201

    @app.post("/api/upload/background")
    def api_upload_background():
        file = request.files.get("file")
        meta = save_background_upload(file)
        return jsonify({"media": public_media(meta)}), 201

    @app.post("/api/upload/border")
    def api_upload_border():
        file = request.files.get("file")
        meta = save_border_upload(file)
        return jsonify({"border": public_border(meta)}), 201

    @app.post("/api/demo/<kind>")
    def api_demo(kind: str):
        meta = import_demo(kind)
        return jsonify({"media": public_media(meta)}), 201

    @app.get("/api/media/<media_id>/preview")
    def api_media_preview(media_id: str):
        meta = load_meta(validate_id(media_id, "media"))
        path, mime = media_file_path(meta, "preview")
        if not path.exists():
            raise ApiError("La vista previa no existe.", 404, "not_found")
        resp = send_file(path, mimetype=mime, conditional=True, max_age=3600)
        resp.headers["Accept-Ranges"] = "bytes"
        return resp

    @app.get("/api/media/<media_id>/proxy")
    def api_media_proxy(media_id: str):
        meta = load_meta(validate_id(media_id, "media"))
        path = media_file_path(meta, "preview")[0].parent / "proxy.mp4"
        if not meta.get("proxy") or not path.exists():
            raise ApiError("La vista previa no existe.", 404, "not_found")
        return send_file(path, mimetype="video/mp4", conditional=True, max_age=3600)

    @app.get("/api/media/<media_id>/still")
    def api_media_still(media_id: str):
        meta = load_meta(validate_id(media_id, "media"))
        frame_raw = request.args.get("frame")
        time_raw = request.args.get("t")
        frame = None
        t = None
        if time_raw is not None and time_raw != "":
            try:
                t = float(time_raw)
            except ValueError as exc:
                raise ApiError("Tiempo de frame inválido.", 400) from exc
        elif frame_raw is not None and frame_raw != "":
            try:
                frame = int(frame_raw)
            except ValueError as exc:
                raise ApiError("Frame inválido.", 400) from exc
        data = get_still_png(meta, frame=frame, t=t)
        resp = Response(data, mimetype="image/png")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.get("/api/borders/<border_id>/page/<int:index>")
    def api_border_page(border_id: str, index: int):
        meta = load_border_meta(validate_id(border_id, "borde"))
        path, _name = border_page_file(meta, index)
        if not path.exists():
            raise ApiError("La pagina del borde no existe.", 404, "not_found")
        resp = send_file(path, mimetype="image/png", conditional=True, max_age=3600)
        return resp

    @app.post("/api/estimate")
    def api_estimate():
        payload = request.get_json(silent=True) or {}
        ctx = resolve_context(payload)
        # Una estimacion a la vez: las que quedan viejas en cola se descartan
        # (el navegador ya las ha cancelado) y no compiten por la CPU.
        ESTIMATE_LATEST[0] += 1
        turn = ESTIMATE_LATEST[0]
        with ESTIMATE_LOCK:
            if turn != ESTIMATE_LATEST[0]:
                raise ApiError("Estimación sustituida por otra más reciente.", 409, "stale")
            result = estimate_project(ctx)
        result["template"] = ctx["template_key"]
        result["outputMode"] = ctx["output_mode"]
        result["loopDuration"] = round(ctx["loop_duration"], 2)
        result["baseFrames"] = ctx["base_frames"]
        result["baseFps"] = ctx["base_fps"]
        result["gifPriority"] = ctx["gif_priority"]
        result["targetFps"] = ctx["spec"]["targetFps"]
        result["bgAnimated"] = bool(ctx["bg_animated"])
        return jsonify(result)

    @app.post("/api/export")
    def api_export():
        payload = request.get_json(silent=True) or {}
        ctx = resolve_context(payload)
        job_id = uuid.uuid4().hex[:24]
        with JOBS_LOCK:
            JOBS[job_id] = {
                "status": "queued",
                "progress": 0,
                "message": "En cola...",
                "created": time.time(),
                "ctx": None,
            }
        _prune_jobs()
        thread = threading.Thread(
            target=_run_export_job,
            args=(app, job_id, ctx),
            name=f"export-{job_id[:6]}",
            daemon=True,
        )
        thread.start()
        return jsonify({"jobId": job_id}), 202

    def _get_job(job_id: str) -> dict[str, Any]:
        if not JOB_ID_RE.match(job_id or ""):
            raise ApiError("Trabajo de exportación inválido.", 400, "bad_job")
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if job is None:
            raise ApiError("El trabajo de exportación no existe o caducó.", 404, "job_not_found")
        return job

    @app.get("/api/export/<job_id>")
    def api_export_status(job_id: str):
        job = _get_job(job_id)
        return jsonify(_public_job(job_id, job))

    @app.get("/api/download/<job_id>/<path:filename>")
    def api_download_file(job_id: str, filename: str):
        job = _get_job(job_id)
        result = job.get("result")
        if job.get("status") != "done" or not result:
            raise ApiError("La exportación aún no está lista.", 409, "not_ready")
        allowed = {item["filename"] for item in result.get("outputs", [])}
        if filename not in allowed:
            raise ApiError("Archivo no perteneciente a esta exportación.", 404, "not_found")
        folder = Path(result["folder"])
        return send_file(
            folder / filename,
            mimetype="application/octet-stream",
            as_attachment=True,
            download_name=filename,
            conditional=False,
        )

    @app.get("/api/download-zip/<job_id>")
    def api_download_zip(job_id: str):
        job = _get_job(job_id)
        result = job.get("result")
        if job.get("status") != "done" or not result:
            raise ApiError("La exportación aún no está lista.", 409, "not_ready")
        zip_path = Path(result["zipPath"])
        if not zip_path.exists():
            raise ApiError("El ZIP ya no existe en disco.", 404, "not_found")
        return send_file(
            zip_path,
            mimetype="application/zip",
            as_attachment=True,
            download_name=result["zipName"],
            conditional=False,
        )

    @app.post("/api/open-folder/<job_id>")
    def api_open_folder(job_id: str):
        job = _get_job(job_id)
        result = job.get("result")
        if job.get("status") != "done" or not result:
            raise ApiError("La exportación aún no está lista.", 409, "not_ready")
        folder = Path(result["folder"])
        if not folder.exists():
            raise ApiError("La carpeta de exportación ya no existe.", 404, "not_found")
        try:
            if os.name == "nt":
                os.startfile(str(folder))  # type: ignore[attr-defined]
            elif shutil.which("open"):
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:  # pragma: no cover - depende del SO
            raise ApiError(f"No se pudo abrir la carpeta: {exc}", 500, "open_failed") from exc
        return jsonify({"ok": True, "folderName": result["folderName"]})

    return app
