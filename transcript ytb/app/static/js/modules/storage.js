import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';

let initialized = false;

export async function fetchStorageStats(showNotify = false) {
  try {
    const data = await apiFetch('/api/storage/stats');

    document.getElementById('navStorageSize').innerText = data.total_formatted;
    document.getElementById('storageTotalFormatted').innerText = data.total_formatted;
    document.getElementById('storageTotalFiles').innerText = `(${data.total_files} tệp)`;

    if (data.categories) {
      document.getElementById('storageUploadsSize').innerText = data.categories.uploads.size_mb + ' MB';
      if (data.categories.downloads) {
        document.getElementById('storageDownloadsSize').innerText = data.categories.downloads.size_mb + ' MB';
      }
      document.getElementById('storageScenesSize').innerText = data.categories.scenes.size_mb + ' MB';
      if (data.categories.captures) {
        document.getElementById('storageCapturesSize').innerText = data.categories.captures.size_mb + ' MB';
      }
      document.getElementById('storageTranscriptsSize').innerText = data.categories.transcripts.size_mb + ' MB';
    }

    if (showNotify) {
      showToast(`Bộ nhớ đệm hiện chiếm ${data.total_formatted}`, 'info');
    }
  } catch (e) {
    console.error('Storage scan error:', e);
  }
}

export function openStorageModal() {
  fetchStorageStats(false);
  const modal = document.getElementById('storageModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function closeStorageModal() {
  const modal = document.getElementById('storageModal');
  if (modal) modal.classList.add('hidden');
}

export async function cleanStorageCategory(target, olderThanHours) {
  let confirmMsg = 'Xác nhận xóa các tệp này?';
  if (olderThanHours === 0 && target === 'all') {
    confirmMsg = 'CẢNH BÁO: Bạn có chắc chắn muốn xóa toàn bộ 100% dữ liệu bộ nhớ đệm?';
  } else if (olderThanHours === 24) {
    confirmMsg = 'Xác nhận xóa tệp tạm cũ hơn 24 giờ (giữ lại phiên hôm nay)?';
  }

  if (!confirm(confirmMsg)) return;

  const formData = new FormData();
  formData.append('target', target);
  formData.append('older_than_hours', olderThanHours);

  try {
    const data = await apiFetch('/api/storage/clean', {
      method: 'POST',
      body: formData,
    });
    showToast(`Đã giải phóng ${data.freed_formatted} (${data.deleted_files} tệp)`, 'success');
    fetchStorageStats(false);
  } catch (_) {
    showToast('Lỗi khi thực hiện dọn dẹp', 'error');
  }
}

export function initStorageModule() {
  if (initialized) return;
  initialized = true;
  fetchStorageStats(false);
  bus.on('storage:refresh', () => fetchStorageStats(false));
}

export function registerStorageGlobals() {
  Object.assign(window, {
    fetchStorageStats,
    openStorageModal,
    closeStorageModal,
    cleanStorageCategory,
  });
}
