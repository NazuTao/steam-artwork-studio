/* ==========================================================================
   Steam Artwork Studio · app.js
   Estimacion de peso en vivo, exportacion con progreso y descarga, tarjetas
   de salida, panel de notas y arranque de la aplicacion.
   ========================================================================== */
(function () {
  'use strict';

  const SAS = window.SAS;
  const { $, $$, clamp, esc } = SAS;

  let estimateAbort = null;
  let estimateToken = 0;
  let cardsSig = null;

  const POLL_MS = 300;

  /* ------------------------------------------------------------- auxiliares */
  function state() { return SAS.state; }
  function currentKey() {
    const st = state();
    return st && st.source ? SAS.specKey() : '';
  }
  function plural(n, one, many) { return n === 1 ? one : many; }
  function limitLabel(o) {
    const limit = Number(o.limit || state().config.maxArtworkBytes);
    return o.budgeted ? `Límite ${(limit / 1e6).toFixed(2).replace('.', ',')} MB` : 'Sin límite de peso';
  }
  const PRIORITY_LABEL = { quality: 'Calidad', balanced: 'Equilibrado', fps: 'Más FPS' };
  function priorityLabel(key) {
    return PRIORITY_LABEL[key] || 'Equilibrado';
  }
  function estimateParamsText(o) {
    if (o.format === 'GIF') {
      const p = o.params || {};
      const parts = [`${p.fps || 10} fps`, `${p.colors || 256} colores`];
      if (p.priority) parts.push(priorityLabel(p.priority));
      parts.push(SAS.fmtDuration(p.duration || 0));
      return parts.join(' · ');
    }
    if (o.compressed) return `PNG cuantizado · ${(o.params || {}).colors || '—'} colores`;
    return 'PNG sin pérdidas';
  }
  function barHTML(o, width) {
    if (!o.budgeted) return '<div class="out-bar" style="visibility:hidden"><span style="width:0%"></span></div>';
    return `<div class="out-bar"><span style="width:${width.toFixed(1)}%"></span></div>`;
  }

  /* ============================================================== tarjetas */
  function emptyCardsHTML() {
    return `
      <div class="exports-empty">
        ${SAS.icon('layers')}
        <div><strong>Aún no hay nada que exportar</strong>Sube un render o prueba una demo y aquí verás el peso estimado de cada archivo antes de exportarlo.</div>
      </div>`;
  }

  function loadingCardsHTML() {
    return `
      <div class="exports-loading"><span class="spinner"></span><span>Calculando el peso de cada salida…</span></div>`;
  }

  function errorCardsHTML() {
    const st = state();
    return `
      <div class="exports-empty">
        ${SAS.icon('alert')}
        <div><strong>No se pudo calcular la estimación</strong>${esc(st.estimateError || 'Error desconocido.')}
          <div style="margin-top:8px"><button class="btn btn--soft btn--xs" type="button" data-retry-estimate>${SAS.icon('refresh')}Reintentar</button></div>
        </div>
      </div>`;
  }

  function estimateCard(o) {
    const limit = Number(o.limit || state().config.maxArtworkBytes);
    const budgeted = !!o.budgeted;
    let cls = 'is-ok';
    let iconName = 'check';
    let stateText = budgeted ? 'Cabe en 5 MB' : 'Calidad completa';
    if (budgeted && (o.willCompress || o.bytes > limit * 1.02)) {
      cls = 'is-warn';
      iconName = 'sparkles';
      stateText = 'Se comprimirá al exportar';
    } else if (o.compressed) {
      cls = 'is-warn';
      iconName = 'sparkles';
      stateText = 'PNG optimizado';
    }
    const ratio = budgeted ? clamp((o.bytes / limit) * 100, 2.5, 100) : 0;
    const params = estimateParamsText(o);
    const limitTxt = limitLabel(o);
    return `
      <article class="out-card ${cls}" title="${esc(o.filename)}">
        <div class="out-top">
          <span class="out-name" title="${esc(o.filename)}">${esc(o.filename)}</span>
          <span class="out-format">${esc(o.format)}</span>
        </div>
        <div class="out-size-row">
          <span class="out-dims">${o.width} × ${o.height} px</span>
          <span class="out-size is-approx" title="Peso estimado">≈ ${SAS.fmtMB(o.bytes)}</span>
        </div>
        ${barHTML(o, ratio)}
        <div class="out-foot">
          <span class="out-state">${SAS.icon(iconName)}${esc(stateText)}</span>
          <span class="out-limit" title="${o.approximate ? 'Peso estimado · ' : ''}${esc(limitTxt)}">${esc(limitTxt)}</span>
        </div>
        <div class="out-params" title="${esc(params)}">${esc(params)}</div>
      </article>`;
  }

  function resultCard(o) {
    const limit = Number(o.limit || state().config.maxArtworkBytes);
    const budgeted = !!o.budgeted;
    const over = budgeted && Number(o.bytes) > limit;
    const pngQuant = o.format === 'PNG' && o.compressed;
    const cls = over ? 'is-over' : pngQuant ? 'is-warn' : 'is-ok';
    const iconName = over ? 'alert' : pngQuant ? 'sparkles' : 'check';
    const stateText = over ? 'Supera los 5 MB' : pngQuant ? 'PNG optimizado' : 'Listo para subir';
    const ratio = budgeted ? clamp((o.bytes / limit) * 100, 2.5, 100) : 0;
    const params = o.paramsText || '';
    return `
      <article class="out-card out-card--result ${cls}" title="${esc(o.filename)} · ${esc(limitLabel(o))}">
        <div class="out-top">
          <div class="out-thumb"><img src="${esc(o.url)}" alt="Vista de ${esc(o.filename)}" loading="lazy" draggable="false"></div>
          <span class="out-name" title="${esc(o.filename)}">${esc(o.filename)}</span>
          <span class="out-format">${esc(o.format)}</span>
        </div>
        <div class="out-size-row">
          <span class="out-dims">${o.width} × ${o.height} px</span>
          <span class="out-size">${SAS.fmtMB(o.bytes)}</span>
        </div>
        ${barHTML(o, ratio)}
        <div class="out-foot">
          <span class="out-state">${SAS.icon(iconName)}${esc(stateText)}</span>
          <a class="out-dl" href="${esc(o.url)}" download="${esc(o.filename)}" title="Descargar ${esc(o.filename)}">${SAS.icon('download')}${esc(o.format)}</a>
        </div>
        <div class="out-params" title="${esc(params)}">${esc(params)}</div>
      </article>`;
  }

  function renderExportCards() {
    const st = state();
    const host = $('#exportCards');
    if (!host || !st) return;
    const key = currentKey();
    const tpl = SAS.template();
    let sig = 'loading';
    let html = '';
    let single = true;

    // Un resultado exportado solo se muestra mientras coincide con los ajustes
    // actuales; al cambiar de modo se vuelve a la estimación.
    const showResult = !!st.exportResult && st.exportKey === key;
    if (showResult) {
      sig = 'res:' + st.exportResult.jobId;
      single = st.exportResult.outputs.length === 1;
      html = st.exportResult.outputs.map(resultCard).join('');
    } else if (!st.source) {
      sig = 'empty';
      html = emptyCardsHTML();
    } else if (st.estimate && st.estimate.template === tpl.key) {
      sig = 'est:' + st.estimateKey + ':' + st.estimate.outputs.length;
      single = st.estimate.outputs.length === 1;
      html = st.estimate.outputs.map(estimateCard).join('');
    } else if (st.estimateError && !st.estimatePending) {
      sig = 'err:' + key + ':' + st.estimateError;
      html = errorCardsHTML();
    } else {
      sig = 'loading:' + key;
      html = loadingCardsHTML();
    }

    if (sig !== cardsSig) {
      cardsSig = sig;
      host.innerHTML = html;
    }
    host.classList.toggle('is-single', single);
    const stale = !!st.source && !showResult && !(st.estimate && st.estimateKey === key);
    host.classList.toggle('is-pending', stale && !!st.estimate && !st.estimateError);
  }

  /* =============================================================== panel lado */
  function renderExportSide() {
    const st = state();
    const host = $('#exportSide');
    if (!host || !st) return;
    const key = currentKey();
    const tpl = SAS.template();
    let html = '';

    if (st.exporting && st.exportProgress) {
      const pct = clamp(Math.round(st.exportProgress.percent || 0), 0, 100);
      html = `
        <div class="side-title">${SAS.icon('clock')}Exportando…</div>
        <ul class="side-notes">
          <li>${esc(st.exportProgress.message || 'Preparando la exportación…')}</li>
          <li>No cierres esta pestaña: el progreso es ${pct}%.</li>
          <li>Al terminar, el ZIP se descargará automáticamente.</li>
        </ul>
        <div class="side-tips">
          <span class="side-tip">${SAS.icon('archive')}ZIP automático</span>
          <span class="side-tip">${SAS.icon('lock')}100% local</span>
        </div>`;
    } else if (st.exportResult) {
      const r = st.exportResult;
      const n = r.outputs.length;
      const fresh = st.exportKey === key;
      const warnings = Array.isArray(r.warnings) ? r.warnings : [];
      html += `<div class="side-success">${SAS.icon('check')}<span>¡Exportación completada! ${n} ${plural(n, 'archivo', 'archivos')} · ${SAS.fmtMB(r.totalBytes)} · ${r.outputMode === 'animated' ? 'GIF animado' : 'PNG estático'}</span></div>`;
      warnings.forEach((w) => { html += `<div class="side-warn">${SAS.icon('alert')}<span>${esc(w)}</span></div>`; });
      if (!fresh) {
        html += `<div class="side-warn">${SAS.icon('alert')}<span>Cambiaste parámetros después de exportar. Pulsa <strong>Exportar</strong> para actualizar los archivos.</span></div>`;
      }
      html += `
        <div class="side-title">${SAS.icon('folder')}Carpeta de salida</div>
        <div class="side-meta">data/exports/${esc(r.folderName)}</div>
        <div class="side-title">${SAS.icon('info')}Siguiente paso</div>
        <ul class="side-notes">
          <li>El ZIP se guardó en tus Descargas; también puedes bajar archivos sueltos desde cada tarjeta. La carpeta local es temporal: se borra al cerrar la app.</li>
          <li>Sube cada archivo manualmente en tu perfil de Steam con el mismo nombre.</li>
          <li>Recuerda: el watermark de la vista previa no existe en estos archivos.</li>
        </ul>
        <div class="side-tips">
          <span class="side-tip">${SAS.icon('check')}Sin watermark</span>
          <span class="side-tip">${SAS.icon('lock')}100% local</span>
        </div>`;
    } else if (!st.source) {
      html = `
        <div class="side-title">${SAS.icon('sparkles')}Consejos rápidos</div>
        <ul class="side-notes">
          <li>Sube un render PNG, JPG, GIF o vídeo MP4/WebM, o prueba una demo.</li>
          <li>Elige la plantilla de Steam en la barra superior.</li>
          <li>Ajusta zoom, fondo y bordes con la estimación de peso en vivo.</li>
          <li>Exporta: ZIP y carpeta local con los nombres exactos de Steam.</li>
        </ul>
        <div class="side-tips">
          <span class="side-tip">${SAS.icon('lock')}100% local</span>
          <span class="side-tip">${SAS.icon('check')}Sin subida automática</span>
          <span class="side-tip">${SAS.icon('archive')}&lt; 5 MB por artwork</span>
        </div>`;
    } else if (st.estimate && st.estimate.template === tpl.key) {
      const est = st.estimate;
      const notes = Array.isArray(est.notes) ? est.notes.slice() : [];
      const fresh = st.estimateKey === key;
      if (!notes.length) notes.push('PNG sin pérdidas siempre que cada archivo quepa en 5 MB.');
      html += `<div class="side-title">${SAS.icon('sparkles')}Estimación en vivo</div>`;
      html += `<ul class="side-notes">${notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>`;
      if (est.animated) {
        html += `<div class="side-meta">Loop ${SAS.fmtDuration(est.loopDuration || 0)} · ${est.baseFrames || 0} frames base · ${est.baseFps || 10} fps base · objetivo ${est.targetFps || 10} fps · ${esc(priorityLabel(est.gifPriority || 'balanced'))}</div>`;
      } else {
        html += `<div class="side-meta">Salida PNG · ${est.outputs.length} ${plural(est.outputs.length, 'archivo', 'archivos')}</div>`;
      }
      if (!fresh) html += `<div class="side-warn">${SAS.icon('clock')}<span>Actualizando la estimación con los últimos cambios…</span></div>`;
      html += `
        <div class="side-tips">
          <span class="side-tip">${SAS.icon('image')}Watermark solo en la vista previa</span>
          <span class="side-tip">${SAS.icon('archive')}ZIP al exportar</span>
          <span class="side-tip">${SAS.icon('lock')}100% local</span>
        </div>`;
    } else if (st.estimateError && !st.estimatePending) {
      html = `
        <div class="side-title">${SAS.icon('alert')}Sin estimación</div>
        <div class="side-warn">${SAS.icon('alert')}<span>${esc(st.estimateError)}</span></div>
        <ul class="side-notes"><li>Puedes reintentar la estimación o exportar directamente.</li></ul>`;
    } else {
      html = `
        <div class="side-title">${SAS.icon('clock')}Calculando…</div>
        <ul class="side-notes"><li>Midiendo el peso de cada salida con los ajustes actuales.</li><li>En GIF animado se muestrean frames para estimar el resultado comprimido.</li></ul>`;
    }
    host.innerHTML = html;
  }

  /* ============================================================= barra inferior */
  function updateExportBar() {
    const st = state();
    if (!st) return;
    const key = currentKey();
    const est = st.estimate;
    const estFresh = !!(est && st.estimateKey === key);
    const r = st.exportResult;
    const summary = $('#exportSummary');
    const btnExport = $('#btnExport');
    const btnLabel = $('#btnExportLabel');
    const btnZip = $('#btnZip');
    const btnFolder = $('#btnOpenFolder');
    const dock = $('#exportDock');

    if (dock) dock.classList.toggle('is-exporting', !!st.exporting);

    let text = 'Sin render';
    let cls = '';
    if (!st.source) {
      text = 'Sin render';
    } else if (st.exporting) {
      const pct = clamp(Math.round((st.exportProgress && st.exportProgress.percent) || 0), 0, 100);
      text = `Exportando… ${pct}%`;
      cls = 'is-warn';
    } else if (r) {
      const n = r.outputs.length;
      const fresh = st.exportKey === key;
      text = `${n} ${plural(n, 'archivo', 'archivos')} · ${SAS.fmtMB(r.totalBytes)} · ${fresh ? 'listo' : 'hay cambios sin exportar'}`;
      cls = fresh ? 'is-ok' : 'is-warn';
    } else if (st.estimateError && !st.estimatePending) {
      text = 'No se pudo estimar el peso';
      cls = 'is-warn';
    } else if (estFresh) {
      const n = est.outputs.length;
      const total = est.outputs.reduce((acc, o) => acc + Number(o.bytes || 0), 0);
      const willCompress = est.outputs.some((o) => o.budgeted && (o.willCompress || o.bytes > Number(o.limit || 5e6) * 1.02));
      text = `${n} ${plural(n, 'archivo', 'archivos')} · ${est.animated ? '≈ ' : ''}${SAS.fmtMB(total)} · ${est.animated ? 'GIF animado' : 'PNG estático'}`;
      if (willCompress) text += ' · se comprimirá al exportar';
      cls = willCompress ? 'is-warn' : 'is-ok';
    } else {
      text = 'Calculando peso…';
    }
    if (summary) {
      summary.textContent = text;
      summary.classList.toggle('is-ok', cls === 'is-ok');
      summary.classList.toggle('is-warn', cls === 'is-warn');
    }

    const mode = SAS.effectiveMode();
    if (btnExport) btnExport.disabled = !st.source || !!st.exporting;
    if (btnLabel) {
      if (st.exporting) btnLabel.textContent = 'Exportando…';
      else if (!st.source) btnLabel.textContent = 'Exportar';
      else btnLabel.textContent = `Exportar ${SAS.modeShort(mode)}`;
    }
    if (btnExport) btnExport.title = st.source ? 'Generar los archivos finales y descargar el ZIP' : 'Primero carga un render';
    if (btnZip) btnZip.disabled = !(r && r.jobId) || !!st.exporting;
    if (btnFolder) btnFolder.disabled = !(r && r.jobId) || !!st.exporting;
  }

  function paintProgress() {
    const st = state();
    const wrap = $('#exportProgressWrap');
    if (!wrap || !st) return;
    const prog = st.exporting && st.exportProgress ? st.exportProgress : null;
    wrap.hidden = !prog;
    if (!prog) return;
    const pct = clamp(Math.round(prog.percent || 0), 0, 100);
    const msg = $('#exportProgressMessage');
    if (msg) { msg.textContent = prog.message || 'Exportando…'; msg.title = msg.textContent; }
    const pctEl = $('#exportProgressPercent');
    if (pctEl) pctEl.textContent = `${pct}%`;
    const fill = $('#exportProgressFill');
    if (fill) fill.style.width = `${pct}%`;
  }

  let sideTimer = null;

  function flushSideNow() {
    if (sideTimer != null) {
      clearTimeout(sideTimer);
      sideTimer = null;
    }
    renderExportSide();
  }

  function renderExport() {
    if (!state()) return;
    flushSideNow();
    renderExportCards();
    updateExportBar();
    paintProgress();
  }
  SAS.renderExport = renderExport;

  /** Cambios de spec (arrastre, rueda, sliders): tarjetas y resumen al
   *  instante; el panel lateral se repinta como mucho ~10 veces por segundo. */
  function handleSpecChanged() {
    const st = state();
    if (!st) return;
    renderExportCards();
    updateExportBar();
    if (sideTimer != null) return;
    sideTimer = setTimeout(() => {
      sideTimer = null;
      renderExportSide();
    }, 95);
  }
  SAS.handleSpecChanged = handleSpecChanged;

  /* ================================================================ estimación */
  function cancelEstimate() {
    estimateToken += 1;
    if (estimateAbort) {
      try { estimateAbort.abort(); } catch (_) { /* ignore */ }
      estimateAbort = null;
    }
  }

  async function runEstimate() {
    const st = state();
    if (!st) return;
    if (!st.source) {
      cancelEstimate();
      st.estimate = null;
      st.estimateKey = '';
      st.estimatePending = false;
      st.estimateError = null;
      st.exportResult = null;
      st.exportKey = '';
      st.exportJobId = null;
      renderExport();
      return;
    }
    const spec = SAS.buildSpec();
    const key = SAS.specKey(spec);
    if (st.estimate && st.estimateKey === key && !st.estimateError && !st.estimatePending) {
      handleSpecChanged();
      return;
    }
    cancelEstimate();
    const controller = new AbortController();
    estimateAbort = controller;
    const token = estimateToken;
    st.estimatePending = true;
    st.estimateError = null;
    handleSpecChanged();
    try {
      const res = await SAS.api('/api/estimate', { method: 'POST', json: spec, signal: controller.signal });
      if (token !== estimateToken) return;
      st.estimate = res;
      st.estimateKey = key;
      st.estimatePending = false;
      st.estimateError = null;
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (token !== estimateToken) return;
      st.estimatePending = false;
      st.estimateError = (err && err.message) || 'No se pudo calcular la estimación.';
    }
    if (estimateAbort === controller) estimateAbort = null;
    renderExport();
  }

  const debouncedEstimate = SAS.debounce(() => { runEstimate(); }, 450);

  /** Punto de entrada desde el editor: debounce + limpieza inmediata si no hay render. */
  SAS.scheduleEstimate = function scheduleEstimate() {
    const st = state();
    if (!st) return;
    if (!st.source) {
      debouncedEstimate.cancel();
      debouncedEstimate.flush();
      return;
    }
    handleSpecChanged();
    debouncedEstimate();
  };

  SAS.onNewProject = function onNewProject() {
    const st = state();
    st.exportToken += 1;
    st.exporting = false;
    st.exportProgress = null;
    st.exportResult = null;
    st.exportKey = '';
    st.exportJobId = null;
    st.exportError = null;
    debouncedEstimate.cancel();
    cancelEstimate();
    st.estimate = null;
    st.estimateKey = '';
    st.estimatePending = false;
    st.estimateError = null;
    cardsSig = null;
    renderExport();
  };

  /* ================================================================== exportar */
  function finishExportError(message) {
    const st = state();
    st.exporting = false;
    st.exportProgress = null;
    st.exportError = message || 'No se pudo exportar.';
    cardsSig = null;
    renderExport();
    SAS.toast(st.exportError, 'error', 6500);
  }

  function finishExportDone(job, jobId, key, token) {
    const st = state();
    if (token !== st.exportToken) return;
    const result = { ...(job.result || {}), jobId };
    st.exporting = false;
    st.exportProgress = null;
    st.exportError = null;
    st.exportResult = result;
    st.exportKey = key;
    st.exportJobId = jobId;
    cardsSig = null;
    renderExport();
    const n = (result.outputs || []).length;
    if (result.zipUrl) SAS.triggerDownload(result.zipUrl, result.zipName || 'steam_artwork.zip');
    SAS.toast(`¡Exportación lista! ${n} ${plural(n, 'archivo', 'archivos')} · ${SAS.fmtMB(result.totalBytes)}. Descargando ZIP…`, 'ok', 5200);
    const warnings = Array.isArray(result.warnings) ? result.warnings : [];
    if (warnings.length) {
      setTimeout(() => SAS.toast(warnings[0], 'warn', 6500), 500);
    }
  }

  async function pollExport(jobId, token) {
    const st = state();
    let failures = 0;
    while (token === st.exportToken && st.exporting) {
      await SAS.sleep(POLL_MS);
      if (token !== st.exportToken) return;
      let job;
      try {
        job = await SAS.api(`/api/export/${jobId}`);
      } catch (err) {
        failures += 1;
        if (failures >= 5) {
          finishExportError(err.message || 'Se perdió la conexión con el servidor local.');
          return;
        }
        continue;
      }
      if (token !== st.exportToken) return;
      failures = 0;
      st.exportProgress = { percent: Number(job.progress) || 0, message: job.message || 'Exportando…' };
      renderExport();
      if (job.status === 'done' && job.result) {
        finishExportDone(job, jobId, st.exportingKey, token);
        return;
      }
      if (job.status === 'error') {
        finishExportError(job.error || 'Error al exportar.');
        return;
      }
    }
  }

  async function startExport() {
    const st = state();
    if (!st || !st.source || st.exporting) return;
    if (estimateAbort) {
      // Si había una estimación en curso, se deja terminar o cancelar sin afectar al export.
      debouncedEstimate.cancel();
    }
    const spec = SAS.buildSpec();
    const key = SAS.specKey(spec);
    st.exportToken += 1;
    const token = st.exportToken;
    st.exporting = true;
    st.exportingKey = key;
    st.exportError = null;
    st.exportJobId = null;
    st.exportResult = null;
    st.exportProgress = { percent: 0, message: 'Enviando trabajo al servidor local…' };
    cardsSig = null;
    renderExport();
    try {
      const res = await SAS.api('/api/export', { method: 'POST', json: spec });
      if (token !== st.exportToken) return;
      st.exportJobId = res.jobId;
      st.exportProgress = { percent: 1, message: 'Trabajo aceptado. Preparando archivos…' };
      renderExport();
      await pollExport(res.jobId, token);
    } catch (err) {
      if (token !== st.exportToken) return;
      finishExportError((err && err.message) || 'No se pudo iniciar la exportación.');
    }
  }
  SAS.startExport = startExport;

  async function openExportFolder() {
    const st = state();
    const r = st.exportResult;
    if (!r || !r.jobId) return;
    try {
      const res = await SAS.api(`/api/open-folder/${r.jobId}`, { method: 'POST' });
      SAS.toast(`Carpeta abierta: ${res.folderName || r.folderName}`, 'ok', 3500);
    } catch (err) {
      SAS.toast((err && err.message) || 'No se pudo abrir la carpeta.', 'error', 5200);
    }
  }

  function bindExportUI() {
    $('#btnExport').addEventListener('click', startExport);
    $('#btnZip').addEventListener('click', () => {
      const r = state().exportResult;
      if (!r || !r.zipUrl) return;
      SAS.triggerDownload(r.zipUrl, r.zipName || 'steam_artwork.zip');
      SAS.toast('Descargando de nuevo el ZIP de la última exportación…', 'info', 3200);
    });
    $('#btnOpenFolder').addEventListener('click', openExportFolder);

    // Reintento de estimación desde la tarjeta de error.
    $('#exportCards').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-retry-estimate]');
      if (!btn) return;
      debouncedEstimate.cancel();
      runEstimate();
    });

    window.addEventListener('beforeunload', (event) => {
      if (state() && state().exporting) {
        event.preventDefault();
        event.returnValue = '';
      }
    });
  }

  /* ==================================================================== arranque */
  async function boot() {
    if (!$('#app')) return;
    let config;
    try {
      config = await SAS.api('/api/config');
    } catch (err) {
      SAS.toast((err && err.message) || 'No se pudo cargar la configuración.', 'error', 8000);
      return;
    }
    const st = SAS.createState(config);
    SAS.state = st;

    SAS.syncTemplateBar();
    SAS.bindStudio();
    bindExportUI();
    SAS.worlds.renderStage();
    SAS.worlds.renderPreview();
    SAS.syncControls();
    renderExport();
    if (typeof ResizeObserver !== 'undefined') {
      // El primer render ocurre antes de que el layout esté asentado.
      requestAnimationFrame(() => {
        if (st.source) SAS.worlds.syncStageSize();
      });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
