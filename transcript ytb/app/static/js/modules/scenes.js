import { apiFetch } from '../core/api.js';
import {
  bus,
  createTrackedObjectUrl,
  refreshIcons,
  renderBatchedList,
  revokeTrackedObjectUrl,
  showToast,
  state,
} from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import { renderLinkedAssetChip, renderSendToMenu } from '../ui/handoff.js';

let selectedVideoFile = null;
let selectedSampleVideo = null;
let linkedSceneAssetRef = null;
let currentSceneSessionId = null;
let extractionMode = 'smart_scene';
let currentThreshold = 0.28;
let currentInterval = 2.0;
let currentCount = 15;
let currentFps = 2;
let sceneImageFormat = 'jpg';
let currentScenes = [];
let currentLightboxUrl = '';
let manualCaptureSessionId = null;
let initialized = false;

export function formatPreviewTime(seconds) {
  const s = Math.max(0, Number(seconds) || 0);
  const totalMs = Math.round(s * 1000);
  const ms = totalMs % 1000;
  const totalSec = Math.floor(totalMs / 1000);
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const base = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${String(ms).padStart(3, '0')}`;
  return hrs > 0 ? `${String(hrs).padStart(2, '0')}:${base}` : base;
}

function updateScenePreviewTimecode() {
  const v = document.getElementById('scenePreviewVideo');
  const tc = document.getElementById('scenePreviewTimecode');
  if (!v || !tc) return;
  const cur = formatPreviewTime(v.currentTime || 0);
  const dur = formatPreviewTime(isFinite(v.duration) ? v.duration : 0);
  tc.innerText = `${cur} / ${dur}`;
}

function initScenePreviewListeners() {
  const v = document.getElementById('scenePreviewVideo');
  if (!v) return;
  v.addEventListener('loadedmetadata', () => {
    const resBadge = document.getElementById('scenePreviewRes');
    if (resBadge && v.videoWidth && v.videoHeight) {
      resBadge.innerText = `${v.videoWidth}x${v.videoHeight}`;
      resBadge.classList.remove('hidden');
    }
    updateScenePreviewTimecode();
  });
  v.addEventListener('timeupdate', updateScenePreviewTimecode);
  v.addEventListener('seeked', updateScenePreviewTimecode);
}

export function loadScenePreview(src, isObjectUrl = false) {
  const card = document.getElementById('sceneVideoPreviewCard');
  const v = document.getElementById('scenePreviewVideo');
  const resBadge = document.getElementById('scenePreviewRes');
  if (!card || !v) return;

  if (!isObjectUrl) {
    revokeTrackedObjectUrl('scenePreview');
  }
  manualCaptureSessionId = null;
  if (resBadge) resBadge.classList.add('hidden');
  v.src = src;
  v.load();
  card.classList.remove('hidden');
  updateScenePreviewTimecode();
  refreshIcons(card);
}

export function clearScenePreview() {
  const card = document.getElementById('sceneVideoPreviewCard');
  const v = document.getElementById('scenePreviewVideo');
  if (v) {
    v.pause();
    v.removeAttribute('src');
    v.load();
  }
  revokeTrackedObjectUrl('scenePreview');
  manualCaptureSessionId = null;
  if (card) card.classList.add('hidden');
}

export function seekScenePreview(pos) {
  const v = document.getElementById('scenePreviewVideo');
  if (!v || !isFinite(v.duration)) return;
  v.pause();
  if (pos === 'start') {
    v.currentTime = 0;
  } else if (pos === 'end') {
    v.currentTime = Math.max(0, v.duration - 0.04);
  }
}

export function stepScenePreview(deltaSec) {
  const v = document.getElementById('scenePreviewVideo');
  if (!v || !isFinite(v.duration)) return;
  v.pause();
  v.currentTime = Math.max(0, Math.min(v.duration, (v.currentTime || 0) + deltaSec));
}

export function stepSceneFrame(deltaFrames) {
  const v = document.getElementById('scenePreviewVideo');
  if (!v || !isFinite(v.duration)) return;
  v.pause();
  const step = deltaFrames * (1 / 30);
  v.currentTime = Math.max(0, Math.min(v.duration, (v.currentTime || 0) + step));
}

export function appendTimestampToken(tok) {
  const el = document.getElementById('sceneTimestampsInput');
  if (!el) return;
  const cur = el.value.trim();
  el.value = cur ? `${cur}, ${tok}` : tok;
}

export function pinCurrentTimestamp() {
  const v = document.getElementById('scenePreviewVideo');
  if (!v) return;
  const formatted = formatPreviewTime(v.currentTime || 0);
  appendTimestampToken(formatted);
  setExtractionMode('timestamps');
  showToast(`Đã ghim mốc ${formatted} vào danh sách cắt`, 'info');
}

export async function captureCurrentVideoFrame() {
  const v = document.getElementById('scenePreviewVideo');
  if (!v || !v.videoWidth || !v.videoHeight) {
    showToast('Video chưa sẵn sàng để chụp frame', 'warning');
    return;
  }

  const btn = document.getElementById('btnCaptureFrameNow');
  if (btn) btn.disabled = true;

  try {
    const canvas = document.createElement('canvas');
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(v, 0, 0, canvas.width, canvas.height);

    const mimeType = sceneImageFormat === 'png' ? 'image/png' : 'image/jpeg';
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, mimeType, 0.95));
    if (!blob) throw new Error('Không thể tạo ảnh từ khung hình này');

    const curSec = v.currentTime || 0;
    const nextIdx = (manualCaptureSessionId ? currentScenes.length : 0) + 1;
    let label = `Frame #${nextIdx}`;
    if (curSec <= 0.05) label = 'Frame Đầu';
    else if (isFinite(v.duration) && v.duration > 0 && curSec >= v.duration - 0.1) label = 'Frame Cuối';

    const formData = new FormData();
    formData.append('file', blob, `frame.${sceneImageFormat}`);
    if (manualCaptureSessionId) formData.append('session_id', manualCaptureSessionId);
    formData.append('timestamp_sec', curSec.toFixed(3));
    formData.append('label', label);
    formData.append('image_format', sceneImageFormat);
    formData.append('index', String(nextIdx));

    const data = await apiFetch('/api/scenes/save-frame', { method: 'POST', body: formData });

    const isNewCaptureSession = !manualCaptureSessionId;
    manualCaptureSessionId = data.session_id;
    if (isNewCaptureSession) {
      currentScenes = [];
      document.getElementById('scenesGrid').innerHTML = '';
    }

    currentScenes.push(data.scene);
    document.getElementById('resTotalScenes').innerText = currentScenes.length;
    document.getElementById('resResolutionBadge').innerText = `${v.videoWidth}x${v.videoHeight}`;
    document.getElementById('resDurationBadge').innerText = formatPreviewTime(isFinite(v.duration) ? v.duration : 0);
    document.getElementById('downloadZipBtn').href = data.zip_url;
    document.getElementById('scenesGrid').insertAdjacentHTML('beforeend', createSceneCardHtml(data.scene));
    const resContainer = document.getElementById('sceneResultsContainer');
    resContainer.classList.remove('hidden');
    refreshIcons(resContainer);
    showToast(`Đã chụp ${data.scene.label} (${data.scene.timestamp})`, 'success');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}

