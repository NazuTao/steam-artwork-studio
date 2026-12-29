/* ==========================================================================
   Steam Artwork Studio · core.js
   Utilidades, estado global, calculo de encuadre y cliente de la API local.
   ========================================================================== */
(function () {
  'use strict';

  const SAS = (window.SAS = window.SAS || {});

  /* ------------------------------------------------------------------ DOM */
  SAS.$ = (sel, root = document) => root.querySelector(sel);
  SAS.$$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  SAS.clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  SAS.round = (v, d = 2) => {
    const f = Math.pow(10, d);
    return Math.round(v * f) / f;
  };
  SAS.esc = (value) =>
    String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  SAS.sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  SAS.uid = (() => {
    let n = 0;
    return (prefix = 'u') => `${prefix}${++n}`;
  })();
  SAS.debounce = (fn, ms) => {
    let timer = null;
    const wrapped = (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fn(...args);
      }, ms);
    };
    wrapped.cancel = () => {
      clearTimeout(timer);
      timer = null;
    };
    wrapped.flush = (...args) => {
      clearTimeout(timer);
      timer = null;
      fn(...args);
    };
    return wrapped;
  };
  SAS.icon = (name, cls = '') =>
    `<svg class="icon${cls ? ' ' + cls : ''}" aria-hidden="true" focusable="false"><use href="#i-${name}"></use></svg>`;

  /* ------------------------------------------------------------ formato */
  SAS.fmtMB = (bytes) => `${(Number(bytes || 0) / 1e6).toFixed(2).replace('.', ',')} MB`;
  SAS.fmtInt = (n) => Number(n || 0).toLocaleString('es-ES');
  SAS.fmtSeconds = (s) => {
    const v = Number(s || 0);
    return `${Number.isInteger(v) ? v : v.toFixed(1).replace('.', ',')} s`;
  };
  SAS.fmtDuration = (s) => {
    const v = Number(s || 0);
    return `${v.toFixed(2).replace('.', ',')} s`;
  };
  SAS.fileSize = (bytes) => {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1).replace('.', ',')} KB`;
    return `${(n / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
  };
  SAS.kindLabel = (kind) => ({ image: 'Imagen', gif: 'GIF', video: 'Vídeo' }[kind] || 'Archivo');
  SAS.kindIcon = (kind) => (kind === 'image' ? 'image' : 'film');
  /** Etiqueta legible del formato real (WebP animado, Vídeo MP4, GIF…). */
  SAS.mediaFormatLabel = (m) => {
    if (!m) return '';
    const fmt = String(m.format || '').toUpperCase();
    if (m.kind === 'video') {
      const ext = String(m.ext || '').replace('.', '').toUpperCase();
      return `Vídeo ${fmt && fmt.length <= 5 ? fmt : (ext || 'MP4')}`;
    }
    const isAnimated = m.kind === 'gif' && m.animated && Number(m.frameCount || 1) > 1;
    if (fmt === 'WEBP') return isAnimated ? 'WebP animado' : 'WebP';
    if (fmt === 'GIF') return isAnimated ? 'GIF animado' : 'GIF';
    if (fmt === 'JPEG' || fmt === 'JPG') return 'JPG';
    return fmt || SAS.kindLabel(m.kind);
  };
  /** True si el fondo aporta movimiento (vídeo o GIF/WebP animado). */
  SAS.bgAnimated = (bg) => !!bg && (bg.kind === 'video' || (bg.kind === 'gif' && !!bg.animated && Number(bg.frameCount || 1) > 1));

  /* --------------------------------------------------------------- estado */
  SAS.createState = function createState(config) {
    const templates = config.templates || [];
    const hasSplit = templates.some((t) => t.key === 'split');
    return {
      config,
      templates,
      templateKey: hasSplit ? 'split' : (templates[0] && templates[0].key) || 'middle',
      source: null,
      gifMode: 'static', // 'static' | 'animated' (solo aplica a GIF animados)
      frameIndex: 0,
      captureTime: 0,
      maxDuration: Number(config.maxAnimSeconds || 10),
      zoom: 1,
      offsetX: 0,
      offsetY: 0,
      background: null,
      backgroundFit: 'cover',
      backgroundShow: true, // solo afecta al lienzo del editor
      backgroundOpacity: 100,
      gifPriority: 'balanced', // 'quality' | 'balanced' | 'fps'
      targetFps: Number(config.baseAnimFps || 10),
      border: {
        type: 'none', // 'none' | 'simple' | 'custom'
        style: 'solid', // 'solid' | 'double' | 'neon'
        thickness: 14,
        color: '#66c0f4',
        radius: 18,
        opacity: 100,
        fit: 'contain',
        customOpacity: 100,
        sequence: true,
        pageIndex: 0,
      },
      borderCustom: null,
      guides: { safe: false, grid: false, divisions: true },
      viewZoom: 1,
      showWatermark: true,
      pvTab: 'profile', // 'profile' | 'workshop'
      showcaseSize: 192,
      profile: { name: 'PixelRaven', level: 32, avatar: 'aurora', avatarImg: null, avatarFrame: 'none' },
      // estimacion en vivo
      estimate: null,
      estimateKey: '',
      estimatePending: false,
      estimateError: null,
      // exportacion
      exporting: false,
      exportingKey: '',
      exportJobId: null,
      exportToken: 0,
      exportResult: null,
      exportKey: '',
      exportError: null,
      // UI
      profileCustomizer: false,
    };
  };

  SAS.template = () => {
    const st = SAS.state;
    return st.templates.find((t) => t.key === st.templateKey) || st.templates[0];
  };
  SAS.templateByKey = (key) => {
    const st = SAS.state;
    return st.templates.find((t) => t.key === key) || null;
  };

  /** True si el render principal aporta movimiento (video o GIF en modo animado). */
  SAS.mainAnimated = () => {
    const st = SAS.state;
    const s = st.source;
    if (!s) return false;
    if (s.kind === 'video') return true;
    if (s.kind === 'gif' && s.animated && Number(s.frameCount || 1) > 1 && st.gifMode === 'animated') return true;
    return false;
  };

  /** True si el fondo se ve bajo el render (un video opaco lo tapa por completo). */
  SAS.bgVisible = () => {
    const st = SAS.state;
    if (!st.background) return false;
    return !(st.source && st.source.kind === 'video' && !st.source.hasAlpha);
  };

  /** True si el fondo aporta animación al resultado. */
  SAS.bgAnimates = () => SAS.bgAnimated(SAS.state.background) && SAS.bgVisible();

  /** Modo de salida efectivo: 'static' (PNG) o 'animated' (GIF). */
  SAS.effectiveMode = () => {
    const st = SAS.state;
    if (!st.source) return 'static';
    const tpl = SAS.template();
    if (tpl.staticOnly) return 'static';
    if (SAS.mainAnimated()) return 'animated';
    if (SAS.bgAnimates()) return 'animated';
    return 'static';
  };
  SAS.modeLabel = (mode) => (mode === 'animated' ? 'GIF animado' : 'PNG estático');
  SAS.modeShort = (mode) => (mode === 'animated' ? 'GIF' : 'PNG');

  const assetDur = (m) => (m ? Math.max(0.05, Number(m.duration || 0)) : 0);
  /** Duración del material animado más largo (antes de limitar por maxDuration). */
  SAS.sourceLoopDuration = () => {
    const st = SAS.state;
    if (!st.source || SAS.effectiveMode() !== 'animated') return 0;
    const mainDur = SAS.mainAnimated() ? assetDur(st.source) : 0;
    const bgDur = SAS.bgAnimates() ? assetDur(st.background) : 0;
    return Math.max(mainDur, bgDur, 0.1);
  };

  /** Duración del loop animado (igual que el backend). */
  SAS.loopDuration = () => {
    const st = SAS.state;
    if (SAS.effectiveMode() !== 'animated' || !st.source) return 0;
    const source = SAS.sourceLoopDuration();
    return Math.max(0.1, Math.min(source, Number(st.maxDuration || 10)));
  };

  /** Imita compute_view() de render.py: encuadre tipo cover con zoom y offsets clampados. */
  SAS.computeView = (media, W, H, zoom, ox, oy, maxZoom, free) => {
    const sw = Number(media.width) || 1;
    const sh = Number(media.height) || 1;
    const zMax = Number(maxZoom || 4);
    const base = Math.max(W / sw, H / sh);
    const z = SAS.clamp(Number(zoom) || 1, 1, zMax);
    const scale = base * z;
    const rw = sw * scale;
    const rh = sh * scale;
    // free (Workshop): mover libre dejando 40 px visibles. Igual que render.py.
    const mx = Math.max(0, (rw - W) / 2, free ? (rw + W) / 2 - 40 : 0);
    const my = Math.max(0, (rh - H) / 2, free ? (rh + H) / 2 - 40 : 0);
    const cx = SAS.clamp(Number(ox) || 0, -mx, mx);
    const cy = SAS.clamp(Number(oy) || 0, -my, my);
    return {
      sw, sh, zoom: z, scale, rw, rh, mx, my, ox: cx, oy: cy,
      left: (W - rw) / 2 + cx,
      top: (H - rh) / 2 + cy,
    };
  };

  /** Reescribe offsetX/Y dentro de los limites del lienzo actual. */
  SAS.clampFraming = () => {
    const st = SAS.state;
    if (!st.source) return;
    const tpl = SAS.template();
    const v = SAS.computeView(st.source, tpl.width, tpl.height, st.zoom, st.offsetX, st.offsetY, st.config.maxZoom, tpl.family === 'workshop');
    st.zoom = v.zoom;
    st.offsetX = v.ox;
    st.offsetY = v.oy;
  };

  /** Duración máxima (s) del instante elegible: vídeo principal y/o fondo vídeo en Captura. */
  SAS.captureMaxSeconds = () => {
    const st = SAS.state;
    const tpl = SAS.template();
    const parts = [];
    if (st.source && st.source.kind === 'video') parts.push(Number(st.source.duration || 0));
    if (tpl && tpl.staticOnly && st.background && st.background.kind === 'video' && SAS.bgVisible()) {
      parts.push(Number(st.background.duration || 0));
    }
    return parts.length ? Math.max(0.05, Math.min.apply(null, parts)) : 0;
  };

  SAS.clampCaptureTime = () => {
    const st = SAS.state;
    const dur = SAS.captureMaxSeconds();
    st.captureTime = SAS.clamp(Number(st.captureTime) || 0, 0, Math.max(0, dur - 0.03));
  };

  /** Número de frames que recorre el deslizador de frame (render principal y/o fondo). */
  SAS.frameSliderCount = () => {
    const st = SAS.state;
    const tpl = SAS.template();
    const src = st.source;
    const bg = st.background;
    const mainGif = !!(src && src.kind === 'gif' && src.animated && Number(src.frameCount || 1) > 1);
    const bgGif = !!(bg && bg.kind === 'gif' && bg.animated && Number(bg.frameCount || 1) > 1);
    const mainCount = mainGif ? Math.max(1, Number(src.frameCount || 1)) : 1;
    const bgCount = bgGif ? Math.max(1, Number(bg.frameCount || 1)) : 1;
    if (tpl && tpl.staticOnly) {
      // En Captura 16:9 manda el render principal si es GIF; si no, el fondo animado.
      if (mainGif) return mainCount;
      if (bgGif && SAS.bgVisible()) return bgCount;
      return 1;
    }
    return Math.max(mainGif ? mainCount : 1, bgGif && SAS.bgVisible() ? bgCount : 1);
  };

  SAS.clampFrameIndex = () => {
    const st = SAS.state;
    const count = SAS.frameSliderCount();
    st.frameIndex = SAS.clamp(Math.round(Number(st.frameIndex) || 0), 0, count - 1);
  };

  /** Payload exacto que espera /api/estimate y /api/export. */
  SAS.buildSpec = () => {
    const st = SAS.state;
    const tpl = SAS.template();
    const mode = SAS.effectiveMode();
    const b = st.border;
    let btype = b.type;
    if (btype === 'custom' && !st.borderCustom) btype = 'none';
    const pages = st.borderCustom ? st.borderCustom.pages.length : 0;
    const pageIndex = pages ? Math.min(Math.max(0, Math.round(b.pageIndex) || 0), pages - 1) : 0;
    return {
      template: tpl.key,
      sourceId: st.source ? st.source.id : null,
      // "animated" solo si el render principal anima; un GIF fijado a un frame
      // sigue fijo aunque el fondo sea animado.
      sourceMode: !tpl.staticOnly && SAS.mainAnimated() ? 'animated' : 'static',
      frameIndex: st.frameIndex,
      captureTime: SAS.round(st.captureTime, 3),
      maxDuration: st.maxDuration,
      gifPriority: st.gifPriority,
      targetFps: st.targetFps,
      zoom: SAS.round(st.zoom, 4),
      offsetX: SAS.round(st.offsetX, 2),
      offsetY: SAS.round(st.offsetY, 2),
      backgroundId: st.background ? st.background.id : null,
      backgroundFit: st.backgroundFit,
      backgroundOpacity: SAS.round(st.backgroundOpacity, 1),
      border: {
        type: btype,
        style: b.style,
        thickness: b.thickness,
        color: b.color,
        radius: b.radius,
        opacity: b.opacity,
        customId: btype === 'custom' && st.borderCustom ? st.borderCustom.id : null,
        pageIndex,
        sequence: btype === 'custom' && pages > 1 ? !!b.sequence : false,
        fit: b.fit,
        customOpacity: b.customOpacity,
      },
    };
  };
  SAS.specKey = (spec) => JSON.stringify(spec || SAS.buildSpec());

  /* ------------------------------------------------------------------ API */
  SAS.api = async function api(path, options = {}) {
    const opts = { method: options.method || 'GET', signal: options.signal, headers: {} };
    if (options.json !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(options.json);
    } else if (options.body) {
      opts.body = options.body;
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      if (err && err.name === 'AbortError') throw err;
      const netErr = new Error('No se pudo conectar con el servidor local. Comprueba que la app siga abierta.');
      netErr.network = true;
      throw netErr;
    }
    let data = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      try {
        data = await res.json();
      } catch (_) {
        data = null;
      }
    }
    if (!res.ok) {
      const message = (data && (data.error || data.message)) || `Error ${res.status} al comunicarse con el servidor.`;
      const err = new Error(message);
      err.status = res.status;
      err.code = data && data.code;
      throw err;
    }
    return data;
  };

  /** Descarga un archivo por URL relativa (usada para el ZIP y archivos individuales). */
  SAS.triggerDownload = (url, filename) => {
    const a = document.createElement('a');
    a.href = url;
    if (filename) a.download = filename;
    a.rel = 'noopener';
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(() => a.remove(), 800);
  };

  /** Abre un modal generico. Devuelve { el, close }. */
  SAS.openModal = function openModal({ title, subtitle = '', body = '', className = '', onClose = null, labelledBy = '' }) {
    const root = SAS.$('#modalRoot');
    const previousFocus = document.activeElement;
    root.innerHTML = `
      <div class="modal-backdrop" data-modal-backdrop>
        <div class="modal ${className}" role="dialog" aria-modal="true" ${labelledBy ? `aria-labelledby="${labelledBy}"` : `aria-label="${SAS.esc(title)}"`}>
          <div class="modal-head">
            <div>
              ${subtitle ? `<span class="eyebrow">${SAS.esc(subtitle)}</span>` : ''}
              <h2 ${labelledBy ? `id="${labelledBy}"` : ''}>${SAS.esc(title)}</h2>
            </div>
            <button class="modal-close" type="button" data-modal-close aria-label="Cerrar ventana">${SAS.icon('x')}</button>
          </div>
          <div class="modal-body">${body}</div>
        </div>
      </div>`;
    const backdrop = root.firstElementChild;
    let closed = false;
    const close = (result) => {
      if (closed) return;
      closed = true;
      document.removeEventListener('keydown', onKey);
      root.innerHTML = '';
      if (previousFocus && typeof previousFocus.focus === 'function' && document.contains(previousFocus)) {
        try { previousFocus.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
      }
      if (typeof onClose === 'function') onClose(result);
    };
    const onKey = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        close(undefined);
      }
    };
    backdrop.addEventListener('mousedown', (event) => {
      if (event.target === backdrop) close(undefined);
    });
    root.querySelector('[data-modal-close]').addEventListener('click', () => close(undefined));
    document.addEventListener('keydown', onKey);
    const first = root.querySelector('.modal-body button, .modal-body input, .modal-body a, .modal-actions .btn');
    if (first) setTimeout(() => { try { first.focus({ preventScroll: true }); } catch (_) { /* ignore */ } }, 30);
    return { el: backdrop.querySelector('.modal'), close };
  };

  /** Notificacion flotante. opts = { action: { label, onClick } }. */
  SAS.toast = function toast(message, type = 'info', ms = 4200, opts = {}) {
    const root = SAS.$('#toastRoot');
    if (!root) return;
    const iconName = type === 'ok' ? 'check' : type === 'error' ? 'alert' : type === 'warn' ? 'alert' : 'info';
    while (root.children.length >= 4) root.firstElementChild.remove();
    const el = document.createElement('div');
    el.className = `toast toast--${type}`;
    el.setAttribute('role', type === 'error' ? 'alert' : 'status');
    el.innerHTML = `${SAS.icon(iconName)}<span class="toast-msg">${SAS.esc(message)}</span>` +
      (opts.action ? `<button class="toast-action" type="button">${SAS.esc(opts.action.label)}</button>` : '') +
      `<button class="toast-close" type="button" aria-label="Cerrar aviso">${SAS.icon('x')}</button>`;
    root.appendChild(el);
    let removed = false;
    let ttl = null;
    const remove = () => {
      if (removed) return;
      removed = true;
      clearTimeout(ttl);
      el.classList.add('is-leaving');
      setTimeout(() => el.remove(), 230);
    };
    ttl = setTimeout(remove, ms);
    el.querySelector('.toast-close').addEventListener('click', remove);
    if (opts.action) {
      el.querySelector('.toast-action').addEventListener('click', () => {
        try { opts.action.onClick(); } catch (err) { console.error(err); }
        remove();
      });
    }
    return el;
  };

  SAS.showBusy = (title, text = 'Esto puede tardar unos segundos.') => {
    const overlay = SAS.$('#busyOverlay');
    if (!overlay) return;
    SAS.$('#busyTitle').textContent = title;
    SAS.$('#busyText').textContent = text;
    overlay.hidden = false;
  };
  SAS.hideBusy = () => {
    const overlay = SAS.$('#busyOverlay');
    if (overlay) overlay.hidden = true;
  };
})();
