import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast, state } from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import { renderLinkedAssetChip } from '../ui/handoff.js';

let initialized = false;
let linkedWhisperAssetRef = null;

export function applyWhisperResult(data) {
  if (!data || !data.success) return;
  window.lastWhisperData = data;
  const box = document.getElementById('whisperResultBox');
  const out = document.getElementById('whisperOutputText');
  if (box) box.classList.remove('hidden');
  if (out) out.value = data.timestamped_text || data.clean_text || '';
}

export async function startWhisperTranscribe() {
  const fileInput = document.getElementById('whisperFileInput');
  const urlInput = document.getElementById('whisperUrlInput');
  const onlineUrl = urlInput ? urlInput.value.trim() : '';

  const hasFile = fileInput && fileInput.files && fileInput.files[0];
  if (!hasFile && !onlineUrl && !linkedWhisperAssetRef) {
    showToast('Vui lòng chọn tệp video/audio, liên kết asset hoặc dán liên kết video trực tuyến', 'warning');
    return;
  }

  const model = document.getElementById('whisperModel').value;
  const lang = document.getElementById('whisperLang').value;

  const btn = document.getElementById('btnWhisper');
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang gửi tác vụ Whisper...</span>`;
  refreshIcons(btn);

  const formData = new FormData();
  if (hasFile) {
    formData.append('file', fileInput.files[0]);
  } else if (linkedWhisperAssetRef) {
    formData.append('asset_ref', JSON.stringify(linkedWhisperAssetRef));
  } else {
    formData.append('media_url', onlineUrl);
  }
  formData.append('model_size', model);
  formData.append('language', lang);

  try {
    const data = await apiFetch('/api/whisper/transcribe', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });

    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'whisper_transcribe');
      showToast('Đã đưa tác vụ Whisper AI vào hàng đợi nền!', 'info');
    } else {
      if (!data.success) throw new Error(data.error || 'Lỗi bóc băng');
      applyWhisperResult(data);
      showToast(`Hoàn thành bóc băng giọng nói Whisper AI (${data.detected_language || 'auto'}) - Sẵn sàng tạo AI Shorts!`, 'success');
      bus.emit('storage:refresh');
    }
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="play" stroke-width="1.75" class="w-4 h-4"></i><span>Bắt đầu bóc băng ngoại tuyến</span>`;
    refreshIcons(btn);
  }
}

export function copyWhisperText() {
  const txt = document.getElementById('whisperOutputText').value;
  if (!txt) return;
  navigator.clipboard.writeText(txt);
  showToast('Đã sao chép nội dung Whisper vào Clipboard', 'success');
}

export function handleWhisperUrlPaste(e) {
  const clipboardData = e.clipboardData || window.clipboardData;
  const pasted = clipboardData ? clipboardData.getData('text') : '';
  if (!pasted) return;
  const matches = pasted.match(/https?:\/\/[^\s"'<>]+/gi) || [];
  if (matches.length >= 1) {
    e.preventDefault();
    const url = matches[0].replace(/[.,;!?]+$/, '');
    document.getElementById('whisperUrlInput').value = url;
    showToast('Đã tự động trích xuất liên kết sạch cho Whisper AI!', 'info');
  }
}

export function initWhisperModule() {
  if (initialized) return;
  initialized = true;

  bus.on('job:completed', (job) => {
    if (job.type === 'whisper_transcribe' && job.result && state.activeTab === 'whisper') {
      applyWhisperResult(job.result);
      bus.emit('storage:refresh');
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'whisper_transcribe' && job.result) {
      bus.emit('tab:switch', 'whisper');
      applyWhisperResult(job.result);
    }
  });

  bus.on('asset:handoff', ({ targetTab, assetRef, label, autoFocus }) => {
    if (targetTab !== 'whisper' || !assetRef) return;
    linkedWhisperAssetRef = assetRef;
    const fileInput = document.getElementById('whisperFileInput');
    if (fileInput) fileInput.value = '';
    if (autoFocus) bus.emit('tab:switch', 'whisper');
    renderLinkedAssetChip('whisperLinkedAssetBox', assetRef, label, () => {
      linkedWhisperAssetRef = null;
      renderLinkedAssetChip('whisperLinkedAssetBox', null);
    });
    showToast(`Đã liên kết "${label || assetRef.filename || assetRef.session_id}" vào Whisper AI`, 'info');
  });
}

export function registerWhisperGlobals() {
  Object.assign(window, {
    startWhisperTranscribe,
    copyWhisperText,
    handleWhisperUrlPaste,
  });
}
