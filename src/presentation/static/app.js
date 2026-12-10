// Transcriptor Client Application - Granola-Style Local Architecture
let currentMeetingId = null;
let activeRecordingMeetingId = null;
let recordingTimer = null;
let recordingSeconds = 0;
let metersInterval = null;
let autosaveTimeout = null;
let queuePollInterval = null;
let activeProcessingPoll = null;
let templatesCache = [];
let nanoCapabilities = null;
let activeNanoGeneration = null; // { meetingId, controller }
let currentMeetingData = null;

// DOM Elements
const viewEmpty = document.getElementById('view-empty');
const viewLive = document.getElementById('view-live');
const viewDetail = document.getElementById('view-detail');

// Barra global flotante de grabación
const liveRecordingGlobalBanner = document.getElementById('live-recording-global-banner');
const globalBannerTitle = document.getElementById('global-banner-title');
const globalBannerTimer = document.getElementById('global-banner-timer');
const btnGlobalGotoLive = document.getElementById('btn-global-goto-live');
const btnGlobalStopMeeting = document.getElementById('btn-global-stop-meeting');
const detailRecordingBanner = document.getElementById('detail-recording-banner');
const btnDetailReturnLive = document.getElementById('btn-detail-return-live');

const modalNew = document.getElementById('modal-new');
const btnNewMeeting = document.getElementById('btn-new-meeting');
const btnCancelModal = document.getElementById('btn-cancel-modal');
const btnConfirmStart = document.getElementById('btn-confirm-start');
const newTitleInput = document.getElementById('new-title');

const liveTitleInput = document.getElementById('live-title');
const liveTimer = document.getElementById('live-timer');
const liveScratchpad = document.getElementById('live-scratchpad');
const btnStopMeeting = document.getElementById('btn-stop-meeting');
const meterMic = document.getElementById('meter-mic');
const meterLoopback = document.getElementById('meter-loopback');
const meterBoxLoopback = document.getElementById('meter-box-loopback');

const meetingsList = document.getElementById('meetings-list');
const searchInput = document.getElementById('search-input');

// Detail elements
const detailTitle = document.getElementById('detail-title');
const detailDate = document.getElementById('detail-date');
const detailType = document.getElementById('detail-type');
const detailDuration = document.getElementById('detail-duration');
const detailStatusBadge = document.getElementById('detail-status-badge');
const detailReadyBanner = document.getElementById('detail-ready-banner');
const detailTranscribedBanner = document.getElementById('detail-transcribed-banner');
const btnBannerProcess = document.getElementById('btn-banner-process');
const detailProcessingBanner = document.getElementById('detail-processing-banner');
const processingBannerTitle = document.getElementById('processing-banner-title');
const processingBannerDesc = document.getElementById('processing-banner-desc');
const btnBannerCancel = document.getElementById('btn-banner-cancel');
const btnProcessMeeting = document.getElementById('btn-process-meeting');
const btnCancelProcessing = document.getElementById('btn-cancel-processing');
const minutesGeneratorPanel = document.getElementById('minutes-generator-panel');
const selectAiEngine = document.getElementById('select-ai-engine');
const selectMinutesTemplate = document.getElementById('select-minutes-template');
const btnEditCustomTemplate = document.getElementById('btn-edit-custom-template');
const btnGenerateMinutes = document.getElementById('btn-generate-minutes');
const btnCancelNano = document.getElementById('btn-cancel-nano');
const nanoCapabilityBadge = document.getElementById('nano-capability-badge');
const templateDescriptionHint = document.getElementById('template-description-hint');
const nanoProgressBox = document.getElementById('nano-progress-box');
const nanoProgressText = document.getElementById('nano-progress-text');
const nanoProgressFill = document.getElementById('nano-progress-fill');
const btnRetranscribe = document.getElementById('btn-retranscribe');
const detailMinutes = document.getElementById('detail-minutes');
const detailTranscript = document.getElementById('detail-transcript');
const detailScratchpad = document.getElementById('detail-scratchpad');
const audioElement = document.getElementById('audio-element');
const audioPlayerContainer = document.getElementById('audio-player-container');
const btnToggleAudioMode = document.getElementById('btn-toggle-audio-mode');
const btnDownloadAudio = document.getElementById('btn-download-audio');
const btnDeleteAudio = document.getElementById('btn-delete-audio');
const btnCopyMinutes = document.getElementById('btn-copy-minutes');
const btnDownloadMinutes = document.getElementById('btn-download-minutes');
const minutesOutputToolbar = document.getElementById('minutes-output-toolbar');
const btnInlineCopyMinutes = document.getElementById('btn-inline-copy-minutes');
const btnInlineDownloadMinutes = document.getElementById('btn-inline-download-minutes');
const btnCopyTranscript = document.getElementById('btn-copy-transcript');
const btnDownloadTranscript = document.getElementById('btn-download-transcript');
const btnDeleteMeeting = document.getElementById('btn-delete-meeting');

// Storage elements
const btnOpenStorage = document.getElementById('btn-open-storage');
const modalStorage = document.getElementById('modal-storage');
const btnCloseStorage = document.getElementById('btn-close-storage');
const btnCleanupOld = document.getElementById('btn-cleanup-old');
const storageSummaryBadge = document.getElementById('storage-summary-badge');
const storageTotalMb = document.getElementById('storage-total-mb');
const storageTotalFiles = document.getElementById('storage-total-files');
const storageOldMb = document.getElementById('storage-old-mb');
const storageOldCount = document.getElementById('storage-old-count');

// Logs elements
const btnOpenLogs = document.getElementById('btn-open-logs');
const modalLogs = document.getElementById('modal-logs');
const btnCloseLogs = document.getElementById('btn-close-logs');
const btnCopyLogs = document.getElementById('btn-copy-logs');
const btnRefreshLogs = document.getElementById('btn-refresh-logs');
const logsContainer = document.getElementById('logs-container');

// Custom Template modal elements
const modalCustomTemplate = document.getElementById('modal-custom-template');
const customTplNameInput = document.getElementById('custom-tpl-name');
const customTplInstructionsInput = document.getElementById('custom-tpl-instructions');
const btnCancelCustomTpl = document.getElementById('btn-cancel-custom-tpl');
const btnSaveCustomTpl = document.getElementById('btn-save-custom-tpl');

// Shutdown
const btnShutdown = document.getElementById('btn-shutdown');

// Init
document.addEventListener('DOMContentLoaded', async () => {
  setupEventListeners();
  await initMinutesControls();
  await checkActiveMeeting();
  await loadMeetings();
  await updateStorageSummary();
});

