import { VideoRTC } from '/vendor/video-rtc.js';

class TapoPlayer extends VideoRTC {
  constructor() {
    super();
    this.onStatusChange = null;
  }

  oninit() {
    super.oninit();
    this.video.controls = false;
    this.video.muted = true;
    this.video.autoplay = true;
    this.video.playsInline = true;
    this.appendChild(this.video);
  }

  onconnect() {
    const ok = super.onconnect();
    if (ok && this.onStatusChange) this.onStatusChange('Conectando...', 'warn');
    return ok;
  }

  onopen() {
    const ok = super.onopen();
    this.onmessage['tapo-ui'] = (msg) => {
      if (!this.onStatusChange) return;
      if (msg.type === 'error') {
        this.onStatusChange(`Error: ${msg.value}`, 'error');
      } else if (msg.type === 'mse' || msg.type === 'hls' || msg.type === 'mp4' || msg.type === 'mjpeg') {
        this.onStatusChange(msg.type.toUpperCase(), 'live');
      }
    };
    return ok;
  }

  onpcvideo(video2) {
    super.onpcvideo(video2);
    if (this.pcState !== WebSocket.CLOSED && this.onStatusChange) {
      this.onStatusChange('RTC En vivo', 'live');
    }
  }

  stopMicTracks() {
    if (this.pc) {
      for (const sender of this.pc.getSenders()) {
        if (sender.track) sender.track.stop();
      }
    }
  }
}

customElements.define('tapo-player', TapoPlayer);

const state = {
  cameras: [],
  go2rtcWsBase: 'ws://127.0.0.1:1984/api/ws',
  go2rtcHttpBase: 'http://127.0.0.1:1984',
  hasGlobalCloudPassword: false,
  layout: localStorage.getItem('tapo_layout') || 'grid-2',
  players: new Map(),
  watchdogs: new Map(),
  recordings: new Map(),
  activePip: null,
  draggedSlot: null,
};

const els = {
  engineStatus: document.getElementById('engineStatus'),
  cameraGrid: document.getElementById('cameraGrid'),
  emptyState: document.getElementById('emptyState'),
  mainWorkspace: document.getElementById('mainWorkspace'),
  toast: document.getElementById('toast'),
  wallFullscreenBtn: document.getElementById('wallFullscreenBtn'),
  scanBtn: document.getElementById('scanBtn'),
  emptyScanBtn: document.getElementById('emptyScanBtn'),
  cloudKeyBtn: document.getElementById('cloudKeyBtn'),
  addCameraBtn: document.getElementById('addCameraBtn'),
  emptyAddBtn: document.getElementById('emptyAddBtn'),
  cameraDialog: document.getElementById('cameraDialog'),
  cameraDialogTitle: document.getElementById('cameraDialogTitle'),
  cameraForm: document.getElementById('cameraForm'),
  closeCameraDialogBtn: document.getElementById('closeCameraDialogBtn'),
  cancelCameraBtn: document.getElementById('cancelCameraBtn'),
  addLens2Btn: document.getElementById('addLens2Btn'),
  deleteCameraBtn: document.getElementById('deleteCameraBtn'),
  cloudKeyDialog: document.getElementById('cloudKeyDialog'),
  cloudKeyForm: document.getElementById('cloudKeyForm'),
  closeCloudKeyBtn: document.getElementById('closeCloudKeyBtn'),
  cancelCloudKeyBtn: document.getElementById('cancelCloudKeyBtn'),
  globalCloudPwInput: document.getElementById('globalCloudPwInput'),
  discoverDialog: document.getElementById('discoverDialog'),
  discoverSummary: document.getElementById('discoverSummary'),
  discoverList: document.getElementById('discoverList'),
  closeDiscoverBtn: document.getElementById('closeDiscoverBtn'),
  rescanBtn: document.getElementById('rescanBtn'),
  doneDiscoverBtn: document.getElementById('doneDiscoverBtn'),
  camAuthMode: document.getElementById('camAuthMode'),
  camRtspUrlField: document.getElementById('camRtspUrlField'),
  camCloudFieldset: document.getElementById('camCloudFieldset'),
  camChannelField: document.getElementById('camChannelField'),
  probeCameraBtn: document.getElementById('probeCameraBtn'),
  probeStatus: document.getElementById('probeStatus'),
};

function syncCameraModalFields() {
  const mode = els.camAuthMode.value;
  const isCustom = mode === 'custom_rtsp';
  const isRtspOnly = mode === 'rtsp' || isCustom;
  els.camRtspUrlField.hidden = !isCustom;
  els.camCloudFieldset.hidden = isRtspOnly;
  els.camChannelField.hidden = isCustom;
}

