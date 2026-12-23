(() => {
  'use strict';

  const POLL_INTERVAL_MS = 700;
  const MAX_POLL_FAILURES = 5;
  const ACTIVE_STATUSES = new Set(['queued', 'downloading', 'converting']);
  const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const ICON_MUSIC =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>';

  const STATUS_LABELS = {
    queued: 'En cola…',
    downloading: 'Descargando audio…',
    converting: 'Convirtiendo a MP3…',
    finished: '¡Listo! Tu MP3 está preparado',
    error: 'No se pudo convertir el video',
  };

  const STAGE_ANNOUNCEMENTS = {
    queued: 'Tu video está en cola.',
    obtaining: 'Obteniendo información del video.',
    downloading: 'Descargando el audio del video.',
    converting: 'Convirtiendo el audio a MP3.',
  };

  function byId(id) {
    const element = document.getElementById(id);
    if (!element) throw new Error(`Falta el elemento #${id} en la página.`);
    return element;
  }

  const els = {
    form: byId('convert-form'),
    input: byId('url-input'),
    pasteBtn: byId('paste-btn'),
    submitBtn: byId('submit-btn'),
    submitLabel: byId('submit-label'),
    formError: byId('form-error'),
    formErrorText: byId('form-error-text'),
    jobPanel: byId('job-panel'),
    jobBadge: byId('job-badge'),
    jobStatus: byId('job-status'),
    jobTitle: byId('job-title'),
    jobPct: byId('job-pct'),
    progressWrap: byId('progress-wrap'),
    progressBar: byId('progress-bar'),
    jobError: byId('job-error'),
    jobResult: byId('job-result'),
    audio: byId('job-audio'),
    downloadLink: byId('download-link'),
    newBtn: byId('new-btn'),
    historySection: byId('history-section'),
    historyList: byId('history-list'),
    srStatus: byId('sr-status'),
  };

  let activeJobId = null;
  let pollTimer = null;
  let pollFailures = 0;
  let lastAnnouncement = '';

  // ------------------------------------------------------------ utilidades

  function announce(message) {
    if (!message || message === lastAnnouncement) return;
    lastAnnouncement = message;
    els.srStatus.textContent = message;
  }

  function showFormError(message) {
    els.formErrorText.textContent = message;
    els.formError.hidden = false;
  }

  function clearFormError() {
    els.formError.hidden = true;
    els.formErrorText.textContent = '';
  }

  function setBusy(busy) {
    els.submitBtn.disabled = busy;
    els.pasteBtn.disabled = busy;
    els.input.disabled = busy;
    els.submitBtn.classList.toggle('is-loading', busy);
    els.submitBtn.setAttribute('aria-busy', String(busy));
    els.submitLabel.textContent = busy ? 'Procesando…' : 'Convertir a MP3';
  }

  function scrollToPanel() {
    els.jobPanel.scrollIntoView({
      block: 'nearest',
      behavior: REDUCED_MOTION ? 'auto' : 'smooth',
    });
  }

  async function requestJson(url, options) {
    let response;
    try {
      response = await fetch(url, options);
    } catch (_) {
      throw new Error('No se pudo conectar con la aplicación. Comprueba que el servidor siga encendido.');
    }

    let data = null;
    try {
      data = await response.json();
    } catch (_) {
      // Respuesta sin JSON (por ejemplo, un error del servidor).
    }

    if (!response.ok) {
      throw new Error((data && data.error) || 'Ocurrió un error inesperado. Inténtalo de nuevo.');
    }
    return data;
  }

  // -------------------------------------------------------------- interfaz

  function renderJob(job) {
    const status = STATUS_LABELS[job.status] ? job.status : 'queued';
    const title = typeof job.title === 'string' ? job.title.trim() : '';

    els.jobPanel.hidden = false;
    els.jobPanel.dataset.state = status;
    els.jobBadge.dataset.state = status;

    // Mientras yt-dlp obtiene los datos del video todavía no hay título.
    const obtaining = status === 'downloading' && !title;
    els.jobStatus.textContent = obtaining ? 'Obteniendo información…' : STATUS_LABELS[status];
    els.jobTitle.textContent =
      title ||
      (status === 'error'
        ? 'No se pudo descargar el video'
        : status === 'queued'
          ? 'Preparando la descarga…'
          : 'Obteniendo información del video…');

    let percent = 0;
    if (status === 'finished') {
      percent = 100;
    } else if (status === 'downloading' || status === 'converting') {
      percent = Math.max(0, Math.min(100, Number(job.progress) || 0));
    }

    const indeterminate = status === 'queued' || (status === 'downloading' && percent <= 0);
    els.progressWrap.classList.toggle('is-indeterminate', indeterminate);
    els.progressWrap.classList.toggle('is-done', status === 'finished');
    els.progressWrap.classList.toggle('is-hidden', status === 'error');
    els.progressWrap.setAttribute('aria-valuenow', String(Math.round(percent)));
    els.progressBar.style.width = `${percent}%`;

    if (status === 'error' || indeterminate) {
      els.jobPct.hidden = true;
    } else {
      els.jobPct.hidden = false;
      els.jobPct.textContent = `${Math.round(percent)}%`;
    }

    const isError = status === 'error';
    els.jobError.hidden = !isError;
    els.jobError.textContent = isError
      ? job.error || 'Ocurrió un error al procesar el video.'
      : '';

    const isFinished = status === 'finished';
    els.jobResult.hidden = !isFinished;

    if (isFinished) {
      const id = encodeURIComponent(job.id);
      const audioUrl = `/api/jobs/${id}/audio`;
      if (els.audio.getAttribute('src') !== audioUrl) {
        els.audio.setAttribute('src', audioUrl);
        els.audio.load();
      }
      els.downloadLink.setAttribute('href', `/api/jobs/${id}/file`);
      els.downloadLink.setAttribute('download', job.filename || 'audio.mp3');
    } else if (els.audio.hasAttribute('src')) {
      els.audio.removeAttribute('src');
      els.audio.load();
    }

    if (isFinished) {
      announce('Conversión terminada. Ya puedes reproducir o descargar tu MP3.');
    } else if (isError) {
      announce('La conversión falló.');
    } else {
      announce(STAGE_ANNOUNCEMENTS[obtaining ? 'obtaining' : status] || '');
    }
  }

  function renderHistory(jobs) {
    els.historyList.replaceChildren();
    const recent = jobs.slice(0, 8);
    els.historySection.hidden = recent.length === 0;

    for (const job of recent) {
      const item = document.createElement('li');
      item.className = 'history__item';

      const icon = document.createElement('span');
      icon.className = 'history__icon';
      icon.setAttribute('aria-hidden', 'true');
      icon.innerHTML = ICON_MUSIC;

      const text = document.createElement('div');
      text.className = 'history__text';

      const label = (typeof job.title === 'string' && job.title.trim()) || 'Video de YouTube';

      const title = document.createElement('p');
      title.className = 'history__title';
      title.textContent = label;
      title.title = label;

      const sub = document.createElement('p');
      sub.className = 'history__sub';

      text.append(title, sub);
      item.append(icon, text);

      if (job.status === 'finished') {
        sub.textContent = 'MP3 · listo para descargar';

        const link = document.createElement('a');
        link.className = 'btn btn--soft btn--small';
        link.href = `/api/jobs/${encodeURIComponent(job.id)}/file`;
        link.setAttribute('download', job.filename || 'audio.mp3');
        link.textContent = 'Descargar';
        link.setAttribute('aria-label', `Descargar ${label} en MP3`);
        item.append(link);
      } else if (job.status === 'error') {
        sub.textContent = 'No se pudo convertir';
        item.classList.add('history__item--error');

        const tag = document.createElement('span');
        tag.className = 'history__tag history__tag--error';
        tag.textContent = 'Error';
        item.append(tag);
      } else {
        sub.textContent = 'En proceso…';

        const tag = document.createElement('span');
        tag.className = 'history__tag';
        tag.textContent = 'En proceso';
        item.append(tag);
      }

      els.historyList.append(item);
    }
  }

  // ------------------------------------------------------------- sondeo

  function schedulePoll(jobId) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(() => pollJob(jobId), POLL_INTERVAL_MS);
  }

  async function pollJob(jobId) {
    if (activeJobId !== jobId) return;
    try {
      const job = await requestJson(`/api/jobs/${encodeURIComponent(jobId)}`);
      if (activeJobId !== jobId) return;
      pollFailures = 0;
      renderJob(job);
      if (ACTIVE_STATUSES.has(job.status)) {
        schedulePoll(jobId);
      } else {
        completeJob(job);
      }
    } catch (error) {
      if (activeJobId !== jobId) return;
      pollFailures += 1;
      if (pollFailures >= MAX_POLL_FAILURES) {
        const failedJob = {
          id: jobId,
          status: 'error',
          error:
            error.message ||
            'Se perdió la conexión con la aplicación. Recarga la página para ver si el MP3 terminó.',
        };
        renderJob(failedJob);
        completeJob(failedJob);
      } else {
        schedulePoll(jobId);
      }
    }
  }

  function completeJob(job) {
    activeJobId = null;
    clearTimeout(pollTimer);
    pollTimer = null;
    setBusy(false);

    if (job.status === 'finished') {
      // Lleva el foco a la acción principal para usuarios de teclado.
      els.downloadLink.focus({ preventScroll: true });
      scrollToPanel();
    } else {
      els.input.focus({ preventScroll: true });
    }

    refreshHistory();
  }

  async function refreshHistory() {
    try {
      const data = await requestJson('/api/jobs');
      const jobs = Array.isArray(data.jobs) ? data.jobs : [];
      renderHistory(jobs.filter((job) => job.id !== activeJobId));
    } catch (_) {
      // El historial es opcional: si falla, no interrumpimos al usuario.
    }
  }

  // ------------------------------------------------------------ eventos

  els.form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (activeJobId) return;

    const url = els.input.value.trim();
    if (!url) {
      showFormError('Pega un enlace de YouTube para empezar.');
      els.input.focus();
      return;
    }

    clearFormError();
    lastAnnouncement = '';
    pollFailures = 0;
    setBusy(true);

    try {
      const job = await requestJson('/api/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ url }),
      });
      activeJobId = job.id;
      els.input.value = '';
      renderJob(job);
      scrollToPanel();
      if (ACTIVE_STATUSES.has(job.status)) {
        schedulePoll(job.id);
      } else {
        completeJob(job);
      }
    } catch (error) {
      setBusy(false);
      showFormError(error.message);
      els.input.focus();
    }
  });

  els.input.addEventListener('input', clearFormError);

  els.pasteBtn.addEventListener('click', async () => {
    if (!navigator.clipboard || typeof navigator.clipboard.readText !== 'function') {
      els.input.focus();
      showFormError('Tu navegador no permite pegar automáticamente. Usa Ctrl+V en el campo de texto.');
      return;
    }
    try {
      const text = (await navigator.clipboard.readText()).trim();
      if (!text) {
        showFormError('El portapapeles está vacío. Copia primero el enlace del video.');
        return;
      }
      els.input.value = text;
      clearFormError();
      els.input.focus();
    } catch (_) {
      els.input.focus();
      showFormError('No se pudo leer el portapapeles. Pega el enlace con Ctrl+V.');
    }
  });

  els.newBtn.addEventListener('click', () => {
    els.input.focus();
    els.form.scrollIntoView({
      block: 'center',
      behavior: REDUCED_MOTION ? 'auto' : 'smooth',
    });
  });

  // ------------------------------------------------------------ inicio

  async function init() {
    try {
      const data = await requestJson('/api/jobs');
      const jobs = Array.isArray(data.jobs) ? data.jobs : [];
      const active = jobs.find((job) => ACTIVE_STATUSES.has(job.status));

      if (active) {
        activeJobId = active.id;
        pollFailures = 0;
        setBusy(true);
        renderJob(active);
        schedulePoll(active.id);
      }

      renderHistory(jobs.filter((job) => job.id !== activeJobId));
    } catch (_) {
      // Si el servidor no responde al cargar, el formulario mostrará el error
      // correspondiente cuando el usuario intente convertir un enlace.
    }
  }

  init();
})();