function setupEventListeners() {
  btnNewMeeting.addEventListener('click', () => {
    newTitleInput.value = `Reunión ${new Date().toLocaleDateString('es-ES', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}`;
    modalNew.classList.add('active');
  });

  btnCancelModal.addEventListener('click', () => {
    modalNew.classList.remove('active');
  });

  btnConfirmStart.addEventListener('click', async () => {
    const title = newTitleInput.value.trim() || 'Nueva Reunión';
    const meetingType = document.querySelector('input[name="new-type"]:checked').value;
    modalNew.classList.remove('active');
    await startMeeting(title, meetingType);
  });

  btnStopMeeting.addEventListener('click', stopMeeting);

  if (btnGlobalGotoLive) {
    btnGlobalGotoLive.addEventListener('click', () => {
      if (activeRecordingMeetingId) returnToLiveRecording(activeRecordingMeetingId);
    });
  }

  if (btnGlobalStopMeeting) {
    btnGlobalStopMeeting.addEventListener('click', stopMeeting);
  }

  if (btnDetailReturnLive) {
    btnDetailReturnLive.addEventListener('click', () => {
      if (activeRecordingMeetingId) returnToLiveRecording(activeRecordingMeetingId);
    });
  }

  // Control de procesamiento bajo demanda y cancelación
  if (btnProcessMeeting) {
    btnProcessMeeting.addEventListener('click', () => triggerMeetingProcessing());
  }
  if (btnBannerProcess) {
    btnBannerProcess.addEventListener('click', () => triggerMeetingProcessing());
  }
  if (btnCancelProcessing) {
    btnCancelProcessing.addEventListener('click', () => triggerMeetingCancellation());
  }
  if (btnBannerCancel) {
    btnBannerCancel.addEventListener('click', () => triggerMeetingCancellation());
  }
  if (btnRetranscribe) {
    btnRetranscribe.addEventListener('click', () => triggerMeetingProcessing());
  }

  // Controles de Generación de Acta (Paso 2) y Plantillas
  if (selectAiEngine) {
    selectAiEngine.addEventListener('change', () => {
      localStorage.setItem('transcriptor_ai_engine', selectAiEngine.value);
    });
  }
  if (selectMinutesTemplate) {
    selectMinutesTemplate.addEventListener('change', () => {
      localStorage.setItem('transcriptor_minutes_template', selectMinutesTemplate.value);
      updateTemplateHint();
    });
  }
  if (btnEditCustomTemplate) {
    btnEditCustomTemplate.addEventListener('click', openCustomTemplateModal);
  }
  if (btnGenerateMinutes) {
    btnGenerateMinutes.addEventListener('click', handleGenerateMinutes);
  }
  if (btnCancelNano) {
    btnCancelNano.addEventListener('click', cancelNanoGeneration);
  }
  if (btnCancelCustomTpl && modalCustomTemplate) {
    btnCancelCustomTpl.addEventListener('click', () => modalCustomTemplate.classList.remove('active'));
  }
  if (btnSaveCustomTpl) {
    btnSaveCustomTpl.addEventListener('click', saveCustomTemplateFromModal);
  }

  // Autosave Scratchpad mientras se escribe
  liveScratchpad.addEventListener('input', () => {
    clearTimeout(autosaveTimeout);
    autosaveTimeout = setTimeout(saveScratchpad, 500);
  });

  // Búsqueda en vivo
  searchInput.addEventListener('input', (e) => {
    const q = e.target.value.trim();
    loadMeetings(q);
  });

  // Tabs de Detalle
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById(btn.dataset.tab).classList.add('active');
    });
  });

  // Botones de copiado
  function copyMinutesWithFeedback(btn) {
    const text = detailMinutes.dataset.raw || detailMinutes.innerText;
    if (!text) return;
    navigator.clipboard.writeText(text);
    const original = btn.innerText;
    btn.innerText = '✅ ¡Copiado!';
    setTimeout(() => btn.innerText = original, 2000);
  }

  btnCopyMinutes.addEventListener('click', () => copyMinutesWithFeedback(btnCopyMinutes));
  if (btnInlineCopyMinutes) {
    btnInlineCopyMinutes.addEventListener('click', () => copyMinutesWithFeedback(btnInlineCopyMinutes));
  }

  btnCopyTranscript.addEventListener('click', () => {
    const text = detailTranscript.dataset.raw || detailTranscript.innerText;
    navigator.clipboard.writeText(text);
    btnCopyTranscript.innerText = '✅ ¡Copiado!';
    setTimeout(() => btnCopyTranscript.innerText = 'Copiar Transcripción', 2000);
  });

  // Eliminar reunión completa
  btnDeleteMeeting.addEventListener('click', async () => {
    if (!currentMeetingId) return;
    if (confirm('¿Eliminar esta reunión del historial local? Se borrará el acta, notas y audio.')) {
      await fetch(`/api/meetings/${currentMeetingId}`, { method: 'DELETE' });
      currentMeetingId = null;
      switchView('empty');
      await loadMeetings();
      await updateStorageSummary();
    }
  });

  // Liberar solo el audio de la reunión activa
  btnDeleteAudio.addEventListener('click', async () => {
    if (!currentMeetingId) return;
    if (confirm('¿Eliminar el archivo de audio para liberar espacio? Las notas, acta y transcripción escrita se conservarán intactas.')) {
      try {
        const res = await fetch(`/api/meetings/${currentMeetingId}/audio`, { method: 'DELETE' });
        if (res.ok) {
          audioPlayerContainer.style.display = 'none';
          await updateStorageSummary();
        } else {
          alert('No se pudo borrar el archivo de audio.');
        }
      } catch (e) {
        alert('Error liberando audio: ' + e.message);
      }
    }
  });

  // Control de modo de reproducción (Centrado / Estéreo L-R)
  if (btnToggleAudioMode) {
    btnToggleAudioMode.addEventListener('click', () => {
      initWebAudioRouting();
      if (audioCtx && audioCtx.state === 'suspended') {
        audioCtx.resume();
      }
      isMonoAudioMode = !isMonoAudioMode;
      applyAudioChannelRouting();
      if (isMonoAudioMode) {
        btnToggleAudioMode.innerHTML = '🔊 Modo: Centrado';
        btnToggleAudioMode.title = 'Modo actual: Ambas voces centradas en ambos oídos. Clic para cambiar a Estéreo L/R.';
      } else {
        btnToggleAudioMode.innerHTML = '🎧 Modo: Estéreo (L/R)';
        btnToggleAudioMode.title = 'Modo actual: Izquierdo = Micrófono, Derecho = Llamada. Clic para centrar.';
      }
    });
  }

  if (audioElement) {
    audioElement.addEventListener('play', () => {
      initWebAudioRouting();
      if (audioCtx && audioCtx.state === 'suspended') {
        audioCtx.resume();
      }
    });
  }

  // Modal Almacenamiento
  btnOpenStorage.addEventListener('click', openStorageModal);
  btnCloseStorage.addEventListener('click', () => modalStorage.classList.remove('active'));
  btnCleanupOld.addEventListener('click', cleanupOldAudios);

  // Modal Logs
  btnOpenLogs.addEventListener('click', openLogsModal);
  btnCloseLogs.addEventListener('click', () => modalLogs.classList.remove('active'));
  btnRefreshLogs.addEventListener('click', fetchLogs);
  btnCopyLogs.addEventListener('click', () => {
    navigator.clipboard.writeText(logsContainer.innerText);
    btnCopyLogs.innerText = '✅ ¡Copiado!';
    setTimeout(() => btnCopyLogs.innerText = 'Copiar Logs', 2000);
  });

  // Botón de apagado / detención segura
  if (btnShutdown) {
    btnShutdown.addEventListener('click', async () => {
      if (confirm("¿Estás seguro de que deseas detener Transcriptor y cerrar la aplicación?")) {
        try {
          btnShutdown.disabled = true;
          btnShutdown.innerText = "Deteniendo servicio...";
          await fetch('/api/system/shutdown', { method: 'POST' });
          document.body.innerHTML = `
            <div style="height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; background: #0f172a; color: #f8fafc; font-family: Inter, sans-serif; text-align: center; padding: 20px;">
              <div style="font-size: 48px; margin-bottom: 16px;">👋</div>
              <h2 style="font-size: 24px; margin-bottom: 8px;">Transcriptor detenido</h2>
              <p style="color: #94a3b8; font-size: 14px; max-width: 420px; margin-bottom: 24px;">
                El servidor local se ha apagado correctamente y los puertos se han liberado. Ya podés cerrar esta pestaña del navegador.
              </p>
            </div>
          `;
        } catch (err) {
          alert("El servicio ya se ha cerrado.");
        }
      }
    });
  }
}

