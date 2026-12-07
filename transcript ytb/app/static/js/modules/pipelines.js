import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';
import { trackSubmittedJob } from '../core/jobs.js';
import { renderLinkedAssetChip } from '../ui/handoff.js';
import { renderSceneResults } from './scenes.js';
import { loadDownloadHistory, previewHistoryDownload } from './downloader.js';

let presets = [];
let selectedPresetId = null;
let linkedPipelineAssetRef = null;
let initialized = false;

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

async function loadPresetsAndSamples() {
  try {
    const [pData, sData] = await Promise.all([
      apiFetch('/api/pipelines/presets'),
      apiFetch('/api/scenes/samples'),
    ]);
    presets = pData.presets || [];
    if (!selectedPresetId && presets.length > 0) {
      selectedPresetId = presets[0].id;
    }
    renderPresets();
    renderOptions();

    const sel = document.getElementById('pipelineSampleSelect');
    if (sel && sData.samples) {
      const currentVal = sel.value;
      sel.innerHTML =
        `<option value="">-- Hoặc chọn video mẫu --</option>` +
        sData.samples
          .map((s) => `<option value="${escapeHtml(s.filename)}">${escapeHtml(s.name)} (${escapeHtml(s.duration)})</option>`)
          .join('');
      if (currentVal) sel.value = currentVal;
    }
  } catch (err) {
    console.error('[Pipelines] Failed to load presets:', err);
  }
}

function renderPresets() {
  const listEl = document.getElementById('pipelinePresetsList');
  if (!listEl) return;

  listEl.innerHTML = presets
    .map((p) => {
      const active = p.id === selectedPresetId;
      return `
        <button type="button" onclick="selectPipelinePreset('${escapeHtml(p.id)}')"
          class="option-card flex-col !items-start !gap-1.5 ${active ? 'active' : ''}">
          <div class="flex items-center justify-between w-full gap-2">
            <span class="text-xs font-semibold text-white text-left">${escapeHtml(p.name)}</span>
          </div>
          <p class="text-[11px] text-[var(--text-muted)] text-left leading-snug">${escapeHtml(p.description)}</p>
          <div class="flex flex-wrap gap-1 pt-1">
            ${(p.steps || []).map((s, idx) => `<span class="px-1.5 py-0.5 rounded bg-black/40 border border-white/10 text-[9px] font-mono text-[var(--text-secondary)]">${idx + 1}. ${escapeHtml(s)}</span>`).join('')}
          </div>
        </button>
      `;
    })
    .join('');
}

function renderOptions() {
  const box = document.getElementById('pipelineOptionsBox');
  if (!box) return;
  const preset = presets.find((p) => p.id === selectedPresetId);
  if (!preset || !preset.options) {
    box.innerHTML = '';
    return;
  }

  box.innerHTML = preset.options
    .map((opt) => {
      if (opt.type === 'boolean') {
        return `
          <label class="flex items-center gap-2 p-2.5 rounded-[var(--radius-sm)] bg-[var(--bg-base)] border border-[var(--border)] cursor-pointer">
            <input type="checkbox" id="pipeOpt_${escapeHtml(opt.key)}" ${opt.default ? 'checked' : ''} class="rounded border-[var(--border)] bg-black/40 text-[var(--accent)]">
            <span class="text-[var(--text-primary)]">${escapeHtml(opt.label)}</span>
          </label>
        `;
      }
      if (opt.type === 'select') {
        return `
          <div class="space-y-1">
            <label class="text-[11px] text-[var(--text-muted)] block">${escapeHtml(opt.label)}</label>
            <select id="pipeOpt_${escapeHtml(opt.key)}" class="ui-input !text-xs !py-1.5">
              ${(opt.choices || [])
                .map((c) => `<option value="${escapeHtml(c)}" ${c === opt.default ? 'selected' : ''}>${escapeHtml(c)}</option>`)
                .join('')}
            </select>
          </div>
        `;
      }
      return `
        <div class="space-y-1">
          <label class="text-[11px] text-[var(--text-muted)] block">${escapeHtml(opt.label)}</label>
          <input type="number" id="pipeOpt_${escapeHtml(opt.key)}" value="${opt.default ?? 1}" min="${opt.min ?? 1}" max="${opt.max ?? 10}" class="ui-input !text-xs !py-1.5 font-mono">
        </div>
      `;
    })
    .join('');
}

