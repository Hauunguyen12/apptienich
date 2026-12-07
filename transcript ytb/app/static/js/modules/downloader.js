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
import { renderSendToMenu } from '../ui/handoff.js';
import { loadScenePreview } from './scenes.js';
import { setCurrentTranscriptData, updateTranscriptView } from './transcripts.js';

let selectedDlFormat = 'video';
let selectedDlQuality = '1080';
let selectedDlCutMode = 'fast';
let currentDlData = null;
let currentInspectedVideo = null;
let dlSourceMode = 'url';
let selectedDlLocalFile = null;
let dlLocalFileDurationSec = 0;
let initialized = false;

export function getCurrentDlData() {
  return currentDlData;
}

export function getSelectedDlLocalFile() {
  return selectedDlLocalFile;
}

export function setDlSourceMode(mode) {
  dlSourceMode = mode;
  const btnUrl = document.getElementById('btnDlModeUrl');
  const btnLocal = document.getElementById('btnDlModeLocal');
  const blockUrl = document.getElementById('dlSourceBlockUrl');
  const blockLocal = document.getElementById('dlSourceBlockLocal');
  const btnText = document.getElementById('btnStartDownloadText');
  const btnIcon = document.getElementById('dlBtnIcon');

  if (mode === 'url') {
    if (btnUrl) btnUrl.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium transition flex items-center gap-1.5 bg-[var(--accent)] text-white shadow-sm';
    if (btnLocal) btnLocal.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)] transition flex items-center gap-1.5';
    if (blockUrl) blockUrl.classList.remove('hidden');
    if (blockLocal) blockLocal.classList.add('hidden');
    if (btnText) btnText.innerText = 'Bắt đầu tải video ngay';
    if (btnIcon) btnIcon.setAttribute('data-lucide', 'download');
  } else {
    if (btnLocal) btnLocal.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium transition flex items-center gap-1.5 bg-[var(--accent)] text-white shadow-sm';
    if (btnUrl) btnUrl.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)] transition flex items-center gap-1.5';
    if (blockUrl) blockUrl.classList.add('hidden');
    if (blockLocal) blockLocal.classList.remove('hidden');
    if (btnText) btnText.innerText = 'Bắt đầu cắt & xuất video ngay';
    if (btnIcon) btnIcon.setAttribute('data-lucide', 'scissors');
  }
  refreshIcons(document.getElementById('tab-downloader'));
}

function initDlLocalDropzone() {
  const dropzone = document.getElementById('dlLocalDropzone');
  if (!dropzone) return;

  ['dragenter', 'dragover'].forEach((eventName) => {
    dropzone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.add('border-[var(--accent)]', 'bg-[var(--accent-soft)]');
    });
  });

  ['dragleave', 'drop'].forEach((eventName) => {
    dropzone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove('border-[var(--accent)]', 'bg-[var(--accent-soft)]');
    });
  });

  dropzone.addEventListener('drop', (e) => {
    const dt = e.dataTransfer;
    const files = dt ? dt.files : null;
    if (files && files.length > 0) {
      handleDlLocalFileSelected(files[0]);
    }
  });
}

export function parseTimeToSec(str) {
  if (!str) return 0;
  const clean = str.trim();
  const parts = clean.split(':').map(Number);
  if (parts.some(isNaN)) return 0;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 1) return parts[0];
  return 0;
}