let toastTimer = 0;
function showToast(message) {
  els.toast.textContent = message;
  els.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    els.toast.hidden = true;
  }, 3800);
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Error HTTP ${resp.status}`);
  }
  return data;
}

function setupDialogFallbacks() {
  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.addEventListener('close', () => {
      dialog.returnValue = '';
    });
  }

  // Fallback for browsers without <dialog closedby="any">
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      dialog.addEventListener('click', (event) => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        const isContent =
          rect.top <= event.clientY &&
          event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX &&
          event.clientX <= rect.left + rect.width;
        if (!isContent) dialog.close();
      });
    }
  }
}

function updateGridMetrics() {
  const count = Math.max(1, state.cameras.length);
  const cols = Number(String(state.layout).replace('grid-', '')) || 2;
  const rows = Math.max(1, Math.ceil(count / cols));
  els.cameraGrid.style.setProperty('--cam-count', String(count));
  els.cameraGrid.style.setProperty('--grid-cols', String(cols));
  els.cameraGrid.style.setProperty('--grid-rows', String(rows));
}

function applyLayout(layout) {
  state.layout = layout;
  localStorage.setItem('tapo_layout', layout);
  els.cameraGrid.classList.remove('grid-1', 'grid-2', 'grid-3', 'grid-4', 'grid-5');
  els.cameraGrid.classList.add(layout);
  for (const btn of document.querySelectorAll('.layout-btn')) {
    btn.classList.toggle('active', btn.dataset.layout === layout);
  }
  updateGridMetrics();
}

function buildStreamUrl(camId) {
  return `${state.go2rtcWsBase}?src=${encodeURIComponent(camId)}`;
}

function createCameraCard(cam) {
  const slot = document.createElement('div');
  slot.className = 'cam-slot';
  slot.dataset.camId = cam.id;

  const card = document.createElement('article');
  card.className = 'cam-card';
  card.dataset.camId = cam.id;

  const header = document.createElement('div');
  header.className = 'cam-header';
  header.title = 'Arrastra este encabezado para mover la cámara de posición';

  const dragHandle = document.createElement('span');
  dragHandle.className = 'drag-handle';
  dragHandle.textContent = '⋮⋮';
  dragHandle.setAttribute('aria-hidden', 'true');

  // Enable drag only when grabbing the header (not buttons)
  header.addEventListener('pointerdown', (e) => {
    if (e.target.closest('button')) return;
    slot.draggable = true;
  });
  header.addEventListener('pointerup', () => {
    slot.draggable = false;
  });

  slot.addEventListener('dragstart', (e) => {
    if (!slot.draggable) {
      e.preventDefault();
      return;
    }
    state.draggedSlot = slot;
    slot.classList.add('dragging');
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', cam.id);
  });

  slot.addEventListener('dragend', () => {
    slot.draggable = false;
    slot.classList.remove('dragging');
    state.draggedSlot = null;
    for (const s of els.cameraGrid.querySelectorAll('.cam-slot.drag-over')) {
      s.classList.remove('drag-over');
    }
  });

  slot.addEventListener('dragover', (e) => {
    if (!state.draggedSlot || state.draggedSlot === slot) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    slot.classList.add('drag-over');
  });

  slot.addEventListener('dragleave', () => {
    slot.classList.remove('drag-over');
  });

  slot.addEventListener('drop', async (e) => {
    e.preventDefault();
    slot.classList.remove('drag-over');
    const dragged = state.draggedSlot;
    if (!dragged || dragged === slot) return;

    const children = Array.from(els.cameraGrid.children);
    const fromIdx = children.indexOf(dragged);
    const toIdx = children.indexOf(slot);
    if (fromIdx === -1 || toIdx === -1) return;

    const refNode = fromIdx < toIdx ? slot.nextSibling : slot;
    if (typeof els.cameraGrid.moveBefore === 'function') {
      els.cameraGrid.moveBefore(dragged, refNode);
    } else {
      els.cameraGrid.insertBefore(dragged, refNode);
      const movedPlayer = dragged.querySelector('tapo-player');
      if (movedPlayer && movedPlayer.video) {
        movedPlayer.video.play().catch(() => {});
      }
    }

    const newOrder = Array.from(els.cameraGrid.querySelectorAll('.cam-slot')).map(
      (s) => s.dataset.camId
    );
    const camById = new Map(state.cameras.map((c) => [c.id, c]));
    state.cameras = newOrder.map((id) => camById.get(id)).filter(Boolean);

    try {
      await apiFetch('/api/cameras/reorder', {
        method: 'POST',
        body: JSON.stringify({ order: newOrder }),
      });
      showToast('Orden de cámaras guardado.');
    } catch (err) {
      showToast(`No se pudo guardar el orden: ${err.message}`);
    }
  });

  const titleWrap = document.createElement('div');
  titleWrap.className = 'cam-title-wrap';
  const title = document.createElement('h2');
  title.className = 'cam-name';
  title.textContent = cam.name;
  const ipSpan = document.createElement('span');
  ipSpan.className = 'cam-ip';
  const modelSuffix = cam.model ? ` · ${cam.model}` : '';
  ipSpan.textContent = cam.channel === '1' ? `${cam.ip} · Lente 2` : `${cam.ip}${modelSuffix}`;
  if (cam.model) ipSpan.title = `${cam.ip} — ${cam.model}`;
  titleWrap.append(dragHandle, title, ipSpan);

  const headerRight = document.createElement('div');
  headerRight.className = 'cam-header-right';
  const badge = document.createElement('span');
  badge.className = 'mode-badge';
  badge.textContent = 'Conectando...';

  const editBtn = document.createElement('button');
  editBtn.type = 'button';
  editBtn.className = 'btn-icon';
  editBtn.title = 'Configurar cámara';
  editBtn.setAttribute('aria-label', `Configurar ${cam.name}`);
  editBtn.textContent = '⚙️';
  editBtn.addEventListener('click', () => openCameraModal(cam));

  headerRight.append(badge, editBtn);
  header.append(titleWrap, headerRight);

  const stage = document.createElement('div');
  stage.className = 'video-stage';

  const player = document.createElement('tapo-player');
  player.mode = 'webrtc,mse,hls,mjpeg';
  player.media = 'video,audio';
  player.background = true;
  player.onStatusChange = (text, kind) => {
    badge.textContent = text;
    badge.classList.toggle('live', kind === 'live');
    badge.classList.toggle('error', kind === 'error');
  };

  stage.appendChild(player);

  // PTZ overlay
  let ptzPad = null;
  if (cam.has_ptz) {
    ptzPad = document.createElement('div');
    ptzPad.className = 'ptz-pad';
    ptzPad.hidden = true;
    const dirs = [
      { cls: 'ptz-up', label: '▲', x: 0, y: 0.5, title: 'Arriba' },
      { cls: 'ptz-left', label: '◄', x: -0.5, y: 0, title: 'Izquierda' },
      { cls: 'ptz-stop', label: '■', x: 0, y: 0, title: 'Detener', isStop: true },
      { cls: 'ptz-right', label: '►', x: 0.5, y: 0, title: 'Derecha' },
      { cls: 'ptz-down', label: '▼', x: 0, y: -0.5, title: 'Abajo' },
    ];
    for (const d of dirs) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = `ptz-btn ${d.cls}`;
      b.textContent = d.label;
      b.title = d.title;
      b.setAttribute('aria-label', d.title);
      if (d.isStop) {
        b.addEventListener('click', () => sendPtzStop(cam.id));
      } else {
        let moving = false;
        const startMove = (e) => {
          e.preventDefault();
          moving = true;
          sendPtzMove(cam.id, d.x, d.y);
        };
        const stopMove = () => {
          if (!moving) return;
          moving = false;
          sendPtzStop(cam.id);
        };
        b.addEventListener('pointerdown', startMove);
        b.addEventListener('pointerup', stopMove);
        b.addEventListener('pointercancel', stopMove);
        b.addEventListener('pointerleave', stopMove);
      }
      ptzPad.appendChild(b);
    }
    stage.appendChild(ptzPad);
  }

  // Controls bar
  const controls = document.createElement('div');
  controls.className = 'cam-controls';

  const audioBtn = document.createElement('button');
  audioBtn.type = 'button';
  audioBtn.className = 'ctrl-btn';
  audioBtn.textContent = '🔇 Sin audio';
  audioBtn.title = 'Activar o silenciar el audio de la cámara';
  audioBtn.addEventListener('click', () => {
    const v = player.video;
    if (!v) return;
    v.muted = !v.muted;
    audioBtn.textContent = v.muted ? '🔇 Sin audio' : '🔊 Escuchando';
  });
  controls.appendChild(audioBtn);

  let talkActive = false;
  if (cam.has_mic) {
    const talkBtn = document.createElement('button');
    talkBtn.type = 'button';
    talkBtn.className = 'ctrl-btn';
    talkBtn.textContent = '🎙️ Hablar';
    talkBtn.title = 'Activar micrófono para hablar hacia la cámara';

    talkBtn.addEventListener('click', async () => {
      if (cam.auth_mode === 'rtsp' || cam.auth_mode === 'custom_rtsp') {
        showToast('Esta cámara está en modo RTSP. Cámbiala a modo Tapo/VIGI con Micrófono en ⚙️.');
        return;
      }
      if (!window.isSecureContext) {
        showToast('El micrófono requiere abrir la app en http://127.0.0.1:8090 o localhost.');
        return;
      }

      talkActive = !talkActive;
      if (talkActive) {
        try {
          // Request permission early so user sees prompt if needed
          const testStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          testStream.getTracks().forEach((t) => t.stop());
        } catch (err) {
          talkActive = false;
          showToast(`No se pudo acceder al micrófono de la PC: ${err.message}`);
          return;
        }
        talkBtn.classList.add('talk-active');
        talkBtn.textContent = '🔴 Hablando (Apagar)';
        if (player.video && player.video.muted) {
          player.video.muted = false;
          audioBtn.textContent = '🔊 Escuchando';
        }
        player.ondisconnect();
        player.mode = 'webrtc';
        player.media = 'video,audio,microphone';
        player.src = buildStreamUrl(cam.id);
      } else {
        talkBtn.classList.remove('talk-active');
        talkBtn.textContent = '🎙️ Hablar';
        player.stopMicTracks();
        player.ondisconnect();
        player.mode = 'webrtc,mse,hls,mjpeg';
        player.media = 'video,audio';
        player.src = buildStreamUrl(cam.id);
      }
    });
    controls.appendChild(talkBtn);
  }

  const pipBtn = document.createElement('button');
  pipBtn.type = 'button';
  pipBtn.className = 'ctrl-btn';
  pipBtn.textContent = '🪟 PiP';
  pipBtn.title = 'Abrir ventana flotante siempre visible (Picture-in-Picture)';
  pipBtn.addEventListener('click', () => togglePictureInPicture(cam, card, slot, player));
  controls.appendChild(pipBtn);

  const fsBtn = document.createElement('button');
  fsBtn.type = 'button';
  fsBtn.className = 'ctrl-btn';
  fsBtn.textContent = '⛶ Pantalla';
  fsBtn.title = 'Pantalla completa';
  fsBtn.addEventListener('click', () => {
    if (document.fullscreenElement === card) {
      document.exitFullscreen().catch(() => {});
    } else {
      card.requestFullscreen().catch((err) => showToast(`No se pudo abrir pantalla completa: ${err.message}`));
    }
  });
  controls.appendChild(fsBtn);

  if (ptzPad) {
    const ptzToggle = document.createElement('button');
    ptzToggle.type = 'button';
    ptzToggle.className = 'ctrl-btn';
    ptzToggle.textContent = '🎮 Mover';
    ptzToggle.title = 'Mostrar/ocultar controles de movimiento';
    ptzToggle.addEventListener('click', () => {
      ptzPad.hidden = !ptzPad.hidden;
    });
    controls.appendChild(ptzToggle);
  }

  const snapBtn = document.createElement('button');
  snapBtn.type = 'button';
  snapBtn.className = 'ctrl-btn';
  snapBtn.textContent = '📸 Foto';
  snapBtn.title = 'Guardar captura de imagen';
  snapBtn.addEventListener('click', () => takeSnapshot(cam, player.video));
  controls.appendChild(snapBtn);

  const recBtn = document.createElement('button');
  recBtn.type = 'button';
  recBtn.className = 'ctrl-btn';
  recBtn.textContent = '⏺️ Grabar';
  recBtn.title = 'Grabar video en vivo a archivo MP4';
  recBtn.addEventListener('click', () => toggleRecording(cam, recBtn));
  controls.appendChild(recBtn);

  const reconnectPlayer = () => {
    badge.textContent = 'Reconectando...';
    badge.classList.remove('live', 'error');
    player.stopMicTracks();
    player.ondisconnect();
    player.mode = talkActive ? 'webrtc' : 'webrtc,mse,hls,mjpeg';
    player.media = talkActive ? 'video,audio,microphone' : 'video,audio';
    player.src = buildStreamUrl(cam.id);
  };

  const retryBtn = document.createElement('button');
  retryBtn.type = 'button';
  retryBtn.className = 'ctrl-btn';
  retryBtn.textContent = '🔄 Reconectar';
  retryBtn.title = 'Reiniciar conexión si el video se congela';
  retryBtn.addEventListener('click', reconnectPlayer);
  controls.appendChild(retryBtn);

  let lastTime = -1;
  let stallCount = 0;
  const watchdogId = setInterval(() => {
    const v = player.video;
    if (!v || !player.isConnected) return;
    if (document.visibilityState !== 'visible' && !(state.activePip && state.activePip.camId === cam.id)) {
      return;
    }
    if (v.readyState >= 2 && !v.paused) {
      if (v.currentTime === lastTime) {
        stallCount += 1;
        if (stallCount >= 3) {
          stallCount = 0;
          lastTime = -1;
          reconnectPlayer();
        }
      } else {
        lastTime = v.currentTime;
        stallCount = 0;
      }
    }
  }, 4000);
  state.watchdogs.set(cam.id, watchdogId);

  if (cam.door_webhook_url) {
    const doorBtn = document.createElement('button');
    doorBtn.type = 'button';
    doorBtn.className = 'ctrl-btn door-btn';
    doorBtn.textContent = '🚪 Abrir Puerta';
    doorBtn.addEventListener('click', async () => {
      try {
        await apiFetch('/api/door', {
          method: 'POST',
          body: JSON.stringify({ id: cam.id }),
        });
        showToast(`Señal de apertura enviada (${cam.name}).`);
      } catch (err) {
        showToast(err.message);
      }
    });
    controls.appendChild(doorBtn);
  }

  card.append(header, stage, controls);
  slot.appendChild(card);

  // Connect player once attached
  queueMicrotask(() => {
    player.src = buildStreamUrl(cam.id);
  });

  state.players.set(cam.id, player);
  return slot;
}

async function togglePictureInPicture(cam, card, slot, player) {
  // Close existing Document PiP if already open for this card
  if (state.activePip && state.activePip.camId === cam.id) {
    state.activePip.win.close();
    return;
  }
  if (state.activePip) {
    state.activePip.win.close();
  }

  if ('documentPictureInPicture' in window) {
    try {
      const pipWindow = await window.documentPictureInPicture.requestWindow({
        width: 480,
        height: 340,
      });

      const link = pipWindow.document.createElement('link');
      link.rel = 'stylesheet';
      link.href = `${location.origin}/styles.css`;
      pipWindow.document.head.appendChild(link);
      pipWindow.document.body.className = 'pip-window-body';

      const placeholder = document.createElement('div');
      placeholder.className = 'cam-card';
      placeholder.innerHTML = `<div class="video-stage"><div class="pip-banner">🪟 Cámara "${cam.name}" abierta en ventana flotante.<br>Cierra la ventana flotante para devolverla aquí.</div></div>`;
      slot.appendChild(placeholder);

      pipWindow.document.body.appendChild(card);
      const expandFromPip = () => {
        pipWindow.close();
        window.focus();
        setTimeout(() => {
          card.scrollIntoView({ behavior: 'smooth', block: 'center' });
          if (document.fullscreenElement !== card) {
            card.requestFullscreen().catch(() => {});
          }
        }, 80);
      };

      const stage = card.querySelector('.video-stage');
      if (stage) {
        stage.addEventListener('click', expandFromPip);
        stage.title = 'Clic en el video para expandir a pantalla completa';
      }

      state.activePip = { camId: cam.id, win: pipWindow, card, slot, placeholder };

      pipWindow.addEventListener(
        'pagehide',
        () => {
          if (stage) {
            stage.removeEventListener('click', expandFromPip);
            stage.title = '';
          }
          placeholder.remove();
          slot.appendChild(card);
          if (state.activePip && state.activePip.win === pipWindow) {
            state.activePip = null;
          }
        },
        { once: true }
      );
      return;
    } catch (err) {
      console.warn('Document PiP fallback:', err);
    }
  }

  // Fallback to standard HTMLVideoElement Picture-in-Picture
  const video = player.video;
  if (!video || !document.pictureInPictureEnabled) {
    showToast('Tu navegador no soporta Picture-in-Picture en este momento.');
    return;
  }
  try {
    if (document.pictureInPictureElement === video) {
      await document.exitPictureInPicture();
    } else {
      await video.requestPictureInPicture();
    }
  } catch (err) {
    showToast(`No se pudo activar PiP: ${err.message}`);
  }
}

function formatElapsed(seconds) {
  const m = String(Math.floor(seconds / 60)).padStart(2, '0');
  const s = String(seconds % 60).padStart(2, '0');
  return `${m}:${s}`;
}

async function toggleRecording(cam, btn) {
  const active = state.recordings.get(cam.id);
  if (active) {
    active.stoppedByUser = true;
    active.controller.abort();
    return;
  }

  const controller = new AbortController();
  const chunks = [];
  let totalBytes = 0;
  const startedAt = Date.now();
  const rec = { controller, timer: 0, stoppedByUser: false };
  state.recordings.set(cam.id, rec);

  btn.classList.add('talk-active');
  btn.textContent = '⏹️ 00:00';
  rec.timer = setInterval(() => {
    const secs = Math.floor((Date.now() - startedAt) / 1000);
    btn.textContent = `⏹️ ${formatElapsed(secs)}`;
  }, 1000);

  showToast(`Grabando "${cam.name}"... Pulsa de nuevo para guardar el video MP4.`);

  const url = `${state.go2rtcHttpBase}/api/stream.mp4?src=${encodeURIComponent(cam.id)}`;
  try {
    const resp = await fetch(url, { signal: controller.signal });
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const reader = resp.body.getReader();
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value && value.byteLength) {
        chunks.push(value);
        totalBytes += value.byteLength;
      }
    }
  } catch (err) {
    if (err.name !== 'AbortError' && !rec.stoppedByUser) {
      showToast(`Error al grabar ${cam.name}: ${err.message}`);
    }
  } finally {
    clearInterval(rec.timer);
    state.recordings.delete(cam.id);
    btn.classList.remove('talk-active');
    btn.textContent = '⏺️ Grabar';

    if (totalBytes > 0) {
      const blob = new Blob(chunks, { type: 'video/mp4' });
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
      a.href = dlUrl;
      a.download = `${cam.id}_${stamp}.mp4`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 10000);
      const mb = (totalBytes / (1024 * 1024)).toFixed(1);
      showToast(`Video guardado: ${cam.name} (${mb} MB).`);
    } else if (rec.stoppedByUser) {
      showToast(`No se recibieron datos de video de ${cam.name}.`);
    }
  }
}

function takeSnapshot(cam, video) {
  if (!video || !video.videoWidth) {
    showToast('Espera a que cargue el video antes de tomar la foto.');
    return;
  }
  const canvas = document.createElement('canvas');
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  canvas.toBlob((blob) => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    a.href = url;
    a.download = `${cam.id}_${stamp}.png`;
    a.click();
    URL.revokeObjectURL(url);
    showToast(`Captura guardada (${cam.name}).`);
  }, 'image/png');
}

async function sendPtzMove(camId, x, y) {
  try {
    await apiFetch('/api/ptz/move', {
      method: 'POST',
      body: JSON.stringify({ id: camId, x, y }),
    });
  } catch (err) {
    showToast(err.message);
  }
}

async function sendPtzStop(camId) {
  try {
    await apiFetch('/api/ptz/stop', {
      method: 'POST',
      body: JSON.stringify({ id: camId }),
    });
  } catch {
    // Ignore stop errors on release
  }
}

function cleanupCameraResources(camId) {
  const rec = state.recordings.get(camId);
  if (rec) {
    rec.stoppedByUser = true;
    rec.controller.abort();
    clearInterval(rec.timer);
    state.recordings.delete(camId);
  }
  const timerId = state.watchdogs.get(camId);
  if (timerId !== undefined) {
    clearInterval(timerId);
    state.watchdogs.delete(camId);
  }
  const player = state.players.get(camId);
  if (player) {
    player.stopMicTracks();
    player.ondisconnect();
    state.players.delete(camId);
  }
  if (state.activePip && state.activePip.camId === camId) {
    state.activePip.win.close();
  }
}

function removeCameraCard(camId) {
  cleanupCameraResources(camId);
  const slot = els.cameraGrid.querySelector(`.cam-slot[data-cam-id="${CSS.escape(camId)}"]`);
  if (slot) slot.remove();
  state.cameras = state.cameras.filter((c) => c.id !== camId);
  if (state.cameras.length === 0) {
    els.emptyState.hidden = false;
    els.cameraGrid.hidden = true;
  }
  updateGridMetrics();
}

function upsertCameraCard(cam) {
  const idx = state.cameras.findIndex((c) => c.id === cam.id);
  const existingSlot = els.cameraGrid.querySelector(`.cam-slot[data-cam-id="${CSS.escape(cam.id)}"]`);
  if (idx !== -1 && existingSlot) {
    cleanupCameraResources(cam.id);
    state.cameras[idx] = cam;
    existingSlot.replaceWith(createCameraCard(cam));
  } else {
    state.cameras.push(cam);
    els.emptyState.hidden = true;
    els.cameraGrid.hidden = false;
    els.cameraGrid.appendChild(createCameraCard(cam));
  }
  updateGridMetrics();
}

function renderCameras() {
  for (const timerId of state.watchdogs.values()) {
    clearInterval(timerId);
  }
  state.watchdogs.clear();
  for (const player of state.players.values()) {
    player.stopMicTracks();
    player.ondisconnect();
  }
  state.players.clear();
  els.cameraGrid.innerHTML = '';

  if (state.cameras.length === 0) {
    els.emptyState.hidden = false;
    els.cameraGrid.hidden = true;
    return;
  }

  els.emptyState.hidden = true;
  els.cameraGrid.hidden = false;
  for (const cam of state.cameras) {
    els.cameraGrid.appendChild(createCameraCard(cam));
  }
  updateGridMetrics();
}

function openCameraModal(cam = null, prefillIp = '', prefillOnvifPort = '') {
  els.cameraForm.reset();
  els.probeStatus.textContent = '';
  if (cam) {
    els.cameraDialogTitle.textContent = `Editar: ${cam.name}`;
    document.getElementById('camId').value = cam.id;
    document.getElementById('camName').value = cam.name;
    document.getElementById('camIp').value = cam.ip;
    document.getElementById('camModel').value = cam.model || '';
    document.getElementById('camOnvifPort').value = cam.onvif_port || '';
    document.getElementById('camAuthMode').value = cam.auth_mode || 'sha256';
    document.getElementById('camRtspUrl').value = cam.rtsp_url || '';
    document.getElementById('camQuality').value = cam.stream_quality || '0';
    document.getElementById('camChannel').value = cam.channel || '0';
    document.getElementById('camRtspUser').value = cam.rtsp_user || '';
    document.getElementById('camHasMic').checked = cam.has_mic !== false;
    document.getElementById('camHasPtz').checked = cam.has_ptz === true;
    document.getElementById('camDoorUrl').value = cam.door_webhook_url || '';
    els.addLens2Btn.hidden = (cam.channel || '0') === '1' || cam.auth_mode === 'custom_rtsp';
    els.deleteCameraBtn.hidden = false;
  } else {
    els.cameraDialogTitle.textContent = 'Agregar Cámara IP';
    document.getElementById('camId').value = '';
    if (prefillIp) document.getElementById('camIp').value = prefillIp;
    if (prefillOnvifPort) document.getElementById('camOnvifPort').value = prefillOnvifPort;
    document.getElementById('camModel').value = '';
    document.getElementById('camRtspUrl').value = '';
    document.getElementById('camChannel').value = '0';
    document.getElementById('camHasMic').checked = true;
    document.getElementById('camHasPtz').checked = false;
    els.addLens2Btn.hidden = true;
    els.deleteCameraBtn.hidden = true;
  }
  syncCameraModalFields();
  els.cameraDialog.showModal();
}

async function loadCameras() {
  const data = await apiFetch('/api/cameras');
  state.cameras = data.cameras || [];
  state.hasGlobalCloudPassword = Boolean(data.has_global_cloud_password);
  renderCameras();
}

async function refreshStatus() {
  try {
    const status = await apiFetch('/api/status');
    state.go2rtcWsBase = status.go2rtc_ws_base || state.go2rtcWsBase;
    state.go2rtcHttpBase = status.go2rtc_http_base || state.go2rtcHttpBase;
    state.hasGlobalCloudPassword = Boolean(status.has_global_cloud_password);
    const textEl = els.engineStatus.querySelector('.status-text');
    if (status.go2rtc_running) {
      els.engineStatus.className = 'status-pill status-ok';
      textEl.textContent = 'Motor go2rtc activo';
    } else {
      els.engineStatus.className = 'status-pill status-err';
      textEl.textContent = 'Motor detenido';
    }
  } catch {
    els.engineStatus.className = 'status-pill status-err';
    els.engineStatus.querySelector('.status-text').textContent = 'Sin conexión local';
  }
}

async function runDiscovery() {
  els.discoverSummary.textContent = 'Escaneando tu red local en busca de cámaras Tapo (puertos 2020 y 554)...';
  els.discoverList.innerHTML = '';
  if (!els.discoverDialog.open) {
    els.discoverDialog.showModal();
  }
  try {
    const data = await apiFetch('/api/discover');
    const devices = data.devices || [];
    els.discoverSummary.textContent = data.subnet
      ? `Subred analizada: ${data.subnet} — ${devices.length} dispositivo(s) encontrados.`
      : 'No se pudo determinar la red local.';

    if (devices.length === 0) {
      els.discoverList.innerHTML = '<p class="dialog-desc">No se detectaron cámaras automáticamente. Puedes agregar la IP manualmente (la encuentras en la app Tapo → Ajustes de cámara → Información del dispositivo).</p>';
      return;
    }

    for (const dev of devices) {
      const row = document.createElement('div');
      row.className = 'discover-item';
      const info = document.createElement('div');
      const portsLabel = Array.isArray(dev.ports) ? dev.ports.join(', ') : '';
      info.innerHTML = `<strong>${dev.ip}</strong><div class="cam-ip">${
        dev.likely_tapo
          ? `Compatible con Tapo / ONVIF (puertos: ${portsLabel})`
          : `Cámara IP ONVIF / RTSP (puertos: ${portsLabel})`
      }</div>`;
      const addBtn = document.createElement('button');
      addBtn.type = 'button';
      addBtn.className = 'btn btn-primary';
      addBtn.textContent = 'Usar esta IP';
      addBtn.addEventListener('click', () => {
        els.discoverDialog.close();
        openCameraModal(null, dev.ip, dev.onvif_port || '');
      });
      row.append(info, addBtn);
      els.discoverList.appendChild(row);
    }
  } catch (err) {
    els.discoverSummary.textContent = `Error al escanear: ${err.message}`;
  }
}

function bindEvents() {
  for (const btn of document.querySelectorAll('.layout-btn')) {
    btn.addEventListener('click', () => applyLayout(btn.dataset.layout));
  }

  els.wallFullscreenBtn.addEventListener('click', () => {
    if (document.fullscreenElement === els.mainWorkspace) {
      document.exitFullscreen().catch(() => {});
    } else {
      els.mainWorkspace.requestFullscreen().catch((err) => showToast(err.message));
    }
  });

  els.addCameraBtn.addEventListener('click', () => openCameraModal());
  els.emptyAddBtn.addEventListener('click', () => openCameraModal());
  els.scanBtn.addEventListener('click', runDiscovery);
  els.emptyScanBtn.addEventListener('click', runDiscovery);
  els.rescanBtn.addEventListener('click', runDiscovery);

  els.closeCameraDialogBtn.addEventListener('click', () => els.cameraDialog.close());
  els.cancelCameraBtn.addEventListener('click', () => els.cameraDialog.close());

  els.cloudKeyBtn.addEventListener('click', () => {
    els.globalCloudPwInput.value = '';
    els.cloudKeyDialog.showModal();
  });
  els.closeCloudKeyBtn.addEventListener('click', () => els.cloudKeyDialog.close());
  els.cancelCloudKeyBtn.addEventListener('click', () => els.cloudKeyDialog.close());

  els.closeDiscoverBtn.addEventListener('click', () => els.discoverDialog.close());
  els.doneDiscoverBtn.addEventListener('click', () => els.discoverDialog.close());

  els.camAuthMode.addEventListener('change', syncCameraModalFields);

  els.probeCameraBtn.addEventListener('click', async () => {
    const ip = document.getElementById('camIp').value.trim();
    const camId = document.getElementById('camId').value || null;
    if (!ip) {
      els.probeStatus.textContent = 'Primero escribe la IP de la cámara.';
      return;
    }
    els.probeStatus.textContent = 'Consultando cámara por ONVIF...';
    els.probeCameraBtn.disabled = true;
    try {
      const info = await apiFetch('/api/cameras/probe', {
        method: 'POST',
        body: JSON.stringify({
          id: camId,
          ip,
          rtsp_user: document.getElementById('camRtspUser').value.trim(),
          rtsp_password: document.getElementById('camRtspPw').value,
          onvif_port: document.getElementById('camOnvifPort').value || null,
          channel: document.getElementById('camChannel').value,
        }),
      });
      const label = [info.manufacturer, info.model].filter(Boolean).join(' ').trim();
      if (label) document.getElementById('camModel').value = label;
      if (info.onvif_port) document.getElementById('camOnvifPort').value = info.onvif_port;
      document.getElementById('camHasPtz').checked = Boolean(info.has_ptz);
      if (info.stream_uri && els.camAuthMode.value === 'custom_rtsp') {
        document.getElementById('camRtspUrl').value = info.stream_uri;
      }
      els.probeStatus.textContent = `✓ ${label || 'ONVIF OK'} · Puerto ${info.onvif_port} · PTZ: ${
        info.has_ptz ? 'Sí (Mover activo)' : 'No (cámara fija)'
      }`;
    } catch (err) {
      els.probeStatus.textContent = `⚠ ${err.message}`;
    } finally {
      els.probeCameraBtn.disabled = false;
    }
  });

  els.cloudKeyForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiFetch('/api/settings', {
        method: 'POST',
        body: JSON.stringify({ tapo_cloud_password: els.globalCloudPwInput.value }),
      });
      els.cloudKeyDialog.close();
      showToast('Clave global Tapo guardada y motor reiniciado.');
      await refreshStatus();
      renderCameras();
    } catch (err) {
      showToast(err.message);
    }
  });

  els.cameraForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const payload = {
      id: document.getElementById('camId').value || null,
      name: document.getElementById('camName').value.trim(),
      ip: document.getElementById('camIp').value.trim(),
      model: document.getElementById('camModel').value.trim(),
      onvif_port: document.getElementById('camOnvifPort').value || null,
      auth_mode: document.getElementById('camAuthMode').value,
      rtsp_url: document.getElementById('camRtspUrl').value.trim(),
      stream_quality: document.getElementById('camQuality').value,
      channel: document.getElementById('camChannel').value,
      cloud_password: document.getElementById('camCloudPw').value,
      rtsp_user: document.getElementById('camRtspUser').value.trim(),
      rtsp_password: document.getElementById('camRtspPw').value,
      has_mic: document.getElementById('camHasMic').checked,
      has_ptz: document.getElementById('camHasPtz').checked,
      door_webhook_url: document.getElementById('camDoorUrl').value.trim(),
    };

    try {
      const res = await apiFetch('/api/cameras', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      els.cameraDialog.close();
      if (payload.auth_mode !== 'rtsp' && !payload.cloud_password && !state.hasGlobalCloudPassword) {
        showToast('Cámara guardada. Ahora haz clic en "🔑 Clave Tapo" para ingresar la contraseña de tu app Tapo.');
      } else {
        showToast('Cámara guardada correctamente.');
      }
      if (res && res.camera) {
        upsertCameraCard(res.camera);
      } else {
        await loadCameras();
      }
      await refreshStatus();
    } catch (err) {
      showToast(err.message);
    }
  });

  els.addLens2Btn.addEventListener('click', async () => {
    const camId = document.getElementById('camId').value;
    if (!camId) return;
    try {
      const res = await apiFetch('/api/cameras/add-lens2', {
        method: 'POST',
        body: JSON.stringify({ id: camId }),
      });
      els.cameraDialog.close();
      showToast('Lente 2 agregado correctamente.');
      if (res && res.camera) {
        upsertCameraCard(res.camera);
      } else {
        await loadCameras();
      }
      await refreshStatus();
    } catch (err) {
      showToast(err.message);
    }
  });

  els.deleteCameraBtn.addEventListener('click', async () => {
    const camId = document.getElementById('camId').value;
    if (!camId) return;
    try {
      await apiFetch(`/api/cameras/${encodeURIComponent(camId)}`, { method: 'DELETE' });
      els.cameraDialog.close();
      showToast('Cámara eliminada.');
      removeCameraCard(camId);
    } catch (err) {
      showToast(err.message);
    }
  });
}

async function init() {
  setupDialogFallbacks();
  applyLayout(state.layout);
  bindEvents();
  await refreshStatus();
  await loadCameras();
  setInterval(refreshStatus, 8000);
}

init();