export function selectPipelinePreset(presetId) {
  selectedPresetId = presetId;
  renderPresets();
  renderOptions();
}

export function openPipelinesModal(assetRef = null, label = '') {
  if (assetRef) {
    linkedPipelineAssetRef = assetRef;
    renderLinkedAssetChip('pipelineLinkedAssetBox', assetRef, label, () => {
      linkedPipelineAssetRef = null;
      renderLinkedAssetChip('pipelineLinkedAssetBox', null);
    });
  }
  const modal = document.getElementById('pipelinesModal');
  modal.classList.remove('hidden');
  loadPresetsAndSamples();
  refreshIcons(modal);
}

export function closePipelinesModal() {
  const modal = document.getElementById('pipelinesModal');
  if (modal) modal.classList.add('hidden');
}

function collectOptions() {
  const preset = presets.find((p) => p.id === selectedPresetId);
  const out = {};
  if (!preset || !preset.options) return out;

  for (const opt of preset.options) {
    const el = document.getElementById(`pipeOpt_${opt.key}`);
    if (!el) continue;
    if (opt.type === 'boolean') out[opt.key] = !!el.checked;
    else if (opt.type === 'number') out[opt.key] = Number(el.value || opt.default || 1);
    else out[opt.key] = el.value;
  }
  return out;
}

export async function executeSelectedPipeline() {
  if (!selectedPresetId) return;

  const url = (document.getElementById('pipelineUrlInput')?.value || '').trim();
  const sample = (document.getElementById('pipelineSampleSelect')?.value || '').trim();
  const fileInput = document.getElementById('pipelineFileInput');
  const file = fileInput && fileInput.files ? fileInput.files[0] : null;

  if (!url && !sample && !file && !linkedPipelineAssetRef) {
    showToast('Vui lòng nhập URL, chọn video mẫu, tệp máy tính hoặc Linked Asset!', 'warning');
    return;
  }

  const btn = document.getElementById('btnRunPipeline');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-3.5 h-3.5 animate-spin"></i><span>Đang khởi chạy...</span>`;
  refreshIcons(btn);

  try {
    const formData = new FormData();
    formData.append('preset_id', selectedPresetId);
    formData.append('options_json', JSON.stringify(collectOptions()));
    if (file) formData.append('file', file);
    else if (linkedPipelineAssetRef) formData.append('asset_ref', JSON.stringify(linkedPipelineAssetRef));
    else if (sample) formData.append('sample_filename', sample);
    else if (url) formData.append('url', url);

    const data = await apiFetch('/api/pipelines/run', { method: 'POST', body: formData });
    trackSubmittedJob(data.job_id, `pipeline:${selectedPresetId}`);
    showToast('Đã khởi chạy Pipeline! Theo dõi tiến trình từng bước ở Job Drawer.', 'success');
    const summaryEl = document.getElementById('pipelineResultSummary');
    if (summaryEl) summaryEl.classList.add('hidden');
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = origHtml;
    refreshIcons(btn);
  }
}

