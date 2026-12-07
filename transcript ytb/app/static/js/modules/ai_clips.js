import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import {
  extractUrlsFromText,
  getCurrentDlData,
  getSelectedDlLocalFile,
  loadDownloadHistory,
  previewHistoryDownload,
} from './downloader.js';

let activeAiShortsTarget = { type: null, sessionId: null, videoUrl: null, transcriptText: null, name: null };
let currentAiClipsData = [];
let selectedAiShortsDurationMode = 'auto';
let initialized = false;

export function openAiShortsModalFromWhisper() {
  if (!window.lastWhisperData) {
    showToast('Chưa có dữ liệu bóc băng Whisper', 'warning');
    return;
  }
  const text = window.lastWhisperData.timestamped_text || window.lastWhisperData.clean_text;
  if (!text) {
    showToast('Nội dung bóc băng trống', 'warning');
    return;
  }
  const currentDlData = getCurrentDlData();
  activeAiShortsTarget = {
    type: 'transcript',
    sessionId: currentDlData && currentDlData.session_id ? currentDlData.session_id : null,
    videoUrl: null,
    transcriptText: text,
    name: `Bóc băng Whisper (${window.lastWhisperData.cues_count || text.split(/\s+/).length} đoạn)`,
  };
  document.getElementById('aiShortsTargetName').innerText = activeAiShortsTarget.name;
  loadAiClipsConfig();
  resetAiShortsUI();
  const modal = document.getElementById('aiShortsModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
  showToast('Đã nạp kịch bản Whisper vào Opus Flow!', 'info');
}

export function openAiShortsModalForCurrent() {
  const currentDlData = getCurrentDlData();
  const selectedDlLocalFile = getSelectedDlLocalFile();
  if (currentDlData && currentDlData.session_id) {
    activeAiShortsTarget = {
      type: 'download',
      sessionId: currentDlData.session_id,
      videoUrl: null,
      transcriptText: null,
      name: currentDlData.filename || 'Clip vừa tải',
    };
    document.getElementById('aiShortsTargetName').innerText = activeAiShortsTarget.name;
  } else if (selectedDlLocalFile) {
    activeAiShortsTarget = {
      type: 'local_file',
      sessionId: null,
      videoUrl: null,
      transcriptText: null,
      name: selectedDlLocalFile.name,
    };
    document.getElementById('aiShortsTargetName').innerText = `${selectedDlLocalFile.name} (Chưa có kịch bản)`;
  } else {
    const inputUrlEl = document.getElementById('dlYoutubeUrl');
    const rawDlUrl = inputUrlEl ? inputUrlEl.value.trim() : '';
    const urls = extractUrlsFromText(rawDlUrl);
    const inputUrl = urls.length > 0 ? urls[0] : rawDlUrl;
    if (inputUrl) {
      activeAiShortsTarget = {
        type: 'url',
        sessionId: null,
        videoUrl: inputUrl,
        transcriptText: null,
        name: inputUrl,
      };
      document.getElementById('aiShortsTargetName').innerText = inputUrl;
    } else {
      showToast('Vui lòng chọn video từ máy hoặc dán link video vào ô URL trước', 'warning');
      return;
    }
  }

  loadAiClipsConfig();
  resetAiShortsUI();
  const modal = document.getElementById('aiShortsModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function openAiShortsModalForHistory(sessionId, filename) {
  activeAiShortsTarget = {
    type: 'download',
    sessionId,
    videoUrl: null,
    transcriptText: null,
    name: filename,
  };
  document.getElementById('aiShortsTargetName').innerText = filename;
  loadAiClipsConfig();
  resetAiShortsUI();
  const modal = document.getElementById('aiShortsModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function openAiShortsModalFromTranscript() {
  const textOutputEl = document.getElementById('transcriptOutput');
  const text = textOutputEl ? textOutputEl.value.trim() : '';
  if (!text) {
    showToast('Chưa có nội dung kịch bản để phân tích. Hãy bóc băng phụ đề trước', 'warning');
    return;
  }

  const inputUrlEl = document.getElementById('ytbUrlsInput');
  const inputUrl = inputUrlEl ? inputUrlEl.value.trim().split('\n')[0].trim() : '';
  activeAiShortsTarget = {
    type: 'transcript',
    sessionId: null,
    videoUrl: inputUrl || null,
    transcriptText: text,
    name: 'Kịch bản phụ đề (' + text.split(/\s+/).length + ' từ)',
  };

  document.getElementById('aiShortsTargetName').innerText = activeAiShortsTarget.name;
  loadAiClipsConfig();
  resetAiShortsUI();
  const modal = document.getElementById('aiShortsModal');
  modal.classList.remove('hidden');
  refreshIcons(modal);
}

export function closeAiShortsModal() {
  const modal = document.getElementById('aiShortsModal');
  if (modal) modal.classList.add('hidden');
}

export function resetAiShortsUI() {
  document.getElementById('aiShortsLoadingState').classList.add('hidden');
  document.getElementById('aiShortsResultsArea').classList.add('hidden');
  document.getElementById('aiShortsCardsList').innerHTML = '';
  const zipBanner = document.getElementById('aiShortsBatchZipBanner');
  if (zipBanner) zipBanner.classList.add('hidden');

  const localBanner = document.getElementById('aiShortsLocalPromptBanner');
  if (localBanner) {
    localBanner.classList.toggle('hidden', !(activeAiShortsTarget.type === 'local_file' && !activeAiShortsTarget.transcriptText));
  }

  const btn = document.getElementById('btnStartAiShortsScan');
  if (btn) {
    btn.disabled = false;
    btn.classList.remove('opacity-50');
  }
}

export async function loadAiClipsConfig() {
  try {
    const data = await apiFetch('/api/ai-clips/config');
    const badge = document.getElementById('aiShortsApiKeyBadge');
    const input = document.getElementById('geminiApiKeyInput');
    if (data.has_key) {
      badge.className = 'ui-badge !py-0 !px-1.5 !text-[10px] ui-badge-success';
      badge.innerText = 'Gemini AI Sẵn sàng';
      if (data.masked_key) input.placeholder = `Key: ${data.masked_key}`;
    } else {
      badge.className = 'ui-badge !py-0 !px-1.5 !text-[10px] ui-badge-warning';
      badge.innerText = 'Chưa có Key (Dùng Heuristic)';
      input.placeholder = 'Dán Gemini API Key (aistudio.google.com)';
    }
  } catch (err) {
    console.error('AI config error:', err);
  }
}

export async function saveGeminiApiKeyFromUI() {
  const key = document.getElementById('geminiApiKeyInput').value.trim();
  if (!key) {
    showToast('Vui lòng nhập Gemini API Key', 'warning');
    return;
  }
  try {
    const formData = new FormData();
    formData.append('api_key', key);
    formData.append('model', 'gemini-1.5-flash');
    const data = await apiFetch('/api/ai-clips/config', { method: 'POST', body: formData });
    if (data.success) {
      showToast('Đã lưu Gemini API Key thành công!', 'success');
      loadAiClipsConfig();
      document.getElementById('geminiApiKeyInput').value = '';
    }
  } catch (err) {
    showToast('Lỗi lưu API Key: ' + err.message, 'error');
  }
}

export function setAiShortsDurationMode(mode) {
  selectedAiShortsDurationMode = mode;
  ['auto', 'short', 'standard', 'long', 'custom'].forEach((m) => {
    const el = document.getElementById(`aiDurBtn-${m}`);
    if (el) el.classList.toggle('active', m === mode);
  });

  const customBox = document.getElementById('aiDurCustomBox');
  if (customBox) {
    if (mode === 'custom') {
      customBox.classList.remove('hidden');
      customBox.classList.add('flex');
    } else {
      customBox.classList.add('hidden');
      customBox.classList.remove('flex');
    }
  }
}

function parseTimeToSeconds(tStr) {
  if (!tStr) return NaN;
  const parts = tStr.trim().split(':').map(Number);
  if (parts.some(isNaN)) return NaN;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 1) return parts[0];
  return NaN;
}

export function recalculateAiClipDuration(idx) {
  const startInput = document.getElementById(`aiClipStart_${idx}`);
  const endInput = document.getElementById(`aiClipEnd_${idx}`);
  const durLabel = document.getElementById(`aiClipDurLabel_${idx}`);
  if (!startInput || !endInput || !durLabel) return;

  const s = parseTimeToSeconds(startInput.value);
  const e = parseTimeToSeconds(endInput.value);

  if (!isNaN(s) && !isNaN(e) && e > s) {
    const diff = Math.round(e - s);
    const m = Math.floor(diff / 60);
    const rem = diff % 60;
    const readable = m > 0 ? `${m}p${rem > 0 ? rem + 's' : ''}` : `${diff}s`;
    durLabel.innerText = `(${diff}s ~ ${readable})`;
    durLabel.className = 'text-[10px] text-amber-300 font-mono';
    if (currentAiClipsData && currentAiClipsData[idx]) {
      currentAiClipsData[idx].start_time = startInput.value.trim();
      currentAiClipsData[idx].end_time = endInput.value.trim();
      currentAiClipsData[idx].duration_sec = diff;
    }
  } else {
    durLabel.innerText = '(Mốc chưa hợp lệ)';
    durLabel.className = 'text-[10px] text-rose-400 font-mono';
  }
}

export async function startAiShortsAnalysis() {
  if (activeAiShortsTarget.type === 'local_file' && !activeAiShortsTarget.transcriptText) {
    showToast('Video từ máy chưa có kịch bản. Vui lòng bấm "Bóc băng bằng Whisper AI" để tạo kịch bản trước!', 'warning');
    return;
  }
  if (!activeAiShortsTarget.transcriptText && !activeAiShortsTarget.sessionId && !activeAiShortsTarget.videoUrl && !activeAiShortsTarget.assetRef) {
    showToast('Vui lòng chọn video hoặc bóc băng phụ đề trước khi quét', 'warning');
    return;
  }

  const btn = document.getElementById('btnStartAiShortsScan');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.classList.add('opacity-50');
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang gửi tác vụ...</span>`;
  refreshIcons(btn);

  const formData = new FormData();
  formData.append('duration_mode', selectedAiShortsDurationMode);
  if (selectedAiShortsDurationMode === 'custom') {
    const minVal = parseInt(document.getElementById('aiDurCustomMin')?.value, 10) || 30;
    const maxVal = parseInt(document.getElementById('aiDurCustomMax')?.value, 10) || 180;
    formData.append('custom_min_sec', minVal);
    formData.append('custom_max_sec', maxVal);
  }
  if (activeAiShortsTarget.transcriptText) formData.append('transcript_text', activeAiShortsTarget.transcriptText);
  if (activeAiShortsTarget.assetRef) formData.append('asset_ref', JSON.stringify(activeAiShortsTarget.assetRef));
  else if (activeAiShortsTarget.sessionId) formData.append('download_session_id', activeAiShortsTarget.sessionId);
  if (activeAiShortsTarget.videoUrl) formData.append('video_url', activeAiShortsTarget.videoUrl);

  try {
    const data = await apiFetch('/api/ai-clips/analyze', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });
    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'ai_clips_analyze');
      showToast('Đã đưa tác vụ phân tích AI Viral Clips vào hàng đợi nền!', 'info');
    } else {
      currentAiClipsData = data.clips || [];
      renderAiClipsResults(currentAiClipsData);
    }
  } catch (err) {
    console.error(err);
    showToast('Lỗi phân tích: ' + err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.classList.remove('opacity-50');
    btn.innerHTML = origHtml;
    refreshIcons(btn);
  }
}

export function renderAiClipsResults(clips) {
  const resultsArea = document.getElementById('aiShortsResultsArea');
  const countEl = document.getElementById('aiShortsFoundCount');
  const listEl = document.getElementById('aiShortsCardsList');

  resultsArea.classList.remove('hidden');
  countEl.innerText = `${clips.length} clip`;

  if (clips.length === 0) {
    listEl.innerHTML = '<p class="text-xs text-[var(--text-muted)]  p-3 text-center">Không tìm thấy phân đoạn phù hợp.</p>';
    return;
  }

  listEl.innerHTML = clips
    .map((c, idx) => {
      const score = c.viral_score || 90;
      const scoreBadge =
        score >= 90
          ? `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">Điểm Viral: ${score}/100</span>`
          : `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">Điểm Viral: ${score}/100</span>`;

      return `
        <div class="p-3.5 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] border border-[var(--border)] space-y-2.5">
          <div class="flex items-start justify-between gap-2.5">
            <div class="flex items-start gap-2.5">
              <input type="checkbox" id="aiClipCb_${idx}" class="ai-clip-checkbox rounded border-[var(--border)] bg-black/40 text-[var(--accent)] focus:ring-0 mt-0.5" checked onchange="updateSelectedAiClipsCount()">
              <div class="space-y-0.5">
                <div class="flex items-center gap-2">
                  <span class="font-mono text-xs font-bold text-[var(--accent)]">#${idx + 1}</span>
                  <h4 class="text-xs font-semibold text-[var(--text-primary)] leading-snug">${c.title || 'Clip Viral'}</h4>
                </div>
                <p class="text-[11px] text-[var(--text-muted)] ">"${c.hook || c.summary || ''}"</p>
              </div>
            </div>
            <div class="shrink-0 flex items-center gap-1.5">
              ${scoreBadge}
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border)] text-xs">
            <div class="flex items-center gap-1.5">
              <span class="text-[11px] text-[var(--text-muted)]">Mốc:</span>
              <input type="text" id="aiClipStart_${idx}" value="${c.start_time || '00:00'}" oninput="recalculateAiClipDuration(${idx})" class="ui-input !text-xs !py-1 !px-2 w-16 text-center font-mono">
              <span class="text-[var(--text-muted)]">→</span>
              <input type="text" id="aiClipEnd_${idx}" value="${c.end_time || '00:45'}" oninput="recalculateAiClipDuration(${idx})" class="ui-input !text-xs !py-1 !px-2 w-16 text-center font-mono">
              <span class="text-[10px] text-amber-300 font-mono" id="aiClipDurLabel_${idx}">(${c.duration_sec || 45}s)</span>
            </div>

            <div class="flex items-center gap-1.5">
              <label class="text-[11px] text-[var(--text-muted)]">Định dạng:</label>
              <select id="aiClipLayout_${idx}" class="ui-input !text-xs !py-1 !px-2 font-mono">
                <option value="autocrop" selected>AutoCrop 9:16 (Modal GPU)</option>
                <option value="raw">Gốc 16:9</option>
              </select>
            </div>
          </div>

          <div id="aiClipActionRow_${idx}" class="flex items-center justify-end gap-2 pt-1 border-t border-[var(--border)]">
            <button onclick="executeAiSingleClip(${idx})" id="btnClipGen_${idx}" class="btn-primary !py-1.5 !px-3.5 !text-xs bg-[#5e6ad2] hover:bg-[#6875e2] text-white flex items-center gap-1.5">
              <i data-lucide="scissors" stroke-width="1.75" class="w-3.5 h-3.5"></i>
              <span>Cắt clip này</span>
            </button>
          </div>
        </div>`;
    })
    .join('');

  updateSelectedAiClipsCount();
  refreshIcons(listEl);
}