export function quickExtractFirstLast() {
  setExtractionMode('first_last');
  startSceneExtraction();
}

export function handleFileSelected(file) {
  selectedVideoFile = file;
  selectedSampleVideo = null;
  linkedSceneAssetRef = null;
  renderLinkedAssetChip('sceneLinkedAssetBox', null);
  window.activeDownloadedSessionId = null;
  document.getElementById('sceneYoutubeUrl').value = '';

  document.getElementById('dropPrompt').classList.add('hidden');
  document.getElementById('fileSelectedBanner').classList.remove('hidden');
  document.getElementById('selectedFileName').innerText = file.name;
  document.getElementById('selectedFileSize').innerText = (file.size / (1024 * 1024)).toFixed(2) + ' MB';

  const objUrl = createTrackedObjectUrl('scenePreview', file);
  loadScenePreview(objUrl, true);

  showToast(`Đã chọn tệp: ${file.name}`, 'info');
  refreshIcons(document.getElementById('tab-scenes'));
}

export function removeSelectedFile(e) {
  if (e) e.stopPropagation();
  selectedVideoFile = null;
  window.activeDownloadedSessionId = null;
  document.getElementById('videoFileInput').value = '';
  document.getElementById('fileSelectedBanner').classList.add('hidden');
  document.getElementById('dropPrompt').classList.remove('hidden');
  if (!selectedSampleVideo) {
    clearScenePreview();
  }
}