let audioCtx = null;
let audioSourceNode = null;
let audioSplitterNode = null;
let audioMergerNode = null;
let isMonoAudioMode = true; // Por defecto: centrado en ambos oídos para máxima inteligibilidad

function initWebAudioRouting() {
  if (audioCtx || !audioElement) return;
  try {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) return;
    audioCtx = new AudioContextClass();
    audioSourceNode = audioCtx.createMediaElementSource(audioElement);
    audioSplitterNode = audioCtx.createChannelSplitter(2);
    audioMergerNode = audioCtx.createChannelMerger(2);

    audioSourceNode.connect(audioSplitterNode);
    applyAudioChannelRouting();
    audioMergerNode.connect(audioCtx.destination);
  } catch (e) {
    console.warn("Web Audio API no inicializado:", e);
  }
}

function applyAudioChannelRouting() {
  if (!audioSplitterNode || !audioMergerNode) return;
  try {
    audioSplitterNode.disconnect();
    if (isMonoAudioMode) {
      // Modo Centrado: Enrutamos ambos canales a ambos auriculares para escuchar equilibrado
      audioSplitterNode.connect(audioMergerNode, 0, 0);
      audioSplitterNode.connect(audioMergerNode, 0, 1);
      audioSplitterNode.connect(audioMergerNode, 1, 0);
      audioSplitterNode.connect(audioMergerNode, 1, 1);
    } else {
      // Modo Estéreo L/R: Canal 0 (Micrófono) en canal izquierdo, Canal 1 (Llamada) en derecho
      audioSplitterNode.connect(audioMergerNode, 0, 0);
      audioSplitterNode.connect(audioMergerNode, 1, 1);
    }
  } catch (e) {
    console.warn("Error enrutando canales de audio:", e);
  }
}

window.seekAudio = function(seconds) {
  if (audioElement && !isNaN(seconds)) {
    audioElement.currentTime = Number(seconds);
    audioElement.play().catch(() => {});
  }
};

function switchView(viewName) {
  document.querySelectorAll('.view-panel').forEach(v => v.classList.remove('active'));
  if (viewName === 'empty') viewEmpty.classList.add('active');
  if (viewName === 'live') viewLive.classList.add('active');
  if (viewName === 'detail') viewDetail.classList.add('active');
  updateGlobalRecordingBanner();
}

function updateGlobalRecordingBanner() {
  if (!liveRecordingGlobalBanner) return;
  const isLive = viewLive && viewLive.classList.contains('active');
  if (activeRecordingMeetingId && !isLive) {
    liveRecordingGlobalBanner.style.display = 'flex';
  } else {
    liveRecordingGlobalBanner.style.display = 'none';
  }
}

async function returnToLiveRecording(meetingId) {
  try {
    activeRecordingMeetingId = meetingId;
    currentMeetingId = meetingId;
    const res = await fetch(`/api/meetings/${meetingId}`);
    if (res.ok) {
      const m = await res.json();
      liveTitleInput.value = m.title;
      liveScratchpad.value = m.scratchpad_notes || '';
      meterBoxLoopback.style.display = m.meeting_type === 'virtual' ? 'flex' : 'none';
      if (globalBannerTitle) globalBannerTitle.innerText = m.title;
      recordingSeconds = m.duration_seconds || 0;
      updateTimerDisplay();
    }
    switchView('live');
    if (!recordingTimer) {
      recordingTimer = setInterval(() => {
        recordingSeconds++;
        updateTimerDisplay();
      }, 1000);
    }
    if (!metersInterval) {
      metersInterval = setInterval(fetchAudioLevels, 120);
    }
    await loadMeetings();
  } catch (err) {
    console.error('Error volviendo a grabación en vivo:', err);
    switchView('live');
  }
}

// Comprueba si hay una reunión que quedó grabándose al recargar el navegador
async function checkActiveMeeting() {
  try {
    const res = await fetch('/api/meetings/active');
    if (!res.ok) return;
    const data = await res.json();
    if (data.active_meeting_id && data.is_recording) {
      activeRecordingMeetingId = data.active_meeting_id;
      await returnToLiveRecording(data.active_meeting_id);
    } else {
      activeRecordingMeetingId = null;
      updateGlobalRecordingBanner();
    }
  } catch (err) {
    console.warn('No se pudo sincronizar estado activo previo:', err);
  }
}

