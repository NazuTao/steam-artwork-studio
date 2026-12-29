/* ==========================================================================
   Steam Artwork Studio · worlds.js
   "Art worlds": representacion fiel en DOM de lo que se exporta (fondo,
   render, borde, guias y marca de agua de preview). Tambien gestiona el
   lienzo principal, la vista previa de Steam y el reloj de animacion.
   ========================================================================== */
(function () {
  'use strict';

  const SAS = window.SAS;
  const { $, $$, clamp, esc, uid } = SAS;

  const resizeObserver = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const el = entry.target;
      const W = el._worldW;
      if (!W) continue;
      const cw = el.clientWidth;
      if (cw <= 0) continue;
      const ch = el.clientHeight;
      const cover = el.classList.contains('art-viewport--cover');
      const H = el._worldH || 800;
      // Los fondos a sangre (vista previa de perfil) escalan con "cover":
      // el mundo cubre todo el contenedor aunque cambie su proporcion.
      const k = cover && ch > 0 ? Math.max(cw / W, ch / H) : cw / W;
      el.style.setProperty('--k', String(k));
    }
  });

  function trackViewport(vp, W, H) {
    vp._worldW = W;
    vp._worldH = H || 800;
    resizeObserver.observe(vp);
  }

  function div(className) {
    const el = document.createElement('div');
    if (className) el.className = className;
    return el;
  }

  function gifFrameSrc(media, index) {
    const max = Math.max(0, (media.frameCount || 1) - 1);
    const idx = clamp(Math.round(index) || 0, 0, max);
    return media.stillFrameUrl.replace('{frame}', String(idx));
  }

  function videoStillSrc(media, t) {
    return media.stillTimeUrl.replace('{t}', encodeURIComponent((Number(t) || 0).toFixed(2)));
  }

  function slotLabel(slot) {
    const map = {
      Artwork_Middle: 'Middle',
      Artwork_Right: 'Right',
      Featured_Artwork: 'Featured',
      Screenshot: 'Captura',
    };
    if (map[slot.name]) return map[slot.name];
    if (/^Workshop_\d+$/.test(slot.name)) return slot.name.replace('Workshop_', 'Tira ');
    return slot.name;
  }

  /* ------------------------------------------------------- borde simple SVG */
  function lighten(hex, add) {
    const h = String(hex || '#66c0f4').replace('#', '');
    if (h.length !== 6) return '#ffffff';
    const parts = [0, 2, 4].map((i) => Math.min(255, parseInt(h.slice(i, i + 2), 16) + add));
    return '#' + parts.map((v) => v.toString(16).padStart(2, '0')).join('');
  }

  /**
   * Reproduce el borde integrado de render.py (solid / double / neon) en SVG.
   * Pillow dibuja el trazo hacia dentro del rectangulo [0, W-1] x [0, H-1];
   * aqui el centro del trazo se desplaza thickness/2 para que coincida.
   */
  function simpleBorderSVG(b, W, H) {
    const color = /^#[0-9a-fA-F]{6}$/.test(b.color) ? b.color : '#66c0f4';
    const op = clamp((Number(b.opacity) || 100) / 100, 0.05, 1);
    const t = clamp(Math.round(Number(b.thickness) || 0), 0, 80);
    if (t <= 0) return '';
    const r = clamp(Math.round(Number(b.radius) || 0), 0, Math.floor((Math.min(W, H) - 1) / 2));
    const open = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="none" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">`;

    if (b.style === 'double') {
      const ow = Math.max(1, Math.floor(t / 3));
      const gap = Math.max(4, Math.round(t * 0.95));
      const iw = Math.max(1, Math.floor(t / 4));
      const outer = `<rect x="${ow / 2}" y="${ow / 2}" width="${W - ow}" height="${H - ow}" rx="${Math.max(0, r - ow / 2)}" fill="none" stroke="${color}" stroke-opacity="${op}" stroke-width="${ow}"/>`;
      let inner = '';
      if (W - 1 - 2 * gap > 2 && H - 1 - 2 * gap > 2) {
        const x = gap + iw / 2;
        inner = `<rect x="${x}" y="${x}" width="${W - 2 * x}" height="${H - 2 * x}" rx="${Math.max(0, r - gap - iw / 2)}" fill="none" stroke="${color}" stroke-opacity="${op}" stroke-width="${iw}"/>`;
      }
      return open + outer + inner + '</svg>';
    }

    if (b.style === 'neon') {
      const coreW = Math.max(2, Math.round(t * 0.45));
      const outerW = coreW + Math.max(1, Math.floor(coreW / 2));
      const glowW = Math.max(2, t);
      const blur = Math.max(2, t * 0.85);
      const inset = Math.max(1, Math.floor(coreW / 4));
      const innerW = Math.max(1, Math.floor(coreW / 2));
      const fid = uid('neon');
      const glow = `<rect x="${glowW / 2}" y="${glowW / 2}" width="${W - glowW}" height="${H - glowW}" rx="${Math.max(0, r - glowW / 2)}" fill="none" stroke="${color}" stroke-opacity="${op * 0.95}" stroke-width="${glowW}" filter="url(#${fid})"/>`;
      const core = `<rect x="${outerW / 2}" y="${outerW / 2}" width="${W - outerW}" height="${H - outerW}" rx="${Math.max(0, r - outerW / 2)}" fill="none" stroke="${color}" stroke-opacity="${op}" stroke-width="${outerW}"/>`;
      const ix = inset + innerW / 2;
      const light = `<rect x="${ix}" y="${ix}" width="${W - 2 * ix}" height="${H - 2 * ix}" rx="${Math.max(0, r - inset - innerW / 2)}" fill="none" stroke="${lighten(color, 110)}" stroke-opacity="${op}" stroke-width="${innerW}"/>`;
      const defs = `<defs><filter id="${fid}" x="-25%" y="-25%" width="150%" height="150%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="${blur}"/></filter></defs>`;
      return open + defs + glow + core + light + '</svg>';
    }

    return open + `<rect x="${t / 2}" y="${t / 2}" width="${W - t}" height="${H - t}" rx="${Math.max(0, r - t / 2)}" fill="none" stroke="${color}" stroke-opacity="${op}" stroke-width="${t}"/>` + '</svg>';
  }

  /* -------------------------------------------------------- capas del mundo */
  function startVideo(el, loopd) {
    el.muted = true;
    el.defaultMuted = true;
    el.loop = true;
    el.autoplay = true;
    el.playsInline = true;
    el.preload = 'auto';
    el.setAttribute('muted', '');
    el.setAttribute('playsinline', '');
    el.setAttribute('autoplay', '');
    el.dataset.anim = 'video';
    el.dataset.loopd = String(loopd || 1);
    const tryPlay = () => {
      try {
        const p = el.play();
        if (p && typeof p.catch === 'function') p.catch(() => {});
      } catch (_) { /* ignore */ }
    };
    el.addEventListener('loadeddata', tryPlay, { once: true });
    el.addEventListener('canplay', tryPlay, { once: true });
    return el;
  }

  /** Cambia los <video> recién creados por los que ya estaban reproduciendo. */
  function adoptVideos(oldRoot, newRoot) {
    const pool = Array.from(oldRoot.querySelectorAll('video'));
    for (const fresh of newRoot.querySelectorAll('video')) {
      const i = pool.findIndex((v) => v.dataset.src === fresh.dataset.src && v.className === fresh.className);
      if (i < 0) continue;
      const old = pool.splice(i, 1)[0];
      old.style.cssText = fresh.style.cssText;
      old.dataset.loopd = fresh.dataset.loopd;
      fresh.removeAttribute('src');
      fresh.load();
      fresh.replaceWith(old);
      if (old.paused) old.play().catch(() => {});
    }
    for (const unused of pool) {
      unused.removeAttribute('src');
      unused.load();
    }
  }

  /** URL fija del fondo (frame o instante elegido en Captura para fondo animado). */
  function bgStillSrc(bg, tpl) {
    const st = SAS.state;
    if (tpl && tpl.staticOnly) {
      if (bg.kind === 'video' && bg.stillTimeUrl) {
        return bg.stillTimeUrl.replace('{t}', encodeURIComponent((Number(st.captureTime) || 0).toFixed(2)));
      }
      if (bg.kind === 'gif' && bg.animated && Number(bg.frameCount || 1) > 1 && bg.stillFrameUrl) {
        const f = clamp(Math.round(Number(st.frameIndex) || 0), 0, Math.max(0, Number(bg.frameCount || 1) - 1));
        return bg.stillFrameUrl.replace('{frame}', String(f));
      }
    }
    return bg.stillUrl;
  }

  /** Columna del fondo (en px reales) que cae en el borde izquierdo del recorte. */
  function bgOffsetX(bgW, crop) {
    return Math.floor(bgW / 2) + Number(crop.x) - 960;
  }

  /** Tamaño con el que Steam pinta el fondo (igual que bg_display_scale). */
  function bgDisplaySize(bg) {
    const w = Number(bg.width) || 0;
    const h = Number(bg.height) || 0;
    const wideAnim = !!bg.animated && h > 0 && Math.abs(w / h - 16 / 9) < 0.04;
    if (w > 0 && h > 0 && (bg.kind === 'video' || wideAnim)) {
      return { w: 1920, h: Math.round((h * 1920) / w) };
    }
    return { w, h };
  }

  /** Capa de fondo (imagen fija, GIF/WebP animado o vídeo). `show` solo afecta al editor. */
  function makeBgLayer(mode, show = true, tpl = null, force = false, cropBg = true) {
    const st = SAS.state;
    const bg = st.background;
    if (!show || !bg || !st.source) return null;
    // Un vídeo principal opaco tapa el fondo por completo (salvo en el fondo
    // decorativo del perfil, que se muestra igualmente tras la cabecera).
    if (!force && st.source.kind === 'video' && !st.source.hasAlpha) return null;
    const layer = div('aw-bg');
    layer.style.background = st.config.matteColor || '#0b1018';
    const opacity = clamp((Number(st.backgroundOpacity) || 0) / 100, 0, 1);
    // En salida estática (PNG o Captura 16:9) se usa un frame fijo.
    const animateBg = mode === 'animated' && SAS.bgAnimated(bg);
    let el;
    if (animateBg && (bg.kind === 'video' || bg.proxyUrl)) {
      el = document.createElement('video');
      el.className = 'aw-bg-img';
      startVideo(el, SAS.loopDuration());
      el.src = bg.proxyUrl || bg.previewUrl;
      if (bg.proxyUrl) el.dataset.loopd = String(bg.duration || 1);
      el.dataset.src = el.getAttribute('src');
    } else {
      el = document.createElement('img');
      el.className = 'aw-bg-img';
      el.alt = '';
      el.draggable = false;
      el.decoding = 'async';
      // Con transparencia no hay proxy: el navegador anima el original él solo.
      const native = animateBg && bg.hasAlpha;
      if (animateBg && !native) {
        el.dataset.anim = 'gif';
        el.dataset.duration = String(bg.duration || 1);
        el.dataset.frames = String(Math.max(1, bg.frameCount || 1));
        el.dataset.urlTemplate = bg.stillFrameUrl;
        el.dataset.wrap = '1';
      }
      const src = native ? bg.previewUrl : bgStillSrc(bg, tpl);
      el.dataset.src = src;
      el.src = src;
      el.addEventListener('error', () => { el.style.opacity = '0.2'; }, { once: true });
    }
    el.style.opacity = String(opacity);
    el.style.objectFit = st.backgroundFit === 'contain' ? 'contain' : 'cover';
    // Recorte del fondo igual que en el export: las plantillas de artwork toman
    // la zona que muestra Steam (bgCrop) en vez de cubrir el lienzo entero.
    const crop = cropBg && tpl && tpl.bgCrop;
    const bgW = Number(bg.width) || 0;
    const bgH = Number(bg.height) || 0;
    if (crop && st.backgroundFit !== 'contain' && bgW > 0 && bgH > 0 && !(bgW === bgH && bgW < 700)) {
      // Igual que Steam: centrado; vídeos a 1920 px, imágenes a tamaño real.
      const size = bgDisplaySize(bg);
      el.style.position = 'absolute';
      el.style.objectFit = 'fill';
      el.style.maxWidth = 'none';
      el.style.width = `${size.w}px`;
      el.style.height = `${size.h}px`;
      el.style.left = `${-bgOffsetX(size.w, crop)}px`;
      el.style.top = `${-crop.y}px`;
    }
    layer.appendChild(el);
    return layer;
  }

  function makeSourceMedia(tpl, mode) {
    const st = SAS.state;
    const src = st.source;
    const isVideoEl = src.kind === 'video' && !tpl.staticOnly;

    if (isVideoEl) {
      const video = document.createElement('video');
      video.className = 'aw-media';
      video.disablePictureInPicture = true;
      startVideo(video, SAS.loopDuration());
      video.src = src.previewUrl;
      video.dataset.src = src.previewUrl;
      return video;
    }

    if (src.kind === 'gif' && src.animated && src.proxyUrl && mode === 'animated'
        && !tpl.staticOnly && st.gifMode === 'animated') {
      const video = document.createElement('video');
      video.className = 'aw-media';
      video.disablePictureInPicture = true;
      startVideo(video, src.duration || 1);
      video.src = src.proxyUrl;
      video.dataset.src = src.proxyUrl;
      return video;
    }

    const img = document.createElement('img');
    img.className = 'aw-media';
    img.alt = '';
    img.draggable = false;
    img.decoding = 'async';
    if (src.kind === 'gif' && src.animated) {
      const frameCount = Math.max(1, src.frameCount || 1);
      const animateMain = !tpl.staticOnly && st.gifMode === 'animated' && frameCount > 1;
      if (animateMain) {
        img.dataset.anim = 'gif';
        img.dataset.duration = String(src.duration || 1);
        img.dataset.frames = String(frameCount);
        img.dataset.urlTemplate = src.stillFrameUrl;
        img.dataset.wrap = '1';
        img.src = gifFrameSrc(src, 0);
      } else {
        img.src = gifFrameSrc(src, st.frameIndex);
      }
    } else if (src.kind === 'video') {
      // Captura 16:9: frame fijo en captureTime.
      img.src = videoStillSrc(src, st.captureTime);
    } else {
      img.src = src.previewUrl;
    }
    img.addEventListener('error', () => { img.style.opacity = '0.25'; }, { once: true });
    return img;
  }

  function makeBorderLayer(tpl, mode) {
    const st = SAS.state;
    const b = st.border;
    if (b.type === 'simple') {
      const html = simpleBorderSVG(b, tpl.width, tpl.height);
      if (!html) return null;
      const layer = div('aw-border');
      layer.innerHTML = html;
      return layer;
    }
    if (b.type === 'custom' && st.borderCustom && st.borderCustom.pages.length) {
      const pages = st.borderCustom.pages;
      const layer = div('aw-border');
      const img = document.createElement('img');
      img.className = 'aw-border-img';
      img.alt = '';
      img.draggable = false;
      img.decoding = 'async';
      const fit = b.fit || 'contain';
      img.style.objectFit = fit === 'stretch' ? 'fill' : fit;
      img.style.opacity = String(clamp((Number(b.customOpacity) || 100) / 100, 0.1, 1));
      const base = pages[0].url.split('?')[0].replace(/\/\d+$/, '/');
      const sequence = mode === 'animated' && b.sequence && pages.length > 1;
      if (sequence) {
        img.dataset.anim = 'borderSeq';
        img.dataset.pages = String(pages.length);
        img.dataset.urlBase = base;
        img.src = base + '0';
      } else {
        const idx = clamp(Math.round(Number(b.pageIndex) || 0), 0, pages.length - 1);
        img.src = base + String(idx);
      }
      img.addEventListener('error', () => { img.style.opacity = '0'; }, { once: true });
      layer.appendChild(img);
      return layer;
    }
    return null;
  }

  function makeGuides(tpl) {
    const st = SAS.state;
    const W = tpl.width;
    const H = tpl.height;
    const layer = div('aw-guides');
    const ratio = Number(st.config.safeInsetRatio || 0.08);
    layer.style.setProperty('--safe-x', `${W * ratio}px`);
    layer.style.setProperty('--safe-y', `${H * ratio}px`);

    const safe = div('guide-safe');
    const grid = div('guide-grid');
    grid.innerHTML = '<i class="v1"></i><i class="v2"></i><i class="h1"></i><i class="h2"></i>';
    const divisions = div('guide-divisions');

    tpl.slots.forEach((slot, i) => {
      if (i > 0) {
        const line = div('guide-div');
        line.style.left = `${slot.x}px`;
        divisions.appendChild(line);
      }
      const label = div('guide-label');
      label.style.left = `${slot.x + slot.width / 2}px`;
      label.innerHTML = `<b>${esc(slotLabel(slot))}:</b> ${slot.width} × ${slot.height} px`;
      divisions.appendChild(label);
    });
    if (tpl.slots.length > 1) {
      const first = div('guide-div guide-div--outer');
      first.style.left = '1px';
      divisions.appendChild(first);
      const last = div('guide-div guide-div--outer');
      last.style.left = `${W - 1}px`;
      divisions.appendChild(last);
    }
    layer.append(safe, grid, divisions);
    return layer;
  }

  function makeWatermark(kind) {
    const st = SAS.state;
    const layer = div(`aw-wm aw-wm--${kind}`);
    if (kind === 'preview') {
      layer.innerHTML = '<span class="aw-wm-stamp">Vista previa</span>';
    }
    return layer;
  }

  /** Construye un "art world" completo. Devuelve referencias utiles. */
  function makeWorld(opts) {
    const st = SAS.state;
    const tpl = typeof opts.template === 'string' ? SAS.templateByKey(opts.template) : (opts.template || SAS.template());
    const W = tpl.width;
    const H = tpl.height;
    // Una plantilla staticOnly (Captura) siempre se representa como PNG.
    const mode = tpl.staticOnly ? 'static' : SAS.effectiveMode();

    const vp = div('art-viewport' + (opts.fluid ? ' art-viewport--fluid' : ''));
    vp.style.aspectRatio = `${W} / ${H}`;
    vp.dataset.template = tpl.key;

    const world = div('art-world' + (opts.guides ? ' has-guides' : ''));
    world.style.width = `${W}px`;
    world.style.height = `${H}px`;
    world.dataset.template = tpl.key;
    world.dataset.mode = mode;
    vp.appendChild(world);

    const built = { vp, world, sourceBox: null, mediaEl: null, borderEl: null, template: tpl, mode };

    const bgLayer = makeBgLayer(mode, opts.showBg !== false, tpl, !!opts.backgroundOnly, !opts.backgroundOnly);
    if (bgLayer) world.appendChild(bgLayer);

    // Mundo decorativo: solo la capa de fondo (sin render, borde ni guias).
    if (opts.backgroundOnly) {
      if (opts.fluid) trackViewport(vp, W, H);
      return built;
    }

    if (st.source) {
      const box = div('aw-source');
      const media = makeSourceMedia(tpl, mode);
      box.appendChild(media);
      world.appendChild(box);
      built.sourceBox = box;
      built.mediaEl = media;
      layoutSource(box, tpl);
    }

    const borderLayer = makeBorderLayer(tpl, mode);
    if (borderLayer) {
      world.appendChild(borderLayer);
      built.borderEl = borderLayer;
    }

    if (opts.guides) {
      world.appendChild(makeGuides(tpl));
      applyGuideClasses(world, opts.tiny);
    }

    if (opts.watermark) {
      world.appendChild(makeWatermark(opts.watermark));
      if (opts.watermark === 'preview') {
        const flag = document.createElement('span');
        flag.className = 'pv-flag';
        flag.textContent = 'VISTA PREVIA';
        vp.appendChild(flag);
      }
    }

    if (opts.fluid) {
      trackViewport(vp, W, H);
    } else if (opts.scale != null) {
      vp.style.aspectRatio = 'auto';
      setViewportScale(vp, W, H, opts.scale);
    }
    return built;
  }

  function setViewportScale(vp, W, H, scale) {
    vp.style.width = `${W * scale}px`;
    vp.style.height = `${H * scale}px`;
    vp.style.aspectRatio = 'auto';
    vp.style.setProperty('--k', String(scale));
  }

  function layoutSource(box, tpl) {
    const st = SAS.state;
    if (!box || !st.source) return;
    const v = SAS.computeView(st.source, tpl.width, tpl.height, st.zoom, st.offsetX, st.offsetY, st.config.maxZoom, tpl.family === 'workshop');
    box.style.left = `${v.left}px`;
    box.style.top = `${v.top}px`;
    box.style.width = `${v.rw}px`;
    box.style.height = `${v.rh}px`;
  }

  function applyGuideClasses(world, tiny) {
    const st = SAS.state;
    world.classList.toggle('show-safe', !!st.guides.safe);
    world.classList.toggle('show-grid', !!st.guides.grid);
    world.classList.toggle('show-div', !!st.guides.divisions);
    world.classList.toggle('is-tiny', !!tiny);
  }

  /* ------------------------------------------------------ reloj de animacion */
  let animRaf = null;
  let animEpoch = 0;
  const preloaded = new Set();

  function preload(url) {
    if (!url || preloaded.has(url) || preloaded.size > 900) return;
    preloaded.add(url);
    const img = new Image();
    img.decoding = 'async';
    img.src = url;
  }

  function resetAnimClock() {
    animEpoch = performance.now();
  }

  function ensureAnimLoop() {
    if (SAS.effectiveMode() !== 'animated') {
      if (animRaf != null) cancelAnimationFrame(animRaf);
      animRaf = null;
      return;
    }
    if (animRaf != null) return;
    animEpoch = performance.now();
    animRaf = requestAnimationFrame(tickAnim);
  }

  let animLastApply = 0;
  function tickAnim(now) {
    if (SAS.effectiveMode() !== 'animated') {
      animRaf = null;
      return;
    }
    // Los frames base van a 10 fps: refrescar el DOM a ~20 Hz es suficiente y
    // deja el hilo principal libre para arrastrar, hacer zoom y pintar la UI.
    if (now - animLastApply >= 45) {
      animLastApply = now;
      const D = Math.max(0.1, SAS.loopDuration());
      const local = Math.max(0, (now - animEpoch) / 1000);
      const t = local % D;
      applyAnimations(t, D, local, now);
    }
    animRaf = requestAnimationFrame(tickAnim);
  }

  function applyAnimations(t, D, local, now) {
    // 1) Frames de GIF / WebP animado (render principal y fondos animados).
    // Cada capa repite su propio ciclo dentro del loop: si dura menos que el
    // loop vuelve a empezar; si dura mas, el loop la corta al reiniciar t.
    for (const el of $$('[data-anim="gif"]')) {
      const dur = Math.max(0.05, parseFloat(el.dataset.duration) || 1);
      const frames = Math.max(1, parseInt(el.dataset.frames, 10) || 1);
      const phase = (((t % dur) + dur) % dur) / dur;
      const f = Math.min(frames - 1, Math.floor(phase * frames));
      if (el._animFrame !== f) {
        el._animFrame = f;
        el.src = el.dataset.urlTemplate.replace('{frame}', String(f));
        if (frames > 1) preload(el.dataset.urlTemplate.replace('{frame}', String((f + 1) % frames)));
      }
    }
    // 2) Videos: cortar el loop en loopDuration (si es menor que el clip)
    for (const v of $$('video[data-anim="video"]')) {
      const d = parseFloat(v.dataset.loopd) || D;
      if (v.readyState >= 2) {
        if (d > 0 && v.currentTime >= d - 0.03) {
          if (!v._resetStamp || now - v._resetStamp > 400) {
            v._resetStamp = now;
            try { v.currentTime = 0; } catch (_) { /* ignore */ }
          }
        }
        if (v.paused) {
          try {
            const p = v.play();
            if (p && typeof p.catch === 'function') p.catch(() => {});
          } catch (_) { /* ignore */ }
        }
      }
    }
    // 3) Paquetes ZIP de bordes en secuencia
    for (const el of $$('[data-anim="borderSeq"]')) {
      const pages = Math.max(1, parseInt(el.dataset.pages, 10) || 1);
      const idx = Math.min(pages - 1, Math.floor((t / D) * pages));
      if (el._animPage !== idx) {
        el._animPage = idx;
        el.src = el.dataset.urlBase + String(idx);
        if (pages > 1) preload(el.dataset.urlBase + String((idx + 1) % pages));
      }
    }
  }

  /* ----------------------------------------------------------- lienzo principal */
  let stage = null;
  let fitInfo = { scale: 0.5, availW: 600, availH: 500 };

  function measureStage() {
    const scroll = $('#stageScroll');
    const tpl = SAS.template();
    if (!scroll) return fitInfo;
    const cs = getComputedStyle(scroll);
    const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
    const availW = Math.max(40, scroll.clientWidth - padX);
    const availH = Math.max(40, scroll.clientHeight - padY);
    const scale = Math.max(0.03, Math.min(availW / tpl.width, availH / tpl.height));
    fitInfo = { scale, availW, availH };
    return fitInfo;
  }

  /* El fondo continua fuera del lienzo, alineado px a px con el recorte. */
  function syncStageContext() {
    const host = $('#stageContext');
    const box = $('#stage');
    const scroll = $('#stageScroll');
    if (!host || !box || !scroll) return;
    const st = SAS.state;
    const tpl = SAS.template();
    const bg = st.background;
    const layer = stage && stage.world.querySelector('.aw-bg');
    const src = layer && layer.querySelector('.aw-bg-img');
    const on = !!(src && bg && tpl.bgCrop && st.backgroundFit !== 'contain'
      && src.style.position === 'absolute');
    box.classList.toggle('has-context', on);
    if (!on) { host.replaceChildren(); return; }
    let el = host.firstElementChild;
    const ctxSrc = src.tagName === 'VIDEO' ? src.dataset.src : bg.previewUrl;
    if (!el || el.dataset.bg !== ctxSrc || el.tagName !== src.tagName) {
      el = src.cloneNode(false);
      el.removeAttribute('style');
      el.className = 'stage-context-img';
      el.dataset.bg = ctxSrc;
      if (el.tagName === 'VIDEO') {
        startVideo(el, src.dataset.loopd);
        el.src = ctxSrc;
      }
      host.replaceChildren(el);
    }
    if (el.tagName === 'IMG' && !el.dataset.anim && el.getAttribute('src') !== src.getAttribute('src')) {
      el.src = src.getAttribute('src');
    }
    const vp = stage.vp.getBoundingClientRect();
    const origin = box.getBoundingClientRect();
    const k = vp.width / tpl.width;
    el.style.opacity = src.style.opacity;
    const size = bgDisplaySize(bg);
    el.style.width = `${size.w * k}px`;
    el.style.height = `${size.h * k}px`;
    el.style.left = `${vp.left - origin.left - bgOffsetX(size.w, tpl.bgCrop) * k}px`;
    el.style.top = `${vp.top - origin.top - tpl.bgCrop.y * k}px`;
  }

  /** Marcos de color con la etiqueta de cada archivo que se exportará. */
  function makeSlotFrames(tpl) {
    const layer = div('slot-frames');
    const pct = (v) => `${(v / tpl.width) * 100}%`;
    let end = 0;
    tpl.slots.forEach((slot, i) => {
      if (slot.x > end) {
        const gap = div('slot-gap');
        gap.style.left = pct(end);
        gap.style.width = pct(slot.x - end);
        gap.title = 'Hueco de Steam: no se exporta';
        layer.appendChild(gap);
      }
      end = slot.x + slot.width;
      const frame = div(`slot-frame slot-frame--${i % 2 ? 'blue' : 'pink'}`);
      frame.style.left = pct(slot.x);
      frame.style.width = pct(slot.width);
      frame.innerHTML = tpl.slots.length > 2
        ? `<span>W${i + 1} · ${slot.width} px</span>`
        : `<span>${esc(slotLabel(slot))}: ${slot.width} × ${slot.height} px</span>`;
      layer.appendChild(frame);
    });
    return layer;
  }

  function renderStage() {
    const st = SAS.state;
    const host = $('#stageViewport');
    const scroll = $('#stageScroll');
    const empty = $('#emptyState');
    const flag = $('#stageFlag');
    if (!host || !scroll || !empty || !flag) return;

    if (!st.source) {
      stage = null;
      host.innerHTML = '';
      scroll.classList.add('is-empty');
      scroll.classList.remove('is-dragging');
      syncStageContext();
      empty.hidden = false;
      flag.hidden = true;
      return;
    }
    empty.hidden = true;
    flag.hidden = !st.showWatermark;
    scroll.classList.remove('is-empty');

    const tpl = SAS.template();
    // El margen para las etiquetas se aplica antes de medir el hueco.
    scroll.classList.add('has-frames');
    measureStage();
    const scale = fitInfo.scale * st.viewZoom;
    const built = makeWorld({
      template: tpl,
      fluid: false,
      scale,
      guides: true,
      watermark: st.showWatermark ? 'stage' : null,
      showBg: st.backgroundShow,
    });
    built.vp.classList.add('art-viewport--stage');
    built.vp.appendChild(makeSlotFrames(tpl));
    const previous = Array.from(host.children);
    host.appendChild(built.vp);
    for (const node of previous) {
      adoptVideos(node, built.vp);
      node.remove();
    }
    // mediaEl puede haber sido sustituido por un vídeo adoptado.
    built.mediaEl = built.world.querySelector('.aw-media');
    stage = { ...built, scale };
    syncStageGeometry();
    syncStageContext();
    resetAnimClock();
    ensureAnimLoop();
  }

  function syncStageSize() {
    if (!stage) return;
    const st = SAS.state;
    const tpl = SAS.template();
    measureStage();
    const scale = fitInfo.scale * st.viewZoom;
    stage.scale = scale;
    setViewportScale(stage.vp, tpl.width, tpl.height, scale);
    stage.world.classList.toggle('is-tiny', tpl.width * scale < 230);
    syncStageContext();
  }

  function syncStageGeometry() {
    if (!stage || !SAS.state.source) return;
    const st = SAS.state;
    const tpl = SAS.template();
    const v = SAS.computeView(st.source, tpl.width, tpl.height, st.zoom, st.offsetX, st.offsetY, st.config.maxZoom, tpl.family === 'workshop');
    // Mantener el estado sincronizado con el encuadre realmente aplicado.
    st.zoom = v.zoom;
    st.offsetX = v.ox;
    st.offsetY = v.oy;
    if (stage.sourceBox) {
      stage.sourceBox.style.left = `${v.left}px`;
      stage.sourceBox.style.top = `${v.top}px`;
      stage.sourceBox.style.width = `${v.rw}px`;
      stage.sourceBox.style.height = `${v.rh}px`;
    }
    applyGuideClasses(stage.world, tpl.width * stage.scale < 230);
    const readout = $('#panReadout');
    if (readout) readout.textContent = `X ${Math.round(v.ox)} · Y ${Math.round(v.oy)} px`;
  }

  function syncStageBorder() {
    if (!stage) return;
    const tpl = SAS.template();
    const fresh = makeBorderLayer(tpl, stage.mode);
    if (stage.borderEl) stage.borderEl.remove();
    stage.borderEl = fresh;
    if (fresh) stage.world.appendChild(fresh);
    resetAnimClock();
    ensureAnimLoop();
  }

  function syncStageSourceMedia() {
    if (!stage || !stage.mediaEl) return;
    const st = SAS.state;
    const el = stage.mediaEl;
    if (el.tagName !== 'IMG') return;
    const src = st.source;
    if (src.kind === 'gif' && src.animated) {
      // Un GIF fijado a un frame sigue fijo aunque el fondo anime la salida.
      if (!SAS.mainAnimated() || SAS.template().staticOnly) {
        el.src = gifFrameSrc(src, st.frameIndex);
      }
    } else if (src.kind === 'video') {
      el.src = videoStillSrc(src, st.captureTime);
    }
  }

  /** Muestra/oculta el fondo en el lienzo y aplica su opacidad sin rehacer todo. */
  function syncStageBackground() {
    if (!stage || !stage.world) return;
    const st = SAS.state;
    const want = st.backgroundShow && !!st.background && !!st.source
      && !(st.source.kind === 'video' && !st.source.hasAlpha);
    let layer = stage.world.querySelector('.aw-bg');
    if (!want) {
      if (layer) layer.remove();
      syncStageContext();
      return;
    }
    const tpl = SAS.template();
    const fresh = !layer;
    if (fresh) {
      layer = makeBgLayer(stage.mode, true, tpl);
      if (!layer) return;
      stage.world.insertBefore(layer, stage.world.firstChild);
      resetAnimClock();
      ensureAnimLoop();
    }
    const media = layer.querySelector('.aw-bg-img');
    if (media) media.style.opacity = String(clamp((Number(st.backgroundOpacity) || 0) / 100, 0, 1));
    // Captura 16:9 con fondo animado: reflejar el frame (GIF/WebP) o instante (vídeo) elegido.
    const bg = st.background;
    if (!fresh && !!bg && tpl && tpl.staticOnly && stage.mode !== 'animated' && media && media.tagName === 'IMG') {
      const want = bgStillSrc(bg, tpl);
      if (media.dataset.src !== want) { media.dataset.src = want; media.src = want; }
    }
    syncStageContext();
  }

  function getStageScale() {
    if (!stage || !stage.vp) return 0.5;
    const W = SAS.template().width;
    return stage.vp.getBoundingClientRect().width / W || stage.scale || 0.5;
  }

  /* -------------------------------------------------------------- Preview Maker */
  function initials(name) {
    const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return 'S';
    return (parts[0][0] + (parts[1] ? parts[1][0] : '')).toUpperCase();
  }

  // Estadisticas de ejemplo de la simulacion de perfil (como en Steam).
  const PROFILE_STATS = [
    ['play', 'Games', '192', '#66c0f4'],
    ['archive', 'Inventory', '', '#b695ff'],
    ['monitor', 'Screenshots', '108', '#5be49b'],
    ['film', 'Videos', '', '#ff8fc7'],
    ['layers', 'Workshop Items', '74', '#ffc35c'],
    ['sparkles', 'Reviews', '18', '#8fd3ff'],
    ['help', 'Guides', '8', '#a7e86b'],
    ['frame', 'Artwork', '46', '#e7a6ff'],
  ];

  function profileHeaderHTML() {
    const p = SAS.state.profile;
    const name = (p.name || '').trim() || 'Jugador de Steam';
    const level = clamp(Math.round(Number(p.level) || 1), 1, 999);
    const avatar = ['aurora', 'sunset', 'mint', 'ember'].includes(p.avatar) ? p.avatar : 'aurora';
    const pic = p.avatarImg
      ? `<img src="${esc(p.avatarImg)}" alt="" draggable="false">`
      : esc(initials(name));
    return `
      <div class="sp-head">
        <div class="sp-avatar-frame" aria-hidden="true">
          <div class="sp-avatar sp-avatar--${avatar}">${pic}</div>
        </div>
        <div class="sp-id">
          <div class="sp-name-row">
            <span class="sp-name" title="${esc(name)}">${esc(name)}</span>
            <span class="sp-level-pill">Level ${level}</span>
          </div>
          <div class="sp-tagline">«Tu perfil, en modo épico.»</div>
          <div class="sp-meta-row">
            <span class="sp-fav">+ Añadir a favoritos</span>
            <span class="sp-badges" title="Insignias" aria-label="Insignias">
              <span class="sp-medal sp-medal--gold">${SAS.icon('sparkles')}</span>
              <span class="sp-medal sp-medal--blue">${SAS.icon('shield')}</span>
              <span class="sp-medal sp-medal--pink">${SAS.icon('frame')}</span>
              <span class="sp-medal sp-medal--mint">${SAS.icon('check')}</span>
            </span>
          </div>
          <div class="sp-presence"><span class="sp-offline-dot"></span>Currently Offline</div>
        </div>
      </div>`;
  }

  function profileStatsHTML() {
    return `
      <aside class="sp-stats" aria-label="Estadísticas del perfil">
        <div class="sp-stats-head"><span class="sp-stats-dot"></span><strong>Steam Profile</strong></div>
        <ul class="sp-stats-list">
          ${PROFILE_STATS.map(([ico, label, val, color]) => `
            <li>
              <span class="sp-stat-ico" style="color:${color}">${SAS.icon(ico)}</span>
              <span class="sp-stat-label">${esc(label)}</span>
              ${val !== '' ? `<b>${esc(val)}</b>` : ''}
            </li>`).join('')}
        </ul>
      </aside>`;
  }

  // Trozo de la página de Steam que se simula, en px de un fondo de 1920.
  const PAGE = { x: 420, width: 1080, height: 1100 };

  /** Perfil con las mismas coordenadas que Steam (avatar, Middle, Right...). */
  function renderSteamPage(host) {
    const st = SAS.state;
    const tpl = SAS.template();
    const artKey = tpl.family === 'workshop' ? 'split' : tpl.key;
    const artTpl = SAS.templateByKey(artKey);
    const p = st.profile;
    const name = (p.name || '').trim() || 'Jugador de Steam';
    const level = clamp(Math.round(Number(p.level) || 1), 1, 999);
    const avatar = ['aurora', 'sunset', 'mint', 'ember'].includes(p.avatar) ? p.avatar : 'aurora';
    const pic = p.avatarImg
      ? `<img src="${esc(p.avatarImg)}" alt="" draggable="false">`
      : esc(initials(name));

    const shell = div('sp-shell');
    const wrap = div('steam-profile');
    const vp = div('art-viewport art-viewport--fluid');
    vp.style.aspectRatio = `${PAGE.width} / ${PAGE.height}`;
    const page = div('art-world steam-page');
    page.style.width = `${PAGE.width}px`;
    page.style.height = `${PAGE.height}px`;
    vp.appendChild(page);

    const bg = st.source && makeBgLayer(SAS.effectiveMode(), true,
      { width: PAGE.width, height: PAGE.height, bgCrop: { x: PAGE.x, y: 0 } }, true);
    if (bg) page.appendChild(bg);

    page.insertAdjacentHTML('beforeend', `
      <div class="steam-column"></div>
      <div class="steam-avatar sp-avatar--${avatar}">${pic}</div>
      <div class="steam-id">
        <strong>${esc(name)}</strong>
        <span>«Tu perfil, en modo épico.»</span>
        <span class="steam-muted">+ Añadir a favoritos</span>
      </div>
      <div class="steam-level">Level <b>${level}</b></div>
      <aside class="steam-side">
        <h4>Currently Offline</h4>
        <ul>${PROFILE_STATS.map(([, label, val]) => `<li><span>${esc(label)}</span><b>${esc(val)}</b></li>`).join('')}</ul>
      </aside>`);

    const art = div('steam-art');
    art.style.left = `${artTpl.bgCrop.x - PAGE.x}px`;
    art.style.top = `${artTpl.bgCrop.y}px`;
    art.style.width = `${artTpl.width}px`;
    art.style.height = `${artTpl.height}px`;
    if (st.source) {
      art.appendChild(makeWorld({ template: artKey, scale: 1, watermark: st.showWatermark ? 'preview' : null }).vp);
      // Cada showcase se ve por separado: el hueco deja ver la página.
      if (artTpl.slots.length > 1) {
        const [a, b] = artTpl.slots;
        const left = a.x + a.width;
        art.style.clipPath = `path('M0 0H${left}V${artTpl.height}H0Z M${b.x} 0H${artTpl.width}V${artTpl.height}H${b.x}Z')`;
      }
    } else {
      art.classList.add('is-empty');
      art.textContent = 'Sube un render';
    }
    page.appendChild(art);
    trackViewport(vp, PAGE.width, PAGE.height);
    wrap.appendChild(vp);

    const caption = div('sp-caption');
    caption.innerHTML = `${SAS.icon('info')}<span><strong>Posiciones reales del perfil de Steam.</strong><small>El watermark solo aparece aquí; los archivos exportados salen limpios.</small></span>`;
    shell.append(wrap, caption);
    host.appendChild(shell);
  }

  function renderProfilePreview(host) {
    const st = SAS.state;
    const has = !!st.source;
    const tpl = SAS.template();
    const wm = st.showWatermark ? 'preview' : null;
    const shotMode = tpl.key === 'screenshot';

    if (!shotMode) {
      renderSteamPage(host);
      return;
    }

    const shell = div('sp-shell');
    const wrap = div('steam-profile');
    const cover = div('sp-cover');

    // Fondo del perfil a sangre detras de toda la simulacion.
    if (has) {
      const bgBuilt = makeWorld({ template: 'split', fluid: true, backgroundOnly: true });
      if (bgBuilt.world.querySelector('.aw-bg')) {
        const bgWrap = div('sp-bg');
        bgBuilt.vp.classList.add('art-viewport--cover', 'sp-bg-vp');
        bgWrap.appendChild(bgBuilt.vp);
        cover.appendChild(bgWrap);
      }
    }
    cover.appendChild(div('sp-overlay'));

    const content = div('sp-content');
    content.insertAdjacentHTML('beforeend', profileHeaderHTML());
    const main = div('sp-main sp-main--shot');

    // La Captura 16:9 se muestra como captura reciente del perfil.
    const shot = div('sp-shot');
    const shotHead = div('sp-shot-head');
    shotHead.innerHTML = `<strong>${SAS.icon('monitor')}Captura reciente</strong><span>1920 × 1080 px</span>`;
    const shotWorld = div('sp-shot-world');
    if (has) {
      shotWorld.appendChild(makeWorld({ template: 'screenshot', fluid: true, watermark: wm }).vp);
    } else {
      const emptyShot = div('sp-shot-empty');
      emptyShot.innerHTML = `${SAS.icon('image')}<span>Sube un render para ver tu Captura 16:9.</span>`;
      shotWorld.appendChild(emptyShot);
    }
    const name = (st.profile.name || '').trim() || 'Jugador de Steam';
    const shotFoot = div('sp-shot-foot');
    shotFoot.innerHTML = `
      <span class="sp-react sp-react--heart"><i>♥</i> 128</span>
      <span class="sp-react sp-react--star"><i>★</i> 24</span>
      <span style="margin-left:auto">${esc(name)} · hace un momento</span>`;
    shot.append(shotHead, shotWorld, shotFoot);
    main.appendChild(shot);
    content.appendChild(main);
    cover.appendChild(content);
    wrap.appendChild(cover);

    const caption = div('sp-caption');
    caption.innerHTML = `${SAS.icon('info')}<span><strong>Vista previa exacta del perfil de Steam.</strong><small>El watermark solo aparece aquí; los archivos exportados salen limpios.</small></span>`;

    shell.append(wrap, caption);
    host.appendChild(shell);
  }

  function renderWorkshopPreview(host) {
    const st = SAS.state;
    const has = !!st.source;
    const size = st.showcaseSize === 150 ? 150 : 192;
    const tplKey = size === 150 ? 'workshop150' : 'workshop192';
    const tpl = SAS.templateByKey(tplKey);

    const wrap = div('ws-showcase');
    const head = div('ws-head');
    head.innerHTML = `
      <div>
        <span class="eyebrow">Workshop Showcase</span>
        <strong>5 tiras de ${size} × 800 px</strong>
      </div>
      <div class="segmented segmented--mini" role="group" aria-label="Ancho de las tiras">
        <button type="button" data-showcase-size="192" class="${size === 192 ? 'is-active' : ''}" aria-pressed="${size === 192}">192 px</button>
        <button type="button" data-showcase-size="150" class="${size === 150 ? 'is-active' : ''}" aria-pressed="${size === 150}">150 px</button>
      </div>`;
    wrap.appendChild(head);

    const frame = div('ws-frame');
    if (has) {
      frame.appendChild(makeWorld({ template: tplKey, fluid: true, watermark: st.showWatermark ? 'preview' : null }).vp);
    } else {
      const empty = div('ws-empty');
      empty.innerHTML = `${SAS.icon('columns')}<span>Sube un render para dividirlo automáticamente en 5 tiras y verlo como Workshop Showcase.</span>`;
      frame.appendChild(empty);
    }
    const splits = div('ws-splits');
    splits.innerHTML = '<i></i><i></i><i></i><i></i><i></i>';
    frame.appendChild(splits);
    wrap.appendChild(frame);

    const strips = div('ws-strips');
    strips.innerHTML = (tpl ? tpl.slots : [])
      .map((slot) => `<span class="ws-strip-tag" title="${esc(slot.name)}">${esc(slot.name.replace('Workshop_', 'W'))} · ${slot.width}px</span>`)
      .join('');
    wrap.appendChild(strips);

    const note = div('ws-note');
    note.innerHTML = `${SAS.icon('info')}<span>Las 5 tiras se exportan como <strong>Workshop_1</strong> … <strong>Workshop_5</strong> (${size}×800 px) y Steam las une sin separación. En modo GIF animado comparten la misma compresión.</span>`;
    wrap.appendChild(note);

    // Simulación de una página de objeto del Workshop
    const mock = div('ws-mock');
    const p = st.profile;
    const name = (p.name || '').trim() || 'Jugador de Steam';
    const pic = p.avatarImg ? `<img src="${esc(p.avatarImg)}" alt="" draggable="false">` : esc(initials(name));
    mock.innerHTML = `
      <div class="ws-mock-row">
        <span class="ws-mock-avatar" aria-hidden="true">${pic}</span>
        <div>
          <strong>Showcase de ${esc(name)}</strong>
          <span>Taller de arte · Colección de cromos</span>
        </div>
        <span class="ws-mock-stars"><i>★★★★★</i></span>
      </div>
      <div class="ws-mock-actions">
        <span class="ws-mock-btn ws-mock-btn--primary">${SAS.icon('check')}Suscrito</span>
        <span class="ws-mock-btn">${SAS.icon('sparkles')}Favoritos</span>
        <span class="ws-mock-btn">${SAS.icon('eye')}1.284 visitas</span>
      </div>`;
    wrap.appendChild(mock);
    host.appendChild(wrap);
  }

  let previewTimer = null;

  function cancelScheduledPreview() {
    if (previewTimer != null) {
      clearTimeout(previewTimer);
      previewTimer = null;
    }
  }

  /** Reconstruye el Preview Maker como mucho ~12 veces por segundo mientras
   *  se arrastra o se hace zoom, evitando rehacer su DOM en cada evento. */
  function schedulePreview() {
    if (previewTimer != null) return;
    previewTimer = setTimeout(() => {
      previewTimer = null;
      renderPreview();
    }, 200);
  }

  function renderPreview() {
    cancelScheduledPreview();
    const host = $('#previewContent');
    if (!host) return;
    const previous = document.createElement('div');
    const st = SAS.state;
    const next = document.createElement('div');
    if (st.pvTab === 'workshop') renderWorkshopPreview(next);
    else renderProfilePreview(next);
    previous.append(...host.childNodes);
    host.append(...next.childNodes);
    adoptVideos(previous, host);
    resetAnimClock();
    ensureAnimLoop();
  }

  /* --------------------------------------------------------------- exports */
  SAS.worlds = {
    makeWorld,
    simpleBorderSVG,
    gifFrameSrc,
    videoStillSrc,
    slotLabel,
    trackViewport,
    renderStage,
    syncStageSize,
    syncStageGeometry,
    syncStageBorder,
    syncStageSourceMedia,
    syncStageBackground,
    syncStageContext,
    getStageScale,
    measureStage,
    renderPreview,
    schedulePreview,
    cancelScheduledPreview,
    resetAnimClock,
    ensureAnimLoop,
    getStage: () => stage,
    getFit: () => fitInfo,
  };
})();