export function renderPipelineSummary(job) {
  const modal = document.getElementById('pipelinesModal');
  const summaryEl = document.getElementById('pipelineResultSummary');
  if (!modal || !summaryEl || !job || !job.result) return;

  modal.classList.remove('hidden');
  summaryEl.classList.remove('hidden');

  const steps = job.result.steps || [];
  summaryEl.innerHTML = `
    <div class="flex items-center justify-between border-b border-[var(--border)] pb-2">
      <div class="flex items-center gap-2">
        <i data-lucide="check-circle-2" class="w-4 h-4 text-emerald-400"></i>
        <span class="text-xs font-semibold text-white">Kết quả Pipeline (${escapeHtml(job.result.preset_id)})</span>
      </div>
      <span class="text-[10px] font-mono text-[var(--text-muted)]">${steps.length} bước</span>
    </div>
    <div class="space-y-2">
      ${steps
        .map((st, idx) => {
          const badgeCls =
            st.status === 'completed'
              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
              : st.status === 'skipped'
              ? 'bg-zinc-500/15 text-zinc-300 border-zinc-500/30'
              : 'bg-rose-500/15 text-rose-300 border-rose-500/30';

          let extraHtml = '';
          if (st.file_url) {
            extraHtml += `<a href="${escapeHtml(st.file_url)}" download class="btn-secondary !py-1 !px-2 !text-[11px]">Tải MP4</a>`;
          }
          if (st.zip_url) {
            extraHtml += `<a href="${escapeHtml(st.zip_url)}" download class="btn-secondary !py-1 !px-2 !text-[11px]">Tải ZIP</a>`;
          }
          if (st.scenes && st.scenes.length) {
            extraHtml += `<button type="button" data-open-scenes="${idx}" class="btn-primary !py-1 !px-2 !text-[11px]">Mở trong Tách Scene (${st.scenes.length})</button>`;
          }
          if (st.prompts && st.prompts.length) {
            extraHtml += `<span class="text-[11px] text-indigo-300 font-mono">${st.prompts.length} prompts đã tạo</span>`;
          }
          if (st.clips && st.clips.length) {
            extraHtml += `<span class="text-[11px] text-amber-300 font-mono">${st.clips.length} clips viral</span>`;
          }
          if (st.asset_ref && st.asset_ref.source === 'downloads' && st.asset_ref.session_id) {
            extraHtml += `<button type="button" data-open-dl="${escapeHtml(st.asset_ref.session_id)}" class="btn-secondary !py-1 !px-2 !text-[11px]">Mở trong Tải &amp; Cắt</button>`;
          }

          return `
            <div class="p-2.5 rounded-[var(--radius-sm)] bg-[var(--bg-elevated)] border border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span class="px-1.5 py-0.5 rounded text-[10px] font-medium border ${badgeCls}">${escapeHtml(st.status)}</span>
                <span class="text-xs font-medium text-[var(--text-primary)]">${escapeHtml(st.step)}</span>
              </div>
              <div class="flex items-center gap-1.5">${extraHtml}</div>
            </div>
          `;
        })
        .join('')}
    </div>
  `;

  summaryEl.querySelectorAll('button[data-open-scenes]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const idx = Number(btn.getAttribute('data-open-scenes'));
      const st = steps[idx];
      if (st) {
        closePipelinesModal();
        bus.emit('tab:switch', 'scenes');
        renderSceneResults(st);
      }
    });
  });

  summaryEl.querySelectorAll('button[data-open-dl]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const sid = btn.getAttribute('data-open-dl');
      if (sid) {
        closePipelinesModal();
        bus.emit('tab:switch', 'downloader');
        loadDownloadHistory();
        previewHistoryDownload(sid);
      }
    });
  });

  refreshIcons(summaryEl);
}

export function initPipelinesModule() {
  if (initialized) return;
  initialized = true;

  bus.on('job:completed', (job) => {
    if (job.type && job.type.startsWith('pipeline:')) {
      renderPipelineSummary(job);
    }
  });

  bus.on('job:open_result', (job) => {
    if (job.type && job.type.startsWith('pipeline:')) {
      renderPipelineSummary(job);
    }
  });
}

export function registerPipelineGlobals() {
  Object.assign(window, {
    openPipelinesModal,
    closePipelinesModal,
    selectPipelinePreset,
    executeSelectedPipeline,
  });
}
