import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, renderBatchedList, showToast, state } from '../core/bus.js';
import { renderSendToMenu } from '../ui/handoff.js';

let selectedCaptureDevice = 'desktop';
let selectedCaptureFormat = 'png';
let currentCaptureData = null;
let capSourceMode = 'url';
let currentChromeTabs = [];
let initialized = false;

export function setCapSourceMode(mode) {
  capSourceMode = mode;
  const btnUrl = document.getElementById('btnCapModeUrl');
  const btnChrome = document.getElementById('btnCapModeChrome');
  const btnUpload = document.getElementById('btnCapModeUpload');

  const blockUrl = document.getElementById('capBlockUrl');
  const blockChrome = document.getElementById('capBlockChrome');
  const blockUpload = document.getElementById('capBlockUpload');
  const actionBtn = document.getElementById('btnStartCapture');

  [btnUrl, btnChrome, btnUpload].forEach((b) => {
    if (b) b.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)] transition flex items-center gap-1.5';
  });

  if (blockUrl) blockUrl.classList.add('hidden');
  if (blockChrome) blockChrome.classList.add('hidden');
  if (blockUpload) blockUpload.classList.add('hidden');

  if (mode === 'url') {
    if (btnUrl) btnUrl.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium transition flex items-center gap-1.5 bg-[var(--accent)] text-white shadow-sm';
    if (blockUrl) blockUrl.classList.remove('hidden');
    if (actionBtn) {
      actionBtn.classList.remove('hidden');
      actionBtn.innerHTML = `<i data-lucide="camera" stroke-width="1.75" class="w-4 h-4"></i><span>Bắt đầu chụp toàn trang</span>`;
    }
  } else if (mode === 'chrome') {
    if (btnChrome) btnChrome.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium transition flex items-center gap-1.5 bg-[var(--accent)] text-white shadow-sm';
    if (blockChrome) blockChrome.classList.remove('hidden');
    if (actionBtn) {
      actionBtn.classList.remove('hidden');
      actionBtn.innerHTML = `<i data-lucide="chrome" stroke-width="1.75" class="w-4 h-4 text-amber-400"></i><span>Bắt đầu chụp tab Chrome đã chọn</span>`;
    }
    checkChromeDebugStatus();
  } else if (mode === 'upload') {
    if (btnUpload) btnUpload.className = 'px-3 py-1.5 rounded-[var(--radius-sm)] text-xs font-medium transition flex items-center gap-1.5 bg-[var(--accent)] text-white shadow-sm';
    if (blockUpload) blockUpload.classList.remove('hidden');
    if (actionBtn) actionBtn.classList.add('hidden');
  }
  refreshIcons(document.getElementById('tab-capture'));
}

export async function checkChromeDebugStatus() {
  try {
    const data = await apiFetch('/api/capture/chrome-status');
    const connectedBanner = document.getElementById('chromeStatusBannerConnected');
    const disconnectedBanner = document.getElementById('chromeStatusBannerDisconnected');
    const selectEl = document.getElementById('chromeTabSelect');

    if (data.running) {
      if (connectedBanner) connectedBanner.classList.remove('hidden');
      if (disconnectedBanner) disconnectedBanner.classList.add('hidden');
      currentChromeTabs = data.tabs || [];
      if (selectEl) {
        selectEl.innerHTML = '';
        if (currentChromeTabs.length === 0) {
          selectEl.innerHTML = '<option value="">(Không có tab web nào đang mở)</option>';
        } else {
          currentChromeTabs.forEach((t) => {
            const opt = document.createElement('option');
            opt.value = t.url || t.id;
            opt.text = `${t.title || 'Tab'} (${t.url.substring(0, 50)}...)`;
            selectEl.appendChild(opt);
          });
        }
      }
    } else {
      if (connectedBanner) connectedBanner.classList.add('hidden');
      if (disconnectedBanner) disconnectedBanner.classList.remove('hidden');
    }
  } catch (err) {
    console.error(err);
  }
  refreshIcons(document.getElementById('capBlockChrome'));
}

export async function refreshChromeTabs() {
  showToast('Đang quét lại danh sách tab Chrome...', 'info');
  await checkChromeDebugStatus();
}