export function toggleSelectAllAiClips(checked) {
  document.querySelectorAll('.ai-clip-checkbox').forEach((cb) => {
    cb.checked = checked;
  });
  updateSelectedAiClipsCount();
}

export function updateSelectedAiClipsCount() {
  const all = document.querySelectorAll('.ai-clip-checkbox');
  const checked = document.querySelectorAll('.ai-clip-checkbox:checked');
  const badge = document.getElementById('aiShortsSelectedCountBadge');
  if (badge) badge.innerText = `(${checked.length} / ${all.length} clip)`;
  const selectAllCb = document.getElementById('aiShortsSelectAllCb');
  if (selectAllCb) selectAllCb.checked = all.length > 0 && checked.length === all.length;
}

function applyBatchGenerateResult(data) {
  if (!data) return;
  const zipBanner = document.getElementById('aiShortsBatchZipBanner');
  const zipBtn = document.getElementById('btnDownloadBatchZip');
  const successMsg = document.getElementById('aiShortsBatchSuccessMsg');
  const zipInfo = document.getElementById('aiShortsBatchZipInfo');

  window.lastBatchSessionId = data.session_id;
  if (zipBanner) zipBanner.classList.remove('hidden');
  if (zipBtn) {
    zipBtn.href = data.zip_url;
    zipBtn.download = data.zip_filename;
  }
  if (successMsg) successMsg.innerText = `Đã xuất xong ${data.total_clips} clip thành công!`;
  if (zipInfo) zipInfo.innerText = `File ZIP: ${data.zip_filename} (${data.file_size_mb} MB) trong ${data.elapsed_seconds}s`;

  loadDownloadHistory();
  if (data.session_id) previewHistoryDownload(data.session_id);
}