async function loadMeetings(query = '') {
  try {
    const url = query ? `/api/search?q=${encodeURIComponent(query)}` : '/api/meetings';
    const res = await fetch(url);
    const meetings = await res.json();

    meetingsList.innerHTML = '';
    if (meetings.length === 0) {
      meetingsList.innerHTML = '<li style="font-size:12px;color:var(--text-muted);padding:8px;">Sin reuniones aún</li>';
      return;
    }

    let hasPendingTasks = false;

    meetings.forEach(m => {
      if (['transcribing', 'synthesizing'].includes(m.status)) {
        hasPendingTasks = true;
      }

      const li = document.createElement('li');
      li.className = `meeting-item ${m.id === currentMeetingId ? 'active' : ''}`;

      const statusBadge = getStatusBadgeHtml(m.status);

      li.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
          <h4 style="margin:0;">${escapeHtml(m.title)}</h4>
          ${statusBadge}
        </div>
        <div class="meta">
          <span>${m.started_at}</span>
          <span>${m.meeting_type === 'virtual' ? '💻 Virtual' : '👥 Presencial'}</span>
        </div>
      `;
      li.addEventListener('click', () => {
        if (m.id === activeRecordingMeetingId || m.status === 'recording') {
          returnToLiveRecording(m.id);
        } else {
          openMeetingDetail(m.id);
        }
      });
      meetingsList.appendChild(li);
    });

    // Control de sondeo automático si hay alguna tarea en procesamiento
    const activeTask = meetings.find(m => ['transcribing', 'synthesizing'].includes(m.status));
    if (activeTask && !activeProcessingPoll) {
      startProcessingPoll(activeTask.id);
    } else if (!activeTask && activeProcessingPoll) {
      stopProcessingPoll();
    }
  } catch (err) {
    console.error('Error cargando reuniones:', err);
  }
}

function getStatusBadgeHtml(status) {
  switch (status) {
    case 'recording':
      return '<span class="badge-status" style="background:#ef4444;color:white;">🔴 Grabando</span>';
    case 'recorded':
    case 'queued':
      return '<span class="badge-status badge-recorded">🎙️ Grabada</span>';
    case 'transcribing':
      return '<span class="badge-status badge-transcribing">⚙️ Transcribiendo</span>';
    case 'transcribed':
      return '<span class="badge-status badge-transcribed">📝 Transcrita</span>';
    case 'synthesizing':
      return '<span class="badge-status badge-synthesizing">✨ Creando acta</span>';
    case 'completed':
      return '<span class="badge-status badge-completed">✅ Lista</span>';
    case 'error':
      return '<span class="badge-status badge-error">⚠️ Error</span>';
    default:
      return '';
  }
}

async function startMeeting(title, meetingType) {
  try {
    const payload = {
      title,
      meeting_type: meetingType
    };

    const res = await fetch('/api/meetings/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();

    currentMeetingId = data.id;
    activeRecordingMeetingId = data.id;
    liveTitleInput.value = data.title;
    liveScratchpad.value = '';
    meterBoxLoopback.style.display = meetingType === 'virtual' ? 'flex' : 'none';
    if (globalBannerTitle) globalBannerTitle.innerText = data.title;

    switchView('live');

    // Iniciar temporizador
    recordingSeconds = 0;
    updateTimerDisplay();
    clearInterval(recordingTimer);
    recordingTimer = setInterval(() => {
      recordingSeconds++;
      updateTimerDisplay();
    }, 1000);

    // Iniciar monitoreo de vúmetros de audio
    clearInterval(metersInterval);
    metersInterval = setInterval(fetchAudioLevels, 120);

    await loadMeetings();
  } catch (err) {
    alert(`Error iniciando grabación: ${err.message}`);
  }
}

function updateTimerDisplay() {
  const m = Math.floor(recordingSeconds / 60).toString().padStart(2, '0');
  const s = (recordingSeconds % 60).toString().padStart(2, '0');
  const formatted = `${m}:${s}`;
  liveTimer.innerText = formatted;
  if (globalBannerTimer) globalBannerTimer.innerText = formatted;
}

async function fetchAudioLevels() {
  try {
    const res = await fetch('/api/audio/levels');
    const data = await res.json();
    meterMic.style.width = `${Math.min(100, data.mic * 100)}%`;
    meterLoopback.style.width = `${Math.min(100, data.loopback * 100)}%`;
  } catch (e) {
    // Silencio en caso de micro-latencia transitoria
  }
}

async function saveScratchpad() {
  if (!currentMeetingId) return;
  try {
    await fetch(`/api/meetings/${currentMeetingId}/scratchpad`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ notes: liveScratchpad.value })
    });
  } catch (e) {
    console.error('Error autoguardando notas:', e);
  }
}

// Finalización instantánea: para la grabación y delega a la cola en segundo plano
async function stopMeeting() {
  const targetId = activeRecordingMeetingId || currentMeetingId;
  if (!targetId) return;

  btnStopMeeting.disabled = true;
  btnStopMeeting.innerText = 'Deteniendo...';
  if (btnGlobalStopMeeting) {
    btnGlobalStopMeeting.disabled = true;
    btnGlobalStopMeeting.innerText = 'Deteniendo...';
  }

  clearInterval(recordingTimer);
  clearInterval(metersInterval);
  meterMic.style.width = '0%';
  meterLoopback.style.width = '0%';

  try {
    await saveScratchpad();
    const res = await fetch(`/api/meetings/${targetId}/stop`, { method: 'POST' });
    if (!res.ok) throw new Error(await res.text());

    activeRecordingMeetingId = null;
    updateGlobalRecordingBanner();

    btnStopMeeting.disabled = false;
    btnStopMeeting.innerText = 'Finalizar Grabación';
    if (btnGlobalStopMeeting) {
      btnGlobalStopMeeting.disabled = false;
      btnGlobalStopMeeting.innerText = '⏹️ Finalizar';
    }

    // Abrir de inmediato la vista de detalle con el estado de la cola
    const finishedId = targetId;
    await loadMeetings();
    await openMeetingDetail(finishedId);
    await updateStorageSummary();
  } catch (err) {
    alert(`Error deteniendo reunión: ${err.message}`);
    btnStopMeeting.disabled = false;
    btnStopMeeting.innerText = 'Finalizar Grabación';
    if (btnGlobalStopMeeting) {
      btnGlobalStopMeeting.disabled = false;
      btnGlobalStopMeeting.innerText = '⏹️ Finalizar';
    }
  }
}

function startProcessingPoll(meetingId) {
  if (activeProcessingPoll) {
    clearInterval(activeProcessingPoll);
    activeProcessingPoll = null;
  }

  activeProcessingPoll = setInterval(async () => {
    try {
      const res = await fetch(`/api/meetings/${meetingId}`);
      if (!res.ok) return;
      const m = await res.json();

      // Si el usuario está viendo los detalles de esta reunión, actualizar la vista en vivo
      if (currentMeetingId === meetingId) {
        await openMeetingDetail(meetingId, false);
      }

      // Actualizar la lista lateral de reuniones y badges
      await loadMeetings(searchInput.value.trim());

      // Si el procesamiento finalizó, se canceló o falló
      if (['transcribed', 'completed', 'error', 'recorded'].includes(m.status)) {
        stopProcessingPoll();

        if (m.status === 'transcribed') {
          showNotificationToast('✅ ¡Transcripción Lista!', `Ya puedes generar el acta de "${m.title}" con el motor y plantilla que prefieras.`);
          playNotificationSound();
        } else if (m.status === 'completed') {
          showNotificationToast('✅ ¡Acta y Transcripción Listas!', `"${m.title}" se procesó exitosamente con IA.`);
          playNotificationSound();
        } else if (m.status === 'error') {
          showNotificationToast('⚠️ Error en Procesamiento', `Ocurrió un problema al procesar "${m.title}".`);
        }
      }
    } catch (e) {
      console.warn('Error en sondeo de procesamiento:', e);
    }
  }, 1500);
}

function stopProcessingPoll() {
  if (activeProcessingPoll) {
    clearInterval(activeProcessingPoll);
    activeProcessingPoll = null;
  }
}

function playNotificationSound() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.connect(gain);
    gain.connect(ctx.destination);

    const now = ctx.currentTime;
    osc.frequency.setValueAtTime(523.25, now); // Nota C5
    osc.frequency.exponentialRampToValueAtTime(783.99, now + 0.15); // Nota G5
    gain.gain.setValueAtTime(0.15, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.45);

    osc.start(now);
    osc.stop(now + 0.45);
  } catch (err) {
    // Silencioso en caso de bloqueo por política de navegador sin gesto
  }
}

function showNotificationToast(title, message) {
  let toast = document.getElementById('global-toast-notification');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'global-toast-notification';
    toast.style.cssText = `
      position: fixed;
      bottom: 24px;
      right: 24px;
      background: #0f172a;
      border: 1px solid #10b981;
      color: #f8fafc;
      padding: 14px 20px;
      border-radius: 8px;
      box-shadow: 0 10px 25px rgba(0, 0, 0, 0.5), 0 0 15px rgba(16, 185, 129, 0.25);
      display: flex;
      flex-direction: column;
      gap: 4px;
      z-index: 99999;
      font-family: inherit;
      transition: opacity 0.3s ease, transform 0.3s ease;
      transform: translateY(15px);
      opacity: 0;
      pointer-events: none;
    `;
    document.body.appendChild(toast);
  }

  toast.innerHTML = `
    <div style="display:flex;align-items:center;gap:8px;">
      <strong style="color:#34d399;font-size:14px;">${escapeHtml(title)}</strong>
    </div>
    <span style="color:#94a3b8;font-size:12px;">${escapeHtml(message)}</span>
  `;

  requestAnimationFrame(() => {
    toast.style.transform = 'translateY(0)';
    toast.style.opacity = '1';
  });

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(15px)';
  }, 5000);

  // Notificación nativa del sistema operativo Windows
  if ('Notification' in window && Notification.permission === 'granted') {
    try {
      new Notification(title, { body: message });
    } catch (e) {}
  }
}

async function triggerMeetingProcessing(meetingId) {
  const targetId = meetingId || currentMeetingId;
  if (!targetId) return;

  // Solicitar permiso de notificación del sistema si aún no se pidió
  if ('Notification' in window && Notification.permission === 'default') {
    Notification.requestPermission();
  }

  if (btnProcessMeeting) {
    btnProcessMeeting.disabled = true;
    btnProcessMeeting.innerText = 'Iniciando...';
  }
  if (btnBannerProcess) {
    btnBannerProcess.disabled = true;
    btnBannerProcess.innerText = 'Iniciando...';
  }

  try {
    const res = await fetch(`/api/meetings/${targetId}/process`, { method: 'POST' });
    if (!res.ok) throw new Error(await res.text());

    // Iniciar de inmediato el sondeo activo para refrescar en vivo y notificar al terminar
    startProcessingPoll(targetId);

    await loadMeetings();
    await openMeetingDetail(targetId, false);
  } catch (err) {
    alert(`Error al iniciar transcripción: ${err.message}`);
  } finally {
    if (btnProcessMeeting) {
      btnProcessMeeting.disabled = false;
      btnProcessMeeting.innerText = '📝 Transcribir Audio';
    }
    if (btnBannerProcess) {
      btnBannerProcess.disabled = false;
      btnBannerProcess.innerText = '📝 Transcribir Ahora';
    }
  }
}

async function triggerMeetingCancellation(meetingId) {
  const targetId = meetingId || currentMeetingId;
  if (!targetId) return;

  if (btnCancelProcessing) {
    btnCancelProcessing.disabled = true;
    btnCancelProcessing.innerText = 'Cancelando...';
  }
  if (btnBannerCancel) {
    btnBannerCancel.disabled = true;
    btnBannerCancel.innerText = 'Cancelando...';
  }

  try {
    const res = await fetch(`/api/meetings/${targetId}/cancel`, { method: 'POST' });
    if (!res.ok) throw new Error(await res.text());

    stopProcessingPoll();
    showNotificationToast('🛑 Procesamiento Cancelado', 'Se liberó la CPU y la reunión volvió al estado anterior.');

    await loadMeetings();
    await openMeetingDetail(targetId, false);
  } catch (err) {
    alert(`Error al cancelar procesamiento: ${err.message}`);
  } finally {
    if (btnCancelProcessing) {
      btnCancelProcessing.disabled = false;
      btnCancelProcessing.innerText = '🛑 Cancelar';
    }
    if (btnBannerCancel) {
      btnBannerCancel.disabled = false;
      btnBannerCancel.innerText = '🛑 Cancelar';
    }
  }
}

async function openMeetingDetail(meetingId, updateActiveSelection = true) {
  try {
    const res = await fetch(`/api/meetings/${meetingId}`);
    if (!res.ok) throw new Error('No se pudo cargar la reunión');
    const m = await res.json();

    // Si la reunión seleccionada está actualmente en curso, redirigir a la vista en vivo
    if (m.status === 'recording' || meetingId === activeRecordingMeetingId) {
      await returnToLiveRecording(meetingId);
      return;
    }

    if (updateActiveSelection) {
      currentMeetingId = meetingId;
    }
    currentMeetingData = m;

    detailTitle.innerText = m.title;
    detailDate.innerText = m.started_at;
    detailType.innerText = m.meeting_type === 'virtual' ? '💻 Llamada Virtual (Teams/Meet)' : '👥 Presencial';
    detailDuration.innerText = `⏱️ ${Math.floor(m.duration_seconds / 60)}m ${m.duration_seconds % 60}s`;

    // Estado y Badges
    detailStatusBadge.dataset.status = m.status;
    detailStatusBadge.innerHTML = getStatusBadgeHtml(m.status);

    // Gestión de Banners y Botones bajo demanda (Paso 1 y Paso 2)
    const isRecorded = ['recorded', 'queued'].includes(m.status);
    const isTranscribed = m.status === 'transcribed';
    const isProcessing = ['transcribing', 'synthesizing'].includes(m.status);
    const isCompleted = m.status === 'completed';
    const isError = m.status === 'error';
    const hasSegments = Array.isArray(m.segments) && m.segments.length > 0;
    const isNanoBusyForThis = Boolean(activeNanoGeneration && activeNanoGeneration.meetingId === m.id);
    const canGenerateMinutes = !isProcessing && !isRecorded && (isTranscribed || isCompleted || hasSegments);

    // Banner de Grabada (Lista para transcribir en Paso 1)
    if (detailReadyBanner) {
      detailReadyBanner.style.display = isRecorded ? 'block' : 'none';
    }

    // Banner de Transcripción lista (Paso 2 bajo demanda)
    if (detailTranscribedBanner) {
      detailTranscribedBanner.style.display = (isTranscribed && !isNanoBusyForThis) ? 'block' : 'none';
    }

    // Banner de Procesando activamente con opción de cancelar
    if (detailProcessingBanner) {
      detailProcessingBanner.style.display = isProcessing ? 'flex' : 'none';
      if (m.status === 'transcribing') {
        processingBannerTitle.innerText = '⚙️ Transcribiendo audio con Whisper local';
        processingBannerDesc.innerText = 'Identificando oradores en tu CPU. Puedes cancelar en cualquier momento.';
      } else if (m.status === 'synthesizing') {
        processingBannerTitle.innerText = '✨ Generando acta de reunión con IA local';
        processingBannerDesc.innerText = 'Sintetizando resumen y tareas. Puedes cancelar en cualquier momento.';
      }
    }

    // Botones de cabecera: Paso 1 (Transcribir) vs Cancelar
    if (btnProcessMeeting) {
      if (isRecorded) {
        btnProcessMeeting.style.display = 'inline-block';
        btnProcessMeeting.innerText = '📝 Transcribir Audio';
      } else if (isError) {
        btnProcessMeeting.style.display = 'inline-block';
        btnProcessMeeting.innerText = '🔄 Reintentar Transcripción';
      } else {
        btnProcessMeeting.style.display = 'none';
      }
    }

    if (btnCancelProcessing) {
      btnCancelProcessing.style.display = isProcessing ? 'inline-block' : 'none';
      btnCancelProcessing.innerText = '🛑 Cancelar';
    }

    // Botón secundario de re-transcripción en la pestaña de transcripción
    if (btnRetranscribe) {
      btnRetranscribe.style.display = (m.has_audio && (isTranscribed || isCompleted) && !isProcessing) ? 'inline-block' : 'none';
    }

    // Panel de Generación / Regeneración de Acta (Paso 2)
    if (minutesGeneratorPanel) {
      minutesGeneratorPanel.style.display = (canGenerateMinutes || isNanoBusyForThis) ? 'block' : 'none';
    }
    if (btnGenerateMinutes) {
      btnGenerateMinutes.disabled = isNanoBusyForThis;
      btnGenerateMinutes.innerText = m.minutes_markdown ? '🔄 Regenerar Acta' : '✨ Generar Acta';
    }
    if (btnCancelNano) {
      btnCancelNano.style.display = isNanoBusyForThis ? 'inline-block' : 'none';
    }
    if (nanoProgressBox) {
      nanoProgressBox.style.display = isNanoBusyForThis ? 'block' : 'none';
    }

    // 1. Renderizar Acta de Resumen
    detailMinutes.dataset.raw = m.minutes_markdown;
    const downloadUrl = `/api/meetings/${m.id}/minutes/download`;
    if (m.minutes_markdown) {
      detailMinutes.innerHTML = renderMarkdown(m.minutes_markdown);
      if (minutesOutputToolbar) minutesOutputToolbar.style.display = 'flex';
      if (btnDownloadMinutes) {
        btnDownloadMinutes.href = downloadUrl;
        btnDownloadMinutes.style.display = 'inline-flex';
      }
      if (btnInlineDownloadMinutes) {
        btnInlineDownloadMinutes.href = downloadUrl;
        btnInlineDownloadMinutes.style.display = 'inline-flex';
      }
    } else {
      if (minutesOutputToolbar) minutesOutputToolbar.style.display = 'none';
      if (btnDownloadMinutes) btnDownloadMinutes.style.display = 'none';
      if (btnInlineDownloadMinutes) btnInlineDownloadMinutes.style.display = 'none';
      if (isProcessing) {
        detailMinutes.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">Procesando reunión en segundo plano...</p>';
      } else if (isRecorded) {
        detailMinutes.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">(Grabación guardada. Haz clic en "Transcribir Audio" para obtener la transcripción primero.)</p>';
      } else if (isTranscribed) {
        detailMinutes.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">(Transcripción lista. Selecciona un motor de IA y plantilla arriba y haz clic en "Generar Acta".)</p>';
      } else {
        detailMinutes.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">(Sin acta disponible para esta sesión)</p>';
      }
    }

    // 2. Renderizar Transcripción Original con Oradores
    detailTranscript.dataset.raw = m.full_transcript;
    if (m.segments && m.segments.length > 0) {
      if (btnDownloadTranscript) {
        btnDownloadTranscript.href = `/api/meetings/${m.id}/transcript/download?format=md`;
        btnDownloadTranscript.style.display = 'inline-flex';
      }
      detailTranscript.innerHTML = m.segments.map(s => `
        <div class="transcript-row">
          <div class="transcript-speaker ${s.speaker_channel === 0 ? 'speaker-me' : 'speaker-other'}">
            ${escapeHtml(s.speaker_label)}
          </div>
          <div class="transcript-content">
            <div class="transcript-header-line">
              <button class="transcript-time-btn" onclick="seekAudio(${s.start_sec})" title="Reproducir desde ${s.timestamp}">
                ⏱️ ${s.timestamp}
              </button>
            </div>
            <div class="transcript-text">${escapeHtml(s.text)}</div>
          </div>
        </div>
      `).join('');
    } else if (isProcessing) {
      detailTranscript.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">La transcripción se está procesando actualmente...</p>';
      if (btnDownloadTranscript) btnDownloadTranscript.style.display = 'none';
    } else if (isRecorded) {
      detailTranscript.innerHTML = '<p style="color:var(--text-muted);font-style:italic;">(Audio listo. La transcripción palabra por palabra se generará al procesar la reunión).</p>';
      if (btnDownloadTranscript) btnDownloadTranscript.style.display = 'none';
    } else {
      detailTranscript.innerHTML = `<p style="color:var(--text-muted);font-size:14px;">${escapeHtml(m.full_transcript)}</p>`;
      if (btnDownloadTranscript) btnDownloadTranscript.style.display = 'none';
    }

    // 3. Renderizar Apuntes
    detailScratchpad.innerHTML = `<pre style="font-family:var(--font-sans);white-space:pre-wrap;font-size:14px;color:var(--text-main);">${escapeHtml(m.scratchpad_notes || '(Sin apuntes tomados)')}</pre>`;

    // 4. Audio Player
    if (m.has_audio) {
      audioElement.src = `/api/meetings/${m.id}/audio`;
      if (btnDownloadAudio) {
        btnDownloadAudio.href = `/api/meetings/${m.id}/audio?download=true`;
      }
      audioPlayerContainer.style.display = 'flex';
    } else {
      audioPlayerContainer.style.display = 'none';
    }

    switchView('detail');
  } catch (err) {
    console.error('Error cargando detalle:', err);
  }
}

// Actualización del resumen de almacenamiento en el sidebar
async function updateStorageSummary() {
  try {
    const res = await fetch('/api/storage');
    if (!res.ok) return;
    const data = await res.json();
    storageSummaryBadge.innerText = `${data.total_audio_mb} MB`;
  } catch (e) {
    storageSummaryBadge.innerText = '--';
  }
}

// Modal de Almacenamiento
async function openStorageModal() {
  try {
    const res = await fetch('/api/storage');
    if (res.ok) {
      const data = await res.json();
      storageTotalMb.innerText = `${data.total_audio_mb} MB`;
      storageTotalFiles.innerText = `${data.total_audio_files} grabaciones`;
      storageOldMb.innerText = `${data.old_audio_7d_mb} MB`;
      storageOldCount.innerText = data.old_audio_7d_count;
    }
    modalStorage.classList.add('active');
  } catch (err) {
    alert('Error obteniendo estado de almacenamiento: ' + err.message);
  }
}

async function cleanupOldAudios() {
  if (!confirm('¿Deseas liberar los archivos de audio de reuniones realizadas hace más de 7 días?\n\nLas transcripciones de texto, notas y actas completas se conservarán para siempre.')) {
    return;
  }
  try {
    btnCleanupOld.disabled = true;
    btnCleanupOld.innerText = 'Liberando...';
    const res = await fetch('/api/storage/cleanup?days=7', { method: 'POST' });
    const data = await res.json();
    alert(`✅ Operación completada:\nSe liberaron ${data.freed_mb} MB eliminando ${data.deleted_count} archivos de audio antiguos.`);
    btnCleanupOld.disabled = false;
    btnCleanupOld.innerText = '🧹 Liberar audios > 7 días';
    modalStorage.classList.remove('active');
    await updateStorageSummary();
    if (currentMeetingId) await openMeetingDetail(currentMeetingId, false);
  } catch (e) {
    alert('Error al limpiar audios: ' + e.message);
    btnCleanupOld.disabled = false;
    btnCleanupOld.innerText = '🧹 Liberar audios > 7 días';
  }
}

// Modal de Logs de Diagnóstico
async function openLogsModal() {
  modalLogs.classList.add('active');
  await fetchLogs();
}

async function fetchLogs() {
  logsContainer.innerText = 'Cargando registros...';
  try {
    const res = await fetch('/api/system/logs');
    if (res.ok) {
      const data = await res.json();
      logsContainer.innerText = (data.lines && data.lines.length > 0)
        ? data.lines.join('\n')
        : 'El log no contiene registros aún.';
      logsContainer.scrollTop = logsContainer.scrollHeight;
    } else {
      const errText = await res.text();
      logsContainer.innerText = `No se pudieron recuperar los logs del servidor (Error ${res.status}):\n${errText}`;
    }
  } catch (err) {
    logsContainer.innerText = 'Error de conexión con el servicio: ' + err.message;
  }
}

// Inicialización de Controles de IA Local (Chrome Gemini Nano) y Plantillas
async function initMinutesControls() {
  try {
    const res = await fetch('/api/templates');
    if (res.ok) {
      const data = await res.json();
      templatesCache = Array.isArray(data.templates) ? data.templates : [];
      populateTemplatesSelect();
    }
  } catch (err) {
    console.warn('No se pudieron cargar las plantillas de acta:', err);
  }

  try {
    if (window.NanoMinutesEngine) {
      nanoCapabilities = await window.NanoMinutesEngine.detectCapabilities();
    }
  } catch (err) {
    console.warn('Error detectando Chrome Gemini Nano:', err);
  }

  updateNanoCapabilityBadge();

  if (selectAiEngine) {
    const savedEngine = localStorage.getItem('transcriptor_ai_engine');
    const validEngines = ['chrome-nano', 'ollama', 'fallback'];
    const canUseNano = Boolean(nanoCapabilities && nanoCapabilities.canUseNano);
    if (savedEngine && validEngines.includes(savedEngine) && (savedEngine !== 'chrome-nano' || canUseNano)) {
      selectAiEngine.value = savedEngine;
    } else {
      selectAiEngine.value = canUseNano ? 'chrome-nano' : 'fallback';
    }
  }
}

function populateTemplatesSelect(selectedId = null) {
  if (!selectMinutesTemplate) return;
  selectMinutesTemplate.innerHTML = '';

  templatesCache.forEach((tpl) => {
    const opt = document.createElement('option');
    opt.value = tpl.id;
    opt.textContent = tpl.is_custom ? `✏️ ${tpl.name}` : tpl.name;
    selectMinutesTemplate.appendChild(opt);
  });

  const preferred = selectedId || localStorage.getItem('transcriptor_minutes_template') || 'standard';
  if (templatesCache.some((t) => t.id === preferred)) {
    selectMinutesTemplate.value = preferred;
  } else if (templatesCache.length > 0) {
    selectMinutesTemplate.value = templatesCache[0].id;
  }
  updateTemplateHint();
}

function updateTemplateHint() {
  if (!templateDescriptionHint || !selectMinutesTemplate) return;
  const tpl = templatesCache.find((t) => t.id === selectMinutesTemplate.value);
  templateDescriptionHint.innerText = tpl ? tpl.description : '';
}

function updateNanoCapabilityBadge() {
  if (!nanoCapabilityBadge) return;
  if (nanoCapabilities && nanoCapabilities.readyImmediately) {
    nanoCapabilityBadge.className = 'nano-badge ready';
    nanoCapabilityBadge.innerText = '✅ Chrome Gemini Nano listo (100% local)';
  } else if (nanoCapabilities && nanoCapabilities.canUseNano) {
    nanoCapabilityBadge.className = 'nano-badge warn';
    nanoCapabilityBadge.innerText = '⏳ Chrome Gemini Nano descargable (se preparará al generar)';
  } else {
    nanoCapabilityBadge.className = 'nano-badge warn';
    nanoCapabilityBadge.innerText = '⚠️ Chrome Gemini Nano no detectado (usa Ollama o Respaldo Extractivo)';
  }
}

function updateNanoProgressUi(percent, message) {
  if (nanoProgressBox) nanoProgressBox.style.display = 'block';
  if (nanoProgressText) nanoProgressText.innerText = message || 'Procesando...';
  if (nanoProgressFill) {
    const pct = Math.max(0, Math.min(100, Number(percent) || 0));
    nanoProgressFill.style.width = `${pct}%`;
  }
}

function cancelNanoGeneration() {
  if (activeNanoGeneration && activeNanoGeneration.controller) {
    activeNanoGeneration.controller.abort();
  }
}

async function handleGenerateMinutes() {
  const targetId = currentMeetingId;
  if (!targetId) return;

  const engine = selectAiEngine ? selectAiEngine.value : 'chrome-nano';
  const templateId = selectMinutesTemplate ? selectMinutesTemplate.value : 'standard';

  localStorage.setItem('transcriptor_ai_engine', engine);
  localStorage.setItem('transcriptor_minutes_template', templateId);

  let meetingData = currentMeetingData && currentMeetingData.id === targetId ? currentMeetingData : null;
  try {
    const freshRes = await fetch(`/api/meetings/${targetId}`);
    if (!freshRes.ok) throw new Error('No se pudo obtener la reunión actualizada.');
    meetingData = await freshRes.json();
    currentMeetingData = meetingData;
  } catch (err) {
    alert(`Error cargando datos de la reunión: ${err.message}`);
    return;
  }

  const templateObj = templatesCache.find((t) => t.id === templateId) || null;

  if (engine === 'chrome-nano') {
    if (!window.NanoMinutesEngine) {
      alert('El módulo de Chrome Gemini Nano no se cargó correctamente.');
      return;
    }
    const controller = new AbortController();
    activeNanoGeneration = { meetingId: targetId, controller };

    if (detailTranscribedBanner) detailTranscribedBanner.style.display = 'none';
    if (btnGenerateMinutes) {
      btnGenerateMinutes.disabled = true;
      btnGenerateMinutes.innerText = '✨ Generando...';
    }
    if (btnCancelNano) btnCancelNano.style.display = 'inline-block';
    updateNanoProgressUi(10, 'Inicializando Chrome Gemini Nano en tu equipo...');

    try {
      const result = await window.NanoMinutesEngine.generateMinutes({
        title: meetingData.title,
        scratchpadNotes: meetingData.scratchpad_notes || '',
        transcriptText: meetingData.full_transcript || '',
        template: templateObj,
        signal: controller.signal,
        onProgress: (info) => {
          updateNanoProgressUi(info.percent, info.message);
        },
      });

      updateNanoProgressUi(98, 'Guardando acta localmente...');
      const saveRes = await fetch(`/api/meetings/${targetId}/minutes`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          raw_markdown: result.markdown,
          engine: result.mode,
          template_id: templateId,
        }),
      });
      if (!saveRes.ok) throw new Error(await saveRes.text());

      activeNanoGeneration = null;
      await loadMeetings(searchInput.value.trim());
      if (currentMeetingId === targetId) {
        await openMeetingDetail(targetId, false);
      }
      playNotificationSound();
      showNotificationToast('✅ ¡Acta generada en local!', `"${meetingData.title}" lista con Chrome Gemini Nano.`);
    } catch (err) {
      activeNanoGeneration = null;
      if (err && err.name === 'AbortError') {
        showNotificationToast('🛑 Generación cancelada', 'Se detuvo la creación del acta en Chrome.');
      } else {
        alert(
          `No se pudo generar el acta con Chrome Gemini Nano:\n${err.message}\n\nPuedes seleccionar "Ollama (Local)" o "Respaldo Extractivo (Sin IA)" e intentarlo de nuevo.`
        );
      }
      await loadMeetings(searchInput.value.trim());
      if (currentMeetingId === targetId) {
        await openMeetingDetail(targetId, false);
      }
    } finally {
      activeNanoGeneration = null;
      if (nanoProgressBox) nanoProgressBox.style.display = 'none';
      if (btnCancelNano) btnCancelNano.style.display = 'none';
      if (btnGenerateMinutes) {
        btnGenerateMinutes.disabled = false;
        btnGenerateMinutes.innerText = currentMeetingData && currentMeetingData.minutes_markdown ? '🔄 Regenerar Acta' : '✨ Generar Acta';
      }
    }
    return;
  }

  // Motores en backend: Ollama o Respaldo Extractivo
  if (btnGenerateMinutes) {
    btnGenerateMinutes.disabled = true;
    btnGenerateMinutes.innerText = '✨ Generando...';
  }
  updateNanoProgressUi(
    45,
    engine === 'ollama' ? 'Sintetizando acta en local con Ollama...' : 'Generando acta estructurada con respaldo extractivo...'
  );

  try {
    const synthRes = await fetch(`/api/meetings/${targetId}/synthesize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ engine, template_id: templateId }),
    });
    if (!synthRes.ok) throw new Error(await synthRes.text());

    await loadMeetings(searchInput.value.trim());
    if (currentMeetingId === targetId) {
      await openMeetingDetail(targetId, false);
    }
    playNotificationSound();
    showNotificationToast('✅ ¡Acta generada!', `"${meetingData.title}" lista.`);
  } catch (err) {
    alert(`Error generando acta en backend: ${err.message}`);
  } finally {
    if (nanoProgressBox) nanoProgressBox.style.display = 'none';
    if (btnGenerateMinutes) {
      btnGenerateMinutes.disabled = false;
      btnGenerateMinutes.innerText = currentMeetingData && currentMeetingData.minutes_markdown ? '🔄 Regenerar Acta' : '✨ Generar Acta';
    }
  }
}

