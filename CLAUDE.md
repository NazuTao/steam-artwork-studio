# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Local Flask + Pillow + FFmpeg editor that produces Steam profile artwork (Artwork, Workshop strips, 16:9 screenshot). Frontend is vanilla HTML/CSS/JS with no build step or linter. UI text, comments and docs are in Spanish. `AGENTS.md` holds the full user-facing documentation (templates, limits, API routes); keep it in step with behavior changes.

## Commands

```bash
python -m pip install -r requirements.txt
python app.py                  # opens the browser; --port N, --no-browser, --host
python -m unittest discover -s tests -v
python -m unittest tests.test_api -k test_config_and_health   # single test
python scripts/build_demo.py   # regenerate assets/ demos
```

FFmpeg and FFprobe must be on `PATH` for video and animated GIF. The full test suite takes about 2.5 minutes.

## Surrounding folders

- This folder (`version_optimizada`) is the active version. The parent folder is the older, unoptimized copy.
- `..\..\steam-artwork-studio` (in Downloads) is a clean snapshot prepared for GitHub, with `AGENTS.md` turned into `README.md`. It does not update by itself.
- `atelier-uploader/` is a third-party browser extension, unlicensed: reference only, never include it in published copies.

## Architecture

**The spec is the contract.** `SAS.buildSpec()` (`static/js/core.js`) builds the JSON sent to `/api/estimate` and `/api/export`. `resolve_context()` (`steam_studio/render.py`) validates it into a `ctx` that every render path consumes, and decides static PNG vs animated GIF. A new editing option has to go through both, and through `SAS.specKey()` consumers that decide whether an estimate or export result is still current.

**Framing is implemented twice and must match:** `compute_view()` in `render.py` and `SAS.computeView()` in `core.js`. The render covers the canvas, except in the `workshop` family, where it moves freely (`free` flag) and the view reports `gap`. Gaps show the background, or `MATTE_RGBA` without one.

**Three pixel paths** apply that view, so a framing change needs all of them:
- `_resize_from_view` for images and GIF frames (Pillow)
- `_video_crop_filter` for video (FFmpeg filter string, also used for stills)
- the CSS-positioned source box in `static/js/worlds.js` for the live preview

The canvas is composed once (background → render → border) and then cut into the template's slots.

**Config flows one way.** Templates, slot rectangles and limits live in `steam_studio/config.py`; the frontend receives them through `/api/config`. Don't hardcode sizes in JS.

**Frontend** is four scripts sharing `window.SAS`, loaded in this order: `core.js` (state, spec, framing, API), `worlds.js` (stage and profile/showcase previews), `studio.js` (controls; `commit()` is the refresh point after a state change), `app.js` (estimate, export, boot).

**Preview performance:** opaque animated GIF/WebP uploads get a `proxy.mp4` that the browser plays instead of requesting frames; export always uses the original. `<video>` elements are reused across preview rebuilds (`adoptVideos`), and queued stale estimates are dropped with HTTP 409.

**`data/` is temporary.** `app.py` purges uploads, borders, cache and exports on start and on exit (`purge_temp()`), guarded by `data/.lock` so a second instance purges nothing. Final files reach the user through the browser download. Tests and manual runs should set `SAS_DATA_DIR` to a temp folder, because starting the app wipes the real one.

The preview watermark exists only in the frontend and must never appear in exported files. Budgeted outputs are capped at `MAX_ARTWORK_BYTES` (5,000,000).