export async function executeBatchAiClips(layoutMode = 'autocrop') {
  const checkedCbs = Array.from(document.querySelectorAll('.ai-clip-checkbox:checked'));
  if (checkedCbs.length === 0) {
    showToast('Vui lòng chọn ít nhất 1 clip để xuất hàng loạt', 'warning');
    return;
  }

  const selectedIndices = checkedCbs.map((cb) => parseInt(cb.id.replace('aiClipCb_', ''), 10));
  const clipsToProcess = selectedIndices.map((idx) => {
    const c = currentAiClipsData[idx];
    const startInput = document.getElementById(`aiClipStart_${idx}`);
    const endInput = document.getElementById(`aiClipEnd_${idx}`);
    return {
      title: c.title || `Clip #${idx + 1}`,
      start_time: startInput ? startInput.value.trim() : c.start_time || '00:00',
      end_time: endInput ? endInput.value.trim() : c.end_time || '00:45',
      ratio: '9:16',
      viral_score: c.viral_score || 90,
      hook: c.hook || '',
      summary: c.summary || '',
    };
  });

  const btnId = layoutMode === 'raw' ? 'btnBatchRaw' : 'btnBatchCrop';
  const btn = document.getElementById(btnId);
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.classList.add('opacity-50');
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang gửi tác vụ...</span>`;
    refreshIcons(btn);
  }

  const formData = new FormData();
  formData.append('clips_json', JSON.stringify(clipsToProcess));
  formData.append('layout_mode', layoutMode);
  formData.append('autocrop', layoutMode === 'autocrop' ? 'true' : 'false');
  formData.append('ratio', '9:16');
  formData.append('quality', 'balanced');

  const currentDlData = getCurrentDlData();
  if (activeAiShortsTarget.assetRef) formData.append('asset_ref', JSON.stringify(activeAiShortsTarget.assetRef));
  else if (activeAiShortsTarget.sessionId) formData.append('download_session_id', activeAiShortsTarget.sessionId);
  else if (activeAiShortsTarget.videoUrl) formData.append('video_url', activeAiShortsTarget.videoUrl);
  else if (currentDlData && currentDlData.session_id) formData.append('download_session_id', currentDlData.session_id);

  try {
    const data = await apiFetch('/api/ai-clips/batch-generate', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });
    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'ai_clips_batch_generate');
      showToast(`Đã đưa tác vụ tạo ${clipsToProcess.length} clips vào hàng đợi nền!`, 'info');
    } else {
      applyBatchGenerateResult(data);
    }
  } catch (err) {
    console.error(err);
    showToast('Lỗi xuất hàng loạt: ' + err.message, 'error');
  } finally {
    if (btn && origHtml) {
      btn.disabled = false;
      btn.classList.remove('opacity-50');
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export async function executeAiSingleClip(clipIdx) {
  const clip = currentAiClipsData[clipIdx];
  if (!clip) return;

  const startInput = document.getElementById(`aiClipStart_${clipIdx}`);
  const endInput = document.getElementById(`aiClipEnd_${clipIdx}`);
  const layoutSelect = document.getElementById(`aiClipLayout_${clipIdx}`);

  const startTime = startInput ? startInput.value.trim() : clip.start_time || '00:00';
  const endTime = endInput ? endInput.value.trim() : clip.end_time || '00:45';
  const selectedLayout = layoutSelect ? layoutSelect.value : 'autocrop';

  const btn = document.getElementById(`btnClipGen_${clipIdx}`);
  const origHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.classList.add('opacity-50');
    btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang gửi...</span>`;
    refreshIcons(btn);
  }

  const formData = new FormData();
  formData.append('start_time', startTime);
  formData.append('end_time', endTime);
  formData.append('clip_title', clip.title || `Clip #${clipIdx + 1}`);
  formData.append('layout_mode', selectedLayout);
  formData.append('autocrop', selectedLayout === 'autocrop' ? 'true' : 'false');
  formData.append('ratio', '9:16');
  formData.append('quality', 'balanced');

  const currentDlData = getCurrentDlData();
  if (activeAiShortsTarget.assetRef) {
    formData.append('asset_ref', JSON.stringify(activeAiShortsTarget.assetRef));
  } else if (activeAiShortsTarget.sessionId) {
    formData.append('download_session_id', activeAiShortsTarget.sessionId);
  } else if (activeAiShortsTarget.videoUrl) {
    formData.append('video_url', activeAiShortsTarget.videoUrl);
  } else if (currentDlData && currentDlData.session_id) {
    formData.append('download_session_id', currentDlData.session_id);
  } else {
    showToast('Vui lòng chọn hoặc tải video trước khi xuất clip', 'warning');
    if (btn && origHtml) {
      btn.disabled = false;
      btn.classList.remove('opacity-50');
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
    return;
  }

  try {
    const data = await apiFetch('/api/ai-clips/generate', {
      method: 'POST',
      body: formData,
      asyncMode: true,
    });
    if (data.job_id) {
      trackSubmittedJob(data.job_id, 'ai_clips_generate');
      showToast('Đã đưa tác vụ tạo clip vào hàng đợi nền!', 'info');
    } else {
      loadDownloadHistory();
      previewHistoryDownload(data.session_id);
    }
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    if (btn && origHtml) {
      btn.disabled = false;
      btn.classList.remove('opacity-50');
      btn.innerHTML = origHtml;
      refreshIcons(btn);
    }
  }
}