export async function loadSampleVideos() {
  try {
    const data = await apiFetch('/api/scenes/samples');
    const container = document.getElementById('sampleVideoChips');
    if (!container) return;
    if (data.samples && data.samples.length > 0) {
      container.innerHTML = data.samples
        .map(
          (s) => `
          <button type="button" onclick="selectSampleVideo('${s.filename}')" class="sample-chip btn-secondary !py-1 !px-2.5 !text-xs">
            <i data-lucide="play" stroke-width="1.75" class="w-3 h-3 text-[var(--accent)]"></i>
            <span class="truncate max-w-[140px]">${s.name} (${s.duration})</span>
          </button>`
        )
        .join('');
      refreshIcons(container);
    } else {
      container.innerHTML = `<span class="text-xs text-[var(--text-muted)]">Chưa có video mẫu trong thư mục.</span>`;
    }
  } catch (err) {
    console.error(err);
  }
}

export function selectSampleVideo(filename) {
  selectedVideoFile = null;
  linkedSceneAssetRef = null;
  renderLinkedAssetChip('sceneLinkedAssetBox', null);
  window.activeDownloadedSessionId = null;
  document.getElementById('videoFileInput').value = '';
  document.getElementById('fileSelectedBanner').classList.add('hidden');
  document.getElementById('dropPrompt').classList.remove('hidden');
  selectedSampleVideo = filename;
  document.getElementById('sceneYoutubeUrl').value = '';
  loadScenePreview(`/sample-media/${encodeURIComponent(filename)}`, false);
  showToast(`Đã chọn video mẫu: ${filename}`, 'info');
  document.querySelectorAll('.sample-chip').forEach((el) => {
    if (el.innerText.includes(filename.slice(0, 10))) {
      el.classList.add('!border-[var(--accent)]', '!text-[var(--accent)]');
    } else {
      el.classList.remove('!border-[var(--accent)]', '!text-[var(--accent)]');
    }
  });
}

export function clearSceneUrl() {
  document.getElementById('sceneYoutubeUrl').value = '';
}

export function setExtractionMode(mode) {
  extractionMode = mode;
  ['smart_scene', 'first_last', 'frames_fps', 'timestamps', 'interval', 'count', 'keyframe'].forEach((m) => {
    const btn = document.getElementById(`modeBtn-${m}`);
    if (!btn) return;
    if (m === mode) {
      btn.classList.add('active');
      const icon = btn.querySelector('svg, i');
      if (icon) icon.classList.replace('text-[var(--text-muted)]', 'text-[var(--accent)]');
    } else {
      btn.classList.remove('active');
      const icon = btn.querySelector('svg, i');
      if (icon) icon.classList.replace('text-[var(--accent)]', 'text-[var(--text-muted)]');
    }
  });

  document.getElementById('paramThreshold').classList.toggle('hidden', mode !== 'smart_scene');
  document.getElementById('paramFirstLast').classList.toggle('hidden', mode !== 'first_last');
  document.getElementById('paramFramesFps').classList.toggle('hidden', mode !== 'frames_fps');
  document.getElementById('paramTimestamps').classList.toggle('hidden', mode !== 'timestamps');
  document.getElementById('paramInterval').classList.toggle('hidden', mode !== 'interval');
  document.getElementById('paramCount').classList.toggle('hidden', mode !== 'count');
  refreshIcons(document.getElementById('tab-scenes'));
}

export function setSceneImageFormat(fmt) {
  sceneImageFormat = fmt === 'png' ? 'png' : 'jpg';
  ['jpg', 'png'].forEach((f) => {
    const btn = document.getElementById(`imgFmtBtn-${f}`);
    if (!btn) return;
    if (f === sceneImageFormat) {
      btn.className = 'px-2.5 py-1 rounded-[var(--radius-sm)] bg-[var(--accent)] text-white font-semibold';
    } else {
      btn.className = 'px-2.5 py-1 rounded-[var(--radius-sm)] bg-[var(--bg-base)] text-[var(--text-secondary)] border border-[var(--border)]';
    }
  });
}

export function setFpsVal(val) {
  currentFps = val;
  document.getElementById('fpsValLabel').innerText = val === 0 ? 'Gốc (Tất cả frame)' : `${val} fps`;
  document.querySelectorAll('.fps-chip').forEach((c) => {
    const txt = c.innerText.trim().toLowerCase();
    const chipVal = txt === 'gốc' ? 0 : parseFloat(txt);
    if (chipVal === val) {
      c.className = 'fps-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--accent)] text-white font-semibold';
    } else {
      c.className = 'fps-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--bg-base)] text-[var(--text-secondary)] border border-[var(--border)]';
    }
  });
}