export function formatSecToHms(sec) {
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) {
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function handleDlLocalFileSelected(file) {
  if (!file) return;
  selectedDlLocalFile = file;

  const fileNameEl = document.getElementById('dlLocalFileName');
  const fileSizeEl = document.getElementById('dlLocalFileSize');
  const fileDurEl = document.getElementById('dlLocalFileDuration');
  const promptEl = document.getElementById('dlLocalDropPrompt');
  const bannerEl = document.getElementById('dlLocalFileBanner');

  if (fileNameEl) fileNameEl.innerText = file.name;
  const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
  if (fileSizeEl) fileSizeEl.innerText = `${sizeMb} MB`;
  if (fileDurEl) fileDurEl.innerText = 'Đang đọc thời lượng...';

  if (promptEl) promptEl.classList.add('hidden');
  if (bannerEl) bannerEl.classList.remove('hidden');

  const vPlayer = document.getElementById('dlVideoPlayer');
  const aPlayer = document.getElementById('dlAudioPlayer');
  if (aPlayer) {
    aPlayer.classList.add('hidden');
    aPlayer.pause();
  }
  if (vPlayer) {
    const objectUrl = createTrackedObjectUrl('dlLocalPreview', file);
    vPlayer.src = objectUrl;
    vPlayer.classList.remove('hidden');
    vPlayer.onloadedmetadata = () => {
      dlLocalFileDurationSec = vPlayer.duration || 0;
      const formatted = formatSecToHms(dlLocalFileDurationSec);
      if (fileDurEl) fileDurEl.innerText = formatted;

      document.getElementById('dlStartTime').value = '00:00:00';
      document.getElementById('dlEndTime').value = dlLocalFileDurationSec > 60 ? '00:01:00' : formatted;

      const trimCheck = document.getElementById('dlEnableTrim');
      if (trimCheck && !trimCheck.checked) {
        trimCheck.checked = true;
        toggleTrimControls();
      }
    };
  }

  const emptyState = document.getElementById('dlEmptyState');
  const activeResult = document.getElementById('dlActiveResult');
  const resFileName = document.getElementById('dlResultFileName');
  const badgeSize = document.getElementById('dlBadgeSize');
  const trimRange = document.getElementById('dlResultTrimRange');

  if (emptyState) emptyState.classList.add('hidden');
  if (activeResult) activeResult.classList.remove('hidden');
  if (resFileName) resFileName.innerText = file.name;
  if (badgeSize) badgeSize.innerText = `${sizeMb} MB`;
  if (trimRange) trimRange.innerText = 'Video tải lên từ máy (Sẵn sàng cắt)';

  showToast(`Đã chọn video: ${file.name}`, 'info');
  refreshIcons(document.getElementById('tab-downloader'));
}

export function removeDlLocalFile() {
  selectedDlLocalFile = null;
  dlLocalFileDurationSec = 0;
  revokeTrackedObjectUrl('dlLocalPreview');

  const input = document.getElementById('dlLocalFileInput');
  if (input) input.value = '';
  const promptEl = document.getElementById('dlLocalDropPrompt');
  const bannerEl = document.getElementById('dlLocalFileBanner');
  if (promptEl) promptEl.classList.remove('hidden');
  if (bannerEl) bannerEl.classList.add('hidden');

  const vPlayer = document.getElementById('dlVideoPlayer');
  if (vPlayer) {
    vPlayer.pause();
    vPlayer.removeAttribute('src');
    vPlayer.load();
    vPlayer.classList.add('hidden');
  }
  const emptyState = document.getElementById('dlEmptyState');
  const activeResult = document.getElementById('dlActiveResult');
  if (emptyState) emptyState.classList.remove('hidden');
  if (activeResult) activeResult.classList.add('hidden');

  showToast('Đã hủy chọn tệp video cục bộ', 'info');
}

export function captureDlStartFromPlayer() {
  const vPlayer = document.getElementById('dlVideoPlayer');
  if (!vPlayer || isNaN(vPlayer.currentTime)) {
    showToast('Chưa có video đang phát để lấy mốc thời gian', 'warning');
    return;
  }
  const cur = vPlayer.currentTime;
  document.getElementById('dlStartTime').value = formatSecToHms(cur);
  showToast(`Đã gán mốc bắt đầu: ${formatSecToHms(cur)}`, 'info');
}

export function captureDlEndFromPlayer() {
  const vPlayer = document.getElementById('dlVideoPlayer');
  if (!vPlayer || isNaN(vPlayer.currentTime)) {
    showToast('Chưa có video đang phát để lấy mốc thời gian', 'warning');
    return;
  }
  const cur = vPlayer.currentTime;
  document.getElementById('dlEndTime').value = formatSecToHms(cur);
  showToast(`Đã gán mốc kết thúc: ${formatSecToHms(cur)}`, 'info');
}

export function setDlCutMode(mode) {
  selectedDlCutMode = mode;
  const btnFast = document.getElementById('dlCutModeBtn-fast');
  const btnAcc = document.getElementById('dlCutModeBtn-accurate');
  if (btnFast) btnFast.classList.toggle('active', mode === 'fast');
  if (btnAcc) btnAcc.classList.toggle('active', mode === 'accurate');
  const hint = document.getElementById('dlCutModeHint');
  if (hint) {
    hint.innerText = mode === 'fast'
      ? 'Bám Keyframe gốc, tốc độ cao nhất (~3-5s)'
      : 'Re-encode biên cắt, chính xác từng frame';
  }
}

export function setDlOption(fmt, qual) {
  selectedDlFormat = fmt;
  selectedDlQuality = qual;

  ['video-1080', 'video-720', 'video-best', 'audio-mp3'].forEach((k) => {
    const btn = document.getElementById(`dlOptBtn-${k}`);
    if (!btn) return;
    const isTarget = k === `${fmt}-${qual}`;
    btn.classList.toggle('active', isTarget);
    const icon = btn.querySelector('svg, i');
    if (icon) {
      if (isTarget) icon.classList.replace('text-[var(--text-muted)]', 'text-[var(--accent)]');
      else icon.classList.replace('text-[var(--accent)]', 'text-[var(--text-muted)]');
    }
  });
  refreshIcons(document.getElementById('tab-downloader'));
}

export function extractUrlsFromText(rawText) {
  if (!rawText || typeof rawText !== 'string') return [];
  const preSpaced = rawText.replace(/([^\s\n\r])(https?:\/\/)/gi, '$1\n$2');
  const tokens = preSpaced.split(/[\r\n,;\t]+/);
  const urls = [];
  const seen = new Set();
  const urlRegex = /(https?:\/\/[^\s"'<>\(\)]+)/i;
  for (let token of tokens) {
    token = token.trim();
    if (!token) continue;
    const match = token.match(urlRegex);
    if (match) {
      const url = match[1].trim().replace(/[.,;:)">]+$/, '');
      if (url && (url.startsWith('http://') || url.startsWith('https://')) && !seen.has(url)) {
        seen.add(url);
        urls.push(url);
      }
    }
  }
  return urls;
}

export function handleDlUrlPaste(e) {
  const clipboardData = e.clipboardData || window.clipboardData;
  if (!clipboardData) return;
  const pastedText = clipboardData.getData('text');
  if (!pastedText) return;

  const extracted = extractUrlsFromText(pastedText);
  if (extracted.length > 1 || (extracted.length === 1 && pastedText.includes('http') && pastedText.trim() !== extracted[0])) {
    e.preventDefault();
    const textarea = document.getElementById('dlYoutubeUrl');
    const currentVal = (textarea.value || '').trim();
    if (!currentVal) {
      textarea.value = extracted.join('\n');
    } else {
      const existing = extractUrlsFromText(currentVal);
      textarea.value = [...new Set([...existing, ...extracted])].join('\n');
    }
    handleDlUrlChange();
    showToast(`Đã tự động tách và nạp ${extracted.length} liên kết video!`, 'info');
  }
}

export function formatDlUrls() {
  const textarea = document.getElementById('dlYoutubeUrl');
  const urls = extractUrlsFromText(textarea.value);
  if (urls.length === 0) {
    showToast('Chưa có liên kết video nào để định dạng', 'warning');
    return;
  }
  textarea.value = urls.join('\n');
  handleDlUrlChange();
  showToast(`Đã định dạng chuẩn ${urls.length} liên kết video`, 'success');
}

export async function loadDlFromLinksTxt() {
  try {
    const data = await apiFetch('/api/transcripts/saved-links');
    if (data.links && data.links.length > 0) {
      document.getElementById('dlYoutubeUrl').value = data.links.join('\n');
      handleDlUrlChange();
      showToast(`Đã nạp ${data.links.length} liên kết từ links.txt`, 'info');
    } else {
      showToast('Tệp links.txt chưa có liên kết nào', 'warning');
    }
  } catch (_) {
    showToast('Không thể đọc tệp links.txt', 'error');
  }
}

export function setDlBatchDemo() {
  const gluedSample = 'https://www.youtube.com/watch?v=qkXMTQfLgvEhttps://www.facebook.com/watch/?v=10153231379946729https://www.instagram.com/reel/C8_example/';
  const urls = extractUrlsFromText(gluedSample);
  document.getElementById('dlYoutubeUrl').value = urls.join('\n');
  handleDlUrlChange();
  showToast('Đã nạp mẫu dán hàng loạt (3 link đã tự động tách dòng)', 'info');
}

export function setDlDemoUrl(url) {
  document.getElementById('dlYoutubeUrl').value = url;
  handleDlUrlChange();
  inspectDlVideo();
}

export function clearDlUrl() {
  document.getElementById('dlYoutubeUrl').value = '';
  document.getElementById('dlVideoInfoBanner').classList.add('hidden');
  currentInspectedVideo = null;
  handleDlUrlChange();
}

export async function quickPasteDlUrl() {
  try {
    const text = await navigator.clipboard.readText();
    if (!text) {
      showToast('Clipboard rỗng', 'warning');
      return;
    }
    const urls = extractUrlsFromText(text);
    if (urls.length === 0) {
      showToast('Clipboard không chứa liên kết video hợp lệ', 'warning');
      return;
    }
    const textarea = document.getElementById('dlYoutubeUrl');
    textarea.value = urls.join('\n');
    handleDlUrlChange();
    if (urls.length === 1) {
      showToast('Đã dán liên kết video từ Clipboard', 'success');
      inspectDlVideo();
    } else {
      showToast(`Đã tách và dán ${urls.length} liên kết video từ Clipboard`, 'success');
    }
  } catch (_) {
    showToast('Vui lòng cấp quyền đọc Clipboard trên trình duyệt', 'warning');
  }
}

export function toggleTrimControls() {
  const isEnabled = document.getElementById('dlEnableTrim').checked;
  const block = document.getElementById('dlTrimInputsBlock');
  block.classList.toggle('opacity-40', !isEnabled);
  block.classList.toggle('pointer-events-none', !isEnabled);
}

export function setDlStartZero() {
  document.getElementById('dlStartTime').value = '00:00:00';
}

export function adjustDlStart(sec) {
  const input = document.getElementById('dlStartTime');
  let cur = parseTimeToSec(input.value);
  cur = Math.max(0, cur + sec);
  input.value = formatSecToHms(cur);
}

export function setDlEndFull() {
  if (dlSourceMode === 'local' && dlLocalFileDurationSec > 0) {
    document.getElementById('dlEndTime').value = formatSecToHms(dlLocalFileDurationSec);
  } else if (currentInspectedVideo && currentInspectedVideo.duration) {
    document.getElementById('dlEndTime').value = currentInspectedVideo.duration_formatted;
  } else {
    document.getElementById('dlEndTime').value = '';
  }
}

export function adjustDlEnd(sec) {
  const input = document.getElementById('dlEndTime');
  let cur = parseTimeToSec(input.value);
  if (cur === 0) {
    if (dlSourceMode === 'local' && dlLocalFileDurationSec > 0) cur = Math.min(dlLocalFileDurationSec, 60);
    else if (currentInspectedVideo && currentInspectedVideo.duration) cur = Math.min(currentInspectedVideo.duration, 60);
  }
  cur = Math.max(0, cur + sec);
  input.value = formatSecToHms(cur);
}

export function handleDlUrlChange() {
  const val = (document.getElementById('dlYoutubeUrl').value || '').trim();
  const badge = document.getElementById('dlPlatformBadge');
  const hint = document.getElementById('dlDetectedHint');
  const countBadge = document.getElementById('dlUrlCountBadge');
  const statusText = document.getElementById('dlUrlStatusText');
  const btnStartText = document.getElementById('btnStartDownloadText');

  if (!val) {
    if (badge) badge.classList.add('hidden');
    if (countBadge) countBadge.classList.add('hidden');
    if (hint) hint.innerText = 'Tự động nhận diện & tách dòng';
    if (statusText) statusText.innerText = 'Mỗi dòng 1 link - Tự động bóc tách link dính liền';
    if (btnStartText) btnStartText.innerText = 'Bắt đầu tải video ngay';
    return;
  }

  const urls = extractUrlsFromText(val);
  const count = urls.length;

  if (count > 1) {
    if (countBadge) {
      countBadge.innerText = `${count} video`;
      countBadge.classList.remove('hidden');
    }
    if (badge) {
      badge.innerText = `Hàng loạt (${count})`;
      badge.classList.remove('hidden');
    }
    if (hint) hint.innerText = `Chế độ tải hàng loạt: ${count} video`;
    if (statusText) statusText.innerText = `Đã nhận diện ${count} liên kết video hợp lệ`;
    if (btnStartText) btnStartText.innerText = `Bắt đầu tải hàng loạt (${count} video)`;
  } else if (count === 1) {
    if (countBadge) {
      countBadge.innerText = '1 video';
      countBadge.classList.remove('hidden');
    }
    if (btnStartText) btnStartText.innerText = 'Bắt đầu tải video ngay';
    const url = urls[0].toLowerCase();
    if (url.includes('instagram.com') || url.includes('instagr.am')) {
      if (badge) { badge.innerText = 'Instagram'; badge.classList.remove('hidden'); }
      if (hint) hint.innerText = 'Đã nhận diện: Instagram Reel / Post';
    } else if (url.includes('facebook.com') || url.includes('fb.watch') || url.includes('fb.com')) {
      if (badge) { badge.innerText = 'Facebook'; badge.classList.remove('hidden'); }
      if (hint) hint.innerText = 'Đã nhận diện: Facebook Watch / Reel';
    } else if (url.includes('tiktok.com')) {
      if (badge) { badge.innerText = 'TikTok'; badge.classList.remove('hidden'); }
      if (hint) hint.innerText = 'Đã nhận diện: TikTok Video';
    } else if (url.includes('youtube.com') || url.includes('youtu.be')) {
      if (badge) { badge.innerText = 'YouTube'; badge.classList.remove('hidden'); }
      if (hint) hint.innerText = 'Đã nhận diện: YouTube Video';
    } else {
      if (badge) { badge.innerText = 'Video Link'; badge.classList.remove('hidden'); }
      if (hint) hint.innerText = 'Đường dẫn video trực tuyến';
    }
    if (statusText) statusText.innerText = '1 liên kết sẵn sàng tải hoặc cắt phân đoạn';
  } else {
    if (badge) badge.classList.add('hidden');
    if (countBadge) countBadge.classList.add('hidden');
    if (hint) hint.innerText = 'Đang nhập liên kết...';
    if (statusText) statusText.innerText = 'Vui lòng dán liên kết video hợp lệ';
    if (btnStartText) btnStartText.innerText = 'Bắt đầu tải video ngay';
  }
}

export async function inspectDlVideo() {
  const rawVal = document.getElementById('dlYoutubeUrl').value.trim();
  const urls = extractUrlsFromText(rawVal);
  if (urls.length === 0) return;
  const url = urls[0];

  if (urls.length > 1) {
    showToast(`Đang kiểm tra video đầu tiên trong danh sách (${urls.length} link)...`, 'info');
  }

  const btn = document.getElementById('btnInspectDl');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i>`;
  refreshIcons(btn);

  const formData = new FormData();
  formData.append('url', url);

  try {
    const data = await apiFetch('/api/downloader/info', { method: 'POST', body: formData });
    currentInspectedVideo = data;

    document.getElementById('dlThumbImg').src = data.thumbnail;
    document.getElementById('dlVideoTitle').innerText = data.title;
    document.getElementById('dlVideoUploader').innerText = data.uploader;
    document.getElementById('dlVideoDuration').innerText = data.duration_formatted;

    const bannerBadge = document.getElementById('dlBannerPlatformBadge');
    if (bannerBadge) bannerBadge.innerText = data.platform_label || 'Video';

    document.getElementById('dlVideoInfoBanner').classList.remove('hidden');

    if (data.duration > 60) {
      document.getElementById('dlStartTime').value = '00:00:00';
      document.getElementById('dlEndTime').value = '00:01:00';
    } else {
      document.getElementById('dlStartTime').value = '00:00:00';
      document.getElementById('dlEndTime').value = data.duration_formatted;
    }

    showToast(`Đã nhận diện (${data.platform_label || 'Video'}): ${data.title}`, 'info');
    refreshIcons(document.getElementById('dlVideoInfoBanner'));
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = origHtml;
    refreshIcons(btn);
  }
}

export function renderDlResult(data) {
  if (!data) return;
  currentDlData = data;
  document.getElementById('dlResultFileName').innerText = data.filename || data.title || 'Clip';
  if (data.is_trimmed) {
    document.getElementById('dlResultTrimRange').innerText = `Đoạn cắt: ${data.trim_range} (${data.clip_duration || ''})`;
    document.getElementById('dlBadgeTrimmed').classList.remove('hidden');
  } else {
    document.getElementById('dlResultTrimRange').innerText = 'Toàn bộ video';
    document.getElementById('dlBadgeTrimmed').classList.add('hidden');
  }

  document.getElementById('dlBadgeSize').innerText = `${data.file_size_mb || 0} MB`;

  const vPlayer = document.getElementById('dlVideoPlayer');
  const aPlayer = document.getElementById('dlAudioPlayer');

  if (data.format_type === 'video' || !data.format_type) {
    vPlayer.src = data.file_url;
    vPlayer.classList.remove('hidden');
    aPlayer.classList.add('hidden');
    aPlayer.pause();
  } else {
    aPlayer.src = data.file_url;
    aPlayer.classList.remove('hidden');
    vPlayer.classList.add('hidden');
    vPlayer.pause();
  }

  const dlBtn = document.getElementById('dlDirectDownloadBtn');
  dlBtn.href = data.file_url || `/api/downloader/file/${data.session_id}`;
  dlBtn.download = data.filename || 'video.mp4';

  const sendSlot = document.getElementById('dlResultSendToSlot');
  if (sendSlot && data.session_id) {
    sendSlot.innerHTML = renderSendToMenu(
      { source: 'downloads', session_id: data.session_id, filename: data.filename },
      ['whisper', 'scenes', 'ai_clips', 'autocrop', 'watermark'],
      data.filename
    );
  } else if (sendSlot) {
    sendSlot.innerHTML = '';
  }

  document.getElementById('dlEmptyState').classList.add('hidden');
  document.getElementById('dlResultBadges').classList.remove('hidden');
  document.getElementById('dlActiveResult').classList.remove('hidden');

  loadDownloadHistory();
  bus.emit('storage:refresh');
  refreshIcons(document.getElementById('tab-downloader'));
}

export function triggerFileDownload(url, filename) {
  if (!url) return;
  const a = document.createElement('a');
  a.href = url;
  if (filename) a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => a.remove(), 1000);
}

export async function startDownloadVideo() {
  const isTrimEnabled = document.getElementById('dlEnableTrim').checked;
  const startTime = isTrimEnabled ? document.getElementById('dlStartTime').value.trim() : null;
  const endTime = isTrimEnabled ? document.getElementById('dlEndTime').value.trim() : null;
  const btn = document.getElementById('btnStartDownload');

  if (dlSourceMode === 'local') {
    if (!selectedDlLocalFile) {
      showToast('Vui lòng chọn hoặc kéo thả tệp video từ máy của bạn', 'warning');
      return;
    }

    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang xử lý & cắt video...</span>`;
    refreshIcons(btn);

    const formData = new FormData();
    formData.append('file', selectedDlLocalFile);
    formData.append('format_type', selectedDlFormat);
    formData.append('quality', selectedDlQuality);
    formData.append('cut_mode', selectedDlCutMode);
    if (startTime) formData.append('start_time', startTime);
    if (endTime) formData.append('end_time', endTime);

    try {
      const data = await apiFetch('/api/downloader/cut-local', { method: 'POST', body: formData });
      renderDlResult(data);
      const dlFileUrl = data.file_url || `/api/downloader/file/${data.session_id}`;
      triggerFileDownload(dlFileUrl, data.filename);
      showToast(`Cắt video thành công và đã tải về máy! (${data.file_size_mb} MB)`, 'success');
    } catch (err) {
      console.error(err);
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="scissors" id="dlBtnIcon" stroke-width="1.75" class="w-4 h-4"></i><span id="btnStartDownloadText">Bắt đầu cắt & xuất video ngay</span>`;
      refreshIcons(btn);
    }
    return;
  }

  const rawUrls = document.getElementById('dlYoutubeUrl').value.trim();
  const urls = extractUrlsFromText(rawUrls);
  if (urls.length === 0) {
    showToast('Vui lòng nhập liên kết video cần tải (YouTube, Instagram, Facebook, TikTok)', 'warning');
    return;
  }

  // Single Video Mode -> async_mode=true
  if (urls.length === 1) {
    const url = urls[0];
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang gửi tác vụ tải...</span>`;
    refreshIcons(btn);

    const formData = new FormData();
    formData.append('url', url);
    formData.append('format_type', selectedDlFormat);
    formData.append('quality', selectedDlQuality);
    formData.append('cut_mode', selectedDlCutMode);
    if (startTime) formData.append('start_time', startTime);
    if (endTime) formData.append('end_time', endTime);

    try {
      const data = await apiFetch('/api/downloader/download', {
        method: 'POST',
        body: formData,
        asyncMode: true,
      });
      if (data.job_id) {
        trackSubmittedJob(data.job_id, 'downloader_download');
        showToast('Đã đưa tác vụ tải video vào hàng đợi nền!', 'info');
      } else {
        renderDlResult(data);
      }
    } catch (err) {
      console.error(err);
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="download" id="dlBtnIcon" stroke-width="1.75" class="w-4 h-4"></i><span id="btnStartDownloadText">Bắt đầu tải video ngay</span>`;
      refreshIcons(btn);
    }
    return;
  }

  // Batch Download Mode
  btn.disabled = true;
  let successCount = 0;
  let failCount = 0;
  const downloadedBatchItems = [];
  const failedBatchItems = [];
  window.lastFailedDlUrls = [];

  const reportBanner = document.getElementById('dlBatchReportBanner');
  if (reportBanner) reportBanner.classList.add('hidden');
  showToast(`Bắt đầu tải hàng loạt ${urls.length} video...`, 'info');

  for (let i = 0; i < urls.length; i++) {
    const currentUrl = urls[i];
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang tải (${i + 1}/${urls.length})...</span>`;
    refreshIcons(btn);

    const formData = new FormData();
    formData.append('url', currentUrl);
    formData.append('format_type', selectedDlFormat);
    formData.append('quality', selectedDlQuality);
    formData.append('cut_mode', selectedDlCutMode);
    if (startTime) formData.append('start_time', startTime);
    if (endTime) formData.append('end_time', endTime);

    try {
      const data = await apiFetch('/api/downloader/download', { method: 'POST', body: formData });
      renderDlResult(data);
      downloadedBatchItems.push({
        session_id: data.session_id,
        filename: data.filename,
        file_url: data.file_url,
        file_size_mb: data.file_size_mb,
      });
      successCount++;
    } catch (err) {
      console.error(err);
      failCount++;
      failedBatchItems.push({ index: i + 1, url: currentUrl, error: err.message });
      showToast(`Video ${i + 1}/${urls.length} thất bại: ${err.message}`, 'error');
    }

    if (i < urls.length - 1) {
      await new Promise((r) => setTimeout(r, 1200));
    }
  }

  if (failedBatchItems.length > 0) {
    window.lastFailedDlUrls = failedBatchItems.map((f) => f.url);
    const reportTitle = document.getElementById('dlBatchReportTitle');
    const reportContent = document.getElementById('dlBatchReportContent');
    if (reportTitle) {
      reportTitle.innerText = `Báo cáo tải hàng loạt: ${successCount}/${urls.length} thành công, ${failedBatchItems.length} video lỗi`;
    }
    if (reportContent) {
      reportContent.innerHTML = failedBatchItems
        .map(
          (f) => `
          <div class="p-2 rounded bg-rose-500/10 border border-rose-500/20 text-rose-300">
            <p class="font-semibold text-rose-200">Video #${f.index}: ${f.url}</p>
            <p class="text-[10px] text-rose-400/90 mt-0.5 break-words font-sans">${f.error}</p>
          </div>`
        )
        .join('');
    }
    if (reportBanner) {
      reportBanner.classList.remove('hidden');
      reportBanner.scrollIntoView({ behavior: 'smooth' });
    }
  }

  if (downloadedBatchItems.length >= 2) {
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang đóng gói ZIP để tải về máy...</span>`;
    refreshIcons(btn);
    showToast(`Đang đóng gói ZIP ${downloadedBatchItems.length} video để tải về máy...`, 'info');
    try {
      const zipForm = new FormData();
      zipForm.append('items_json', JSON.stringify(downloadedBatchItems));
      const zipData = await apiFetch('/api/downloader/batch-zip', { method: 'POST', body: zipForm });
      triggerFileDownload(zipData.download_url, zipData.zip_filename);
      renderDlResult(zipData);
      showToast(`Hoàn tất! Đã nén và tải về máy gói ZIP (${zipData.total_files} video, ${zipData.file_size_mb} MB)`, 'success');
    } catch (zErr) {
      console.error('ZIP package error:', zErr);
    }
  } else if (downloadedBatchItems.length === 1) {
    const single = downloadedBatchItems[0];
    triggerFileDownload(single.file_url || `/api/downloader/file/${single.session_id}`, single.filename);
    showToast(`Đã hoàn tất và lưu video về máy: ${single.filename}`, 'success');
  }

  btn.disabled = false;
  btn.innerHTML = `<i data-lucide="download" id="dlBtnIcon" stroke-width="1.75" class="w-4 h-4"></i><span id="btnStartDownloadText">Bắt đầu tải hàng loạt (${urls.length} video)</span>`;
  refreshIcons(btn);

  if (successCount > 0) {
    loadDownloadHistory();
    bus.emit('storage:refresh');
  } else {
    showToast(`Không có video nào tải thành công (${failCount} lỗi)`, 'error');
  }
}

export function retryFailedLinks() {
  if (!window.lastFailedDlUrls || window.lastFailedDlUrls.length === 0) {
    showToast('Không có liên kết lỗi nào cần thử lại', 'info');
    return;
  }
  const textarea = document.getElementById('dlYoutubeUrl');
  if (textarea) {
    textarea.value = window.lastFailedDlUrls.join('\n');
    handleDlUrlChange();
    showToast(`Đã nạp ${window.lastFailedDlUrls.length} liên kết lỗi vào ô tải`, 'info');
    const reportBanner = document.getElementById('dlBatchReportBanner');
    if (reportBanner) reportBanner.classList.add('hidden');
  }
}

export function sendDownloadedToScenes() {
  if (selectedDlLocalFile) {
    bus.emit('tab:switch', 'scenes');
    try {
      const dt = new DataTransfer();
      dt.items.add(selectedDlLocalFile);
      document.getElementById('videoFileInput').files = dt.files;
    } catch (_) {}
    window.activeDownloadedSessionId = null;
    document.getElementById('dropPrompt').classList.add('hidden');
    document.getElementById('fileSelectedBanner').classList.remove('hidden');
    document.getElementById('selectedFileName').innerText = selectedDlLocalFile.name;
    document.getElementById('selectedFileSize').innerText = `${(selectedDlLocalFile.size / (1024 * 1024)).toFixed(2)} MB`;
    loadScenePreview(createTrackedObjectUrl('scenePreview', selectedDlLocalFile), true);
    showToast(`Đã nạp video "${selectedDlLocalFile.name}" vào bộ cắt Scene!`, 'info');
    refreshIcons(document.getElementById('tab-scenes'));
    return;
  }
  if (!currentDlData || !currentDlData.session_id) {
    showToast('Vui lòng chọn hoặc tải video trước khi chuyển sang Cắt Scene', 'warning');
    return;
  }
  bus.emit('tab:switch', 'scenes');
  showToast(`Đã nạp clip "${currentDlData.filename}" vào bộ cắt Scene!`, 'info');
  window.activeDownloadedSessionId = currentDlData.session_id;

  document.getElementById('dropPrompt').classList.add('hidden');
  document.getElementById('fileSelectedBanner').classList.remove('hidden');
  document.getElementById('selectedFileName').innerText = `[Clip đã tải] ${currentDlData.filename}`;
  document.getElementById('selectedFileSize').innerText = `${currentDlData.file_size_mb} MB`;
  if (currentDlData.file_url) {
    loadScenePreview(currentDlData.file_url, false);
  }
  refreshIcons(document.getElementById('tab-scenes'));
}

export async function sendDownloadedToWhisper() {
  if (selectedDlLocalFile) {
    bus.emit('tab:switch', 'whisper');
    try {
      const dt = new DataTransfer();
      dt.items.add(selectedDlLocalFile);
      document.getElementById('whisperFileInput').files = dt.files;
    } catch (_) {}
    showToast(`Đã nạp video "${selectedDlLocalFile.name}" sang Whisper AI. Bấm "Bắt đầu bóc băng ngoại tuyến" để lấy kịch bản!`, 'info');
    return;
  }
  if (!currentDlData || !currentDlData.session_id) {
    showToast('Vui lòng chọn tệp từ máy hoặc tải video trước khi bóc băng', 'warning');
    return;
  }
  await transcribeHistoryClip(currentDlData.session_id, currentDlData.filename);
}

function applyDownloadedTranscriptResult(data, fallbackName = 'Clip') {
  setCurrentTranscriptData({
    clean_text: data.clean_text,
    timestamped_text: data.timestamped_text,
    srt_text: data.srt_text,
  });

  bus.emit('tab:switch', 'transcript');
  document.getElementById('transcriptMetaCard').classList.remove('hidden');
  document.getElementById('transcriptTitle').innerText = `[Clip đã tải] ${data.title || fallbackName}`;
  document.getElementById('transcriptDuration').innerText = data.duration ? `${data.duration}s` : '00:00';
  document.getElementById('transcriptWordCount').innerText = `${(data.clean_text || '').split(/\s+/).length} từ`;
  document.getElementById('transcriptLang').innerText = data.detected_language || 'auto';

  const pBadge = document.getElementById('transcriptPlatformBadge');
  if (pBadge) pBadge.innerText = 'Đã tải';
  const eBadge = document.getElementById('transcriptEngineBadge');
  if (eBadge) eBadge.innerText = 'Whisper AI';

  updateTranscriptView();
}

export async function transcribeHistoryClip(sessionId, filename) {
  showToast(`Đang gửi yêu cầu bóc băng clip "${filename}" bằng Whisper AI...`, 'info');
  const formData = new FormData();
  formData.append('model_size', 'base');
  formData.append('language', 'auto');

  try {
    const data = await apiFetch(`/api/downloader/transcribe/${sessionId}`, {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });
    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'downloader_transcribe');
    } else {
      applyDownloadedTranscriptResult(data, filename);
      bus.emit('storage:refresh');
    }
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  }
}

export async function loadDownloadHistory() {
  const grid = document.getElementById('dlHistoryGrid');
  const badge = document.getElementById('dlHistoryCountBadge');
  const batchToolbar = document.getElementById('dlBatchToolbar');
  if (!grid) return;

  try {
    const data = await apiFetch('/api/downloader/history?limit=80');
    const items = data.downloads || [];

    if (badge) badge.innerText = `${items.length} video`;

    if (items.length === 0) {
      if (batchToolbar) {
        batchToolbar.classList.add('hidden');
        batchToolbar.classList.remove('flex');
      }
      grid.innerHTML = `
        <div class="col-span-full py-8 text-center text-xs text-[var(--text-muted)] space-y-1">
          <p>Chưa có video nào trong lịch sử tải.</p>
          <p class="text-[11px] text-[var(--text-muted)]">Các video hoặc đoạn cắt từ YouTube, Facebook, Instagram bạn tải sẽ xuất hiện tại đây.</p>
        </div>
      `;
      return;
    }

    if (batchToolbar) {
      batchToolbar.classList.remove('hidden');
      batchToolbar.classList.add('flex');
    }

    window.recentDownloadItems = items;
    renderBatchedList({
      container: grid,
      items,
      batchSize: 40,
      renderItem: (item, idx) => `
        <div class="ui-card !p-0 overflow-hidden border border-[var(--border)] hover:border-[var(--accent)] transition flex flex-col justify-between group relative">
          <label class="absolute top-2 left-2 z-10 cursor-pointer p-1 rounded bg-black/70 border border-[var(--border)] hover:border-[var(--accent)] transition flex items-center justify-center shadow" onclick="event.stopPropagation()">
            <input type="checkbox" id="histCb_${idx}" class="history-card-cb rounded border-[var(--border)] bg-black/40 text-[var(--accent)] focus:ring-0 w-3.5 h-3.5" onchange="updateSelectedHistoryCount()">
          </label>

          <div class="relative bg-[var(--bg-elevated)] h-36 overflow-hidden cursor-pointer flex items-center justify-center" onclick="previewHistoryDownload('${item.session_id}', '${item.file_url}')">
            <div class="w-10 h-10 rounded-full bg-[var(--bg-base)]/80 text-[var(--accent)] flex items-center justify-center border border-[var(--border)] group-hover:scale-110 transition">
              <i data-lucide="${item.format_type === 'audio' ? 'music' : 'play'}" stroke-width="1.75" class="w-5 h-5"></i>
            </div>
            <span class="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--bg-base)]/90 text-[10px] font-mono text-[var(--text-primary)] border border-[var(--border)] tabular-nums">
              ${item.file_size_mb} MB
            </span>
            <span class="absolute top-2 right-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--accent-soft)] text-[10px] text-[var(--accent)] border border-[var(--border)]">
              ${item.platform_label || 'Video'}
            </span>
            ${item.is_trimmed ? `<span class="absolute bottom-2 right-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--accent-soft)] text-[10px] text-[var(--accent)] border border-[var(--border)]">Đoạn cắt</span>` : ''}
          </div>

          <div class="p-3 bg-[var(--bg-surface)] space-y-2 border-t border-[var(--border)]">
            <div>
              <h4 class="text-xs font-semibold text-[var(--text-primary)] truncate" title="${item.filename}">${item.filename}</h4>
              <p class="text-[10px] text-[var(--text-muted)] truncate">${item.trim_range || 'Toàn bộ video'}</p>
            </div>

            <div class="flex items-center justify-between gap-1 pt-1 border-t border-[var(--border)]">
              <a href="${item.file_url}" download="${item.filename}" title="Tải về máy" class="btn-primary flex-1 !py-1 !px-1.5 !text-xs !rounded-[var(--radius-sm)] flex items-center justify-center space-x-1">
                <i data-lucide="download" stroke-width="1.75" class="w-3 h-3"></i>
                <span>Lưu</span>
              </a>

              <button onclick="useHistoryInScenes('${item.session_id}', '${item.filename}', '${item.file_size_mb}')" title="Chuyển sang Cắt Scene" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
                <i data-lucide="scissors" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              <button onclick="transcribeHistoryClip('${item.session_id}', '${item.filename}')" title="Bóc băng phụ đề Whisper AI" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
                <i data-lucide="mic" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              <button onclick="openAutoCropModalForHistory('${item.session_id}', '${item.filename}')" title="AutoCrop 9:16 Shorts/TikTok (Modal GPU)" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-fuchsia-400 hover:!border-fuchsia-400">
                <i data-lucide="smartphone" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              <button onclick="openAiShortsModalForHistory('${item.session_id}', '${item.filename}')" title="AI Gợi ý Clips Viral (Opus Flow)" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-amber-400 hover:!border-amber-400">
                <i data-lucide="sparkles" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              ${renderSendToMenu(
                { source: 'downloads', session_id: item.session_id, filename: item.filename },
                ['whisper', 'scenes', 'ai_clips', 'autocrop', 'watermark'],
                item.filename
              )}

              <button onclick="deleteSingleHistoryCard(${idx})" title="Xóa mục này" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--text-muted)] hover:text-[var(--danger)]">
                <i data-lucide="trash-2" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>
            </div>
          </div>
        </div>
      `,
      onBatchAppended: (el) => refreshIcons(el),
    });

    updateSelectedHistoryCount();
  } catch (err) {
    console.error('History load error:', err);
  }
}

export function previewHistoryDownload(sessionId, targetFileUrl = null) {
  apiFetch('/api/downloader/history').then((data) => {
    let item = null;
    if (targetFileUrl) {
      item = (data.downloads || []).find((d) => d.file_url === targetFileUrl);
    }
    if (!item) {
      item = (data.downloads || []).find((d) => d.session_id === sessionId);
    }
    if (!item) return;

    currentDlData = item;
    document.getElementById('dlResultFileName').innerText = item.title || item.filename;
    if (item.is_trimmed) {
      document.getElementById('dlResultTrimRange').innerText = `Đoạn cắt: ${item.trim_range} (${item.clip_duration || ''})`;
      document.getElementById('dlBadgeTrimmed').classList.remove('hidden');
    } else {
      document.getElementById('dlResultTrimRange').innerText = 'Toàn bộ video';
      document.getElementById('dlBadgeTrimmed').classList.add('hidden');
    }

    document.getElementById('dlBadgeSize').innerText = `${item.file_size_mb} MB`;

    const vPlayer = document.getElementById('dlVideoPlayer');
    const aPlayer = document.getElementById('dlAudioPlayer');
    const batchContainer = document.getElementById('dlBatchClipsContainer');
    const batchList = document.getElementById('dlBatchClipsList');
    const batchCount = document.getElementById('dlBatchClipsCount');

    if (item.format_type === 'archive' || item.batch) {
      if (item.clips && item.clips.length > 0) {
        vPlayer.src = item.clips[0].file_url;
        vPlayer.classList.remove('hidden');
        aPlayer.classList.add('hidden');
        vPlayer.load();

        if (batchContainer && batchList) {
          batchContainer.classList.remove('hidden');
          batchCount.innerText = `${item.clips.length} clip`;
          batchList.innerHTML = item.clips
            .map(
              (c, cIdx) => `
              <div class="flex items-center justify-between p-2 rounded bg-black/40 border border-[var(--border)] hover:border-[var(--accent)] transition cursor-pointer" onclick="selectBatchClip(${cIdx})">
                <div class="flex items-center gap-2 overflow-hidden mr-2">
                  <button type="button" id="batchPlayBtn_${cIdx}" onclick="event.stopPropagation(); selectBatchClip(${cIdx})" class="batch-clip-play-btn w-6 h-6 rounded-full ${cIdx === 0 ? 'bg-[var(--accent)] text-black' : 'bg-[var(--accent-soft)] text-[var(--accent)]'} flex items-center justify-center shrink-0 hover:scale-110 transition" title="Phát clip này">
                    <i data-lucide="play" stroke-width="1.75" class="w-3 h-3"></i>
                  </button>
                  <div class="truncate">
                    <p class="font-medium text-[var(--text-primary)] truncate">${c.title || c.filename}</p>
                    <p class="text-[10px] text-[var(--text-muted)] font-mono">${c.ratio || '9:16'} • ${c.file_size_mb} MB</p>
                  </div>
                </div>
                <div class="flex items-center gap-1.5 shrink-0">
                  <a href="${c.file_url}" download="${c.filename}" onclick="event.stopPropagation()" class="btn-secondary !py-1 !px-2 !text-xs shrink-0 flex items-center gap-1 text-[var(--accent)]">
                    <i data-lucide="download" stroke-width="1.75" class="w-3 h-3"></i>
                    <span>Tải MP4</span>
                  </a>
                </div>
              </div>`
            )
            .join('');
          refreshIcons(batchList);
        }
      } else {
        vPlayer.classList.add('hidden');
        aPlayer.classList.add('hidden');
        if (batchContainer) batchContainer.classList.add('hidden');
      }
    } else if (item.format_type === 'video') {
      vPlayer.src = item.file_url;
      vPlayer.classList.remove('hidden');
      aPlayer.classList.add('hidden');
      vPlayer.load();
      vPlayer.play().catch(() => {});
      if (batchContainer) batchContainer.classList.add('hidden');
    } else {
      aPlayer.src = item.file_url;
      aPlayer.classList.remove('hidden');
      vPlayer.classList.add('hidden');
      aPlayer.load();
      aPlayer.play().catch(() => {});
      if (batchContainer) batchContainer.classList.add('hidden');
    }

    const dlBtn = document.getElementById('dlDirectDownloadBtn');
    dlBtn.href = item.zip_url || item.file_url || `/api/downloader/file/${item.session_id}`;
    dlBtn.download = item.zip_filename || item.filename;
    const dlBtnText = dlBtn.querySelector('span');
    if (dlBtnText) {
      dlBtnText.innerText = item.format_type === 'archive' || item.batch ? 'Tải toàn bộ (ZIP)' : 'Lưu về máy';
    }

    document.getElementById('dlEmptyState').classList.add('hidden');
    document.getElementById('dlResultBadges').classList.remove('hidden');
    document.getElementById('dlActiveResult').classList.remove('hidden');
    document.getElementById('tab-downloader').scrollIntoView({ behavior: 'smooth' });
  });
}

export function selectBatchClip(cIdx) {
  if (!currentDlData || !currentDlData.clips || !currentDlData.clips[cIdx]) return;
  const clip = currentDlData.clips[cIdx];
  const vPlayer = document.getElementById('dlVideoPlayer');
  if (vPlayer) {
    vPlayer.src = clip.file_url;
    vPlayer.load();
    vPlayer.play().catch(() => {});
  }
  document.getElementById('dlResultFileName').innerText = clip.title || clip.filename;
  if (clip.start_time && clip.end_time) {
    document.getElementById('dlResultTrimRange').innerText = `Mốc: ${clip.start_time} → ${clip.end_time} (${clip.ratio || '9:16'})`;
  }
  document.querySelectorAll('.batch-clip-play-btn').forEach((b, idx) => {
    b.className = idx === cIdx
      ? 'batch-clip-play-btn w-6 h-6 rounded-full bg-[var(--accent)] text-black flex items-center justify-center shrink-0 hover:scale-110 transition'
      : 'batch-clip-play-btn w-6 h-6 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] flex items-center justify-center shrink-0 hover:scale-110 transition';
  });
  const dlBtn = document.getElementById('dlDirectDownloadBtn');
  if (dlBtn) {
    dlBtn.href = clip.file_url;
    dlBtn.download = clip.filename;
    const txt = dlBtn.querySelector('span');
    if (txt) txt.innerText = `Lưu Clip #${cIdx + 1} (${clip.file_size_mb} MB)`;
  }
}

export function useHistoryInScenes(sessionId, filename, sizeMb) {
  bus.emit('tab:switch', 'scenes');
  showToast(`Đã nạp "${filename}" vào bộ cắt Scene!`, 'info');
  window.activeDownloadedSessionId = sessionId;

  document.getElementById('dropPrompt').classList.add('hidden');
  document.getElementById('fileSelectedBanner').classList.remove('hidden');
  document.getElementById('selectedFileName').innerText = `[Clip đã tải] ${filename}`;
  document.getElementById('selectedFileSize').innerText = `${sizeMb} MB`;
  refreshIcons(document.getElementById('tab-scenes'));
}

export function toggleSelectAllHistory(checked) {
  document.querySelectorAll('.history-card-cb').forEach((cb) => {
    cb.checked = checked;
  });
  updateSelectedHistoryCount();
}

export function updateSelectedHistoryCount() {
  const all = document.querySelectorAll('.history-card-cb');
  const checked = document.querySelectorAll('.history-card-cb:checked');
  const btnDel = document.getElementById('btnBatchDeleteHistory');
  const labelDel = document.getElementById('batchDeleteBtnLabel');
  const btnDl = document.getElementById('btnBatchDownloadHistory');
  const labelDl = document.getElementById('batchDownloadBtnLabel');
  const selectAll = document.getElementById('cbSelectAllHistory');

  const count = checked.length;
  if (labelDel) labelDel.innerText = `Xóa đã chọn (${count})`;
  if (selectAll) selectAll.checked = all.length > 0 && count === all.length;

  if (btnDel) {
    if (count > 0) {
      btnDel.classList.add('!bg-rose-600', '!text-white', '!border-rose-600');
      btnDel.classList.remove('text-rose-400');
    } else {
      btnDel.classList.remove('!bg-rose-600', '!text-white', '!border-rose-600');
      btnDel.classList.add('text-rose-400');
    }
  }

  if (btnDl && labelDl) {
    if (count === 0) {
      btnDl.classList.add('opacity-50', 'pointer-events-none');
      labelDl.innerText = 'Tải đã chọn (0)';
    } else if (count === 1) {
      btnDl.classList.remove('opacity-50', 'pointer-events-none');
      labelDl.innerText = 'Tải về máy (1 video)';
    } else {
      btnDl.classList.remove('opacity-50', 'pointer-events-none');
      labelDl.innerText = `Tải gói ZIP (${count} video)`;
    }
  }
}

export async function executeBatchDownloadHistory() {
  const checked = Array.from(document.querySelectorAll('.history-card-cb:checked'));
  if (checked.length === 0) {
    showToast('Vui lòng tích chọn ít nhất 1 video để tải về máy', 'warning');
    return;
  }

  const indices = checked.map((cb) => parseInt(cb.id.replace('histCb_', ''), 10));
  const itemsToDownload = indices.map((i) => {
    const item = window.recentDownloadItems[i];
    return {
      session_id: item.session_id,
      filename: item.filename,
      file_url: item.file_url,
      is_batch_item: !!item.is_batch_item,
    };
  });

  if (itemsToDownload.length === 1) {
    const target = itemsToDownload[0];
    const dlUrl = target.file_url || `/api/downloader/file/${target.session_id}`;
    triggerFileDownload(dlUrl, target.filename);
    showToast(`Đang tải video "${target.filename}" về máy...`, 'success');
    return;
  }

  const btn = document.getElementById('btnBatchDownloadHistory');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang nén ZIP...</span>`;
    refreshIcons(btn);
  }

  showToast(`Đang đóng gói ZIP ${itemsToDownload.length} video đã chọn...`, 'info');

  try {
    const formData = new FormData();
    formData.append('items_json', JSON.stringify(itemsToDownload));
    const data = await apiFetch('/api/downloader/batch-zip', { method: 'POST', body: formData });
    triggerFileDownload(data.download_url, data.zip_filename);
    showToast(`Đã đóng gói và tải về máy: ${data.zip_filename} (${data.file_size_mb} MB)!`, 'success');
    loadDownloadHistory();
  } catch (err) {
    console.error(err);
    showToast('Lỗi khi tải gói ZIP: ' + err.message, 'error');
  } finally {
    if (btn && origHtml) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function deleteSingleHistoryCard(idx) {
  const item = window.recentDownloadItems && window.recentDownloadItems[idx];
  if (!item) return;

  const title = item.title || item.filename || 'mục này';
  if (!confirm(`Bạn có chắc chắn muốn xóa "${title}"?`)) return;

  try {
    let url = `/api/downloader/${item.session_id}`;
    if (item.is_batch_item && item.filename) {
      url += `?filename=${encodeURIComponent(item.filename)}`;
    }
    await apiFetch(url, { method: 'DELETE' });
    showToast('Đã xóa thành công!', 'success');
    loadDownloadHistory();
    bus.emit('storage:refresh');
  } catch (err) {
    showToast('Lỗi khi xóa: ' + err.message, 'error');
  }
}

export async function executeBatchDeleteHistory() {
  const checked = Array.from(document.querySelectorAll('.history-card-cb:checked'));
  if (checked.length === 0) {
    showToast('Vui lòng tích chọn ít nhất 1 video để xóa hàng loạt', 'warning');
    return;
  }

  const indices = checked.map((cb) => parseInt(cb.id.replace('histCb_', ''), 10));
  const itemsToDelete = indices.map((i) => {
    const item = window.recentDownloadItems[i];
    return {
      session_id: item.session_id,
      filename: item.filename,
      is_batch_item: !!item.is_batch_item,
    };
  });

  if (!confirm(`Bạn có chắc muốn xóa vĩnh viễn ${itemsToDelete.length} video đã chọn?`)) return;

  const btn = document.getElementById('btnBatchDeleteHistory');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3 h-3 animate-spin"></i><span>Đang xóa...</span>`;
    refreshIcons(btn);
  }

  try {
    const formData = new FormData();
    formData.append('items_json', JSON.stringify(itemsToDelete));
    const data = await apiFetch('/api/downloader/batch-delete', { method: 'POST', body: formData });
    showToast(`Đã xóa thành công ${data.deleted_count || itemsToDelete.length} video!`, 'success');
    loadDownloadHistory();
    bus.emit('storage:refresh');
  } catch (err) {
    showToast('Lỗi khi xóa hàng loạt: ' + err.message, 'error');
  } finally {
    if (btn && origHtml) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function confirmClearAllHistory() {
  if (!confirm('CẢNH BÁO: Bạn có chắc muốn XÓA SẠCH toàn bộ lịch sử video tải về để giải phóng ổ cứng? Thao tác này không thể hoàn tác.')) return;

  try {
    const data = await apiFetch('/api/downloader/clear-all', { method: 'POST' });
    showToast(`Đã dọn sạch toàn bộ ${data.cleared_count || 0} mục trong lịch sử!`, 'success');
    loadDownloadHistory();
    bus.emit('storage:refresh');
  } catch (err) {
    showToast('Lỗi khi xóa sạch lịch sử: ' + err.message, 'error');
  }
}

export async function deleteDownloadSession(sessionId) {
  if (!confirm('Bạn có chắc chắn muốn xóa video này?')) return;
  try {
    await apiFetch(`/api/downloader/${sessionId}`, { method: 'DELETE' });
    showToast('Đã xóa video thành công', 'success');
    loadDownloadHistory();
    bus.emit('storage:refresh');
  } catch (_) {
    showToast('Lỗi khi xóa video', 'error');
  }
}

export function initDownloaderModule() {
  if (initialized) return;
  initialized = true;
  initDlLocalDropzone();

  bus.on('job:completed', (job) => {
    if (job.type === 'downloader_download' && job.result && state.activeTab === 'downloader') {
      renderDlResult(job.result);
    } else if (job.type === 'downloader_transcribe' && job.result && state.activeTab === 'downloader') {
      applyDownloadedTranscriptResult(job.result);
      bus.emit('storage:refresh');
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'downloader_download' && job.result) {
      bus.emit('tab:switch', 'downloader');
      renderDlResult(job.result);
    } else if (job.type === 'downloader_transcribe' && job.result) {
      applyDownloadedTranscriptResult(job.result);
    }
  });
}

export function registerDownloaderGlobals() {
  Object.assign(window, {
    setDlSourceMode,
    handleDlLocalFileSelected,
    removeDlLocalFile,
    captureDlStartFromPlayer,
    captureDlEndFromPlayer,
    setDlCutMode,
    setDlOption,
    extractUrlsFromText,
    handleDlUrlPaste,
    formatDlUrls,
    loadDlFromLinksTxt,
    setDlBatchDemo,
    setDlDemoUrl,
    clearDlUrl,
    quickPasteDlUrl,
    toggleTrimControls,
    setDlStartZero,
    adjustDlStart,
    setDlEndFull,
    adjustDlEnd,
    parseTimeToSec,
    formatSecToHms,
    handleDlUrlChange,
    inspectDlVideo,
    renderDlResult,
    triggerFileDownload,
    startDownloadVideo,
    retryFailedLinks,
    sendDownloadedToScenes,
    sendDownloadedToWhisper,
    transcribeHistoryClip,
    loadDownloadHistory,
    previewHistoryDownload,
    selectBatchClip,
    useHistoryInScenes,
    toggleSelectAllHistory,
    updateSelectedHistoryCount,
    executeBatchDownloadHistory,
    deleteSingleHistoryCard,
    executeBatchDeleteHistory,
    confirmClearAllHistory,
    deleteDownloadSession,
  });
}