export function initAiClipsModule() {
  if (initialized) return;
  initialized = true;

  bus.on('job:completed', (job) => {
    if (job.type === 'ai_clips_analyze' && job.result) {
      const modal = document.getElementById('aiShortsModal');
      if (modal && !modal.classList.contains('hidden')) {
        currentAiClipsData = job.result.clips || [];
        renderAiClipsResults(currentAiClipsData);
      }
    } else if (job.type === 'ai_clips_batch_generate' && job.result) {
      applyBatchGenerateResult(job.result);
    } else if (job.type === 'ai_clips_generate' && job.result) {
      loadDownloadHistory();
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type === 'ai_clips_analyze' && job.result) {
      currentAiClipsData = job.result.clips || [];
      loadAiClipsConfig();
      resetAiShortsUI();
      const modal = document.getElementById('aiShortsModal');
      modal.classList.remove('hidden');
      renderAiClipsResults(currentAiClipsData);
    } else if ((job.type === 'ai_clips_batch_generate' || job.type === 'ai_clips_generate') && job.result) {
      bus.emit('tab:switch', 'downloader');
      loadDownloadHistory();
      if (job.result.session_id) previewHistoryDownload(job.result.session_id);
    }
  });

  bus.on('asset:handoff', ({ targetTab, assetRef, label }) => {
    if (targetTab !== 'ai_clips' || !assetRef) return;
    activeAiShortsTarget = {
      type: 'asset_ref',
      assetRef,
      sessionId: assetRef.session_id || null,
      videoUrl: null,
      transcriptText: null,
      name: label || assetRef.filename || assetRef.session_id,
    };
    document.getElementById('aiShortsTargetName').innerText = `${activeAiShortsTarget.name} (${assetRef.source})`;
    loadAiClipsConfig();
    resetAiShortsUI();
    const modal = document.getElementById('aiShortsModal');
    modal.classList.remove('hidden');
    refreshIcons(modal);
  });
}

export function registerAiClipsGlobals() {
  Object.assign(window, {
    openAiShortsModalFromWhisper,
    openAiShortsModalForCurrent,
    openAiShortsModalForHistory,
    openAiShortsModalFromTranscript,
    closeAiShortsModal,
    resetAiShortsUI,
    loadAiClipsConfig,
    saveGeminiApiKeyFromUI,
    setAiShortsDurationMode,
    recalculateAiClipDuration,
    startAiShortsAnalysis,
    renderAiClipsResults,
    toggleSelectAllAiClips,
    updateSelectedAiClipsCount,
    executeBatchAiClips,
    executeAiSingleClip,
  });
}