export async function launchChromeDebugFromUI() {
  const btn = document.getElementById('btnLaunchChromeDebug');
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang khởi động Chrome...</span>`;
    refreshIcons(btn);
  }
  try {
    await apiFetch('/api/capture/chrome-launch', { method: 'POST' });
    showToast('Đã khởi động Chrome ở cổng 9222!', 'success');
    setTimeout(checkChromeDebugStatus, 2000);
  } catch (err) {
    showToast('Lỗi mở Chrome: ' + err.message, 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function handleCapImageFile(file) {
  if (!file) return;
  showToast(`Đang tải & xử lý ảnh chụp "${file.name}"...`, 'info');
  const split16x9 = document.getElementById('captureSplit16x9') ? document.getElementById('captureSplit16x9').checked : false;

  const formData = new FormData();
  formData.append('file', file);
  formData.append('split_16x9', split16x9);

  try {
    const data = await apiFetch('/api/capture/upload', {
      method: 'POST',
      body: formData,
    });
    renderCaptureResult(data);
    showToast('Đã nạp ảnh chụp thành công!', 'success');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  }
}

function initCapDropzoneAndPaste() {
  const dropzone = document.getElementById('capImageDropzone');
  if (dropzone) {
    ['dragenter', 'dragover'].forEach((ev) => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.add('border-[var(--accent)]', 'bg-[var(--accent-soft)]');
      });
    });
    ['dragleave', 'drop'].forEach((ev) => {
      dropzone.addEventListener(ev, (e) => {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.remove('border-[var(--accent)]', 'bg-[var(--accent-soft)]');
      });
    });
    dropzone.addEventListener('drop', (e) => {
      const dt = e.dataTransfer;
      if (dt && dt.files && dt.files.length > 0) {
        handleCapImageFile(dt.files[0]);
      }
    });
  }

  window.addEventListener('paste', (e) => {
    if (state.activeTab !== 'capture') return;
    const items = e.clipboardData ? e.clipboardData.items : [];
    for (let i = 0; i < items.length; i++) {
      if (items[i].type.indexOf('image') !== -1) {
        const blob = items[i].getAsFile();
        if (blob) {
          handleCapImageFile(blob);
          break;
        }
      }
    }
  });
}

export function renderCaptureResult(data) {
  currentCaptureData = data;
  document.getElementById('capturePreviewImg').src = data.image_url;
  document.getElementById('captureResultTitle').innerText = data.title;
  document.getElementById('captureResultLink').href = data.url;
  document.getElementById('captureResultLink').innerText = data.url;

  document.getElementById('captureBadgeDimensions').innerText = data.dimensions;
  document.getElementById('captureBadgeSize').innerText = data.png_size_mb + ' MB';

  document.getElementById('captureDownloadPngBtn').href = data.image_url;
  document.getElementById('captureDownloadPngBtn').download = `${data.session_id}_fullpage.png`;

  const pdfBtn = document.getElementById('captureDownloadPdfBtn');
  if (data.has_pdf && data.pdf_url) {
    pdfBtn.href = data.pdf_url;
    pdfBtn.download = `${data.session_id}_doc.pdf`;
    pdfBtn.classList.remove('hidden');
  } else {
    pdfBtn.classList.add('hidden');
  }

  document.getElementById('captureEmptyState').classList.add('hidden');
  document.getElementById('captureResultBadges').classList.remove('hidden');
  document.getElementById('captureActiveResult').classList.remove('hidden');

  if (data.slices_data && data.slices_data.slices && data.slices_data.slices.length > 0) {
    renderSlices(data.slices_data);
  } else {
    document.getElementById('captureSlicesContainer').classList.add('hidden');
  }

  loadCaptureHistory();
  bus.emit('storage:refresh');
  refreshIcons(document.getElementById('tab-capture'));
}

export function setCaptureDevice(device) {
  selectedCaptureDevice = device;
  ['desktop', 'laptop', 'tablet', 'mobile'].forEach((d) => {
    const btn = document.getElementById(`captureDeviceBtn-${d}`);
    if (btn) {
      btn.classList.toggle('active', d === device);
      const icon = btn.querySelector('svg, i');
      if (icon) {
        if (d === device) icon.classList.replace('text-[var(--text-muted)]', 'text-[var(--accent)]');
        else icon.classList.replace('text-[var(--accent)]', 'text-[var(--text-muted)]');
      }
    }
  });
  refreshIcons(document.getElementById('tab-capture'));
}

export function setCaptureFormat(fmt) {
  selectedCaptureFormat = fmt;
  const pngBtn = document.getElementById('captureFormatBtn-png');
  const bothBtn = document.getElementById('captureFormatBtn-both');
  if (fmt === 'png') {
    pngBtn.className = 'btn-primary !text-xs !py-1 !px-3';
    bothBtn.className = 'btn-secondary !text-xs !py-1 !px-3';
  } else {
    pngBtn.className = 'btn-secondary !text-xs !py-1 !px-3';
    bothBtn.className = 'btn-primary !text-xs !py-1 !px-3';
  }
}

export function setCaptureDemoUrl(url) {
  document.getElementById('captureUrl').value = url;
}

export function clearCaptureUrl() {
  document.getElementById('captureUrl').value = '';
}

export async function quickPasteCaptureUrl() {
  try {
    const text = await navigator.clipboard.readText();
    if (text && (text.startsWith('http') || text.includes('.'))) {
      document.getElementById('captureUrl').value = text.trim();
      showToast('Đã dán liên kết từ Clipboard', 'success');
    } else {
      showToast('Clipboard không chứa liên kết hợp lệ', 'warning');
    }
  } catch (_) {
    showToast('Vui lòng cấp quyền đọc Clipboard trên trình duyệt', 'warning');
  }
}

export async function startWebCapture() {
  const autoScroll = document.getElementById('captureAutoScroll').checked;
  const hidePopups = document.getElementById('captureHidePopups').checked;
  const split16x9 = document.getElementById('captureSplit16x9').checked;
  const btn = document.getElementById('btnStartCapture');

  if (capSourceMode === 'chrome') {
    const selectEl = document.getElementById('chromeTabSelect');
    const selectedTab = selectEl ? selectEl.value : '';
    if (!selectedTab) {
      showToast('Vui lòng mở trang web bạn muốn chụp trên Chrome hoặc bấm "Làm mới tab"', 'warning');
      return;
    }

    btn.disabled = true;
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang mượn tab Chrome & cuộn chụp toàn trang...</span>`;
    refreshIcons(btn);

    const formData = new FormData();
    formData.append('tab_id', selectedTab);
    formData.append('auto_scroll', autoScroll);
    formData.append('hide_popups', hidePopups);
    formData.append('split_16x9', split16x9);

    try {
      const data = await apiFetch('/api/capture/chrome-capture', {
        method: 'POST',
        body: formData,
      });
      renderCaptureResult(data);
      showToast('Chụp từ tab Chrome thành công! (Giữ nguyên tài khoản đăng nhập)', 'success');
    } catch (err) {
      console.error(err);
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="chrome" stroke-width="1.75" class="w-4 h-4 text-amber-400"></i><span>Bắt đầu chụp tab Chrome đã chọn</span>`;
      refreshIcons(btn);
    }
    return;
  }

  const url = document.getElementById('captureUrl').value.trim();
  if (!url) {
    showToast('Vui lòng nhập URL trang web cần chụp', 'warning');
    return;
  }

  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang điều khiển Chrome chụp toàn trang...</span>`;
  refreshIcons(btn);

  const formData = new FormData();
  formData.append('url', url);
  formData.append('device', selectedCaptureDevice);
  formData.append('export_format', selectedCaptureFormat);
  formData.append('auto_scroll', autoScroll);
  formData.append('hide_popups', hidePopups);
  formData.append('split_16x9', split16x9);

  try {
    const data = await apiFetch('/api/capture', {
      method: 'POST',
      body: formData,
    });
    renderCaptureResult(data);
    showToast('Đã chụp toàn trang thành công! Nhấp "Sao chép ảnh" để dán ngay.', 'success');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="camera" stroke-width="1.75" class="w-4 h-4"></i><span>Bắt đầu chụp toàn trang</span>`;
    refreshIcons(btn);
  }
}

export async function copyCurrentCaptureImage() {
  if (!currentCaptureData || !currentCaptureData.image_url) return;
  await copyCaptureImage(currentCaptureData.image_url, document.getElementById('btnCopyCapture'));
}

export async function copyCaptureImage(imageUrl, btnElement) {
  const origText = btnElement ? btnElement.innerHTML : null;
  if (btnElement) {
    btnElement.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span class="text-xs">Đang sao chép...</span>`;
    refreshIcons(btnElement);
  }

  try {
    const response = await fetch(imageUrl);
    const blob = await response.blob();
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    showToast('Đã sao chép ảnh toàn trang vào Clipboard! (Ctrl + V để dán ngay)', 'success');
    if (btnElement) {
      btnElement.innerHTML = `<i data-lucide="check" stroke-width="1.75" class="w-3.5 h-3.5"></i><span class="text-xs">Đã chép!</span>`;
      refreshIcons(btnElement);
      setTimeout(() => {
        btnElement.innerHTML = origText;
        refreshIcons(btnElement);
      }, 2000);
    }
  } catch (err) {
    console.error('Clipboard copy error:', err);
    showToast('Trình duyệt chưa cho phép sao chép trực tiếp: hãy dùng nút Tải PNG', 'warning');
    if (btnElement && origText) {
      btnElement.innerHTML = origText;
      refreshIcons(btnElement);
    }
  }
}

export async function loadCaptureHistory() {
  const grid = document.getElementById('captureHistoryGrid');
  if (!grid) return;

  try {
    const data = await apiFetch('/api/capture/history?limit=60');
    const captures = data.captures || [];

    if (captures.length === 0) {
      grid.innerHTML = `
        <div class="col-span-full py-8 text-center text-xs text-[var(--text-muted)] space-y-1">
          <p>Chưa có ảnh chụp web nào trong lịch sử.</p>
          <p class="text-[11px] text-[var(--text-muted)]">Các trang bạn chụp sẽ tự động lưu trữ tại đây.</p>
        </div>
      `;
      return;
    }

    renderBatchedList({
      container: grid,
      items: captures,
      batchSize: 40,
      renderItem: (c) => `
        <div class="ui-card !p-0 overflow-hidden border border-[var(--border)] hover:border-[var(--accent)] transition flex flex-col justify-between group">
          <div class="relative bg-[var(--bg-elevated)] h-44 overflow-hidden cursor-pointer" onclick="previewHistoryCapture('${c.session_id}')">
            <img src="${c.image_url}" alt="${c.title}" class="w-full h-auto object-top group-hover:scale-105 transition duration-300" loading="lazy" decoding="async">
            <span class="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--bg-base)]/90 text-[10px] font-mono text-[var(--text-primary)] border border-[var(--border)] tabular-nums">
              ${c.dimensions || ''}
            </span>
            <span class="absolute top-2 right-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--bg-surface)]/90 text-[10px] text-[var(--accent)] border border-[var(--border)]">
              ${c.device_name ? c.device_name.split(' ')[0] : 'Web'}
            </span>
          </div>

          <div class="p-3 bg-[var(--bg-surface)] space-y-2 border-t border-[var(--border)]">
            <div>
              <div class="flex items-center justify-between gap-1">
                <h4 class="text-xs font-semibold text-[var(--text-primary)] truncate" title="${c.title}">${c.title}</h4>
                ${c.slices_data ? `<span class="ui-badge ui-badge-accent !py-0.2 !px-1 text-[9px] tabular-nums shrink-0">${c.slices_data.total_slices} ảnh 16:9</span>` : ''}
              </div>
              <p class="text-[10px] text-[var(--text-muted)] truncate">${c.url}</p>
            </div>

            <div class="flex items-center justify-between gap-1.5 pt-1 border-t border-[var(--border)]">
              <button onclick="copyCaptureImage('${c.image_url}', this)" class="btn-primary flex-1 !py-1 !px-2 !text-xs !rounded-[var(--radius-sm)]">
                <i data-lucide="copy" stroke-width="1.75" class="w-3 h-3"></i>
                <span>Sao chép</span>
              </button>

              <button onclick="sliceSpecificCapture('${c.session_id}')" title="Chia nhỏ theo khung 16:9" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
                <i data-lucide="layout-grid" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              <button onclick="openPromptModal('${c.image_url}')" title="Tạo Prompt AI từ ảnh này" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
                <i data-lucide="sparkles" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>

              ${renderSendToMenu(
                { source: 'captures', session_id: c.session_id, filename: c.filename || 'fullpage.png' },
                ['prompts', 'watermark'],
                c.title || c.session_id
              )}

              <a href="${c.image_url}" download="${c.session_id}.png" title="Tải PNG" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--text-muted)] hover:text-white">
                <i data-lucide="download" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </a>

              <button onclick="deleteCaptureSession('${c.session_id}')" title="Xóa bản chụp này" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--text-muted)] hover:text-[var(--danger)]">
                <i data-lucide="trash-2" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              </button>
            </div>
          </div>
        </div>
      `,
      onBatchAppended: (el) => refreshIcons(el),
    });
  } catch (err) {
    console.error('History load error:', err);
  }
}

export function previewHistoryCapture(sessionId) {
  apiFetch('/api/capture/history').then((data) => {
    const item = (data.captures || []).find((c) => c.session_id === sessionId);
    if (item) {
      currentCaptureData = item;
      document.getElementById('capturePreviewImg').src = item.image_url;
      document.getElementById('captureResultTitle').innerText = item.title;
      document.getElementById('captureResultLink').href = item.url;
      document.getElementById('captureResultLink').innerText = item.url;

      document.getElementById('captureBadgeDimensions').innerText = item.dimensions;
      document.getElementById('captureBadgeSize').innerText = (item.png_size_mb || 0) + ' MB';

      document.getElementById('captureDownloadPngBtn').href = item.image_url;
      document.getElementById('captureDownloadPngBtn').download = `${item.session_id}_fullpage.png`;

      const pdfBtn = document.getElementById('captureDownloadPdfBtn');
      if (item.has_pdf && item.pdf_url) {
        pdfBtn.href = item.pdf_url;
        pdfBtn.download = `${item.session_id}_doc.pdf`;
        pdfBtn.classList.remove('hidden');
      } else {
        pdfBtn.classList.add('hidden');
      }

      document.getElementById('captureEmptyState').classList.add('hidden');
      document.getElementById('captureResultBadges').classList.remove('hidden');
      document.getElementById('captureActiveResult').classList.remove('hidden');

      if (item.slices_data && item.slices_data.slices && item.slices_data.slices.length > 0) {
        renderSlices(item.slices_data);
      } else {
        document.getElementById('captureSlicesContainer').classList.add('hidden');
      }

      document.getElementById('tab-capture').scrollIntoView({ behavior: 'smooth' });
    }
  });
}

export async function sliceCurrentCapture(aspectRatio = '16:9') {
  if (!currentCaptureData || !currentCaptureData.session_id) {
    showToast('Chưa có ảnh chụp nào để chia nhỏ', 'warning');
    return;
  }
  await executeSlice(currentCaptureData.session_id, aspectRatio, document.getElementById('btnSliceCapture16x9'));
}

export async function sliceSpecificCapture(sessionId, aspectRatio = '16:9') {
  await executeSlice(sessionId, aspectRatio);
}

async function executeSlice(sessionId, aspectRatio = '16:9', btnElement = null) {
  const origHtml = btnElement ? btnElement.innerHTML : null;
  if (btnElement) {
    btnElement.disabled = true;
    btnElement.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span class="text-xs">Đang chia...</span>`;
    refreshIcons(btnElement);
  }

  showToast('Đang chia nhỏ ảnh theo tỉ lệ 16:9...', 'info');

  const formData = new FormData();
  formData.append('session_id', sessionId);
  formData.append('aspect_ratio', aspectRatio);
  formData.append('overlap_last', 'true');

  try {
    const data = await apiFetch('/api/capture/slice', {
      method: 'POST',
      body: formData,
    });
    if (currentCaptureData && currentCaptureData.session_id === sessionId) {
      currentCaptureData.slices_data = data;
    }

    renderSlices(data);
    showToast(`Đã chia nhỏ thành công: ${data.total_slices} khung hình 16:9 (${data.slice_dimensions})`, 'success');
    document.getElementById('captureSlicesContainer').scrollIntoView({ behavior: 'smooth' });
    loadCaptureHistory();
  } catch (err) {
    console.error('Slice error:', err);
    showToast(err.message, 'error');
  } finally {
    if (btnElement && origHtml) {
      btnElement.disabled = false;
      btnElement.innerHTML = origHtml;
      refreshIcons(btnElement);
    }
  }
}

export function renderSlices(slicesData) {
  if (!slicesData || !slicesData.slices || slicesData.slices.length === 0) {
    document.getElementById('captureSlicesContainer').classList.add('hidden');
    return;
  }

  document.getElementById('slicesCountBadge').innerText = `${slicesData.total_slices} ảnh 16:9`;
  document.getElementById('slicesDimensionsBadge').innerText = slicesData.slice_dimensions;
  document.getElementById('slicesDownloadZipBtn').href = slicesData.zip_url;
  document.getElementById('slicesZipSize').innerText = `${slicesData.zip_size_mb || 0} MB`;

  const grid = document.getElementById('slicesGrid');
  renderBatchedList({
    container: grid,
    items: slicesData.slices,
    batchSize: 40,
    renderItem: (s) => `
      <div class="ui-card !p-0 overflow-hidden border border-[var(--border)] hover:border-[var(--accent)] transition flex flex-col justify-between group">
        <div class="relative bg-[var(--bg-elevated)] aspect-video overflow-hidden cursor-pointer" onclick="openLightbox('${s.url}', 'Khung hình #${s.index} (16:9)')">
          <img src="${s.url}" alt="Slide ${s.index}" class="w-full h-full object-cover group-hover:scale-105 transition duration-300" loading="lazy" decoding="async">
          <span class="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-[4px] bg-[var(--bg-base)]/90 text-[10px] font-mono text-[var(--text-primary)] border border-[var(--border)] tabular-nums">
            #${String(s.index).padStart(2, '0')} • ${s.dimensions}
          </span>
          <div class="absolute inset-0 bg-[var(--accent-soft)] opacity-0 group-hover:opacity-100 transition flex items-center justify-center">
            <span class="w-7 h-7 rounded-full bg-[var(--bg-base)]/80 text-white flex items-center justify-center">
              <i data-lucide="zoom-in" stroke-width="1.75" class="w-3.5 h-3.5"></i>
            </span>
          </div>
        </div>

        <div class="p-2 bg-[var(--bg-surface)] border-t border-[var(--border)] flex items-center justify-between gap-1.5">
          <button onclick="copyCaptureImage('${s.url}', this)" title="Sao chép khung 16:9 này (Ctrl+V dán ngay)" class="btn-primary flex-1 !py-1.5 !px-2 !text-xs !rounded-[var(--radius-sm)]">
            <i data-lucide="copy" stroke-width="1.75" class="w-3.5 h-3.5"></i>
            <span>Sao chép</span>
          </button>

          <button onclick="openPromptModal('${s.url}')" title="Tạo Prompt AI từ khung hình này" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)]">
            <i data-lucide="sparkles" stroke-width="1.75" class="w-3.5 h-3.5"></i>
          </button>

          ${s.url ? renderSendToMenu(
            { source: 'captures', session_id: s.url.split('/')[2] || currentCaptureData?.session_id || '', filename: s.filename },
            ['prompts', 'watermark'],
            s.filename
          ) : ''}

          <a href="${s.url}" download="${s.filename}" title="Tải ảnh này về máy" class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--text-muted)] hover:text-white">
            <i data-lucide="download" stroke-width="1.75" class="w-3.5 h-3.5"></i>
          </a>
        </div>
      </div>
    `,
    onBatchAppended: (el) => refreshIcons(el),
  });

  const container = document.getElementById('captureSlicesContainer');
  container.classList.remove('hidden');
  refreshIcons(container);
}

export async function deleteCaptureSession(sessionId) {
  if (!confirm('Bạn có chắc chắn muốn xóa bản chụp này?')) return;
  try {
    await apiFetch(`/api/capture/${sessionId}`, { method: 'DELETE' });
    showToast('Đã xóa bản chụp thành công', 'success');
    loadCaptureHistory();
    bus.emit('storage:refresh');
  } catch (_) {
    showToast('Lỗi khi xóa bản chụp', 'error');
  }
}

export function openPromptModalForCapture() {
  if (currentCaptureData && currentCaptureData.image_url) {
    window.openPromptModal(currentCaptureData.image_url);
  }
}

export function zoomCurrentCaptureImage() {
  if (currentCaptureData && currentCaptureData.image_url) {
    window.openLightbox(currentCaptureData.image_url, currentCaptureData.dimensions || 'Full-Page');
  }
}

export function initCaptureModule() {
  if (initialized) return;
  initialized = true;
  initCapDropzoneAndPaste();
}

export function registerCaptureGlobals() {
  Object.assign(window, {
    setCapSourceMode,
    checkChromeDebugStatus,
    refreshChromeTabs,
    launchChromeDebugFromUI,
    handleCapImageFile,
    renderCaptureResult,
    setCaptureDevice,
    setCaptureFormat,
    setCaptureDemoUrl,
    clearCaptureUrl,
    quickPasteCaptureUrl,
    startWebCapture,
    copyCurrentCaptureImage,
    copyCaptureImage,
    loadCaptureHistory,
    previewHistoryCapture,
    sliceCurrentCapture,
    sliceSpecificCapture,
    renderSlices,
    deleteCaptureSession,
    openPromptModalForCapture,
    zoomCurrentCaptureImage,
  });
}