function openCustomTemplateModal() {
  if (!modalCustomTemplate) return;
  const customTpl = templatesCache.find((t) => t.id === 'custom');
  if (customTplNameInput) {
    customTplNameInput.value = customTpl ? customTpl.name : 'Personalizada';
  }
  if (customTplInstructionsInput) {
    customTplInstructionsInput.value = customTpl ? customTpl.instructions : '';
  }
  modalCustomTemplate.classList.add('active');
}

async function saveCustomTemplateFromModal() {
  const name = customTplNameInput ? customTplNameInput.value.trim() : 'Personalizada';
  const instructions = customTplInstructionsInput ? customTplInstructionsInput.value.trim() : '';
  if (!instructions) {
    alert('Las instrucciones de la plantilla no pueden estar vacías.');
    return;
  }

  if (btnSaveCustomTpl) {
    btnSaveCustomTpl.disabled = true;
    btnSaveCustomTpl.innerText = 'Guardando...';
  }

  try {
    const res = await fetch('/api/templates/custom', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: name || 'Personalizada', instructions }),
    });
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    const updatedTpl = data.template;

    const idx = templatesCache.findIndex((t) => t.id === 'custom');
    if (idx >= 0) {
      templatesCache[idx] = updatedTpl;
    } else {
      templatesCache.push(updatedTpl);
    }
    localStorage.setItem('transcriptor_minutes_template', 'custom');
    populateTemplatesSelect('custom');
    modalCustomTemplate.classList.remove('active');
    showNotificationToast('✅ Plantilla guardada', 'Tu plantilla personalizada quedó guardada en local.');
  } catch (err) {
    alert(`Error guardando plantilla personalizada: ${err.message}`);
  } finally {
    if (btnSaveCustomTpl) {
      btnSaveCustomTpl.disabled = false;
      btnSaveCustomTpl.innerText = '💾 Guardar Plantilla';
    }
  }
}