export function setIntervalVal(sec) {
  currentInterval = sec;
  document.getElementById('intervalVal').innerText = sec.toFixed(1) + ' giây / ảnh';
  document.querySelectorAll('.interval-chip').forEach((c) => {
    if (parseFloat(c.innerText) === sec) {
      c.className = 'interval-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--accent)] text-white font-semibold';
    } else {
      c.className = 'interval-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--bg-base)] text-[var(--text-secondary)] border border-[var(--border)]';
    }
  });
}

export function setCountVal(n) {
  currentCount = n;
  document.getElementById('countVal').innerText = n + ' ảnh';
  document.querySelectorAll('.count-chip').forEach((c) => {
    if (parseInt(c.innerText) === n) {
      c.className = 'count-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--accent)] text-white font-semibold';
    } else {
      c.className = 'count-chip py-1.5 rounded-[var(--radius-sm)] bg-[var(--bg-base)] text-[var(--text-secondary)] border border-[var(--border)]';
    }
  });
}

export async function startSceneExtraction() {
  const ytbUrl = document.getElementById('sceneYoutubeUrl').value.trim();

  if (!selectedVideoFile && !selectedSampleVideo && !ytbUrl && !window.activeDownloadedSessionId && !linkedSceneAssetRef) {
    showToast('Vui lòng chọn tệp video hoặc dán liên kết YouTube', 'warning');
    return;
  }

  const formData = new FormData();
  if (selectedVideoFile) {
    formData.append('file', selectedVideoFile);
  } else if (linkedSceneAssetRef) {
    formData.append('asset_ref', JSON.stringify(linkedSceneAssetRef));
  } else if (selectedSampleVideo) {
    formData.append('sample_filename', selectedSampleVideo);
  } else if (window.activeDownloadedSessionId) {
    formData.append('download_session_id', window.activeDownloadedSessionId);
  } else if (ytbUrl) {
    formData.append('youtube_url', ytbUrl);
  }

  formData.append('mode', extractionMode);
  formData.append('threshold', currentThreshold);
  formData.append('interval', currentInterval);
  formData.append('count', currentCount);
  formData.append('image_format', sceneImageFormat);
  formData.append('fps', currentFps);
  formData.append('start_time', (document.getElementById('frameStartTime')?.value || '').trim());
  formData.append('end_time', (document.getElementById('frameEndTime')?.value || '').trim());
  formData.append('timestamps', (document.getElementById('sceneTimestampsInput')?.value || '').trim());
  formData.append('include_middle', document.getElementById('includeMiddleFrameChk')?.checked ? 'true' : 'false');
  formData.append('max_frames', document.getElementById('frameMaxCount')?.value || '120');

  const btn = document.getElementById('btnStartScene');
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang gửi tác vụ...</span>`;
  refreshIcons(btn);

  try {
    const data = await apiFetch('/api/scenes/extract', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });

    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'scenes_extract');
      showToast('Đã đưa tác vụ tách Scene vào hàng đợi nền!', 'info');
    } else {
      manualCaptureSessionId = null;
      renderSceneResults(data);
      bus.emit('storage:refresh');
    }
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="scissors" stroke-width="1.75" class="w-4 h-4"></i><span>Trích xuất Scene ngay</span>`;
    refreshIcons(btn);
  }
}

