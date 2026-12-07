import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import { extractUrlsFromText, getCurrentDlData, loadDownloadHistory, previewHistoryDownload } from './downloader.js';

let activeAutoCropTarget = {
  type: 'download',
  sessionId: null,
  videoUrl: null,
  sampleVideo: null,
  name: '',
};
let selectedAcRatio = '9:16';
let selectedAcQuality = 'balanced';
let initialized = false;

export function openAutoCropModalForCurrent() {
  const currentDlData = getCurrentDlData();
  if (currentDlData && currentDlData.session_id) {
    activeAutoCropTarget = {
      type: 'download',
      sessionId: currentDlData.session_id,
      videoUrl: null,
      sampleVideo: null,
      name: currentDlData.filename || 'Clip vừa tải',
    };
    document.getElementById('autocropTargetType').innerText = 'Clip vừa tải';
    document.getElementById('autocropTargetName').innerText = activeAutoCropTarget.name;
  } else {
    const rawDlUrl = document.getElementById('dlYoutubeUrl').value.trim();
    const urls = extractUrlsFromText(rawDlUrl);
    const inputUrl = urls.length > 0 ? urls[0] : rawDlUrl;
    if (inputUrl) {
      activeAutoCropTarget = {
        type: 'url',
        sessionId: null,
        videoUrl: inputUrl,
        sampleVideo: null,
        name: inputUrl,
      };
      document.getElementById('autocropTargetType').innerText = 'Link Video Online';
      document.getElementById('autocropTargetName').innerText = inputUrl;
    } else {
      showToast('Vui lòng tải hoặc dán link video trước', 'warning');
      return;
    }
  }

  loadModalConfig();
  const modal = document.getElementById('autocropModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function openAutoCropModalForHistory(sessionId, filename) {
  activeAutoCropTarget = {
    type: 'download',
    sessionId,
    videoUrl: null,
    sampleVideo: null,
    name: filename,
  };
  document.getElementById('autocropTargetType').innerText = 'Video trong lịch sử';
  document.getElementById('autocropTargetName').innerText = filename;
  loadModalConfig();
  const modal = document.getElementById('autocropModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function closeAutoCropModal() {
  const modal = document.getElementById('autocropModal');
  if (modal) modal.classList.add('hidden');
}

export async function loadModalConfig() {
  try {
    const data = await apiFetch('/api/autocrop/config');
    const input = document.getElementById('autocropEndpointInput');
    if (data.endpoint_url && input) input.value = data.endpoint_url;
    updateModalHealthBadge(data.health);
  } catch (err) {
    console.error(err);
  }
}

export function updateModalHealthBadge(health) {
  const badge = document.getElementById('autocropHealthBadge');
  if (!badge) return;
  if (health && health.online) {
    badge.className = 'ui-badge !py-0 !px-1.5 !text-[10px] ui-badge-success';
    badge.innerText = 'Online (GPU T4 Sẵn sàng)';
  } else {
    badge.className = 'ui-badge !py-0 !px-1.5 !text-[10px] ui-badge-danger';
    badge.innerText = 'Chưa kết nối';
  }
}

export async function testModalHealth() {
  const url = document.getElementById('autocropEndpointInput').value.trim();
  if (!url) {
    showToast('Vui lòng nhập Modal Endpoint URL', 'warning');
    return;
  }
  try {
    const data = await apiFetch('/api/autocrop/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: `endpoint_url=${encodeURIComponent(url)}`,
    });
    updateModalHealthBadge(data.health);
    if (data.health && data.health.online) {
      showToast('Kết nối Modal GPU thành công! Sẵn sàng AutoCrop.', 'success');
    } else {
      showToast('Không thể kết nối đến Endpoint. Hãy kiểm tra lại URL.', 'warning');
    }
  } catch (err) {
    showToast('Lỗi kết nối Modal: ' + err.message, 'error');
  }
}

export async function saveModalEndpointFromUI() {
  const url = document.getElementById('autocropEndpointInput').value.trim();
  try {
    const data = await apiFetch('/api/autocrop/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: `endpoint_url=${encodeURIComponent(url)}`,
    });
    updateModalHealthBadge(data.health);
    showToast('Đã lưu Modal Endpoint thành công!', 'success');
  } catch (err) {
    showToast('Lỗi lưu endpoint: ' + err.message, 'error');
  }
}

export function setAutoCropRatio(ratio) {
  selectedAcRatio = ratio;
  ['9:16', '4:5', '1:1'].forEach((r) => {
    const el = document.getElementById('acRatio-' + r.replace(':', 'x'));
    if (el) el.classList.toggle('active', r === ratio);
  });
}

export function setAutoCropQuality(qual) {
  selectedAcQuality = qual;
  ['fast', 'balanced', 'high'].forEach((q) => {
    const el = document.getElementById('acQual-' + q);
    if (el) el.classList.toggle('active', q === qual);
  });
}

function applyAutoCropResult(data) {
  if (!data) return;
  closeAutoCropModal();
  loadDownloadHistory();
  if (data.session_id) previewHistoryDownload(data.session_id);
}