function formatInlineMarkdown(text) {
  return String(text || '')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^\s*](?:[^*\n]*?[^\s*])?)\*/g, '<em>$1</em>');
}

// Renderizador Markdown seguro por bloques (encabezados, listas * y -, numeradas, checklists y citas)
function renderMarkdown(md) {
  const escaped = String(md || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  const lines = escaped.split(/\r?\n/);
  const out = [];
  let listType = null;

  const closeList = () => {
    if (listType) {
      out.push(`</${listType}>`);
      listType = null;
    }
  };

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      closeList();
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,3})\s+(.*)$/);
    if (headingMatch) {
      closeList();
      const level = headingMatch[1].length;
      out.push(`<h${level}>${formatInlineMarkdown(headingMatch[2])}</h${level}>`);
      continue;
    }

    const quoteMatch = trimmed.match(/^&gt;\s?(.*)$/);
    if (quoteMatch) {
      closeList();
      out.push(`<blockquote>${formatInlineMarkdown(quoteMatch[1])}</blockquote>`);
      continue;
    }

    const checkMatch = trimmed.match(/^(?:[-*]\s+)*[-*]\s+\[( |x|X)\]\s+(.*)$/);
    if (checkMatch) {
      if (listType !== 'ul') {
        closeList();
        out.push('<ul>');
        listType = 'ul';
      }
      const isChecked = checkMatch[1].toLowerCase() === 'x' ? 'checked' : '';
      out.push(`<li class="checklist-item"><input type="checkbox" ${isChecked} disabled> <span>${formatInlineMarkdown(checkMatch[2])}</span></li>`);
      continue;
    }

    const bulletMatch = trimmed.match(/^[-*]\s+(.*)$/);
    if (bulletMatch) {
      if (listType !== 'ul') {
        closeList();
        out.push('<ul>');
        listType = 'ul';
      }
      out.push(`<li>${formatInlineMarkdown(bulletMatch[1])}</li>`);
      continue;
    }

    const orderedMatch = trimmed.match(/^\d+\.\s+(.*)$/);
    if (orderedMatch) {
      if (listType !== 'ol') {
        closeList();
        out.push('<ol>');
        listType = 'ol';
      }
      out.push(`<li>${formatInlineMarkdown(orderedMatch[1])}</li>`);
      continue;
    }

    closeList();
    out.push(`<p>${formatInlineMarkdown(trimmed)}</p>`);
  }

  closeList();
  return out.join('\n');
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.innerText = text;
  return div.innerHTML;
}
