import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';

let currentTranscriptData = null;
let currentTranscriptFormat = 'clean';
let initialized = false;

export async function checkSavedLinksTxt() {
  try {
    const data = await apiFetch('/api/transcripts/saved-links');
    if (data.found && data.total > 0) {
      const el = document.getElementById('linksTxtCount');
      if (el) el.innerText = data.total;
    }
  } catch (_) {}
}

export async function loadFromLinksTxt() {
  try {
    const data = await apiFetch('/api/transcripts/saved-links');
    if (data.links && data.links.length > 0) {
      document.getElementById('ytbUrlsInput').value = data.links.join('\n');
      showToast(`Đã nạp ${data.links.length} liên kết từ links.txt`, 'info');
    }
  } catch (_) {
    showToast('Không thể đọc tệp links.txt', 'error');
  }
}

export function displaySingleTranscript(item) {
  document.getElementById('transcriptMetaCard').classList.remove('hidden');
  document.getElementById('transcriptTitle').innerText = item.title;
  document.getElementById('transcriptDuration').innerText = item.duration_formatted;
  document.getElementById('transcriptWordCount').innerText = item.word_count + ' từ';
  document.getElementById('transcriptLang').innerText = item.language;

  const pBadge = document.getElementById('transcriptPlatformBadge');
  if (pBadge) pBadge.innerText = item.platform_label || 'Video';

  const eBadge = document.getElementById('transcriptEngineBadge');
  if (eBadge) {
    eBadge.innerText = item.engine_label || (item.engine === 'whisper' ? 'Whisper AI' : 'Subtitles');
  }

  updateTranscriptView();
}

function handleBatchTranscript(batch) {
  document.getElementById('transcriptMetaCard').classList.remove('hidden');
  document.getElementById('transcriptTitle').innerText = `Batch Transcripts: ${batch.success_count} / ${batch.total} thành công`;
  document.getElementById('transcriptDuration').innerText = `Tổng ${batch.total} video`;
  document.getElementById('transcriptWordCount').innerText = '';

  const combinedClean = batch.results
    .filter((r) => r.success)
    .map((r) => `=== [${r.title}] ===\n\n${r.clean_text}\n\n`)
    .join('--------------------------------------------\n\n');

  const combinedTs = batch.results
    .filter((r) => r.success)
    .map((r) => `=== [${r.title}] ===\n\n${r.timestamped_text}\n\n`)
    .join('--------------------------------------------\n\n');

  currentTranscriptData = {
    clean_text: combinedClean,
    timestamped_text: combinedTs,
    srt_text: combinedTs,
  };
  updateTranscriptView();
}

export async function startTranscriptFetch() {
  const urlsText = document.getElementById('ytbUrlsInput').value.trim();
  const lang = document.getElementById('ytbLangSelect').value;
  const engine = document.getElementById('transcriptEngineSelect').value;
  const modelSize = document.getElementById('transcriptModelSize').value;

  if (!urlsText) {
    showToast('Vui lòng nhập đường dẫn video (YouTube, Instagram, Facebook, TikTok)', 'warning');
    return;
  }

  const btn = document.getElementById('btnFetchTranscript');
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang bóc băng video...</span>`;
  refreshIcons(btn);

  const formData = new FormData();
  formData.append('batch_urls', urlsText);
  formData.append('lang', lang);
  formData.append('engine', engine);
  formData.append('model_size', modelSize);

  try {
    const data = await apiFetch('/api/transcripts/fetch', {
      method: 'POST',
      body: formData,
    });

    if (data.single) {
      const singleData = data.data;
      if (!singleData.success) {
        throw new Error(singleData.error || 'Video không có phụ đề');
      }
      currentTranscriptData = singleData;
      displaySingleTranscript(singleData);
      showToast(`Bóc băng thành công (${singleData.platform_label || 'Video'})!`, 'success');
    } else {
      handleBatchTranscript(data);
      showToast(`Đã xử lý ${data.success_count}/${data.total} video`, 'success');
    }
    bus.emit('storage:refresh');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="file-text" stroke-width="1.75" class="w-4 h-4"></i><span>Bắt đầu bóc băng phụ đề</span>`;
    refreshIcons(btn);
  }
}

export function setTranscriptFormat(fmt) {
  currentTranscriptFormat = fmt;
  ['clean', 'timestamped', 'srt'].forEach((f) => {
    const btn = document.getElementById(`fmtBtn-${f}`);
    if (!btn) return;
    btn.classList.toggle('active', f === fmt);
  });
  updateTranscriptView();
}

export function updateTranscriptView() {
  if (!currentTranscriptData) return;
  const txtArea = document.getElementById('transcriptOutput');
  if (!txtArea) return;
  if (currentTranscriptFormat === 'clean') {
    txtArea.value = currentTranscriptData.clean_text || '';
  } else if (currentTranscriptFormat === 'timestamped') {
    txtArea.value = currentTranscriptData.timestamped_text || '';
  } else {
    txtArea.value = currentTranscriptData.srt_text || '';
  }
}

export function copyTranscriptText() {
  const txt = document.getElementById('transcriptOutput').value;
  if (!txt) return;
  navigator.clipboard.writeText(txt);
  showToast('Đã sao chép nội dung vào Clipboard', 'success');
}

export function downloadTranscriptFile(ext) {
  const txt = document.getElementById('transcriptOutput').value;
  if (!txt) return;
  const blob = new Blob([txt], { type: 'text/plain;charset=utf-8' });
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objUrl;
  a.download = `transcript_${Date.now()}.${ext}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
}

export function setCurrentTranscriptData(data) {
  currentTranscriptData = data;
}

export function initTranscriptsModule() {
  if (initialized) return;
  initialized = true;
  checkSavedLinksTxt();
}

export function registerTranscriptGlobals() {
  Object.assign(window, {
    checkSavedLinksTxt,
    loadFromLinksTxt,
    startTranscriptFetch,
    displaySingleTranscript,
    setTranscriptFormat,
    updateTranscriptView,
    copyTranscriptText,
    downloadTranscriptFile,
  });
}