export function createSceneCardHtml(s) {
  const labelBadge = s.label
    ? `<span class="absolute top-2 left-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--accent)]/90 text-[10px] font-semibold text-white shadow">${s.label}</span>`
    : '';
  const sessId = s.session_id || currentSceneSessionId || (s.url ? s.url.split('/')[2] : '');
  const sendMenu = sessId && s.filename
    ? renderSendToMenu({ source: 'scenes', session_id: sessId, filename: s.filename }, ['prompts', 'watermark'], s.label || s.filename)
    : '';
  return `
    <div class="ui-card !p-0 overflow-hidden border border-[var(--border)] hover:border-[var(--accent)] transition flex flex-col justify-between group">
      <div class="relative bg-[var(--bg-elevated)] aspect-video overflow-hidden cursor-pointer" onclick="openLightbox('${s.url}', '${s.timestamp}')">
        <img src="${s.url}" alt="Scene ${s.id}" class="w-full h-full object-cover group-hover:scale-105 transition duration-300" loading="lazy" decoding="async">
        ${labelBadge}
        <span class="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--bg-base)]/90 text-[11px] font-mono font-medium text-[var(--text-primary)] border border-[var(--border)] tabular-nums">
          ${s.timestamp}
        </span>
        <div class="absolute inset-0 bg-[var(--accent-soft)] opacity-0 group-hover:opacity-100 transition flex items-center justify-center">
          <span class="w-7 h-7 rounded-full bg-[var(--bg-base)]/80 text-white flex items-center justify-center">
            <i data-lucide="zoom-in" stroke-width="1.75" class="w-3.5 h-3.5"></i>
          </span>
        </div>
      </div>

      <div class="p-2 bg-[var(--bg-surface)] border-t border-[var(--border)] flex items-center justify-between gap-1.5">
        <button onclick="copyImageDirectly('${s.url}', this)" title="Sao chép pixel ảnh vào Clipboard" class="btn-primary flex-1 !py-1.5 !px-2 !text-xs !rounded-[var(--radius-sm)]">
          <i data-lucide="copy" stroke-width="1.75" class="w-3.5 h-3.5"></i>
          <span>Sao chép ảnh</span>
        </button>

        <button onclick="openPromptModal('${s.url}')" title="Tạo Prompt ComfyUI & AI Video từ khung hình này" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
          <i data-lucide="sparkles" stroke-width="1.75" class="w-3.5 h-3.5"></i>
        </button>

        ${sendMenu}

        <a href="${s.url}" download="${s.filename}" title="Tải tệp ảnh" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--text-muted)] hover:text-[var(--text-primary)]">
          <i data-lucide="download" stroke-width="1.75" class="w-3.5 h-3.5"></i>
        </a>
      </div>
    </div>
  `;
}

export function renderSceneResults(data) {
  if (!data) return;
  currentSceneSessionId = data.session_id || null;
  currentScenes = data.scenes || [];
  document.getElementById('resTotalScenes').innerText = data.total_scenes ?? currentScenes.length;
  document.getElementById('resResolutionBadge').innerText = data.video_info?.resolution || 'Unknown';
  document.getElementById('resDurationBadge').innerText = data.video_info?.duration_formatted || '00:00';
  document.getElementById('downloadZipBtn').href = data.zip_url || '#';

  const grid = document.getElementById('scenesGrid');
  renderBatchedList({
    container: grid,
    items: currentScenes,
    batchSize: 40,
    renderItem: createSceneCardHtml,
    onBatchAppended: (el) => refreshIcons(el),
  });

  const container = document.getElementById('sceneResultsContainer');
  container.classList.remove('hidden');
  refreshIcons(container);
  container.scrollIntoView({ behavior: 'smooth' });
}

function ensurePngBlob(blob) {
  if (blob.type === 'image/png') return Promise.resolve(blob);
  return new Promise((resolve) => {
    const img = new Image();
    const objUrl = URL.createObjectURL(blob);
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = img.width;
        canvas.height = img.height;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0);
        canvas.toBlob((b) => resolve(b), 'image/png');
      } finally {
        URL.revokeObjectURL(objUrl);
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(objUrl);
      resolve(blob);
    };
    img.src = objUrl;
  });
}

