"""Pruebas de integracion del backend de Steam Artwork Studio.

Ejecutar:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

# Debe fijarse ANTES de importar steam_studio.
_TMP_ROOT = tempfile.mkdtemp(prefix="sas_tests_")
os.environ["SAS_DATA_DIR"] = _TMP_ROOT

from PIL import Image, ImageDraw  # noqa: E402

from steam_studio import config, create_app, render  # noqa: E402
from steam_studio.config import MAX_ARTWORK_BYTES  # noqa: E402

FFMPEG = shutil.which("ffmpeg")


def png_bytes(size=(640, 480), color=(30, 120, 220), mode="RGB", alpha_circle=False) -> bytes:
    im = Image.new("RGBA", size, (*color, 255)) if alpha_circle else Image.new(mode, size, color)
    if alpha_circle:
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((size[0] * 0.15, size[1] * 0.08, size[0] * 0.85, size[1] * 0.92), fill=(255, 90, 160, 255))
        d.rectangle((size[0] * 0.3, size[1] * 0.3, size[0] * 0.7, size[1] * 0.7), fill=(80, 220, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def gif_bytes(frames_count=24, size=(360, 280), duration=100) -> bytes:
    frames = []
    w, h = size
    for i in range(frames_count):
        im = Image.new("RGB", size)
        px = im.load()
        # fondo degradado + barra que se mueve (fácil de comprimir pero animado)
        for y in range(0, h, 2):
            c = (10 + int(60 * y / h), 20, 90 + int(80 * y / h))
            for x in range(0, w, 2):
                px[x, y] = c
                if x + 1 < w:
                    px[x + 1, y] = c
                if y + 1 < h:
                    px[x, y + 1] = c
                    if x + 1 < w:
                        px[x + 1, y + 1] = c
        d = ImageDraw.Draw(im)
        bar_w = max(8, int(w * 0.24))
        bx = int((w - bar_w) * i / max(1, frames_count - 1))
        top, bottom = int(h * 0.15), int(h * 0.85)
        d.rectangle((bx, top, bx + bar_w, bottom), fill=(255, 100 + (i * 5) % 120, 40))
        d.ellipse((bx + bar_w * 0.15, top + h * 0.06, bx + bar_w * 0.85, top + h * 0.06 + bar_w * 0.7), fill=(255, 255, 255))
        frames.append(im)
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=duration, loop=0, optimize=False)
    return buf.getvalue()


def make_video(path: Path, seconds: float = 2.0, size: str = "360x280", source: str = "testsrc2", extra: str = "") -> None:
    assert FFMPEG, "FFmpeg es necesario para esta prueba"
    vf = f"{source}=size={size}:rate=24:duration={seconds}"
    if extra:
        vf += "," + extra
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def webp_bytes(frames_count: int = 1, size=(320, 480), solid=None) -> bytes:
    """WebP estático (frames_count=1) o animado (varios frames)."""
    w, h = size
    total = max(1, int(frames_count))
    frames = []
    for i in range(total):
        if solid is not None:
            frames.append(Image.new("RGB", size, tuple(solid)))
            continue
        im = Image.new("RGB", size, (18, 26, 52))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, w - 1, h - 1), outline=(250, 250, 250), width=4)
        y = int((h - 90) * i / max(1, total - 1)) if total > 1 else 20
        d.rectangle((24, y, w - 24, y + 70), fill=(255, 90 + (i * 11) % 150, 40))
        frames.append(im)
    buf = io.BytesIO()
    if total > 1:
        frames[0].save(buf, "WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0, quality=72)
    else:
        frames[0].save(buf, "WEBP", quality=85)
    return buf.getvalue()


def make_color_video(path: Path, seconds: float = 2.0) -> None:
    """Video cuyo tono cambia con el tiempo (rojo en t=0, verde en t≈1)."""
    assert FFMPEG, "FFmpeg es necesario para esta prueba"
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=red:size=320x180:rate=24:duration={seconds}",
        "-vf", "hue=h=t*120",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


class StudioApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sas_media_"))
        cls.app = create_app()
        cls.app.testing = True
        cls.client = cls.app.test_client()
        cls.demo = cls.client.post("/api/demo/static").get_json()["media"]
        cls.video_path = cls.tmp / "clip.mp4"
        if FFMPEG:
            make_video(cls.video_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        shutil.rmtree(_TMP_ROOT, ignore_errors=True)

    # ------------------------------------------------------------------ helpers
    def upload(self, filename: str, data: bytes, role: str = "main"):
        return self.client.post(
            f"/api/upload/{role}",
            data={"file": (io.BytesIO(data), filename)},
            content_type="multipart/form-data",
        )

    def upload_video(self):
        data = self.video_path.read_bytes()
        return self.upload("clip.mp4", data, "main")

    def estimate(self, spec: dict):
        resp = self.client.post("/api/estimate", json=spec)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        return resp.get_json()

    def export_and_wait(self, spec: dict, timeout: float = 180.0) -> dict:
        resp = self.client.post("/api/export", json=spec)
        self.assertEqual(resp.status_code, 202, resp.get_data(as_text=True))
        job_id = resp.get_json()["jobId"]
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            last = self.client.get(f"/api/export/{job_id}").get_json()
            if last["status"] in {"done", "error"}:
                break
            time.sleep(0.15)
        self.assertIsNotNone(last)
        self.assertEqual(last["status"], "done", f"export fallo: {last}")
        return last

    def base_spec(self, **overrides) -> dict:
        spec = {
            "template": "split",
            "sourceId": self.demo["id"],
            "sourceMode": "static",
            "frameIndex": 0,
            "zoom": 1.0,
            "offsetX": 0,
            "offsetY": 0,
            "captureTime": 0,
            "backgroundId": None,
            "backgroundFit": "cover",
            "border": {"type": "none"},
        }
        spec.update(overrides)
        return spec

    def download_output(self, job_id: str, filename: str) -> bytes:
        resp = self.client.get(f"/api/download/{job_id}/{filename}")
        self.assertEqual(resp.status_code, 200)
        return resp.data

    # ------------------------------------------------------------------ tests
    def test_config_and_health(self):
        cfg = self.client.get("/api/config").get_json()
        templates = {t["key"]: t for t in cfg["templates"]}
        self.assertEqual(templates["middle"]["width"], 506)
        self.assertEqual(templates["middle"]["height"], 800)
        self.assertEqual(templates["right"]["width"], 100)
        self.assertEqual(templates["right"]["height"], 800)
        self.assertEqual(templates["featured"]["width"], 630)
        self.assertEqual(templates["workshop192"]["width"], 960)
        self.assertEqual(templates["workshop150"]["width"], 750)
        self.assertEqual(len(templates["workshop192"]["slots"]), 5)
        self.assertEqual(templates["screenshot"]["width"], 1920)
        self.assertEqual(templates["screenshot"]["height"], 1080)
        self.assertEqual(cfg["maxArtworkBytes"], 5_000_000)
        self.assertEqual(cfg["gifFpsOptions"], [10, 15, 20])
        self.assertEqual(cfg["gifPriorities"], ["quality", "balanced", "fps"])
        self.assertEqual(cfg["maxGifFps"], 20)
        self.assertEqual(cfg["baseAnimFps"], 10)
        for ext in ("webp", "mp4", "webm", "gif", "png", "jpg"):
            self.assertIn(ext, cfg["backgroundExtensions"])
        health = self.client.get("/api/health").get_json()
        self.assertTrue(health["ok"])

    def test_demo_static_and_split_export(self):
        self.assertEqual(self.demo["kind"], "image")
        spec = self.base_spec(zoom=1.25, offsetX=18, offsetY=-12)
        est = self.estimate(spec)
        self.assertEqual(est["outputMode"], "static")
        self.assertEqual([o["filename"] for o in est["outputs"]], ["Artwork_Middle.png", "Artwork_Right.png"])
        self.assertEqual([(o["width"], o["height"]) for o in est["outputs"]], [(506, 800), (100, 800)])
        for out in est["outputs"]:
            self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
            self.assertFalse(out["approximate"])

        result = self.export_and_wait(spec)
        outputs = result["result"]["outputs"]
        self.assertEqual({o["filename"] for o in outputs}, {"Artwork_Middle.png", "Artwork_Right.png"})
        for out in outputs:
            data = self.download_output(result["id"], out["filename"])
            self.assertEqual(len(data), out["bytes"])
            self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.size, (out["width"], out["height"]))
                self.assertEqual(im.format, "PNG")
        # ZIP con nombres exactos
        zip_resp = self.client.get(result["result"]["zipUrl"])
        self.assertEqual(zip_resp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_resp.data)) as zf:
            self.assertEqual(set(zf.namelist()), {"Artwork_Middle.png", "Artwork_Right.png"})
        # Abrir carpeta no debe romper en entornos sin escritorio (solo comprobamos que existe el job).
        self.assertTrue(result["result"]["folderName"].startswith("split_"))

    def test_artwork_background_uses_steam_crop(self):
        """El fondo de las plantillas de artwork se recorta como en Steam (sapic).

        Con un fondo 1920x1080 el Middle toma x=495..1001 y el Right
        x=1010..1110 desde y=256, sin escalar: los 9 px intermedios que Steam
        no muestra quedan fuera de los dos archivos.
        """
        bands = [
            (495, 621, (200, 40, 40)),
            (621, 747, (40, 200, 40)),
            (747, 873, (40, 40, 200)),
            (873, 999, (220, 210, 40)),
            (999, 1125, (230, 60, 200)),
        ]
        bg = Image.new("RGB", (1920, 1080), (0, 0, 0))
        draw = ImageDraw.Draw(bg)
        for x0, x1, color in bands:
            draw.rectangle((x0, 256, x1 - 1, 1079), fill=color)
        draw.rectangle((1001, 256, 1009, 1079), fill=(255, 255, 255))  # hueco
        buf = io.BytesIO()
        bg.save(buf, "PNG")
        resp = self.upload("bg_geo.png", buf.getvalue(), "background")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        bg_id = resp.get_json()["media"]["id"]

        clear = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        buf = io.BytesIO()
        clear.save(buf, "PNG")
        resp = self.upload("clear.png", buf.getvalue(), "main")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        clear_id = resp.get_json()["media"]["id"]

        spec = self.base_spec(template="split", sourceId=clear_id, backgroundId=bg_id)
        result = self.export_and_wait(spec)

        def sample(data: bytes, points):
            with Image.open(io.BytesIO(data)) as im:
                rgb = im.convert("RGB")
                return [rgb.crop((x - 2, y - 2, x + 3, y + 3)).resize((1, 1)).getpixel((0, 0)) for x, y in points]

        middle = sample(self.download_output(result["id"], "Artwork_Middle.png"), [(60, 400), (180, 400), (300, 400), (420, 400), (498, 400)])
        # x=498 del Middle es x=993 del fondo: sigue en la banda amarilla.
        for got, (_x0, _x1, expected) in zip(middle, bands[:4] + [bands[3]]):
            for channel, value in zip(got, expected):
                self.assertAlmostEqual(channel, value, delta=24, msg=f"Middle {got} != {expected}")

        # El Right cae en la ultima banda (zona x=999..1125 del fondo).
        right = sample(self.download_output(result["id"], "Artwork_Right.png"), [(50, 400)])[0]
        for channel, value in zip(right, bands[-1][2]):
            self.assertAlmostEqual(channel, value, delta=24, msg=f"Right {right}")

    def test_video_background_is_shown_1920_wide(self):
        """Steam pinta los videos de fondo a 1920 px: en 4K el recorte es x2."""
        template = config.TEMPLATES["middle"]
        for bg in (
            {"kind": "video", "width": 3840, "height": 2160},
            {"kind": "gif", "animated": True, "width": 3840, "height": 2160},
        ):
            self.assertEqual(render.bg_crop_rect(bg, template), (990, 512, 1012, 1600))
        small = {"kind": "gif", "animated": True, "width": 960, "height": 540}
        self.assertEqual(render.bg_crop_rect(small, template), (248, 128, 253, 400))
        vf = render._bg_fit_filter(506, 800, "cover", (990, 512, 1012, 1600))
        self.assertTrue(vf.endswith("scale=506:800:flags=lanczos"), vf)

    def test_artwork_background_crop_is_not_scaled(self):
        """Steam centra el fondo sin escalarlo, tambien si no mide 1920."""
        template = config.TEMPLATES["middle"]
        self.assertEqual(render.bg_crop_rect({"width": 1920, "height": 1200}, template), (495, 256, 506, 800))
        self.assertEqual(render.bg_crop_rect({"width": 2560, "height": 1440}, template), (815, 256, 506, 800))
        self.assertIsNone(render.bg_crop_rect({"width": 512, "height": 512}, template))

    def test_all_static_templates_shapes(self):
        cases = {
            "middle": ([("Artwork_Middle.png", 506, 800)]),
            "right": ([("Artwork_Right.png", 100, 800)]),
            "featured": ([("Featured_Artwork.png", 630, 800)]),
            "workshop192": ([(f"Workshop_{i}.png", 192, 800) for i in range(1, 6)]),
            "workshop150": ([(f"Workshop_{i}.png", 150, 800) for i in range(1, 6)]),
            "screenshot": ([("Screenshot.png", 1920, 1080)]),
        }
        for template, expected in cases.items():
            with self.subTest(template=template):
                est = self.estimate(self.base_spec(template=template))
                got = [(o["filename"], o["width"], o["height"]) for o in est["outputs"]]
                self.assertEqual(got, expected)
                if template in {"workshop192", "workshop150"}:
                    self.assertEqual(len({o["bytes"] for o in est["outputs"]}) >= 1, True)
        # Export real de las 5 tiras de Workshop 150 y de la captura.
        res = self.export_and_wait(self.base_spec(template="workshop150", border={"type": "none"}))
        self.assertEqual({o["filename"] for o in res["result"]["outputs"]}, {f"Workshop_{i}.png" for i in range(1, 6)})
        for out in res["result"]["outputs"]:
            data = self.download_output(res["id"], out["filename"])
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.size, (150, 800))
                self.assertEqual(im.format, "PNG")
        res2 = self.export_and_wait(self.base_spec(template="screenshot"))
        out = res2["result"]["outputs"][0]
        self.assertEqual(out["filename"], "Screenshot.png")
        self.assertEqual(out["width"], 1920)
        self.assertEqual(out["height"], 1080)
        with Image.open(io.BytesIO(self.download_output(res2["id"], "Screenshot.png"))) as im:
            self.assertEqual(im.size, (1920, 1080))

    def test_gif_static_and_animated_modes(self):
        resp = self.upload("loop.gif", gif_bytes(24), "main")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        gif = resp.get_json()["media"]
        self.assertEqual(gif["kind"], "gif")
        self.assertTrue(gif["animated"])
        self.assertEqual(gif["frameCount"], 24)
        self.assertAlmostEqual(gif["duration"], 2.4, places=2)
        # Frame still disponible
        still = self.client.get(f"/api/media/{gif['id']}/still?frame=5")
        self.assertEqual(still.status_code, 200)
        self.assertEqual(still.mimetype, "image/png")
        with Image.open(io.BytesIO(still.data)) as im:
            self.assertEqual(im.size, (360, 280))

        # a) modo PNG estático con borde simple
        spec_static = self.base_spec(
            template="split",
            sourceId=gif["id"],
            sourceMode="static",
            frameIndex=5,
            border={"type": "simple", "thickness": 16, "color": "#66c0f4", "radius": 22, "opacity": 90},
        )
        est = self.estimate(spec_static)
        self.assertEqual(est["outputMode"], "static")
        self.assertEqual([o["format"] for o in est["outputs"]], ["PNG", "PNG"])
        res = self.export_and_wait(spec_static)
        for out in res["result"]["outputs"]:
            self.assertTrue(out["filename"].endswith(".png"))
            with Image.open(io.BytesIO(self.download_output(res["id"], out["filename"]))) as im:
                self.assertEqual(im.format, "PNG")
                self.assertEqual(im.size, (out["width"], out["height"]))

        # b) GIF animado
        spec_anim = self.base_spec(template="split", sourceId=gif["id"], sourceMode="animated")
        est = self.estimate(spec_anim)
        self.assertEqual(est["outputMode"], "animated")
        self.assertEqual([o["filename"] for o in est["outputs"]], ["Artwork_Middle.gif", "Artwork_Right.gif"])
        self.assertTrue(any(o["approximate"] for o in est["outputs"]))
        res = self.export_and_wait(spec_anim)
        outputs = res["result"]["outputs"]
        self.assertEqual({o["filename"] for o in outputs}, {"Artwork_Middle.gif", "Artwork_Right.gif"})
        for out in outputs:
            data = self.download_output(res["id"], out["filename"])
            self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
            self.assertEqual(len(data), out["bytes"])
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.format, "GIF")
                self.assertEqual(im.size, (out["width"], out["height"]))
                self.assertGreater(im.n_frames, 1)
                self.assertEqual(im.info.get("loop"), 0)
        # Misma compresión/parámetros en ambos slots (sincronizados)
        p0, p1 = outputs[0]["params"], outputs[1]["params"]
        self.assertEqual((p0["fps"], p0["colors"], p0["frames"]), (p1["fps"], p1["colors"], p1["frames"]))
        self.assertLessEqual(max(o["bytes"] for o in outputs), MAX_ARTWORK_BYTES)

        # La estimación debe parecerse razonablemente al peso real (no exigimos exactitud)
        for est_o, real_o in zip(est["outputs"], outputs):
            ratio = real_o["bytes"] / max(1, est_o["bytes"])
            self.assertGreater(ratio, 0.3)
            self.assertLess(ratio, 3.0)

    def test_video_exports_gif_and_screenshot(self):
        if not FFMPEG:
            self.skipTest("FFmpeg no disponible")
        resp = self.upload_video()
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        video = resp.get_json()["media"]
        self.assertEqual(video["kind"], "video")
        self.assertEqual((video["width"], video["height"]), (360, 280))
        self.assertGreater(video["duration"], 1.5)
        # preview range request
        prev = self.client.get(video["previewUrl"], headers={"Range": "bytes=0-1023"})
        self.assertIn(prev.status_code, (200, 206))
        self.assertEqual(prev.mimetype, "video/mp4")

        # Artwork => GIF animado
        spec = self.base_spec(template="middle", sourceId=video["id"], zoom=1.4, offsetX=25, offsetY=-10)
        est = self.estimate(spec)
        self.assertEqual(est["outputMode"], "animated")
        self.assertEqual(est["outputs"][0]["filename"], "Artwork_Middle.gif")
        res = self.export_and_wait(spec)
        out = res["result"]["outputs"][0]
        self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
        data = self.download_output(res["id"], "Artwork_Middle.gif")
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.format, "GIF")
            self.assertEqual(im.size, (506, 800))
            self.assertGreater(im.n_frames, 1)
            first = im.convert("RGB").copy()
        self.assertGreater(len(set(first.resize((16, 16)).getdata())), 4)

        # Captura => PNG 1920x1080 con frame en captureTime
        spec_shot = self.base_spec(template="screenshot", sourceId=video["id"], captureTime=1.0)
        est = self.estimate(spec_shot)
        self.assertEqual(est["outputMode"], "static")
        self.assertEqual(est["outputs"][0]["format"], "PNG")
        res2 = self.export_and_wait(spec_shot)
        data2 = self.download_output(res2["id"], "Screenshot.png")
        with Image.open(io.BytesIO(data2)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size, (1920, 1080))

    def test_background_alpha_border_png_and_zip(self):
        # Render PNG transparente
        resp = self.upload("render_alpha.png", png_bytes((800, 800), alpha_circle=True), "main")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        alpha_media = resp.get_json()["media"]
        self.assertTrue(alpha_media["hasAlpha"])

        # Fondo PNG opaco
        resp = self.upload("bg.png", png_bytes((500, 500), color=(240, 200, 40)), "background")
        self.assertEqual(resp.status_code, 201)
        bg = resp.get_json()["media"]

        # Sin fondo: el PNG debe conservar transparencia
        spec = self.base_spec(template="middle", sourceId=alpha_media["id"])
        res_no_bg = self.export_and_wait(spec)
        data_no_bg = self.download_output(res_no_bg["id"], "Artwork_Middle.png")
        with Image.open(io.BytesIO(data_no_bg)) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.getpixel((2, 2))[3], 0)  # esquina transparente

        # Con fondo: la esquina debe ser del color del fondo (amarillo)
        spec_bg = self.base_spec(template="middle", sourceId=alpha_media["id"], backgroundId=bg["id"], backgroundFit="cover")
        res_bg = self.export_and_wait(spec_bg)
        data_bg = self.download_output(res_bg["id"], "Artwork_Middle.png")
        with Image.open(io.BytesIO(data_bg)) as im:
            r, g, b, a = im.convert("RGBA").getpixel((2, 2))
            self.assertEqual(a, 255)
            self.assertGreater(r, 200)
            self.assertGreater(g, 150)

        # Borde PNG personalizado (marco rojo semitransparente opaco en bordes)
        border_img = Image.new("RGBA", (606, 800), (0, 0, 0, 0))
        d = ImageDraw.Draw(border_img)
        d.rectangle((0, 0, 605, 799), outline=(255, 0, 0, 255), width=24)
        buf = io.BytesIO()
        border_img.save(buf, "PNG")
        resp = self.upload("frame.png", buf.getvalue(), "border")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        border = resp.get_json()["border"]
        self.assertEqual(len(border["pages"]), 1)
        spec_border = self.base_spec(
            template="middle",
            sourceId=alpha_media["id"],
            border={"type": "custom", "customId": border["id"], "pageIndex": 0, "fit": "stretch", "customOpacity": 100},
        )
        res_border = self.export_and_wait(spec_border)
        with Image.open(io.BytesIO(self.download_output(res_border["id"], "Artwork_Middle.png"))) as im:
            r, g, b, a = im.convert("RGBA").getpixel((4, 4))
            self.assertGreater(r, 200)
            self.assertLess(g, 40)
            self.assertEqual(a, 255)

        # Paquete ZIP: 3 PNGs numerados sin orden + un txt y un png invalido
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as zf:
            for idx, color in ((10, (0, 255, 0, 255)), (2, (0, 0, 255, 255)), (1, (255, 0, 255, 255))):
                frame = Image.new("RGBA", (960, 800), (0, 0, 0, 0))
                ImageDraw.Draw(frame).rectangle((0, 0, idx * 60, 799), fill=color)
                b = io.BytesIO()
                frame.save(b, "PNG")
                zf.writestr(f"frames/frame_{idx}.png", b.getvalue())
            zf.writestr("leeme.txt", "no es png")
            zf.writestr("../evil.png", png_bytes((10, 10), (255, 0, 0)))
        resp = self.upload("pack.zip", zbuf.getvalue(), "border")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        pack = resp.get_json()["border"]
        self.assertEqual(pack["extractedCount"], 4)
        self.assertEqual([p["name"] for p in pack["pages"]], ["evil.png", "frame_1.png", "frame_2.png", "frame_10.png"])
        self.assertIn("leeme.txt", pack["skipped"])
        # Nada se escribió fuera de data/borders
        self.assertFalse((Path(_TMP_ROOT) / "evil.png").exists())
        page = self.client.get(pack["pages"][2]["url"])
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.mimetype, "image/png")

    def test_heavy_video_triggers_auto_compression(self):
        if not FFMPEG:
            self.skipTest("FFmpeg no disponible")
        noisy = self.tmp / "noise.mp4"
        make_video(noisy, seconds=8.0, size="480x640", source="testsrc2", extra="noise=alls=70:allf=t+u")
        resp = self.upload("noise.mp4", noisy.read_bytes(), "main")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        media = resp.get_json()["media"]
        spec = self.base_spec(template="middle", sourceId=media["id"])
        est = self.estimate(spec)
        # Con ruido a 256 colores la estimación debe superar 5 MB
        self.assertGreater(est["outputs"][0]["bytes"], MAX_ARTWORK_BYTES)
        self.assertTrue(est["outputs"][0]["willCompress"])
        started = time.time()
        res = self.export_and_wait(spec, timeout=240)
        elapsed = time.time() - started
        out = res["result"]["outputs"][0]
        self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
        self.assertTrue(out["compressed"])
        data = self.download_output(res["id"], "Artwork_Middle.gif")
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size, (506, 800))
            self.assertGreater(im.n_frames, 1)
        self.assertLess(elapsed, 220, f"compresión demasiado lenta: {elapsed:.1f}s")
        print(f"\n[heavy] {out['bytes']/1e6:.2f} MB · {out['paramsText']} · {elapsed:.1f}s")

    def test_workshop_animated_shared_compression(self):
        # 5 tiras animadas a partir de un GIF; todas deben quedar < 5 MB y sincronizadas.
        resp = self.upload("loop.gif", gif_bytes(20, size=(480, 320)), "main")
        gif = resp.get_json()["media"]
        spec = self.base_spec(template="workshop192", sourceId=gif["id"], sourceMode="animated")
        res = self.export_and_wait(spec)
        outputs = res["result"]["outputs"]
        self.assertEqual([o["filename"] for o in outputs], [f"Workshop_{i}.gif" for i in range(1, 6)])
        params = {(o["params"]["fps"], o["params"]["colors"], o["params"]["frames"]) for o in outputs}
        self.assertEqual(len(params), 1)
        for out in outputs:
            self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
            with Image.open(io.BytesIO(self.download_output(res["id"], out["filename"]))) as im:
                self.assertEqual(im.size, (192, 800))
                self.assertGreater(im.n_frames, 1)

    def test_webp_backgrounds_static_animated_and_opacity(self):
        # WebP estático como fondo
        resp = self.upload("bg_static.webp", webp_bytes(1, (320, 480)), "background")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        bg_static = resp.get_json()["media"]
        self.assertEqual(bg_static["kind"], "image")
        self.assertEqual(bg_static["format"], "WEBP")
        self.assertEqual(bg_static["previewMime"], "image/webp")
        prev = self.client.get(bg_static["previewUrl"])
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.mimetype, "image/webp")

        # WebP animado como fondo
        resp = self.upload("bg_anim.webp", webp_bytes(12, (320, 480)), "background")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        bg_anim = resp.get_json()["media"]
        self.assertEqual(bg_anim["kind"], "gif")
        self.assertTrue(bg_anim["animated"])
        self.assertEqual(bg_anim["format"], "WEBP")
        self.assertEqual(bg_anim["frameCount"], 12)
        self.assertAlmostEqual(bg_anim["duration"], 1.2, places=2)
        self.assertEqual(bg_anim["previewMime"], "image/webp")
        still = self.client.get(f"/api/media/{bg_anim['id']}/still?frame=5")
        self.assertEqual(still.status_code, 200)
        self.assertEqual(still.mimetype, "image/png")
        with Image.open(io.BytesIO(still.data)) as im:
            self.assertEqual(im.size, (320, 480))

        # Render estático + fondo WebP animado ⇒ GIF animado
        spec = self.base_spec(template="split", backgroundId=bg_anim["id"])
        est = self.estimate(spec)
        self.assertEqual(est["outputMode"], "animated")
        self.assertTrue(est["animated"])
        self.assertTrue(est["bgAnimated"])
        self.assertEqual([o["filename"] for o in est["outputs"]], ["Artwork_Middle.gif", "Artwork_Right.gif"])
        self.assertEqual((est["baseFps"], est["targetFps"], est["gifPriority"]), (10, 10, "balanced"))
        self.assertEqual(est["baseFrames"], 12)
        self.assertAlmostEqual(est["loopDuration"], 1.2, places=2)

        # Objetivo 15 fps + prioridad Calidad
        est_q = self.estimate({**spec, "targetFps": 15, "gifPriority": "quality"})
        self.assertEqual((est_q["baseFps"], est_q["targetFps"], est_q["gifPriority"]), (15, 15, "quality"))
        self.assertEqual(est_q["baseFrames"], 18)

        # Prioridad inválida y fps fuera de opciones ⇒ equilibrado y opción más cercana
        est_bad = self.estimate({**spec, "targetFps": 17, "gifPriority": "ultra"})
        self.assertEqual(est_bad["gifPriority"], "balanced")
        self.assertEqual(est_bad["targetFps"], 15)
        self.assertEqual(est_bad["baseFps"], 15)

        # Export real: fondo WebP animado + prioridad Más FPS + 15 fps objetivo
        spec_exp = {**spec, "targetFps": 15, "gifPriority": "fps"}
        res = self.export_and_wait(spec_exp)
        outputs = res["result"]["outputs"]
        self.assertEqual({o["filename"] for o in outputs}, {"Artwork_Middle.gif", "Artwork_Right.gif"})
        for out in outputs:
            self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
            self.assertEqual(out["params"]["priority"], "fps")
            self.assertEqual(out["params"]["targetFps"], 15)
            self.assertLessEqual(out["params"]["fps"], 15)
            self.assertIn("Más FPS", out["paramsText"])
            data = self.download_output(res["id"], out["filename"])
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.format, "GIF")
                self.assertGreater(im.n_frames, 2)
                self.assertEqual((out["width"], out["height"]), im.size)

        # Fondo estático WebP ⇒ PNG (no anima la salida)
        est_static = self.estimate(self.base_spec(template="middle", backgroundId=bg_static["id"]))
        self.assertEqual(est_static["outputMode"], "static")
        self.assertEqual(est_static["outputs"][0]["format"], "PNG")

        # Opacidad del fondo (0-100) con render transparente
        resp = self.upload("render_alpha.png", png_bytes((800, 800), alpha_circle=True), "main")
        alpha_media = resp.get_json()["media"]
        resp = self.upload("bg_yellow.webp", webp_bytes(1, (400, 400), solid=(240, 200, 40)), "background")
        self.assertEqual(resp.status_code, 201)
        bg_yellow = resp.get_json()["media"]

        def corner(opacity: int):
            sp = self.base_spec(
                template="screenshot", sourceId=alpha_media["id"], backgroundId=bg_yellow["id"],
                backgroundFit="cover", backgroundOpacity=opacity,
            )
            r = self.export_and_wait(sp)
            self.assertEqual(r["result"]["outputMode"], "static")
            data = self.download_output(r["id"], "Screenshot.png")
            with Image.open(io.BytesIO(data)) as im:
                return im.convert("RGBA").getpixel((3, 3))

        full = corner(100)
        half = corner(40)
        self.assertEqual(full[3], 255)
        self.assertGreater(full[0], 200)
        self.assertGreater(full[1], 160)
        self.assertEqual(half[3], 255)
        self.assertLess(half[0], full[0] - 60)
        self.assertGreater(half[0], 60)

    def test_video_background_render_modes_and_capture_frame(self):
        if not FFMPEG:
            self.skipTest("FFmpeg no disponible")
        color_path = self.tmp / "colors.mp4"
        make_color_video(color_path, seconds=2.0)

        # Fondo de vídeo
        resp = self.upload("bg_colors.mp4", color_path.read_bytes(), "background")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        bg = resp.get_json()["media"]
        self.assertEqual(bg["kind"], "video")
        self.assertEqual(bg["previewMime"], "video/mp4")
        self.assertAlmostEqual(bg["duration"], 2.0, places=1)
        prev = self.client.get(bg["previewUrl"], headers={"Range": "bytes=0-2047"})
        self.assertIn(prev.status_code, (200, 206))
        self.assertEqual(prev.mimetype, "video/mp4")

        # a) Render estático + fondo vídeo ⇒ GIF animado en Artwork
        spec = self.base_spec(template="middle", backgroundId=bg["id"], backgroundOpacity=70)
        est = self.estimate(spec)
        self.assertEqual(est["outputMode"], "animated")
        self.assertTrue(est["bgAnimated"])
        self.assertEqual(est["outputs"][0]["filename"], "Artwork_Middle.gif")
        self.assertAlmostEqual(est["loopDuration"], 2.0, places=1)
        res = self.export_and_wait(spec)
        out = res["result"]["outputs"][0]
        self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
        self.assertEqual(out["format"], "GIF")
        data = self.download_output(res["id"], "Artwork_Middle.gif")
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.format, "GIF")
            self.assertEqual(im.size, (506, 800))
            self.assertGreater(im.n_frames, 3)
            # El render de demo es opaco y tapa el fondo: solo comprobamos que hay animación.
            self.assertEqual(im.info.get("loop"), 0)

        # b) Captura 16:9 con render transparente + fondo vídeo: el instante elegido se usa de verdad
        resp = self.upload("render_alpha2.png", png_bytes((800, 800), alpha_circle=True), "main")
        alpha_media = resp.get_json()["media"]

        def shot(seconds: float):
            sp = self.base_spec(
                template="screenshot", sourceId=alpha_media["id"], backgroundId=bg["id"],
                backgroundFit="cover", captureTime=seconds,
            )
            est2 = self.estimate(sp)
            self.assertEqual(est2["outputMode"], "static")
            self.assertEqual(est2["outputs"][0]["format"], "PNG")
            r = self.export_and_wait(sp)
            data = self.download_output(r["id"], "Screenshot.png")
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual((im.format, im.size), ("PNG", (1920, 1080)))
                px = im.convert("RGB")
                # media de una pequeña zona de la esquina (fondo visible: el render tiene alpha)
                box = px.crop((4, 4, 44, 44))
                pixels = list(box.getdata())
                n = len(pixels)
                return tuple(sum(p[k] for p in pixels) / n for k in range(3))

        c0 = shot(0.0)
        c1 = shot(1.0)
        self.assertGreater(c0[0], c0[1] + 25, f"t=0 debería ser rojizo: {c0}")
        self.assertGreater(c1[1], c1[0] + 25, f"t=1 debería ser verdoso: {c1}")

        # c) Captura 16:9 con render transparente + fondo WebP animado: frameIndex elige el frame del fondo
        resp = self.upload("bg_anim2.webp", webp_bytes(12, (640, 360)), "background")
        self.assertEqual(resp.status_code, 201)
        bg_anim = resp.get_json()["media"]

        def shot_frame(index: int):
            sp = self.base_spec(
                template="screenshot", sourceId=alpha_media["id"], backgroundId=bg_anim["id"],
                backgroundFit="cover", frameIndex=index,
            )
            est3 = self.estimate(sp)
            self.assertEqual(est3["outputMode"], "static")
            r = self.export_and_wait(sp)
            data = self.download_output(r["id"], "Screenshot.png")
            with Image.open(io.BytesIO(data)) as im:
                return im.convert("RGB").crop((0, 0, 1920, 1080)).resize((32, 18)).tobytes()

        f0 = shot_frame(0)
        f7 = shot_frame(7)
        self.assertNotEqual(f0, f7, "el frame del fondo elegido debe cambiar la captura")

        # d) frameIndex fuera de rango se limita al nº de frames del fondo (no al del render)
        est_hi = self.estimate(self.base_spec(
            template="screenshot", sourceId=alpha_media["id"], backgroundId=bg_anim["id"], frameIndex=99,
        ))
        self.assertEqual(est_hi["outputMode"], "static")
        self.assertEqual(est_hi["outputs"][0]["filename"], "Screenshot.png")

    def test_gif_priority_and_target_fps(self):
        resp = self.upload("loop_prio.gif", gif_bytes(24), "main")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        gif = resp.get_json()["media"]

        base = self.base_spec(template="middle", sourceId=gif["id"], sourceMode="animated")
        est = self.estimate(base)
        self.assertEqual((est["baseFps"], est["targetFps"], est["gifPriority"]), (10, 10, "balanced"))
        self.assertEqual(est["baseFrames"], 24)
        self.assertEqual(est["outputs"][0]["params"]["priority"], "balanced")

        for fps, pr in ((15, "quality"), (20, "fps")):
            with self.subTest(fps=fps, priority=pr):
                e = self.estimate({**base, "targetFps": fps, "gifPriority": pr})
                self.assertEqual((e["baseFps"], e["targetFps"], e["gifPriority"]), (fps, fps, pr))
                self.assertEqual(e["baseFrames"], round(2.4 * fps))
                self.assertEqual(e["outputs"][0]["params"]["priority"], pr)
                self.assertEqual(e["outputs"][0]["params"]["targetFps"], fps)
                self.assertLessEqual(e["outputs"][0]["params"]["fps"], fps)

        # Export real a 20 fps con prioridad "Más FPS": mantiene los 20 fps si cabe (bajando colores antes)
        res = self.export_and_wait({**base, "targetFps": 20, "gifPriority": "fps"})
        out = res["result"]["outputs"][0]
        self.assertEqual(out["format"], "GIF")
        self.assertEqual(out["params"]["priority"], "fps")
        self.assertEqual(out["params"]["targetFps"], 20)
        self.assertEqual(out["params"]["fps"], 20)
        self.assertLessEqual(out["params"]["colors"], 256)
        self.assertLess(out["bytes"], MAX_ARTWORK_BYTES)
        self.assertIn("Más FPS", out["paramsText"])
        self.assertIn("20 fps", out["paramsText"])
        with Image.open(io.BytesIO(self.download_output(res["id"], "Artwork_Middle.gif"))) as im:
            self.assertEqual(im.format, "GIF")
            self.assertGreater(im.n_frames, 24)

        # Export con prioridad Calidad a 15 fps
        res_q = self.export_and_wait({**base, "targetFps": 15, "gifPriority": "quality"})
        out_q = res_q["result"]["outputs"][0]
        self.assertEqual(out_q["params"]["priority"], "quality")
        self.assertEqual(out_q["params"]["targetFps"], 15)
        self.assertLessEqual(out_q["params"]["fps"], 15)
        self.assertIn("Calidad", out_q["paramsText"])
        self.assertLess(out_q["bytes"], MAX_ARTWORK_BYTES)

    def test_errors_and_validation(self):
        # formato no soportado
        resp = self.upload("nota.txt", b"hola", "main")
        self.assertEqual(resp.status_code, 415)
        self.assertIn("error", resp.get_json())
        # plantilla inválida
        resp = self.client.post("/api/estimate", json=self.base_spec(template="nope"))
        self.assertEqual(resp.status_code, 400)
        # sin render
        resp = self.client.post("/api/estimate", json=self.base_spec(sourceId=None))
        self.assertEqual(resp.status_code, 400)
        # borde inexistente
        resp = self.client.post("/api/estimate", json=self.base_spec(border={"type": "custom", "customId": "aaaaaaaaaaaa"}))
        self.assertEqual(resp.status_code, 404)
        # job inexistente
        self.assertEqual(self.client.get("/api/export/" + "f" * 24).status_code, 404)
        self.assertEqual(self.client.get("/api/download/" + "f" * 24 + "/x.png").status_code, 404)
        # zip inválido
        resp = self.upload("malo.zip", b"no soy un zip", "border")
        self.assertEqual(resp.status_code, 422)
        # gif con extensión falsa no rompe: se detecta por contenido
        resp = self.upload("falso.png", gif_bytes(3, size=(60, 60)), "main")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.get_json()["media"]["kind"], "gif")

    def test_demo_gif_asset_opens_as_animated(self):
        resp = self.client.post("/api/demo/animated")
        self.assertEqual(resp.status_code, 201, resp.get_data(as_text=True))
        media = resp.get_json()["media"]
        self.assertEqual(media["kind"], "gif")
        self.assertGreater(media["frameCount"], 5)
        self.assertEqual(media["id"] != self.demo["id"], True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
