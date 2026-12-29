/* ==========================================================================
   Steam Artwork Studio · studio.js
   Interaccion del editor: plantillas, panel de controles, subidas, modal de
   GIF, encuadre sobre el lienzo, Preview Maker personalizable y ayuda.
   ========================================================================== */
(function () {
  'use strict';

  const SAS = window.SAS;
  const { $, $$, clamp, esc } = SAS;

  /* ----------------------------------------------------------- utilidades UI */
  const setHidden = (el, hidden) => { if (el) el.hidden = !!hidden; };
  const setText = (sel, text) => { const el = typeof sel === 'string' ? $(sel) : sel; if (el) el.textContent = text; };
  function setActive(container, attr, value) {
    if (!container) return;
    $$(`[${attr}]`, container).forEach((btn) => {
      const on = btn.getAttribute(attr) === String(value);
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  function paintRange(input) {
    if (!input) return;
    const min = Number(input.min || 0);
    const max = Number(input.max || 100);
    const val = Number(input.value || 0);
    const pct = max > min ? clamp(((val - min) / (max - min)) * 100, 0, 100) : 0;
    input.style.setProperty('--fill', `${pct}%`);
  }
  function fmtSecsPlain(v) {
    const n = Number(v || 0);
    return `${Number.isInteger(n) ? n : n.toFixed(1).replace('.', ',')} s`;
  }
  function extOf(name) {
    const m = /\.([a-z0-9]+)$/i.exec(String(name || ''));
    return m ? m[1].toLowerCase() : '';
  }
  function mediaSubtitle(m) {
    if (!m) return '';
    const parts = [SAS.mediaFormatLabel(m), m.width + '×' + m.height];
    if (m.kind === 'gif' && m.animated && Number(m.frameCount || 0) > 1) parts.push(m.frameCount + ' frames', SAS.fmtDuration(m.duration));
    if (m.kind === 'video') parts.push(SAS.fmtDuration(m.duration));
    parts.push(SAS.fileSize(m.fileSize));
    return parts.join(' · ');
  }

  /* ================================================================ plantillas */
  // Chips rápidos de la cabecera: el selector de al lado tiene todas las plantillas.
  const HEADER_CHIPS = [
    { key: 'featured', label: 'Featured 630×800', sub: 'Artwork destacado 630 x 800 px' },
    { key: 'workshop192', label: 'Workshop 192', sub: '5 tiras de 192 x 800 px' },
    { key: 'screenshot', label: 'Captura', sub: 'Captura 16:9 de 1920 x 1080 px' },
  ];

  function prettyHint(tpl) {
    return String((tpl && tpl.hint) || '').replace(/ x /g, ' × ');
  }

  function headerPresetLabel(tpl) {
    return `${tpl.short || tpl.label} (${prettyHint(tpl)})`;
  }

  function syncTemplateBar() {
    const bar = $('#templateBar');
    const st = SAS.state;
    if (bar) {
      bar.innerHTML = HEADER_CHIPS.map((p) => {
        const t = SAS.templateByKey(p.key);
        if (!t) return '';
        const on = t.key === st.templateKey;
        return `
          <button type="button" class="tpl-chip${on ? ' is-active' : ''}" data-template="${esc(t.key)}"
            title="${esc(p.sub)}" aria-pressed="${on}">${esc(p.label)}</button>`;
      }).join('');
    }
    const sig = st.templates.map((t) => t.key).join(',');
    ['#headerPresetSelect', '#presetSelect'].forEach((selId) => {
      const sel = $(selId);
      if (!sel) return;
      if (sel.dataset.sig !== sig) {
        sel.dataset.sig = sig;
        sel.innerHTML = st.templates.map((t) =>
          `<option value="${esc(t.key)}">${esc(selId === '#headerPresetSelect' ? headerPresetLabel(t) : `${t.label} — ${prettyHint(t)}`)}</option>`
        ).join('');
      }
      if (sel.value !== st.templateKey) sel.value = st.templateKey;
    });
  }

  function selectTemplate(key) {
    const st = SAS.state;
    const tpl = SAS.templateByKey(key);
    if (!tpl || key === st.templateKey) return;
    const prev = SAS.template();
    st.templateKey = key;
    st.viewZoom = 1;
    SAS.clampFraming();
    SAS.clampCaptureTime();
    SAS.clampFrameIndex();
    // Cambia la vista previa a Showcase cuando la plantilla es de Workshop.
    if (tpl.family === 'workshop') {
      st.pvTab = 'workshop';
      st.showcaseSize = tpl.stripWidth;
    }
    else if (prev && prev.family === 'workshop' && st.pvTab === 'workshop') st.pvTab = 'profile';
    syncTemplateBar();
    commit({ stage: 'full', preview: true });
    const scroll = $('#stageScroll');
    if (scroll) scroll.scrollTo(0, 0);
  }

  /* ============================================================ panel izquierdo */
  function loopMessage() {
    const st = SAS.state;
    return `loop de ${fmtSecsPlain(SAS.loopDuration())} a ${st.targetFps} fps objetivo, con compresión automática para caber en 5 MB`;
  }

  function syncSourceSection() {
    const st = SAS.state;
    const m = st.source;
    const tpl = SAS.template();
    setHidden($('#sourceDrop'), !!m);
    setHidden($('#sourceCard'), !m);
    const badge = $('#sourceKindBadge');
    setHidden(badge, !m);
    if (m) {
      badge.textContent = String(m.format || SAS.kindLabel(m.kind)).toUpperCase();
      const thumb = $('#sourceThumb');
      const src = m.kind === 'image' ? m.previewUrl : m.stillUrl;
      if (thumb.dataset.src !== src) { thumb.src = src; thumb.dataset.src = src; }
      setText('#sourceName', m.filename);
      setText('#sourceMeta', `${SAS.mediaFormatLabel(m)} · ${m.width}×${m.height} · ${SAS.fileSize(m.fileSize)}`);
      $('#sourceMeta').title = `${m.filename} · ${mediaSubtitle(m)}`;
      $('#sourceCard').title = `${m.filename} · ${mediaSubtitle(m)}`;
    } else {
      setText('#sourceName', '—');
      setText('#sourceMeta', '—');
    }

    const mode = SAS.effectiveMode();
    const bgAnimates = SAS.bgAnimates();
    const isVideo = !!m && m.kind === 'video';
    const isAnimatedGif = !!m && m.kind === 'gif' && m.animated && Number(m.frameCount || 1) > 1;

    // Panel GIF (render principal)
    setHidden($('#gifPanel'), !isAnimatedGif);
    if (isAnimatedGif) {
      const forcedStatic = !!tpl.staticOnly;
      const shownMode = forcedStatic ? 'static' : st.gifMode;
      const seg = $('#gifModeSeg');
      $$('[data-gif-mode]', seg).forEach((btn) => {
        const isAnimatedBtn = btn.dataset.gifMode === 'animated';
        btn.disabled = forcedStatic && isAnimatedBtn;
        const on = btn.dataset.gifMode === shownMode;
        btn.classList.toggle('is-active', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      const frames = Math.max(1, m.frameCount || 1);
      setHidden($('#gifFrameRow'), shownMode === 'animated');
      const range = $('#gifFrameRange');
      range.min = '0';
      range.max = String(frames - 1);
      range.value = String(clamp(st.frameIndex, 0, frames - 1));
      paintRange(range);
      setText('#gifFrameLabel', `Frame ${Math.min(st.frameIndex, frames - 1) + 1} / ${frames}`);
      let hint;
      if (forcedStatic) {
        hint = 'La Captura 16:9 siempre es un PNG de 1920×1080: elige con el deslizador el frame exacto que quieres capturar.';
      } else if (shownMode === 'animated') {
        hint = `Se exportará el GIF animado completo: ${loopMessage()}.`;
      } else if (bgAnimates) {
        hint = 'El GIF queda fijo en el frame elegido; como el fondo está animado, la salida será GIF animado con ese frame encima.';
      } else {
        hint = 'Se exportará un PNG estático con el frame elegido. Podrás añadir fondo, bordes y demás capas.';
      }
      setText('#gifModeHint', hint);
    }

    // Panel vídeo (render principal)
    setHidden($('#videoPanel'), !isVideo);
    if (isVideo) {
      let text;
      if (tpl.staticOnly) {
        text = 'Vídeo detectado. La Captura 16:9 es un PNG de 1920×1080: elige abajo el instante exacto que quieres capturar.';
      } else {
        text = `Vídeo detectado. En Artwork y Workshop se exporta como GIF animado comprimido para caber en 5 MB (${st.targetFps} fps objetivo).`;
        if (m.hasAlpha) {
          text += st.background
            ? ' El fondo se verá a través de la transparencia del vídeo.'
            : ' El vídeo tiene canal alfa: añade un fondo y se verá a través de la transparencia.';
        } else if (st.background) {
          text += ' El vídeo es opaco: el fondo no se verá en el resultado.';
        }
      }
      setText('#videoHintText', text);
    }

    // Panel de instante / frame para la Captura 16:9 (vídeo principal, fondo de vídeo o fondo GIF/WebP animado).
    const bg = st.background;
    const bgVisible = !!bg && SAS.bgVisible();
    const bgIsVideo = !!(bgVisible && bg.kind === 'video');
    const bgIsAnimatedGif = !!(bgVisible && bg.kind === 'gif' && bg.animated && Number(bg.frameCount || 1) > 1);
    const showCapture = !!m && !!tpl.staticOnly && (isVideo || bgIsVideo);
    const showBgFrame = !!m && !!tpl.staticOnly && bgIsAnimatedGif;
    setHidden($('#capturePanel'), !(showCapture || showBgFrame));
    const capRow = $('#captureTimeRow');
    if (capRow) capRow.hidden = !showCapture;
    if (showCapture) {
      const dMain = isVideo ? Math.max(0.05, Number(m.duration || 1)) : Infinity;
      const dBg = bgIsVideo ? Math.max(0.05, Number(bg.duration || 1)) : Infinity;
      const dur = Math.min(dMain, dBg);
      const cap = $('#captureRange');
      cap.min = '0';
      cap.max = String(SAS.round(dur, 2));
      cap.step = '0.05';
      const shownCap = SAS.round(clamp(st.captureTime, 0, Math.max(0, dur - 0.03)), 2);
      cap.value = String(shownCap);
      paintRange(cap);
      setText('#captureLabel', SAS.fmtDuration(shownCap));
      let capHint;
      if (isVideo && bgIsVideo) {
        capHint = 'Vídeo principal y fondo de vídeo: elige el instante que se capturará en el PNG de 1920 × 1080 (se aplica a ambos).';
      } else if (isVideo) {
        capHint = 'Las capturas Steam son PNG de 1920 × 1080; elige el instante exacto del vídeo.';
      } else {
        capHint = 'El fondo es un vídeo: elige el instante que se capturará en el PNG de 1920 × 1080.';
      }
      setText('#captureHint', capHint);
    }
    const bgFrameRow = $('#bgFrameRow');
    if (bgFrameRow) bgFrameRow.hidden = !showBgFrame;
    if (showBgFrame) {
      const frames = Math.max(1, Number(bg.frameCount || 1));
      const rng = $('#bgFrameRange');
      rng.min = '0';
      rng.max = String(frames - 1);
      const idx = clamp(Math.round(Number(st.frameIndex) || 0), 0, frames - 1);
      rng.value = String(idx);
      paintRange(rng);
      setText('#bgFrameLabel', `Frame ${idx + 1} / ${frames}`);
      if (showCapture) {
        setText('#captureHint', 'El fondo animado usa el frame de abajo; el instante de arriba solo afecta al vídeo.');
      } else {
        setText('#captureHint', `Fondo animado (${SAS.mediaFormatLabel(bg)}): elige el frame exacto que se capturará en el PNG de 1920 × 1080.`);
      }
    }

    // Duración del loop + compromiso calidad / FPS.
    const animated = mode === 'animated';
    setHidden($('#animDurationPanel'), !animated);
    if (animated) {
      const maxDur = Number(st.config.maxAnimSeconds || 10);
      const rng = $('#maxDurationRange');
      rng.min = '1';
      rng.max = String(maxDur);
      rng.step = '0.5';
      rng.value = String(st.maxDuration);
      paintRange(rng);
      setText('#maxDurationLabel', fmtSecsPlain(st.maxDuration));
      const loop = SAS.loopDuration();
      const full = SAS.sourceLoopDuration();
      let loopHint = full <= Number(st.maxDuration) + 0.05
        ? `Loop completo de ${fmtSecsPlain(loop)}.`
        : `Se usa este tramo inicial; el material animado dura ${fmtSecsPlain(full)}.`;
      if (bgAnimates && SAS.mainAnimated()) loopHint += ' Render y fondo animados: cada capa repite su propio ciclo dentro del loop.';
      else if (bgAnimates) loopHint += ' El movimiento lo marca el fondo; el render queda fijo encima.';
      setText('#animLoopHint', loopHint);
      if (rng._loop !== loop) {
        rng._loop = loop;
        rng.title = `Loop real: ${fmtSecsPlain(loop)}`;
      }
      setActive($('#gifFpsSeg'), 'data-gif-fps', st.targetFps);
      setActive($('#gifPrioritySeg'), 'data-gif-priority', st.gifPriority);
      const ph = $('#gifPriorityHint');
      if (ph) {
        if (st.gifPriority === 'quality') {
          ph.textContent = `Calidad primero: se conservan los 256 colores y, si no cabe en 5 MB, se reduce primero el fps (desde ${st.targetFps} hacia abajo) y solo al final la duración.`;
        } else if (st.gifPriority === 'fps') {
          ph.textContent = `Más FPS: se mantienen los ${st.targetFps} fps objetivo y se reducen colores (y, si aún no cabe, fps y duración) antes que renunciar a la fluidez.`;
        } else {
          ph.textContent = `Equilibrado: prueba primero los ${st.targetFps} fps objetivo con 256 colores y luego ajusta fps, colores y duración de forma proporcionada hasta caber en 5 MB.`;
        }
      }
      syncGifLoopHint(loop);
    }
  }

  function syncGifLoopHint(loop) {
    const st = SAS.state;
    const m = st.source;
    if (!m || m.kind !== 'gif' || !m.animated || Number(m.frameCount || 1) <= 1) return;
    const tpl = SAS.template();
    if (tpl.staticOnly || st.gifMode !== 'animated') return;
    setText('#gifModeHint', `Se exportará el GIF animado completo: loop de ${fmtSecsPlain(loop)} a ${st.targetFps} fps objetivo, con compresión automática para caber en 5 MB.`);
  }

  function syncFramingSection() {
    const st = SAS.state;
    const enabled = !!st.source;
    const zoom = $('#zoomRange');
    zoom.min = '100';
    zoom.max = String(Math.round(Number(st.config.maxZoom || 4) * 100));
    zoom.value = String(Math.round(st.zoom * 100));
    paintRange(zoom);
    setText('#zoomLabel', `${Math.round(st.zoom * 100)}%`);
    ['#zoomRange', '#btnZoomIn', '#btnZoomOut', '#btnCenter', '#btnResetFrame'].forEach((sel) => {
      const el = $(sel);
      if (el) el.disabled = !enabled;
    });
    const v = enabled
      ? SAS.computeView(st.source, SAS.template().width, SAS.template().height, st.zoom, st.offsetX, st.offsetY, st.config.maxZoom, SAS.template().family === 'workshop')
      : { ox: 0, oy: 0 };
    setText('#panReadout', `X ${Math.round(v.ox)} · Y ${Math.round(v.oy)} px`);
  }

  function syncBgToggle() {
    const st = SAS.state;
    const on = !!st.backgroundShow;
    const btn = $('#btnToggleBg');
    if (btn) {
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.classList.toggle('is-active', on);
      const label = btn.querySelector('span');
      if (label) label.textContent = `Ver Fondo (${on ? 'On' : 'Off'})`;
    }
    const sw = $('#bgShowToggle');
    if (sw) sw.checked = on;
  }

  function syncBackgroundSection() {
    const st = SAS.state;
    const bg = st.background;
    setHidden($('#bgDrop'), !!bg);
    setHidden($('#bgCard'), !bg);
    setHidden($('#bgOptions'), !bg);
    setHidden($('#bgAligned'), !bg);
    if (bg) {
      const thumb = $('#bgThumb');
      if (thumb.dataset.src !== bg.stillUrl) { thumb.src = bg.stillUrl; thumb.dataset.src = bg.stillUrl; }
      setText('#bgName', bg.filename);
      setText('#bgMeta', `Fondo ${SAS.mediaFormatLabel(bg)} · ${bg.width}×${bg.height}`);
      $('#bgCard').title = `${bg.filename} · ${mediaSubtitle(bg)}`;
      const show = $('#bgShowToggle');
      if (show) show.checked = !!st.backgroundShow;
      const op = $('#bgOpacityRange');
      const opVal = clamp(Math.round(Number(st.backgroundOpacity) || 0), 0, 100);
      if (op) { op.value = String(opVal); paintRange(op); }
      setText('#bgOpacityLabel', `${opVal}%`);
      let hint;
      const mainOpaqueVideo = !!(st.source && st.source.kind === 'video' && !st.source.hasAlpha);
      if (mainOpaqueVideo) {
        hint = 'El render principal es un vídeo opaco: el fondo no se verá en el resultado.';
      } else if (SAS.bgAnimated(bg) && st.source) {
        const tpl = SAS.template();
        if (tpl.staticOnly) {
          hint = `Fondo animado (${SAS.mediaFormatLabel(bg)}): en la Captura 16:9 se usa un frame o instante fijo; en Artwork y Workshop la salida sería GIF animado.`;
        } else {
          hint = `Fondo animado (${SAS.mediaFormatLabel(bg)}): la salida será GIF animado con loop de ${fmtSecsPlain(SAS.loopDuration())}. Se dibuja con la misma calidad (LANCZOS) que el render.`;
        }
      } else {
        hint = 'El fondo se dibuja con la misma calidad (LANCZOS) que el render y se comprime para respetar el límite de 5 MB de Steam.';
      }
      setText('#bgHint', hint);
    }
    setActive($('#bgFitSeg'), 'data-bg-fit', st.backgroundFit);
    syncBgToggle();
  }

  function syncAvatarSection() {
    const st = SAS.state;
    const p = st.profile;
    const hasImg = !!p.avatarImg;
    const img = $('#avatarThumbImg');
    const ph = $('#avatarThumbPh');
    if (img) {
      img.hidden = !hasImg;
      if (hasImg && img.dataset.src !== p.avatarImg) { img.src = p.avatarImg; img.dataset.src = p.avatarImg; }
      if (!hasImg) { img.removeAttribute('src'); img.dataset.src = ''; }
    }
    if (ph) ph.hidden = hasImg;
    setText('#avatarName', hasImg ? 'Foto de perfil cargada' : 'Sin foto de perfil');
    setText('#avatarMeta', hasImg ? 'Solo vista previa (no se exporta).' : 'PNG, JPG, WebP o GIF · solo vista previa.');
    const sel = $('#avatarFrameSelect');
    if (sel) sel.value = p.avatarFrame || 'none';
    const rm = $('#btnRemoveAvatar');
    if (rm) rm.disabled = !hasImg;
    const nameInput = $('#avatarNameInput');
    if (nameInput && document.activeElement !== nameInput) nameInput.value = (p.name || '').slice(0, 22);
    const levelInput = $('#avatarLevelInput');
    if (levelInput && document.activeElement !== levelInput) levelInput.value = String(clamp(Math.round(Number(p.level) || 1), 1, 999));
  }

  function syncBorderSection() {
    const st = SAS.state;
    const b = st.border;
    setActive($('#borderTypeSeg'), 'data-border-type', b.type);
    setHidden($('#simpleBorderPanel'), b.type !== 'simple');
    setHidden($('#customBorderPanel'), b.type !== 'custom');

    setActive($('#borderStyleSeg'), 'data-border-style', b.style);
    const thick = $('#borderThickness');
    thick.min = '2'; thick.max = '48';
    thick.value = String(b.thickness); paintRange(thick);
    setText('#borderThicknessLabel', `${b.thickness} px`);
    const radius = $('#borderRadius');
    radius.min = '0'; radius.max = '140';
    radius.value = String(b.radius); paintRange(radius);
    setText('#borderRadiusLabel', `${b.radius} px`);
    const color = $('#borderColor');
    if (color.value.toLowerCase() !== b.color.toLowerCase()) color.value = b.color;
    const colorText = $('#borderColorText');
    if (document.activeElement !== colorText) {
      colorText.value = b.color.toUpperCase();
      colorText.classList.remove('is-invalid');
    }
    const op = $('#borderOpacity');
    op.min = '30'; op.max = '100';
    op.value = String(b.opacity); paintRange(op);
    setText('#borderOpacityLabel', `${b.opacity}%`);

    const pack = st.borderCustom;
    setHidden($('#borderDrop'), !!pack);
    setHidden($('#borderPackCard'), !pack);
    setHidden($('#borderPackOptions'), !pack);
    if (pack) {
      setText('#borderPackName', pack.filename);
      const meta = pack.isZip
        ? `Paquete ZIP · ${pack.pages.length} diseño${pack.pages.length === 1 ? '' : 's'} PNG`
        : 'Borde PNG individual';
      setText('#borderPackMeta', meta);
      $('#borderPackCard').title = `${pack.filename} · ${pack.pages.length} página(s)`;
      const sel = $('#borderPageSelect');
      const sig = pack.id + ':' + pack.pages.length;
      if (sel.dataset.sig !== sig) {
        sel.dataset.sig = sig;
        sel.innerHTML = pack.pages.map((p) => {
          const label = pack.isZip ? `${String(p.index + 1).padStart(2, '0')} · ${p.name} (${p.width}×${p.height})` : `${p.name} (${p.width}×${p.height})`;
          return `<option value="${p.index}">${esc(label)}</option>`;
        }).join('');
      }
      const idx = clamp(Math.round(Number(b.pageIndex) || 0), 0, pack.pages.length - 1);
      sel.value = String(idx);
      const seqRow = $('#borderSeqRow');
      setHidden(seqRow, pack.pages.length < 2);
      const seq = $('#borderSequence');
      seq.checked = !!b.sequence;
      const animated = SAS.effectiveMode() === 'animated';
      seq.disabled = !animated;
      const fit = $('#borderFit');
      if (fit.value !== b.fit) fit.value = b.fit;
      const cop = $('#borderCustomOpacity');
      cop.min = '10'; cop.max = '100';
      cop.value = String(b.customOpacity); paintRange(cop);
      setText('#borderCustomOpacityLabel', `${b.customOpacity}%`);
      let hint;
      if (pack.pages.length > 1) {
        hint = animated
          ? `Los ${pack.pages.length} diseños del ZIP se reparten a lo largo del loop si activas «Secuencia animada»; si no, se usa el diseño seleccionado.`
          : `Con GIF animado activado puedes repartir los ${pack.pages.length} diseños durante el loop. En PNG estático se usa el diseño seleccionado.`;
      } else if (pack.isZip) {
        hint = 'El ZIP solo contenía un PNG válido; se usa como borde fijo.';
      } else {
        hint = 'PNG único: se superpone a tu render conservando la transparencia.';
      }
      setText('#borderPackHint', hint);
    }
  }

  function syncGuides() {
    const st = SAS.state;
    $$('[data-guide]').forEach((btn) => {
      const on = !!st.guides[btn.dataset.guide];
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.classList.toggle('is-active', on);
    });
    $$('.art-world.has-guides').forEach((world) => {
      world.classList.toggle('show-safe', !!st.guides.safe);
      world.classList.toggle('show-grid', !!st.guides.grid);
      world.classList.toggle('show-div', !!st.guides.divisions);
    });
  }

  function templateSpec(tpl) {
    if (!tpl) return '';
    if (tpl.family === 'workshop') return `${tpl.slots.length} × ${tpl.stripWidth || tpl.slots[0].width} × ${tpl.height} px`;
    const widths = tpl.slots.map((s) => s.width);
    if (widths.length > 1) return `${widths.join(' + ')} × ${tpl.height} px`;
    return `${tpl.width} × ${tpl.height} px`;
  }

  function syncStatus() {
    const st = SAS.state;
    const tpl = SAS.template();
    const mode = SAS.effectiveMode();
    setText('#canvasDimsChip', `${tpl.width} × ${tpl.height} px`);
    setText('#viewZoomLabel', `Zoom: ${Math.round(st.viewZoom * 100)}%`);
    setText('#outputModeChip', `Salida: ${SAS.modeLabel(mode)}`);
    const chip = $('#outputModeChip');
    chip.classList.toggle('is-live', mode === 'animated');
    chip.classList.toggle('is-warn', mode === 'animated');
    const specs = templateSpec(tpl);
    setText('#stageInfoLeft', st.source ? st.source.filename : 'Sin render');
    setText('#stageSpecsLeft', specs);
    setText('#stageInfoMode', SAS.modeLabel(mode));
  }

  function syncPreviewChrome() {
    const st = SAS.state;
    $$('[data-pv-tab]').forEach((tab) => {
      const on = tab.dataset.pvTab === st.pvTab;
      tab.classList.toggle('is-active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const cust = $('#profileCustomizer');
    if (cust) cust.hidden = !st.profileCustomizer;
    const btn = $('#btnProfileCustomize');
    if (btn) btn.setAttribute('aria-expanded', st.profileCustomizer ? 'true' : 'false');
    const nameInput = $('#profileNameInput');
    if (nameInput && document.activeElement !== nameInput) nameInput.value = st.profile.name;
    const levelInput = $('#profileLevelInput');
    if (levelInput && document.activeElement !== levelInput) levelInput.value = String(st.profile.level);
    $$('#avatarSwatches [data-avatar]').forEach((sw) => sw.classList.toggle('is-active', sw.dataset.avatar === st.profile.avatar));
  }

  function syncControls() {
    syncSourceSection();
    syncFramingSection();
    syncBackgroundSection();
    syncAvatarSection();
    syncBorderSection();
    syncGuides();
    syncStatus();
    syncPreviewChrome();
  }

  /** Version ligera para gestos continuos (rueda, zoom, arrastre). */
  function syncFrameControls() {
    syncFramingSection();
    syncStatus();
  }

  /** Punto unico de cambio: aplica estado al DOM y programa estimacion. */
  function commit(opts = {}) {
    const st = SAS.state;
    if (opts.controls === 'frame') syncFrameControls();
    else if (opts.controls !== false) syncControls();
    const stage = opts.stage;
    if (stage === 'full') {
      SAS.worlds.renderStage();
    } else if (stage === 'geometry') {
      SAS.worlds.syncStageGeometry();
    } else if (stage === 'border') {
      SAS.worlds.syncStageBorder();
    } else if (stage === 'media') {
      SAS.worlds.syncStageSourceMedia();
      SAS.worlds.syncStageBackground();
    } else if (stage === 'anim') {
      SAS.worlds.resetAnimClock();
      SAS.worlds.ensureAnimLoop();
    }
    if (opts.preview) SAS.worlds.schedulePreview();
    if (opts.export !== false && typeof SAS.scheduleEstimate === 'function') SAS.scheduleEstimate();
  }

  /* ================================================================== subidas */
  function routeFile(role, file) {
    if (!file) return;
    if (role === 'background') return uploadBackgroundFile(file);
    if (role === 'border') return uploadBorderFile(file);
    return uploadMainFile(file);
  }

  async function uploadMainFile(file) {
    if (!file) return;
    const ext = extOf(file.name);
    if (!['png', 'jpg', 'jpeg', 'gif', 'mp4', 'webm'].includes(ext)) {
      SAS.toast('Formato no admitido. Usa PNG, JPG, GIF, MP4 o WebM.', 'error');
      return;
    }
    if (file.size > 512 * 1024 * 1024) {
      SAS.toast('El archivo supera el máximo de 512 MB.', 'error');
      return;
    }
    const isVideo = ext === 'mp4' || ext === 'webm';
    SAS.showBusy(isVideo ? 'Procesando vídeo…' : 'Cargando render…', isVideo ? 'Generando la vista previa del vídeo. Puede tardar unos segundos.' : file.name);
    let media;
    try {
      const fd = new FormData();
      fd.append('file', file, file.name);
      const data = await SAS.api('/api/upload/main', { method: 'POST', body: fd });
      media = data.media;
    } catch (err) {
      SAS.hideBusy();
      SAS.toast(err.message || 'No se pudo cargar el render.', 'error', 5600);
      return;
    }
    SAS.hideBusy();
    applyMainMedia(media, { askGif: true });
  }

  async function loadDemo(kind) {
    SAS.showBusy(kind === 'animated' ? 'Cargando demo GIF…' : 'Cargando demo estática…', 'Preparando el material de ejemplo.');
    let media;
    try {
      const data = await SAS.api(`/api/demo/${kind}`, { method: 'POST' });
      media = data.media;
    } catch (err) {
      SAS.hideBusy();
      SAS.toast(err.message || 'No se pudo cargar la demo.', 'error', 5600);
      return;
    }
    SAS.hideBusy();
    applyMainMedia(media, { askGif: kind === 'animated' });
  }

  function applyMainMedia(media, { askGif = false } = {}) {
    const st = SAS.state;
    st.source = media;
    st.zoom = 1;
    st.offsetX = 0;
    st.offsetY = 0;
    st.frameIndex = 0;
    st.captureTime = 0;
    st.gifMode = 'static';
    st.maxDuration = Number(st.config.maxAnimSeconds || 10);
    st.viewZoom = 1;
    SAS.clampCaptureTime();
    SAS.clampFrameIndex();
    const scroll = $('#stageScroll');
    if (scroll) scroll.scrollTo(0, 0);
    syncControls();
    commit({ stage: 'full', preview: true, controls: false });
    if (askGif && media.kind === 'gif' && media.animated) {
      openGifModeModal(media);
    } else {
      const animated = SAS.effectiveMode() === 'animated';
      let msg = `Render cargado: ${media.filename}`;
      if (animated) msg += ` · salida GIF animado (loop ${fmtSecsPlain(SAS.loopDuration())})`;
      else if (media.kind === 'video') msg += ' · en Captura se exporta PNG estático';
      SAS.toast(msg, 'ok');
    }
  }

  async function uploadBackgroundFile(file) {
    if (!file) return;
    const ext = extOf(file.name);
    if (!['png', 'gif', 'jpg', 'jpeg', 'webp', 'mp4', 'webm'].includes(ext)) {
      SAS.toast('Fondo no válido. Usa PNG, JPG, GIF, WebP o vídeo MP4/WebM.', 'error');
      return;
    }
    if (file.size > 512 * 1024 * 1024) {
      SAS.toast('El fondo supera el máximo de 512 MB.', 'error');
      return;
    }
    const isVideo = ext === 'mp4' || ext === 'webm';
    SAS.showBusy(
      isVideo ? 'Procesando vídeo de fondo…' : 'Cargando fondo…',
      isVideo ? 'Generando la vista previa del vídeo. Puede tardar unos segundos.' : file.name,
    );
    let media;
    try {
      const fd = new FormData();
      fd.append('file', file, file.name);
      media = (await SAS.api('/api/upload/background', { method: 'POST', body: fd })).media;
    } catch (err) {
      SAS.hideBusy();
      SAS.toast(err.message || 'No se pudo cargar el fondo.', 'error', 5600);
      return;
    }
    SAS.hideBusy();
    const st = SAS.state;
    st.background = media;
    st.backgroundFit = 'cover';
    st.backgroundShow = true;
    SAS.clampCaptureTime();
    SAS.clampFrameIndex();
    commit({ stage: 'full', preview: true });
    const fmt = SAS.mediaFormatLabel(media);
    const tpl = SAS.template();
    if (!st.source) {
      SAS.toast(`Fondo cargado (${fmt}). Ahora sube un render principal para verlo.`, 'info');
    } else if (st.source.kind === 'video' && !st.source.hasAlpha) {
      SAS.toast('Fondo cargado. El render principal es un vídeo opaco: el fondo no se verá en el resultado.', 'warn', 5600);
    } else if (SAS.bgAnimates()) {
      if (tpl.staticOnly) {
        SAS.toast(`Fondo animado añadido (${fmt}). En la Captura 16:9 elige el frame o instante a capturar.`, 'ok', 5200);
      } else {
        SAS.toast(`Fondo animado añadido (${fmt}): la salida será GIF animado con loop de ${fmtSecsPlain(SAS.loopDuration())}.`, 'ok', 5200);
      }
    } else {
      SAS.toast(`Fondo añadido: ${media.filename} (${fmt}).`, 'ok');
    }
  }

  /* ================================================================== avatar */
  function readAvatarFile(file) {
    if (!file) return;
    const ext = extOf(file.name);
    if (!['png', 'jpg', 'jpeg', 'webp', 'gif'].includes(ext)) {
      SAS.toast('Avatar no válido. Usa PNG, JPG, WebP o GIF.', 'error');
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      SAS.toast('La foto de perfil supera los 8 MB.', 'error');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const st = SAS.state;
      if (!st) return;
      st.profile.avatarImg = String(reader.result || '');
      syncAvatarSection();
      renderPreviewAndPersist();
      SAS.toast('Foto de perfil aplicada a la vista previa de Steam.', 'ok', 3200);
    };
    reader.onerror = () => SAS.toast('No se pudo leer la imagen del avatar.', 'error');
    reader.readAsDataURL(file);
  }

  async function uploadBorderFile(file) {
    if (!file) return;
    const ext = extOf(file.name);
    if (!['png', 'zip'].includes(ext)) {
      SAS.toast('Borde no válido. Sube un PNG con transparencia o un ZIP de PNGs.', 'error');
      return;
    }
    SAS.showBusy('Analizando bordes…', ext === 'zip' ? 'Extrayendo y ordenando los PNG del ZIP.' : file.name);
    let border;
    try {
      const fd = new FormData();
      fd.append('file', file, file.name);
      border = (await SAS.api('/api/upload/border', { method: 'POST', body: fd })).border;
    } catch (err) {
      SAS.hideBusy();
      SAS.toast(err.message || 'No se pudo cargar el paquete de bordes.', 'error', 5600);
      return;
    }
    SAS.hideBusy();
    const st = SAS.state;
    st.borderCustom = border;
    st.border.type = 'custom';
    st.border.pageIndex = 0;
    st.border.sequence = border.pages.length > 1;
    st.border.fit = st.border.fit || 'contain';
    commit({ stage: 'full', preview: true });
    if (border.warnings && border.warnings.length) {
      SAS.toast(`Paquete cargado con avisos: ${border.warnings[0]}`, 'warn', 6000);
    } else if (border.pages.length > 1) {
      SAS.toast(`Paquete ZIP cargado: ${border.pages.length} diseños PNG listos.`, 'ok');
    } else {
      SAS.toast(`Borde PNG cargado: ${border.filename}`, 'ok');
    }
  }

  /* ============================================================== modal de GIF */
  function openGifModeModal(media) {
    const st = SAS.state;
    const tpl = SAS.template();
    const body = `
      <div class="gif-modal-preview">
        <img src="${esc(media.stillUrl)}" alt="" draggable="false">
        <span><strong>${esc(media.filename)}</strong>${esc(mediaSubtitle(media))}</span>
      </div>
      <p class="modal-lead">Tu archivo es un <strong>GIF animado</strong>. ¿Cómo quieres usarlo en esta plantilla?</p>
      <div class="gif-options">
        <button type="button" class="gif-option" data-gif-choice="static">
          <span class="gif-option-icon">${SAS.icon('image')}</span>
          <strong>PNG estático</strong>
          <span class="gif-option-desc">Un frame fijo exportado como PNG. Ideal para añadir fondo, bordes y otros ajustes sin perder calidad.</span>
          <em>Elige el frame después</em>
        </button>
        <button type="button" class="gif-option" data-gif-choice="animated"${tpl.staticOnly ? ' disabled' : ''}>
          <span class="gif-option-icon">${SAS.icon('film')}</span>
          <strong>GIF animado completo</strong>
          <span class="gif-option-desc">Se exporta todo el movimiento, recortado y comprimido automáticamente por debajo de 5 MB.</span>
          ${tpl.staticOnly
            ? '<em>Solo PNG en Captura 16:9</em>'
            : `<em>${st.targetFps} fps objetivo · loop hasta ${fmtSecsPlain(Math.min(Number(media.duration || 1), Number(st.config.maxAnimSeconds || 10)))}</em>`}
        </button>
      </div>
      <p class="modal-foot">${tpl.staticOnly
        ? 'En la Captura 16:9 siempre se usa un frame fijo. Podrás cambiar el frame en cualquier momento.'
        : 'Podrás cambiar entre PNG estático y GIF animado cuando quieras desde «Render principal».'}</p>`;
    const modal = SAS.openModal({
      title: '¿PNG estático o GIF animado?',
      subtitle: 'GIF animado detectado',
      className: 'modal--gif',
      body,
    });
    $$('[data-gif-choice]', modal.el).forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const choice = btn.dataset.gifChoice;
        st.gifMode = choice;
        if (choice === 'animated') st.frameIndex = 0;
        modal.close();
        commit({ stage: 'full', preview: true });
        if (choice === 'animated') {
          SAS.toast(`GIF animado activado · loop de ${fmtSecsPlain(SAS.loopDuration())} a ${st.targetFps} fps objetivo.`, 'ok');
        } else {
          SAS.toast('PNG estático seleccionado. Ajusta el frame en «Render principal».', 'info');
        }
      });
    });
  }

  /* ================================================================= lienzo */
  let drag = null;

  function stageScale() {
    return SAS.worlds.getStageScale();
  }

  function onStagePointerDown(event) {
    const st = SAS.state;
    if (!st.source || event.button !== 0) return;
    if (event.target.closest('button, a, input, select')) return;
    const stage = SAS.worlds.getStage();
    if (!stage) return;
    const scroll = $('#stageScroll');
    drag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      ox: st.offsetX,
      oy: st.offsetY,
      scale: stageScale(),
      moved: false,
    };
    try { scroll.setPointerCapture(event.pointerId); } catch (_) { /* ignore */ }
    scroll.classList.add('is-dragging');
  }

  function onStagePointerMove(event) {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const st = SAS.state;
    if (!st.source) return;
    const tpl = SAS.template();
    const dx = (event.clientX - drag.startX) / drag.scale;
    const dy = (event.clientY - drag.startY) / drag.scale;
    if (Math.abs(dx) + Math.abs(dy) > 0.5) drag.moved = true;
    const v = SAS.computeView(st.source, tpl.width, tpl.height, st.zoom, drag.ox + dx, drag.oy + dy, st.config.maxZoom, tpl.family === 'workshop');
    st.offsetX = v.ox;
    st.offsetY = v.oy;
    SAS.worlds.syncStageGeometry();
    SAS.scheduleEstimate();
    if (typeof SAS.handleSpecChanged === 'function') SAS.handleSpecChanged();
  }

  function onStagePointerUp(event) {
    if (!drag || (event.pointerId != null && event.pointerId !== drag.pointerId)) return;
    const scroll = $('#stageScroll');
    try { scroll.releasePointerCapture(drag.pointerId); } catch (_) { /* ignore */ }
    scroll.classList.remove('is-dragging');
    const moved = drag.moved;
    drag = null;
    if (moved) syncControls();
  }

  function zoomAt(clientX, clientY, nextZoom) {
    const st = SAS.state;
    const stage = SAS.worlds.getStage();
    if (!st.source || !stage) return;
    const tpl = SAS.template();
    const W = tpl.width;
    const H = tpl.height;
    const sw = Math.max(1, Number(st.source.width) || 1);
    const sh = Math.max(1, Number(st.source.height) || 1);
    const base = Math.max(W / sw, H / sh);
    const rect = stage.vp.getBoundingClientRect();
    const scale = rect.width / W || 1;
    const px = (clientX - rect.left) / scale;
    const py = (clientY - rect.top) / scale;
    const zOld = st.zoom;
    const vOld = SAS.computeView(st.source, W, H, zOld, st.offsetX, st.offsetY, st.config.maxZoom, tpl.family === 'workshop');
    const cx = (px - vOld.left) / (base * zOld);
    const cy = (py - vOld.top) / (base * zOld);
    const zNew = clamp(nextZoom, 1, Number(st.config.maxZoom || 4));
    const scaleNew = base * zNew;
    const rw = sw * scaleNew;
    const rh = sh * scaleNew;
    st.zoom = zNew;
    st.offsetX = px - (W - rw) / 2 - cx * scaleNew;
    st.offsetY = py - (H - rh) / 2 - cy * scaleNew;
    SAS.clampFraming();
    SAS.worlds.syncStageGeometry();
    commit({ stage: false, preview: true, controls: 'frame' });
  }

  function onStageWheel(event) {
    const st = SAS.state;
    if (!st.source) return;
    const stage = SAS.worlds.getStage();
    if (!stage) return;
    event.preventDefault();
    const factor = clamp(Math.exp(-event.deltaY * 0.0016), 0.82, 1.22);
    zoomAt(event.clientX, event.clientY, st.zoom * factor);
  }

  function setViewZoom(z) {
    const st = SAS.state;
    st.viewZoom = clamp(z, 0.5, 4);
    SAS.worlds.syncStageSize();
    setText('#viewZoomLabel', `Zoom: ${Math.round(st.viewZoom * 100)}%`);
  }

  function setZoomPercent(pct) {
    const st = SAS.state;
    if (!st.source) return;
    st.zoom = clamp(pct / 100, 1, Number(st.config.maxZoom || 4));
    SAS.clampFraming();
    commit({ stage: 'geometry', preview: true, controls: 'frame' });
  }

  function resetFraming() {
    const st = SAS.state;
    if (!st.source) return;
    st.zoom = 1;
    st.offsetX = 0;
    st.offsetY = 0;
    commit({ stage: 'geometry', preview: true, controls: 'frame' });
  }

  function centerFraming() {
    const st = SAS.state;
    if (!st.source) return;
    st.offsetX = 0;
    st.offsetY = 0;
    commit({ stage: 'geometry', preview: true, controls: 'frame' });
  }

  /* ============================================================ preview maker */
  function renderPreviewAndPersist() {
    SAS.worlds.renderPreview();
  }

  /* ================================================================== ayuda */
  function openHelp() {
    const steps = [
      ['upload', 'Sube tu render', 'Arrastra un PNG, JPG, GIF o vídeo MP4/WebM al lienzo o a la zona de subida. También puedes probar las demos incluidas.'],
      ['frame', 'Elige la plantilla de Steam', 'Artwork Middle (506×800), Right (100×800), Middle + Right con split automático, Featured (630×800), Workshop en 5 tiras de 192 o 150 px y Captura 16:9 (1920×1080). Usa los presets de la cabecera o el selector del panel izquierdo.'],
      ['layers', 'Añade fondo, avatar y bordes', 'El fondo admite PNG, JPG, GIF, WebP (también animado) y vídeo MP4/WebM, con opacidad y ajuste Cubrir/Contener. Añade tu foto de perfil solo para la vista previa y elige bordes simples o paquetes PNG/ZIP.'],
      ['crop', 'Ajusta el encuadre', 'Arrastra sobre el lienzo para mover, usa la rueda para zoom y activa Zona segura, Cuadrícula, Divisiones o Ver Fondo. El pie muestra el encuadre y los atajos.'],
      ['sparkles', 'Controla calidad ↔ FPS', 'En GIF, vídeo o fondo animado eliges la duración del loop, la prioridad (Calidad, Equilibrado o Más FPS) y los fps objetivo (10, 15 o 20). El compresor sacrifica primero lo que indique tu prioridad para caber en el límite de 5 MB de Steam.'],
      ['eye', 'Mira cómo queda en Steam', 'El Preview Maker simula tu perfil y tu Workshop Showcase. Puedes personalizar nombre, nivel y avatar. El watermark solo aparece en pantalla.'],
      ['download', 'Exporta y sube a Steam', 'Cada archivo se nombra exactamente como lo pide Steam y se comprime automáticamente por debajo de 5 MB (límite de Steam). Descarga el ZIP, abre la carpeta local o baja archivos sueltos.'],
    ];
    const facts = [
      'Middle 506×800', 'Right 100×800', 'Featured 630×800', 'Workshop 5 × (192|150) × 800',
      'Captura 1920×1080', 'Fondos WebP / GIF / vídeo', '10 · 15 · 20 fps objetivo', '< 5 MB por artwork', '100% local',
    ];
    const body = `
      <p class="modal-lead">Steam Artwork Studio prepara los archivos con los <strong>tamaños y nombres exactos</strong> que pide Steam. Sin cuentas, sin nubes y sin subidas automáticas.</p>
      <div class="help-steps">
        ${steps.map(([ico, title, text], i) => `
          <div class="help-step">
            <span class="help-ico">${SAS.icon(ico)}</span>
            <div><strong>${i + 1}. ${title}</strong><p>${text}</p></div>
          </div>`).join('')}
      </div>
      <div class="help-facts">${facts.map((f) => `<span class="chip chip--subtle">${SAS.icon('check')}${f}</span>`).join('')}</div>
      <p class="modal-foot">Atajos: <kbd>Ctrl</kbd> + <kbd>Enter</kbd> exportar · <kbd>F</kbd> ajustar vista · <kbd>Esc</kbd> cerrar ventanas. Arrastra y suelta archivos directamente sobre el lienzo.</p>`;
    SAS.openModal({ title: 'Cómo usar Steam Artwork Studio', subtitle: 'Guía rápida', className: 'modal--wide', body });
  }

  /* ================================================================= ajustes */
  function openSettings() {
    const st = SAS.state;
    const body = `
      <p class="modal-lead">Preferencias de la vista de trabajo. <strong>No cambian los archivos exportados.</strong></p>
      <div class="settings-list">
        <label class="switch-row" for="setShowWatermark">
          <span class="switch-copy"><strong>Marca de agua en la vista previa</strong><small>Se muestra en el lienzo y en el Preview Maker. Nunca se incluye en la exportación.</small></span>
          <input type="checkbox" id="setShowWatermark"${st.showWatermark ? ' checked' : ''}>
          <span class="switch-ui" aria-hidden="true"></span>
        </label>
        <div class="settings-info">
          <strong>Límite de Steam: 5 MB por artwork</strong>
          <span>El tope de 5.000.000 bytes es el que aplica Steam al subir Artworks y tiras de Workshop; no es una restricción de Google. Las Capturas 16:9 (PNG) no tienen ese límite.</span>
        </div>
        <div class="settings-info">
          <strong>Procesado 100% local</strong>
          <span>Los archivos se analizan y exportan en tu equipo con Python, Pillow y FFmpeg. La app no sube nada a Internet.</span>
        </div>
      </div>
      <div class="modal-actions">
        <button class="btn btn--ghost" type="button" data-settings-reset>${SAS.icon('refresh')}Restablecer vista</button>
        <button class="btn btn--primary" type="button" data-settings-close>${SAS.icon('check')}Hecho</button>
      </div>`;
    const modal = SAS.openModal({ title: 'Ajustes del editor', subtitle: 'Preferencias locales', body });
    const chk = modal.el.querySelector('#setShowWatermark');
    if (chk) {
      chk.addEventListener('change', () => {
        st.showWatermark = !!chk.checked;
        commit({ stage: 'full', preview: true, controls: false, export: false });
      });
    }
    const resetBtn = modal.el.querySelector('[data-settings-reset]');
    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        st.guides = { safe: false, grid: false, divisions: true };
        st.viewZoom = 1;
        st.backgroundShow = true;
        st.showWatermark = true;
        if (chk) chk.checked = true;
        commit({ stage: 'full', preview: true, controls: true, export: false });
        SAS.toast('Vista restablecida: guías, zoom, fondo visible y marca de agua.', 'info', 3200);
      });
    }
    const closeBtn = modal.el.querySelector('[data-settings-close]');
    if (closeBtn) closeBtn.addEventListener('click', () => modal.close());
  }

  /* ============================================================ proyecto nuevo */
  function resetProjectState() {
    const st = SAS.state;
    st.templateKey = 'split';
    st.source = null;
    st.gifMode = 'static';
    st.frameIndex = 0;
    st.captureTime = 0;
    st.maxDuration = Number(st.config.maxAnimSeconds || 10);
    st.zoom = 1;
    st.offsetX = 0;
    st.offsetY = 0;
    st.background = null;
    st.backgroundFit = 'cover';
    st.backgroundShow = true;
    st.backgroundOpacity = 100;
    st.gifPriority = 'balanced';
    st.targetFps = Number(st.config.baseAnimFps || 10);
    st.border = {
      type: 'none', style: 'solid', thickness: 14, color: '#66c0f4', radius: 18, opacity: 100,
      fit: 'contain', customOpacity: 100, sequence: true, pageIndex: 0,
    };
    st.borderCustom = null;
    st.guides = { safe: false, grid: false, divisions: true };
    st.viewZoom = 1;
    st.pvTab = 'profile';
    st.profileCustomizer = false;
    st.profile = { ...st.profile, avatarFrame: 'none' };
  }

  function openNewProjectModal() {
    const body = `
      <p class="modal-lead">Se limpiará el render, el fondo, los bordes y los ajustes de encuadre. <strong>Tu perfil de prueba personalizado se conserva.</strong></p>
      <p class="hint">Los archivos ya exportados en <code>data/exports</code> no se borran.</p>
      <div class="modal-actions">
        <button class="btn btn--ghost" type="button" data-new-cancel>Cancelar</button>
        <button class="btn btn--primary" type="button" data-new-ok>${SAS.icon('refresh')}Empezar de cero</button>
      </div>`;
    const modal = SAS.openModal({ title: '¿Empezar un proyecto nuevo?', subtitle: 'Nuevo proyecto', body });
    modal.el.querySelector('[data-new-cancel]').addEventListener('click', () => modal.close());
    modal.el.querySelector('[data-new-ok]').addEventListener('click', () => {
      modal.close();
      resetProjectState();
      if (typeof SAS.onNewProject === 'function') SAS.onNewProject();
      syncTemplateBar();
      commit({ stage: 'full', preview: true, controls: true });
      const scroll = $('#stageScroll');
      if (scroll) scroll.scrollTo(0, 0);
      syncControls();
      SAS.toast('Proyecto nuevo listo. Sube un render para empezar.', 'info');
    });
  }

  /* ================================================================== eventos */
  function openPicker(input) {
    const el = $(input);
    if (el) { el.value = ''; el.click(); }
  }

  function bindDropTargets() {
    $$('.drop-target[data-drop]').forEach((zone) => {
      const role = zone.dataset.drop;
      const isStaticCard = zone.classList.contains('asset-card');
      zone.addEventListener('click', (event) => {
        if (isStaticCard || event.target.closest('button')) return;
        openPicker(role === 'main' ? '#fileMain' : role === 'background' ? '#fileBackground' : '#fileBorder');
      });
      zone.addEventListener('keydown', (event) => {
        if (isStaticCard) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          openPicker(role === 'main' ? '#fileMain' : role === 'background' ? '#fileBackground' : '#fileBorder');
        }
      });
      zone.addEventListener('dragenter', (event) => { event.preventDefault(); zone.classList.add('is-dragover'); });
      zone.addEventListener('dragover', (event) => { event.preventDefault(); zone.classList.add('is-dragover'); });
      zone.addEventListener('dragleave', (event) => {
        if (!zone.contains(event.relatedTarget)) zone.classList.remove('is-dragover');
      });
      zone.addEventListener('drop', (event) => {
        event.preventDefault();
        zone.classList.remove('is-dragover');
        const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        routeFile(role, file);
      });
    });

    const stage = $('#stage');
    if (stage) {
      let depth = 0;
      stage.addEventListener('dragenter', (event) => { event.preventDefault(); depth += 1; stage.classList.add('is-dragover'); });
      stage.addEventListener('dragover', (event) => { event.preventDefault(); });
      stage.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) stage.classList.remove('is-dragover'); });
      stage.addEventListener('drop', (event) => {
        event.preventDefault();
        depth = 0;
        stage.classList.remove('is-dragover');
        const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (file) uploadMainFile(file);
      });
    }
    // Evita que el navegador abra archivos soltados fuera de las zonas.
    window.addEventListener('dragover', (event) => { if (event.dataTransfer && Array.from(event.dataTransfer.types || []).includes('Files')) event.preventDefault(); });
    window.addEventListener('drop', (event) => { if (event.dataTransfer && Array.from(event.dataTransfer.types || []).includes('Files')) event.preventDefault(); });
  }

  function bindControls() {
    /* --- plantillas */
    $('#templateBar').addEventListener('click', (event) => {
      const chip = event.target.closest('.tpl-chip');
      if (chip) selectTemplate(chip.dataset.template);
    });
    $('#headerPresetSelect').addEventListener('change', (event) => selectTemplate(event.target.value));
    $('#presetSelect').addEventListener('change', (event) => selectTemplate(event.target.value));

    /* --- archivos */
    $('#fileMain').addEventListener('change', (event) => { const f = event.target.files[0]; event.target.value = ''; if (f) uploadMainFile(f); });
    $('#fileBackground').addEventListener('change', (event) => { const f = event.target.files[0]; event.target.value = ''; if (f) uploadBackgroundFile(f); });
    $('#fileBorder').addEventListener('change', (event) => { const f = event.target.files[0]; event.target.value = ''; if (f) uploadBorderFile(f); });
    $('#fileAvatar').addEventListener('change', (event) => { const f = event.target.files[0]; event.target.value = ''; if (f) readAvatarFile(f); });
    $('#btnReplaceSource').addEventListener('click', (event) => { event.stopPropagation(); openPicker('#fileMain'); });
    $('#btnReplaceBg').addEventListener('click', (event) => { event.stopPropagation(); openPicker('#fileBackground'); });
    $('#btnReplaceBorder').addEventListener('click', (event) => { event.stopPropagation(); openPicker('#fileBorder'); });
    $('#btnEmptyUpload').addEventListener('click', () => openPicker('#fileMain'));
    $('#btnEmptyDemo').addEventListener('click', () => loadDemo('static'));
    $('#btnDemoStatic').addEventListener('click', () => loadDemo('static'));
    $('#btnDemoAnim').addEventListener('click', () => loadDemo('animated'));

    $('#btnRemoveSource').addEventListener('click', (event) => {
      event.stopPropagation();
      const st = SAS.state;
      st.source = null;
      st.gifMode = 'static';
      st.frameIndex = 0;
      st.captureTime = 0;
      st.zoom = 1; st.offsetX = 0; st.offsetY = 0;
      commit({ stage: 'full', preview: true, controls: true });
      syncControls();
      SAS.toast('Render quitado.', 'info');
    });
    $('#btnRemoveBg').addEventListener('click', (event) => {
      event.stopPropagation();
      const st = SAS.state;
      st.background = null;
      st.frameIndex = 0;
      SAS.clampCaptureTime();
      SAS.clampFrameIndex();
      commit({ stage: 'full', preview: true });
      SAS.toast('Fondo quitado.', 'info');
    });
    $('#btnRemoveBorder').addEventListener('click', (event) => {
      event.stopPropagation();
      SAS.state.borderCustom = null;
      SAS.state.border.pageIndex = 0;
      commit({ stage: 'full', preview: true });
      SAS.toast('Paquete de bordes quitado.', 'info');
    });

    /* --- GIF */
    $('#gifModeSeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-gif-mode]');
      if (!btn || btn.disabled) return;
      const st = SAS.state;
      const mode = btn.dataset.gifMode;
      if (st.gifMode === mode) return;
      st.gifMode = mode;
      if (mode === 'animated') st.frameIndex = 0;
      syncControls();
      commit({ stage: 'full', preview: true, controls: false });
      SAS.toast(mode === 'animated' ? 'GIF animado activado.' : 'PNG estático activado: elige el frame con el deslizador.', 'info', 3000);
    });
    const onFrameSlider = (event) => {
      const st = SAS.state;
      st.frameIndex = clamp(parseInt(event.target.value, 10) || 0, 0, Math.max(0, SAS.frameSliderCount() - 1));
      syncSourceSection();
      commit({ stage: 'media', preview: true, controls: false });
    };
    $('#gifFrameRange').addEventListener('input', onFrameSlider);
    $('#bgFrameRange').addEventListener('input', onFrameSlider);
    $('#captureRange').addEventListener('input', (event) => {
      const st = SAS.state;
      st.captureTime = Number(event.target.value) || 0;
      SAS.clampCaptureTime();
      syncSourceSection();
      commit({ stage: 'media', preview: true, controls: false });
    });
    $('#maxDurationRange').addEventListener('input', (event) => {
      const st = SAS.state;
      st.maxDuration = clamp(Number(event.target.value) || 10, 1, Number(st.config.maxAnimSeconds || 10));
      SAS.clampCaptureTime();
      syncSourceSection();
      commit({ stage: 'full', preview: true, controls: false });
    });

    /* --- calidad ↔ fps */
    $('#gifFpsSeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-gif-fps]');
      if (!btn) return;
      const st = SAS.state;
      const fps = parseInt(btn.dataset.gifFps, 10) || 10;
      if (fps === st.targetFps) return;
      st.targetFps = fps;
      syncSourceSection();
      commit({ stage: false, preview: false, controls: false });
      SAS.toast(`FPS objetivo: ${fps} fps. La estimación se actualizará al instante.`, 'info', 2800);
    });
    $('#gifPrioritySeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-gif-priority]');
      if (!btn) return;
      const st = SAS.state;
      const pr = btn.dataset.gifPriority;
      if (!['quality', 'balanced', 'fps'].includes(pr) || pr === st.gifPriority) return;
      st.gifPriority = pr;
      syncSourceSection();
      commit({ stage: false, preview: false, controls: false });
      const names = { quality: 'Calidad', balanced: 'Equilibrado', fps: 'Más FPS' };
      SAS.toast(`Prioridad de compresión: ${names[pr]}.`, 'info', 2800);
    });

    /* --- encuadre */
    $('#zoomRange').addEventListener('input', (event) => setZoomPercent(Number(event.target.value) || 100));
    $('#btnZoomIn').addEventListener('click', () => { const st = SAS.state; setZoomPercent(Math.min(Number(st.config.maxZoom || 4) * 100, Math.round(st.zoom * 100) + 10)); });
    $('#btnZoomOut').addEventListener('click', () => { const st = SAS.state; setZoomPercent(Math.round(st.zoom * 100) - 10); });
    $('#btnCenter').addEventListener('click', centerFraming);
    $('#btnResetFrame').addEventListener('click', resetFraming);

    /* --- fondo */
    $('#bgFitSeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-bg-fit]');
      if (!btn) return;
      SAS.state.backgroundFit = btn.dataset.bgFit;
      commit({ stage: 'full', preview: true });
    });
    const setBgShow = (show) => {
      const st = SAS.state;
      st.backgroundShow = !!show;
      syncBgToggle();
      SAS.worlds.syncStageBackground();
    };
    $('#btnToggleBg').addEventListener('click', () => setBgShow(!SAS.state.backgroundShow));
    $('#bgShowToggle').addEventListener('change', (event) => setBgShow(event.target.checked));
    $('#bgOpacityRange').addEventListener('input', (event) => {
      const st = SAS.state;
      st.backgroundOpacity = clamp(parseInt(event.target.value, 10) || 0, 0, 100);
      setText('#bgOpacityLabel', `${st.backgroundOpacity}%`);
      paintRange(event.target);
      SAS.worlds.syncStageBackground();
      commit({ stage: false, preview: true, controls: false });
    });

    /* --- avatar (solo vista previa) */
    const pickAvatar = () => openPicker('#fileAvatar');
    $('#avatarDrop').addEventListener('click', pickAvatar);
    $('#btnAvatarUpload').addEventListener('click', pickAvatar);
    $('#btnRemoveAvatar').addEventListener('click', () => {
      const st = SAS.state;
      if (!st.profile.avatarImg) return;
      st.profile.avatarImg = null;
      syncAvatarSection();
      renderPreviewAndPersist();
      SAS.toast('Foto de perfil quitada de la vista previa.', 'info', 3000);
    });
    $('#avatarFrameSelect').addEventListener('change', (event) => {
      const st = SAS.state;
      st.profile.avatarFrame = event.target.value;
      if (event.target.value !== 'none') {
        SAS.toast('Los marcos de avatar llegarán con la API de Steam (Próximamente).', 'info', 3600);
        event.target.value = 'none';
        st.profile.avatarFrame = 'none';
      }
    });

    /* --- bordes */
    $('#borderTypeSeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-border-type]');
      if (!btn) return;
      SAS.state.border.type = btn.dataset.borderType;
      commit({ stage: 'border', preview: true, controls: true });
    });
    $('#borderStyleSeg').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-border-style]');
      if (!btn) return;
      SAS.state.border.style = btn.dataset.borderStyle;
      commit({ stage: 'border', preview: true });
    });
    $('#borderThickness').addEventListener('input', (event) => {
      SAS.state.border.thickness = parseInt(event.target.value, 10) || 0;
      syncBorderSection();
      commit({ stage: 'border', preview: true, controls: false });
    });
    $('#borderRadius').addEventListener('input', (event) => {
      SAS.state.border.radius = parseInt(event.target.value, 10) || 0;
      syncBorderSection();
      commit({ stage: 'border', preview: true, controls: false });
    });
    $('#borderColor').addEventListener('input', (event) => {
      SAS.state.border.color = event.target.value.toLowerCase();
      syncBorderSection();
      commit({ stage: 'border', preview: true, controls: false });
    });
    $('#borderColorText').addEventListener('input', (event) => {
      const raw = event.target.value.trim();
      const ok = /^#[0-9a-fA-F]{6}$/.test(raw);
      event.target.classList.toggle('is-invalid', !ok);
      if (ok) {
        SAS.state.border.color = raw.toLowerCase();
        $('#borderColor').value = raw.toLowerCase();
        commit({ stage: 'border', preview: true, controls: false });
      }
    });
    $('#borderColorText').addEventListener('blur', (event) => {
      event.target.value = SAS.state.border.color.toUpperCase();
      event.target.classList.remove('is-invalid');
    });
    $('#borderOpacity').addEventListener('input', (event) => {
      SAS.state.border.opacity = parseInt(event.target.value, 10) || 100;
      syncBorderSection();
      commit({ stage: 'border', preview: true, controls: false });
    });
    $('#borderPageSelect').addEventListener('change', (event) => {
      SAS.state.border.pageIndex = parseInt(event.target.value, 10) || 0;
      commit({ stage: 'border', preview: true });
    });
    $('#borderSequence').addEventListener('change', (event) => {
      SAS.state.border.sequence = !!event.target.checked;
      commit({ stage: 'border', preview: true });
    });
    $('#borderFit').addEventListener('change', (event) => {
      SAS.state.border.fit = event.target.value;
      commit({ stage: 'border', preview: true });
    });
    $('#borderCustomOpacity').addEventListener('input', (event) => {
      SAS.state.border.customOpacity = parseInt(event.target.value, 10) || 100;
      syncBorderSection();
      commit({ stage: 'border', preview: true, controls: false });
    });

    /* --- guías */
    $$('[data-guide]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.guide;
        SAS.state.guides[key] = !SAS.state.guides[key];
        syncGuides();
      });
    });

    /* --- vista */
    $('#btnViewIn').addEventListener('click', () => setViewZoom(SAS.state.viewZoom * 1.2));
    $('#btnViewOut').addEventListener('click', () => setViewZoom(SAS.state.viewZoom / 1.2));
    $('#btnViewFit').addEventListener('click', () => {
      setViewZoom(1);
      const scroll = $('#stageScroll');
      if (scroll) scroll.scrollTo(0, 0);
    });
  }

  function bindCanvas() {
    const scroll = $('#stageScroll');
    if (!scroll) return;
    scroll.addEventListener('scroll', () => SAS.worlds.syncStageContext());
    scroll.addEventListener('pointerdown', onStagePointerDown);
    scroll.addEventListener('pointermove', onStagePointerMove);
    scroll.addEventListener('pointerup', onStagePointerUp);
    scroll.addEventListener('pointercancel', onStagePointerUp);
    scroll.addEventListener('wheel', onStageWheel, { passive: false });
    scroll.addEventListener('dblclick', (event) => {
      if (!SAS.state.source || event.target.closest('button')) return;
      // Doble clic: alterna zoom 100% / 200% conservando el punto pulsado.
      const st = SAS.state;
      zoomAt(event.clientX, event.clientY, st.zoom > 1.02 ? 1 : 2);
    });

    // Mantener el lienzo ajustado cuando cambia el tamaño de la ventana.
    const ro = new ResizeObserver(() => {
      if (SAS.state && SAS.state.source) SAS.worlds.syncStageSize();
    });
    ro.observe($('#stage'));
  }

  function bindPreview() {
    $$('[data-pv-tab]').forEach((tab) => {
      tab.addEventListener('click', () => {
        const st = SAS.state;
        if (st.pvTab === tab.dataset.pvTab) return;
        st.pvTab = tab.dataset.pvTab;
        syncPreviewChrome();
        renderPreviewAndPersist();
      });
    });

    $('#btnProfileCustomize').addEventListener('click', () => {
      const st = SAS.state;
      st.profileCustomizer = !st.profileCustomizer;
      syncPreviewChrome();
      if (st.profileCustomizer) {
        const input = $('#profileNameInput');
        if (input) setTimeout(() => { try { input.focus({ preventScroll: true }); input.select(); } catch (_) { /* ignore */ } }, 40);
      }
    });

    const nameInput = $('#profileNameInput');
    nameInput.addEventListener('input', () => {
      const st = SAS.state;
      st.profile.name = nameInput.value.slice(0, 22) || 'Jugador de Steam';
      syncAvatarSection();
      renderPreviewAndPersist();
    });
    const levelInput = $('#profileLevelInput');
    levelInput.addEventListener('input', () => {
      const st = SAS.state;
      const raw = parseInt(levelInput.value, 10);
      st.profile.level = Number.isFinite(raw) ? clamp(raw, 1, 999) : 1;
      syncAvatarSection();
      renderPreviewAndPersist();
    });
    levelInput.addEventListener('blur', () => { levelInput.value = String(clamp(Number(SAS.state.profile.level) || 1, 1, 999)); });

    // Nombre y nivel también editables desde la tarjeta 03 del panel izquierdo.
    const leftNameInput = $('#avatarNameInput');
    if (leftNameInput) {
      leftNameInput.addEventListener('input', () => {
        const st = SAS.state;
        st.profile.name = leftNameInput.value.slice(0, 22) || 'Jugador de Steam';
        syncPreviewChrome();
        renderPreviewAndPersist();
      });
      leftNameInput.addEventListener('blur', () => {
        if (!leftNameInput.value.trim()) leftNameInput.value = SAS.state.profile.name;
      });
    }
    const leftLevelInput = $('#avatarLevelInput');
    if (leftLevelInput) {
      leftLevelInput.addEventListener('input', () => {
        const st = SAS.state;
        const raw = parseInt(leftLevelInput.value, 10);
        st.profile.level = Number.isFinite(raw) ? clamp(raw, 1, 999) : 1;
        syncPreviewChrome();
        renderPreviewAndPersist();
      });
      leftLevelInput.addEventListener('blur', () => {
        leftLevelInput.value = String(clamp(Number(SAS.state.profile.level) || 1, 1, 999));
      });
    }

    $('#avatarSwatches').addEventListener('click', (event) => {
      const sw = event.target.closest('[data-avatar]');
      if (!sw) return;
      SAS.state.profile.avatar = sw.dataset.avatar;
      syncPreviewChrome();
      renderPreviewAndPersist();
    });

    $('#previewContent').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-showcase-size]');
      if (!btn) return;
      const size = btn.dataset.showcaseSize === '150' ? 150 : 192;
      // Editando Workshop, el ancho de la vista previa y la plantilla van juntos.
      if (SAS.template().family === 'workshop' && SAS.template().stripWidth !== size) {
        selectTemplate(`workshop${size}`);
        return;
      }
      if (SAS.state.showcaseSize === size) return;
      SAS.state.showcaseSize = size;
      renderPreviewAndPersist();
    });
  }

  function bindTopbar() {
    $('#btnHelp').addEventListener('click', openHelp);
    $('#btnNewProject').addEventListener('click', openNewProjectModal);
    $('#btnSettings').addEventListener('click', openSettings);
  }

  function bindShortcuts() {
    document.addEventListener('keydown', (event) => {
      const modalOpen = $('#modalRoot') && $('#modalRoot').children.length > 0;
      const target = event.target;
      const typing = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable);
      if (event.key === 'Escape' && !modalOpen && SAS.state && SAS.state.profileCustomizer) {
        SAS.state.profileCustomizer = false;
        syncPreviewChrome();
        return;
      }
      if (modalOpen || typing) return;
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
        event.preventDefault();
        if (typeof SAS.startExport === 'function') SAS.startExport();
        return;
      }
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === 'f' || event.key === 'F') {
        event.preventDefault();
        setViewZoom(1);
        const scroll = $('#stageScroll');
        if (scroll) scroll.scrollTo(0, 0);
      }
    });
  }

  function bindStudio() {
    bindTopbar();
    bindControls();
    bindCanvas();
    bindPreview();
    bindDropTargets();
    bindShortcuts();
  }

  /* --------------------------------------------------------------- exports API */
  SAS.ui = { setActive, paintRange, syncControls, syncTemplateBar, syncStatus };
  SAS.bindStudio = bindStudio;
  SAS.syncControls = syncControls;
  SAS.syncTemplateBar = syncTemplateBar;
  SAS.selectTemplate = selectTemplate;
  SAS.commit = commit;
  SAS.applyMainMedia = applyMainMedia;
  SAS.uploadMainFile = uploadMainFile;
  SAS.uploadBackgroundFile = uploadBackgroundFile;
  SAS.uploadBorderFile = uploadBorderFile;
  SAS.loadDemo = loadDemo;
  SAS.openHelp = openHelp;
  SAS.openSettings = openSettings;
  SAS.setViewZoom = setViewZoom;
})();