export async function executeModalAutoCrop(planOnly = false) {
  const endpoint = document.getElementById('autocropEndpointInput').value.trim();
  if (!endpoint) {
    showToast('Vui lòng cấu hình Modal Endpoint URL trước khi chạy', 'warning');
    return;
  }

  const btnExec = document.getElementById('btnExecuteAutoCrop');
  const btnPlan = document.getElementById('btnPreviewAutoCropPlan');
  const loader = document.getElementById('autocropLoadingState');

  btnExec.disabled = true;
  btnExec.classList.add('opacity-50');
  if (btnPlan) {
    btnPlan.disabled = true;
    btnPlan.classList.add('opacity-50');
  }
  if (planOnly) loader.classList.remove('hidden');

  const formData = new FormData();
  formData.append('endpoint_url', endpoint);
  formData.append('ratio', selectedAcRatio);
  formData.append('quality', selectedAcQuality);
  formData.append('plan_only', planOnly ? 'true' : 'false');

  const currentDlData = getCurrentDlData();
  if (activeAutoCropTarget.type === 'asset_ref' && activeAutoCropTarget.assetRef) {
    formData.append('asset_ref', JSON.stringify(activeAutoCropTarget.assetRef));
  } else if (activeAutoCropTarget.type === 'download' && activeAutoCropTarget.sessionId) {
    formData.append('download_session_id', activeAutoCropTarget.sessionId);
  } else if (activeAutoCropTarget.type === 'url' && activeAutoCropTarget.videoUrl) {
    formData.append('video_url', activeAutoCropTarget.videoUrl);
  } else if (activeAutoCropTarget.type === 'sample' && activeAutoCropTarget.sampleVideo) {
    formData.append('sample_video', activeAutoCropTarget.sampleVideo);
  } else if (currentDlData && currentDlData.session_id) {
    formData.append('download_session_id', currentDlData.session_id);
  } else {
    const rawDlUrl = document.getElementById('dlYoutubeUrl') ? document.getElementById('dlYoutubeUrl').value.trim() : '';
    const urls = extractUrlsFromText(rawDlUrl);
    const inputUrl = urls.length > 0 ? urls[0] : rawDlUrl;
    if (inputUrl) {
      formData.append('video_url', inputUrl);
    } else {
      showToast('Vui lòng chọn hoặc tải video trước khi chạy AutoCrop', 'warning');
      btnExec.disabled = false;
      btnExec.classList.remove('opacity-50');
      if (btnPlan) {
        btnPlan.disabled = false;
        btnPlan.classList.remove('opacity-50');
      }
      loader.classList.add('hidden');
      return;
    }
  }

  try {
    const data = await apiFetch('/api/autocrop/process', {
      method: 'POST',
      body: formData,
      asyncMode: !planOnly,
    });

    if (planOnly) {
      const planArea = document.getElementById('autocropPlanArea');
      const planCount = document.getElementById('autocropPlanScenesCount');
      const planList = document.getElementById('autocropPlanList');

      planArea.classList.remove('hidden');
      const scenes = data.scenes || [];
      planCount.innerText = `${scenes.length} cảnh`;

      if (scenes.length === 0) {
        planList.innerHTML = '<p class="text-[var(--text-muted)] ">Không phát hiện cảnh chuyển đổi hoặc video quá ngắn.</p>';
      } else {
        planList.innerHTML = scenes
          .map((s, idx) => {
            const persons = s.people_count || 0;
            const modeTag =
              s.strategy === 'GROUP'
                ? '<span class="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-400 font-mono text-[10px]">Nhóm</span>'
                : '<span class="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 font-mono text-[10px]">Đơn lẻ</span>';
            return `
              <div class="flex items-center justify-between p-2 rounded bg-black/20 border border-[var(--border)]">
                <div class="flex items-center gap-2">
                  <span class="font-semibold text-[var(--text-primary)] font-mono">#${idx + 1}</span>
                  <span class="text-[var(--text-secondary)] font-mono">${s.start_str || s.start_time} - ${s.end_str || s.end_time}</span>
                </div>
                <div class="flex items-center gap-1.5">
                  <span class="text-[var(--text-muted)]">${persons} người</span>
                  ${modeTag}
                </div>
              </div>`;
          })
          .join('');
      }
      showToast(`Đã phân tích xong ${scenes.length} cảnh quay!`, 'success');
    } else if (data.job_id) {
      trackSubmittedJob(data.job_id, 'autocrop_process');
      showToast('Đã đưa tác vụ AutoCrop vào hàng đợi nền!', 'info');
      closeAutoCropModal();
    } else {
      applyAutoCropResult(data);
    }
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btnExec.disabled = false;
    btnExec.classList.remove('opacity-50');
    if (btnPlan) {
      btnPlan.disabled = false;
      btnPlan.classList.remove('opacity-50');
    }
    loader.classList.add('hidden');
  }
}

export function initAutocropModule() {
  if (initialized) return;
  initialized = true;

  bus.on('job:completed', (job) => {
    if (job.type === 'autocrop_process' && job.result) {
      loadDownloadHistory();
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'autocrop_process' && job.result) {
      bus.emit('tab:switch', 'downloader');
      applyAutoCropResult(job.result);
    }
  });

  bus.on('asset:handoff', ({ targetTab, assetRef, label }) => {
    if (targetTab !== 'autocrop' || !assetRef) return;
    activeAutoCropTarget = {
      type: 'asset_ref',
      assetRef,
      sessionId: assetRef.session_id || null,
      videoUrl: null,
      sampleVideo: null,
      name: label || assetRef.filename || assetRef.session_id,
    };
    document.getElementById('autocropTargetType').innerText = `Linked (${assetRef.source})`;
    document.getElementById('autocropTargetName').innerText = activeAutoCropTarget.name;
    loadModalConfig();
    const modal = document.getElementById('autocropModal');
    modal.classList.remove('hidden');
    refreshIcons(modal);
  });
}

export function registerAutocropGlobals() {
  Object.assign(window, {
    openAutoCropModalForCurrent,
    openAutoCropModalForHistory,
    closeAutoCropModal,
    loadModalConfig,
    updateModalHealthBadge,
    testModalHealth,
    saveModalEndpointFromUI,
    setAutoCropRatio,
    setAutoCropQuality,
    executeModalAutoCrop,
  });
}