export async function copyImageDirectly(imageUrl, btnElement) {
  const origText = btnElement ? btnElement.innerHTML : null;
  if (btnElement) {
    btnElement.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span class="text-xs">Đang sao chép...</span>`;
    refreshIcons(btnElement);
  }

  try {
    const response = await fetch(imageUrl);
    const blob = await response.blob();
    const pngBlob = await ensurePngBlob(blob);

    await navigator.clipboard.write([new ClipboardItem({ 'image/png': pngBlob })]);

    showToast('Đã sao chép ảnh vào Clipboard (Ctrl + V để dán)', 'success');
    if (btnElement) {
      btnElement.innerHTML = `<i data-lucide="check" stroke-width="1.75" class="w-3.5 h-3.5"></i><span class="text-xs">Đã chép!</span>`;
      refreshIcons(btnElement);
      setTimeout(() => {
        btnElement.innerHTML = origText;
        refreshIcons(btnElement);
      }, 2000);
    }
  } catch (err) {
    console.error('Clipboard copy failed:', err);
    try {
      await navigator.clipboard.writeText(window.location.origin + imageUrl);
      showToast('Đã sao chép URL ảnh thay thế', 'warning');
    } catch (_) {
      showToast('Không thể sao chép vào bộ nhớ tạm: ' + err.message, 'error');
    }
    if (btnElement) {
      btnElement.innerHTML = origText;
      refreshIcons(btnElement);
    }
  }
}

export function copyAllTimestamps() {
  if (!currentScenes || currentScenes.length === 0) return;
  const text = currentScenes
    .map((s) => (s.label ? `${s.timestamp} - ${s.label}` : `${s.timestamp} - Scene #${s.id}`))
    .join('\n');
  navigator.clipboard.writeText(text);
  showToast('Đã sao chép toàn bộ danh sách mốc thời gian', 'success');
}

export function openLightbox(url, timestamp) {
  currentLightboxUrl = url;
  document.getElementById('lightboxImg').src = url;
  document.getElementById('lightboxTimestamp').innerText = timestamp;
  const modal = document.getElementById('lightboxModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function closeLightbox() {
  const modal = document.getElementById('lightboxModal');
  if (modal) modal.classList.add('hidden');
}

export function copyCurrentLightboxImg() {
  if (currentLightboxUrl) {
    copyImageDirectly(currentLightboxUrl, document.getElementById('lightboxCopyBtn'));
  }
}

function initDropzone() {
  const dropzone = document.getElementById('videoDropzone');
  const fileInput = document.getElementById('videoFileInput');
  if (!dropzone || !fileInput) return;

  dropzone.addEventListener('click', (e) => {
    if (!e.target.closest('button')) {
      fileInput.click();
    }
  });

  fileInput.addEventListener('change', (e) => {
    if (e.target.files && e.target.files[0]) {
      handleFileSelected(e.target.files[0]);
    }
  });

  ['dragenter', 'dragover'].forEach((name) => {
    dropzone.addEventListener(name, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.add('drop-active');
    });
  });

  ['dragleave', 'drop'].forEach((name) => {
    dropzone.addEventListener(name, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove('drop-active');
    });
  });

  dropzone.addEventListener('drop', (e) => {
    const dt = e.dataTransfer;
    if (dt.files && dt.files[0]) {
      handleFileSelected(dt.files[0]);
    }
  });
}

export function initScenesModule() {
  if (initialized) return;
  initialized = true;

  initDropzone();
  initScenePreviewListeners();
  loadSampleVideos();

  const slider = document.getElementById('thresholdSlider');
  if (slider) {
    slider.addEventListener('input', (e) => {
      currentThreshold = parseFloat(e.target.value);
      document.getElementById('thresholdVal').innerText = Math.round(currentThreshold * 100) + '%';
    });
  }

  bus.on('job:completed', (job) => {
    if (job.type === 'scenes_extract' && job.result && state.activeTab === 'scenes') {
      manualCaptureSessionId = null;
      renderSceneResults(job.result);
      bus.emit('storage:refresh');
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'scenes_extract' && job.result) {
      bus.emit('tab:switch', 'scenes');
      manualCaptureSessionId = null;
      renderSceneResults(job.result);
    }
  });

  bus.on('asset:handoff', ({ targetTab, assetRef, label, autoFocus }) => {
    if (targetTab !== 'scenes' || !assetRef) return;
    selectedVideoFile = null;
    selectedSampleVideo = null;
    window.activeDownloadedSessionId = null;
    linkedSceneAssetRef = assetRef;
    if (autoFocus) bus.emit('tab:switch', 'scenes');
    renderLinkedAssetChip('sceneLinkedAssetBox', assetRef, label, () => {
      linkedSceneAssetRef = null;
      renderLinkedAssetChip('sceneLinkedAssetBox', null);
    });
    showToast(`Đã liên kết "${label || assetRef.filename || assetRef.session_id}" vào Tách Scene`, 'info');
  });
}

export function registerSceneGlobals() {
  Object.assign(window, {
    loadScenePreview,
    clearScenePreview,
    seekScenePreview,
    stepScenePreview,
    stepSceneFrame,
    pinCurrentTimestamp,
    captureCurrentVideoFrame,
    quickExtractFirstLast,
    handleFileSelected,
    removeSelectedFile,
    loadSampleVideos,
    selectSampleVideo,
    clearSceneUrl,
    setExtractionMode,
    setSceneImageFormat,
    setFpsVal,
    appendTimestampToken,
    setIntervalVal,
    setCountVal,
    startSceneExtraction,
    copyImageDirectly,
    copyAllTimestamps,
    openLightbox,
    closeLightbox,
    copyCurrentLightboxImg,
  });
}
