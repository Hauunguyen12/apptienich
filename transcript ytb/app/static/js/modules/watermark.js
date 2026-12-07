import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast, state } from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import { renderLinkedAssetChip, renderSendToMenu } from '../ui/handoff.js';
import { openLightbox } from './scenes.js';

let wmSelectedFiles = [];
let wmLinkedAssetRef = null;
let wmSizeMode = 'auto';
let wmLastResults = [];
let wmActiveIndex = 0;
let wmBatchZipData = null;
let initialized = false;

function initWatermarkDropzone() {
  const dropzone = document.getElementById('wmDropzone');
  const fileInput = document.getElementById('wmFileInput');
  if (!dropzone || !fileInput) return;

  dropzone.addEventListener('click', (e) => {
    if (!e.target.closest('button')) {
      fileInput.click();
    }
  });

  fileInput.addEventListener('change', (e) => {
    if (e.target.files && e.target.files.length > 0) {
      handleWatermarkFilesAdded(Array.from(e.target.files));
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
    if (dt && dt.files && dt.files.length > 0) {
      const validFiles = Array.from(dt.files).filter(
        (f) =>
          f.type.startsWith('image/') ||
          f.type.startsWith('video/') ||
          /\.(mp4|webm|mov|mkv|avi|png|jpg|jpeg|webp)$/i.test(f.name)
      );
      if (validFiles.length > 0) {
        handleWatermarkFilesAdded(validFiles);
      } else {
        showToast('Chỉ chấp nhận tệp video (MP4, WebM, MOV) hoặc hình ảnh (PNG, JPG, WebP)', 'warning');
      }
    }
  });

  window.addEventListener('paste', (e) => {
    if (state.activeTab === 'capture') return;
    const items = e.clipboardData ? e.clipboardData.items : [];
    const imageFiles = [];
    for (let i = 0; i < items.length; i++) {
      if (items[i].type.indexOf('image') !== -1) {
        const blob = items[i].getAsFile();
        if (blob) {
          const ext = items[i].type.split('/')[1] || 'png';
          const file = new File([blob], `clipboard_${Date.now()}.${ext}`, { type: items[i].type });
          imageFiles.push(file);
        }
      }
    }

    if (imageFiles.length > 0) {
      e.preventDefault();
      if (state.activeTab !== 'watermark') {
        bus.emit('tab:switch', 'watermark');
      }
      handleWatermarkFilesAdded(imageFiles);
      showToast(`Đã nhận ${imageFiles.length} ảnh từ bộ nhớ tạm (Clipboard)!`, 'success');
    }
  });
}

export function handleWatermarkFilesAdded(newFiles) {
  newFiles.forEach((nf) => {
    if (!wmSelectedFiles.some((f) => f.name === nf.name && f.size === nf.size)) {
      wmSelectedFiles.push(nf);
    }
  });
  renderWatermarkSelectedFiles();
}

export function renderWatermarkSelectedFiles() {
  const promptEl = document.getElementById('wmDropPrompt');
  const bannerEl = document.getElementById('wmFilesSelectedBanner');
  const countEl = document.getElementById('wmFilesCountText');
  const listEl = document.getElementById('wmSelectedFilesList');

  if (!promptEl || !bannerEl) return;

  if (wmSelectedFiles.length === 0) {
    promptEl.classList.remove('hidden');
    bannerEl.classList.add('hidden');
    listEl.innerHTML = '';
    return;
  }

  promptEl.classList.add('hidden');
  bannerEl.classList.remove('hidden');
  countEl.innerText = `${wmSelectedFiles.length} tệp đã sẵn sàng`;

  listEl.innerHTML = wmSelectedFiles
    .map((f, idx) => {
      const isVid = f.type.startsWith('video/') || /\.(mp4|webm|mov|mkv|avi)$/i.test(f.name);
      return `
        <div class="flex items-center justify-between p-2 rounded-[var(--radius-sm)] bg-[var(--bg-elevated)] border border-[var(--border)] text-xs">
          <div class="flex items-center space-x-2 overflow-hidden">
            <i data-lucide="${isVid ? 'film' : 'image'}" stroke-width="1.75" class="w-3.5 h-3.5 ${isVid ? 'text-emerald-400' : 'text-[var(--accent)]'} shrink-0"></i>
            <span class="text-[var(--text-primary)] font-medium truncate max-w-[200px]">${f.name}</span>
            <span class="text-[10px] text-[var(--text-muted)] font-mono">${isVid ? 'VIDEO' : 'ẢNH'}</span>
            <span class="text-[var(--text-muted)] tabular-nums">(${f.size / (1024 * 1024) > 1 ? (f.size / (1024 * 1024)).toFixed(1) + ' MB' : (f.size / 1024).toFixed(0) + ' KB'})</span>
          </div>
          <button type="button" onclick="removeSingleWatermarkFile(${idx}, event)" class="text-[var(--text-muted)] hover:text-[var(--danger)] p-1 transition" title="Bỏ tệp này">
            <i data-lucide="x" stroke-width="1.75" class="w-3.5 h-3.5"></i>
          </button>
        </div>`;
    })
    .join('');

  refreshIcons(listEl);
}

export function removeSingleWatermarkFile(idx, e) {
  if (e) e.stopPropagation();
  wmSelectedFiles.splice(idx, 1);
  renderWatermarkSelectedFiles();
}

export function clearWatermarkSelection(e) {
  if (e) e.stopPropagation();
  wmSelectedFiles = [];
  const fileInput = document.getElementById('wmFileInput');
  if (fileInput) fileInput.value = '';
  renderWatermarkSelectedFiles();
}

export function setWatermarkSizeMode(mode) {
  wmSizeMode = mode;
  ['auto', '48', '96'].forEach((m) => {
    const el = document.getElementById(`wmModeLabel-${m}`);
    if (el) el.classList.toggle('active', m === mode);
  });
}

function applyWatermarkCleanResponse(data) {
  if (!data) return;
  wmLastResults = data.images || data.results || [];
  wmBatchZipData = data.batch_zip || null;
  wmActiveIndex = 0;

  if (wmLastResults.length > 0) {
    renderWatermarkActiveResult(wmLastResults[0]);
  }
}

export async function startWatermarkClean() {
  const urlInput = document.getElementById('wmUrlInput');
  const urlsText = urlInput ? urlInput.value.trim() : '';

  if (wmSelectedFiles.length === 0 && !urlsText && !wmLinkedAssetRef) {
    showToast('Vui lòng chọn hoặc kéo thả tệp video/ảnh, liên kết asset hoặc nhập URL trước!', 'warning');
    return;
  }

  const btn = document.getElementById('btnStartCleanWm');
  const origHtml = btn.innerHTML;

  btn.disabled = true;
  btn.classList.add('opacity-50');
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang gửi tác vụ...</span>`;
  refreshIcons(btn);

  try {
    const formData = new FormData();
    wmSelectedFiles.forEach((f) => formData.append('files', f));
    if (wmLinkedAssetRef) formData.append('asset_ref', JSON.stringify(wmLinkedAssetRef));
    if (urlsText) formData.append('image_urls', urlsText);
    formData.append('size_mode', wmSizeMode);
    formData.append('auto_detect', wmSizeMode === 'auto' ? 'true' : 'false');

    const data = await apiFetch('/api/watermark/clean', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });

    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'watermark_clean');
      showToast('Đã đưa tác vụ xóa Watermark vào hàng đợi nền!', 'info');
    } else {
      applyWatermarkCleanResponse(data);
      bus.emit('storage:refresh');
    }
  } catch (err) {
    console.error(err);
    showToast(err.message || 'Lỗi khi xử lý tệp', 'error');
  } finally {
    btn.disabled = false;
    btn.classList.remove('opacity-50');
    btn.innerHTML = origHtml;
    refreshIcons(btn);
  }
}

export async function runWatermarkSampleDemo() {
  if (state.activeTab !== 'watermark') bus.emit('tab:switch', 'watermark');

  const btn = document.getElementById('btnWatermarkDemo');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Tạo mẫu ảnh...</span>`;
    refreshIcons(btn);
  }

  document.getElementById('wmResultEmpty').classList.add('hidden');
  document.getElementById('wmResultActive').classList.add('hidden');
  document.getElementById('wmResultLoading').classList.remove('hidden');
  document.getElementById('wmLoadingTitle').innerText = 'Đang tạo mẫu ảnh Gemini...';
  document.getElementById('wmLoadingSubtext').innerText = 'Áp dụng Reverse Alpha Blending trên canvas 1024x1024';

  try {
    const data = await apiFetch('/api/watermark/sample');
    const sampleImg = data.image || data;
    wmLastResults = [sampleImg];
    wmBatchZipData = null;
    wmActiveIndex = 0;

    renderWatermarkActiveResult(sampleImg);
    showToast('Đã tải mẫu thử nghiệm Gemini Watermark (Ảnh)!', 'success');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
    document.getElementById('wmResultLoading').classList.add('hidden');
    document.getElementById('wmResultEmpty').classList.remove('hidden');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function runWatermarkSampleVideoDemo() {
  if (state.activeTab !== 'watermark') bus.emit('tab:switch', 'watermark');

  const btn = document.getElementById('btnWatermarkVideoDemo');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Xử lý video...</span>`;
    refreshIcons(btn);
  }

  document.getElementById('wmResultEmpty').classList.add('hidden');
  document.getElementById('wmResultActive').classList.add('hidden');
  document.getElementById('wmResultLoading').classList.remove('hidden');
  document.getElementById('wmLoadingTitle').innerText = 'Đang xử lý video Veo bằng GPU NVENC...';
  document.getElementById('wmLoadingSubtext').innerText = 'Tự học ma trận Reverse Alpha Blending, quét frame và giữ nguyên nét gốc';

  try {
    const data = await apiFetch('/api/watermark/sample-video');
    const sampleVid = data.video || data.image || data;
    wmLastResults = [sampleVid];
    wmBatchZipData = null;
    wmActiveIndex = 0;

    renderWatermarkActiveResult(sampleVid);
    showToast(`Đã xử lý video Veo thành công (${sampleVid.processing_fps || 90} FPS)!`, 'success');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
    document.getElementById('wmResultLoading').classList.add('hidden');
    document.getElementById('wmResultEmpty').classList.remove('hidden');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function clearWatermarkCache() {
  if (!confirm('Bạn có chắc chắn muốn xóa toàn bộ bộ nhớ đệm watermark đã xử lý để giải phóng ổ cứng?')) {
    return;
  }
  try {
    const data = await apiFetch('/api/watermark/cache?older_than_minutes=0', { method: 'DELETE' });
    if (data.success) {
      showToast(`Đã giải phóng ${data.freed_mb} MB bộ nhớ đệm!`, 'success');
      wmLastResults = [];
      wmBatchZipData = null;
      document.getElementById('wmResultActive').classList.add('hidden');
      document.getElementById('wmResultEmpty').classList.remove('hidden');
      bus.emit('storage:refresh');
    } else {
      showToast('Không thể xóa cache', 'error');
    }
  } catch (err) {
    showToast(err.message, 'error');
  }
}

export function renderWatermarkActiveResult(res) {
  if (!res) return;

  document.getElementById('wmResultLoading').classList.add('hidden');
  document.getElementById('wmResultEmpty').classList.add('hidden');
  const activeEl = document.getElementById('wmResultActive');
  activeEl.classList.remove('hidden');

  const isVideo = res.type === 'video' || (res.filename && /\.(mp4|webm|mov|mkv)$/i.test(res.filename));
  const cleanUrl = res.clean_url || res.clean_image_url || res.download_url;
  const zoomBefore = res.zoom_before || res.crop_before_base64 || '';
  const zoomAfter = res.zoom_after || res.crop_after_base64 || '';
  const wmSize = res.watermark_size || (res.watermark_size_detected ? `${res.watermark_size_detected}x${res.watermark_size_detected}` : '48x48');
  const filename = res.filename || (isVideo ? 'gemini_clean.mp4' : 'gemini_clean.png');

  document.getElementById('wmResultFileName').innerText = filename;
  document.getElementById('wmResultTypeBadge').innerText = isVideo ? res.encoder_used || 'Video (GPU NVENC)' : 'Ảnh Pixel-Perfect';
  document.getElementById('wmResultSizeBadge').innerText = `${res.width || 720}x${res.height || 1280}`;

  if (isVideo) {
    document.getElementById('wmResultMetaText').innerText = `${res.duration_sec ? res.duration_sec + 's • ' : ''}${res.processing_fps ? res.processing_fps + ' FPS • ' : ''}${res.file_size_mb ? res.file_size_mb + ' MB • ' : ''}Tự học: ${res.learned_profile_used ? 'Khớp 100%' : 'Đã học'} • Giữ nguyên nét & âm thanh gốc`;
    document.getElementById('wmZoomHint').innerText = 'So sánh chi tiết frame đầu tiên (Phóng to 300%)';
    document.getElementById('wmFullPreviewTitle').innerText = 'Toàn cảnh Video đã xóa Watermark (Sẵn sàng phát)';
    document.getElementById('wmDownloadBtnText').innerText = 'Tải Video về máy';
  } else {
    document.getElementById('wmResultMetaText').innerText = `Watermark: ${wmSize} px • ${res.file_size_mb ? res.file_size_mb + ' MB • ' : ''}Khôi phục 100% nét gốc (Reverse Alpha Blending)`;
    document.getElementById('wmZoomHint').innerText = 'Kiểm tra chi tiết từng pixel';
    document.getElementById('wmFullPreviewTitle').innerText = 'Toàn cảnh ảnh sạch';
    document.getElementById('wmDownloadBtnText').innerText = 'Tải ảnh về máy';
  }

  document.getElementById('wmCropBeforeImg').src = zoomBefore;
  document.getElementById('wmCropAfterImg').src = zoomAfter;

  const fullVideo = document.getElementById('wmFullCleanVideo');
  const fullImg = document.getElementById('wmFullCleanImg');

  if (isVideo) {
    fullImg.classList.add('hidden');
    fullVideo.classList.remove('hidden');
    fullVideo.src = cleanUrl;
    fullVideo.load();
  } else {
    fullVideo.pause();
    fullVideo.classList.add('hidden');
    fullImg.classList.remove('hidden');
    fullImg.src = cleanUrl;
    fullImg.dataset.downloadUrl = cleanUrl;
    fullImg.dataset.filename = filename;
  }

  const dlBtn = document.getElementById('wmDownloadSingleBtn');
  dlBtn.href = cleanUrl;
  dlBtn.download = filename;

  const sendSlot = document.getElementById('wmResultSendToSlot');
  if (sendSlot && res.session_id) {
    const targets = isVideo ? ['whisper', 'scenes', 'ai_clips', 'prompts'] : ['prompts'];
    sendSlot.innerHTML = renderSendToMenu(
      { source: 'watermark_clean', session_id: res.session_id, filename },
      targets,
      filename
    );
  } else if (sendSlot) {
    sendSlot.innerHTML = '';
  }

  const zipBtn = document.getElementById('btnDownloadBatchZip');
  if (wmBatchZipData && wmBatchZipData.download_url) {
    zipBtn.classList.remove('hidden');
    document.getElementById('wmBatchZipBtnText').innerText = `Tải gói ZIP (${wmLastResults.length} tệp)`;
  } else {
    zipBtn.classList.add('hidden');
  }

  const batchContainer = document.getElementById('wmBatchListContainer');
  const batchGrid = document.getElementById('wmBatchGrid');
  if (wmLastResults && wmLastResults.length >= 2) {
    batchContainer.classList.remove('hidden');
    document.getElementById('wmBatchCountBadge').innerText = `${wmLastResults.length} tệp`;
    batchGrid.innerHTML = wmLastResults
      .map((item, idx) => {
        const itemCleanUrl = item.clean_url || item.clean_image_url || item.download_url;
        const isItemVid = item.type === 'video' || (item.filename && /\.(mp4|webm|mov|mkv)$/i.test(item.filename));
        return `
          <div onclick="selectWatermarkBatchItem(${idx})" class="p-2 rounded-[var(--radius-sm)] border ${idx === wmActiveIndex ? 'border-[var(--accent)] bg-[var(--accent-soft)]' : 'border-[var(--border)] bg-[var(--bg-elevated)]'} hover:border-[var(--accent)] cursor-pointer transition flex flex-col space-y-1.5 group">
            <div class="aspect-square rounded-[var(--radius-sm)] overflow-hidden bg-black flex items-center justify-center relative">
              ${
                isItemVid
                  ? `<video src="${itemCleanUrl}" muted class="w-full h-full object-cover"></video>
                     <div class="absolute inset-0 bg-black/30 flex items-center justify-center">
                       <i data-lucide="play" class="w-4 h-4 text-white"></i>
                     </div>`
                  : `<img src="${itemCleanUrl}" alt="${item.filename}" class="w-full h-full object-cover" loading="lazy" decoding="async">`
              }
            </div>
            <div class="overflow-hidden">
              <p class="text-[11px] font-medium text-[var(--text-primary)] truncate">${item.filename}</p>
              <div class="flex items-center justify-between text-[10px] text-[var(--text-muted)]">
                <span>${item.width}x${item.height}</span>
                <span class="text-emerald-400 font-semibold">${isItemVid ? 'VIDEO' : '100%'}</span>
              </div>
            </div>
          </div>`;
      })
      .join('');
  } else {
    batchContainer.classList.add('hidden');
  }

  refreshIcons(activeEl);
}

export function selectWatermarkBatchItem(idx) {
  if (wmLastResults && wmLastResults[idx]) {
    wmActiveIndex = idx;
    renderWatermarkActiveResult(wmLastResults[idx]);
  }
}

export function downloadWatermarkBatchZip() {
  if (wmBatchZipData && wmBatchZipData.download_url) {
    const a = document.createElement('a');
    a.href = wmBatchZipData.download_url;
    a.download = wmBatchZipData.zip_filename || 'gemini_clean_batch.zip';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    showToast('Đang tải gói ZIP về máy...', 'info');
  } else if (wmLastResults && wmLastResults.length > 0) {
    const item = wmLastResults[wmActiveIndex] || wmLastResults[0];
    const a = document.createElement('a');
    a.href = item.clean_url || item.clean_image_url || item.download_url;
    a.download = item.filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }
}

export async function copyCurrentWatermarkMedia() {
  const isVideo = wmLastResults[wmActiveIndex] && wmLastResults[wmActiveIndex].type === 'video';
  const cleanUrl = wmLastResults[wmActiveIndex]?.clean_url || document.getElementById('wmDownloadSingleBtn').href;

  if (isVideo) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(window.location.origin + cleanUrl);
      showToast('Đã sao chép liên kết video sạch vào Clipboard!', 'success');
    } else {
      showToast('Vui lòng click nút Tải Video về máy', 'info');
    }
    return;
  }

  const fullImg = document.getElementById('wmFullCleanImg');
  if (!fullImg || !fullImg.src) {
    showToast('Chưa có ảnh sạch để sao chép', 'warning');
    return;
  }

  try {
    const resp = await fetch(fullImg.src);
    const blob = await resp.blob();
    if (navigator.clipboard && navigator.clipboard.write) {
      const item = new ClipboardItem({ 'image/png': blob });
      await navigator.clipboard.write([item]);
      showToast('Đã sao chép ảnh sạch vào Clipboard! Bạn có thể dán Ctrl+V ngay.', 'success');
    } else {
      showToast('Trình duyệt không hỗ trợ trực tiếp dán blob, hãy click chuột phải > Copy Image', 'info');
    }
  } catch (e) {
    console.warn('Clipboard write error:', e);
    showToast('Vui lòng click chuột phải vào ảnh > "Sao chép hình ảnh"', 'info');
  }
}

export function openCurrentWatermarkLightbox() {
  const isVideo = wmLastResults[wmActiveIndex] && wmLastResults[wmActiveIndex].type === 'video';
  if (isVideo) return;

  const fullImg = document.getElementById('wmFullCleanImg');
  if (!fullImg || !fullImg.src) return;
  openLightbox(fullImg.src, fullImg.dataset.filename || 'Gemini Clean');
}

export function initWatermarkModule() {
  if (initialized) return;
  initialized = true;
  initWatermarkDropzone();

  bus.on('job:completed', (job) => {
    if (job.type === 'watermark_clean' && job.result && state.activeTab === 'watermark') {
      applyWatermarkCleanResponse(job.result);
      bus.emit('storage:refresh');
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'watermark_clean' && job.result) {
      bus.emit('tab:switch', 'watermark');
      applyWatermarkCleanResponse(job.result);
    }
  });

  bus.on('asset:handoff', ({ targetTab, assetRef, label, autoFocus }) => {
    if (targetTab !== 'watermark' || !assetRef) return;
    wmLinkedAssetRef = assetRef;
    if (autoFocus) bus.emit('tab:switch', 'watermark');
    renderLinkedAssetChip('wmLinkedAssetBox', assetRef, label, () => {
      wmLinkedAssetRef = null;
      renderLinkedAssetChip('wmLinkedAssetBox', null);
    });
    showToast(`Đã liên kết "${label || assetRef.filename || assetRef.session_id}" vào Xóa Watermark`, 'info');
  });
}

export function registerWatermarkGlobals() {
  Object.assign(window, {
    handleWatermarkFilesAdded,
    renderWatermarkSelectedFiles,
    removeSingleWatermarkFile,
    clearWatermarkSelection,
    setWatermarkSizeMode,
    startWatermarkClean,
    runWatermarkSampleDemo,
    runWatermarkSampleVideoDemo,
    clearWatermarkCache,
    renderWatermarkActiveResult,
    selectWatermarkBatchItem,
    downloadWatermarkBatchZip,
    copyCurrentWatermarkMedia,
    openCurrentWatermarkLightbox,
  });
}
