import { bus, refreshIcons, showToast } from '../core/bus.js';
import { cancelJob, getActiveJobsCount, getJobById, getJobsList } from '../core/jobs.js';

const JOB_TYPE_LABELS = {
  scenes_extract: 'Tách Scene',
  whisper_transcribe: 'Whisper AI',
  downloader_download: 'Tải Video',
  downloader_transcribe: 'Whisper Clip',
  ai_clips_analyze: 'AI Phân Tích',
  ai_clips_generate: 'AI Tạo Clip',
  ai_clips_batch_generate: 'AI Batch Clips',
  autocrop_process: 'AutoCrop 9:16',
  watermark_clean: 'Xóa Watermark',
  'pipeline:social_to_shorts': 'Pipeline: Shorts',
  'pipeline:social_to_vertical': 'Pipeline: Vertical 9:16',
  'pipeline:video_to_prompts': 'Pipeline: Prompts',
};

const STATUS_BADGES = {
  queued: { text: 'Đang chờ', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  running: { text: 'Đang chạy', cls: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30' },
  completed: { text: 'Hoàn tất', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  failed: { text: 'Lỗi', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
  cancelled: { text: 'Đã hủy', cls: 'bg-zinc-500/15 text-zinc-400 border-zinc-500/30' },
};

let isOpen = false;
let elapsedTimer = null;

function formatElapsed(createdIso, updatedIso, status) {
  if (!createdIso) return '';
  const start = Date.parse(createdIso);
  if (Number.isNaN(start)) return '';
  const isTerminal = status === 'completed' || status === 'failed' || status === 'cancelled';
  const end = isTerminal && updatedIso ? Date.parse(updatedIso) : Date.now();
  const secs = Math.max(0, Math.round((end - start) / 1000));
  if (secs < 60) return `${secs}s`;
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return `${m}m ${s}s`;
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function ensureDrawerDom() {
  if (document.getElementById('jobFloatingPill')) return;

  const pill = document.createElement('button');
  pill.id = 'jobFloatingPill';
  pill.type = 'button';
  pill.className = 'job-floating-pill';
  pill.innerHTML = `
    <span id="jobPillSpinner" class="hidden w-3.5 h-3.5 rounded-full border-2 border-indigo-400 border-t-transparent animate-spin"></span>
    <i id="jobPillIcon" data-lucide="layers" class="w-4 h-4 text-indigo-400"></i>
    <span id="jobPillLabel" class="tabular-nums">Hàng đợi tác vụ</span>
  `;
  pill.addEventListener('click', () => toggleDrawer());

  const drawer = document.createElement('div');
  drawer.id = 'jobDrawer';
  drawer.className = 'job-drawer hidden';
  drawer.innerHTML = `
    <div class="px-4 py-3 border-b border-[var(--border)] flex items-center justify-between bg-[var(--bg-elevated)]/80">
      <div class="flex items-center gap-2">
        <i data-lucide="activity" class="w-4 h-4 text-indigo-400"></i>
        <span class="text-xs font-semibold text-white">Tiến trình nền (Realtime SSE)</span>
      </div>
      <button type="button" id="jobDrawerCloseBtn" class="text-[var(--text-muted)] hover:text-white transition p-1">
        <i data-lucide="x" class="w-4 h-4"></i>
      </button>
    </div>
    <div id="jobDrawerList" class="p-3 space-y-2.5 overflow-y-auto custom-scroll flex-1"></div>
  `;
  drawer.querySelector('#jobDrawerCloseBtn').addEventListener('click', () => toggleDrawer(false));

  document.body.appendChild(pill);
  document.body.appendChild(drawer);
  refreshIcons(pill);
  refreshIcons(drawer);
}

export function toggleDrawer(force) {
  ensureDrawerDom();
  const drawer = document.getElementById('jobDrawer');
  isOpen = typeof force === 'boolean' ? force : !isOpen;
  drawer.classList.toggle('hidden', !isOpen);
  if (isOpen) renderJobs();
}

export function pulseJobPill(openDrawer = false) {
  ensureDrawerDom();
  const pill = document.getElementById('jobFloatingPill');
  pill.classList.remove('pulse');
  void pill.offsetWidth;
  pill.classList.add('pulse');
  if (openDrawer) toggleDrawer(true);
}

function renderJobs() {
  ensureDrawerDom();
  const activeCount = getActiveJobsCount();
  const spinner = document.getElementById('jobPillSpinner');
  const icon = document.getElementById('jobPillIcon');
  const label = document.getElementById('jobPillLabel');

  if (activeCount > 0) {
    spinner.classList.remove('hidden');
    icon.classList.add('hidden');
    label.textContent = `${activeCount} running`;
  } else {
    spinner.classList.add('hidden');
    icon.classList.remove('hidden');
    const total = getJobsList().length;
    label.textContent = total > 0 ? `Tác vụ (${total})` : 'Hàng đợi tác vụ';
  }

  const listEl = document.getElementById('jobDrawerList');
  if (!listEl || !isOpen) return;

  const jobs = getJobsList().slice(0, 25);
  if (jobs.length === 0) {
    listEl.innerHTML = `
      <div class="text-center py-8 text-xs text-[var(--text-muted)]">
        Chưa có tác vụ nền nào.
      </div>
    `;
    return;
  }

  listEl.innerHTML = jobs
    .map((job) => {
      const typeLabel = JOB_TYPE_LABELS[job.type] || job.type || 'Task';
      const badge = STATUS_BADGES[job.status] || STATUS_BADGES.queued;
      const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
      const elapsed = formatElapsed(job.created_at, job.updated_at, job.status);
      const msg = job.error || job.message || job.stage || '';
      const isRunning = job.status === 'running' || job.status === 'queued';
      const isCompleted = job.status === 'completed';

      return `
        <div class="p-3 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] border border-[var(--border)] space-y-2" data-job-id="${escapeHtml(job.id)}">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-white/5 text-zinc-200 border border-white/10 truncate">${escapeHtml(typeLabel)}</span>
              <span class="px-2 py-0.5 rounded text-[10px] font-medium border ${badge.cls}">${badge.text}</span>
            </div>
            <span class="text-[10px] font-mono text-[var(--text-muted)] tabular-nums shrink-0">${elapsed}</span>
          </div>

          <div class="job-progress-track">
            <div class="job-progress-fill ${escapeHtml(job.status)}" style="width: ${pct}%"></div>
          </div>

          <div class="flex items-center justify-between gap-2">
            <p class="text-[11px] text-[var(--text-secondary)] truncate" title="${escapeHtml(msg)}">
              ${escapeHtml(msg || `${pct}%`)}
            </p>
            <div class="flex items-center gap-1.5 shrink-0">
              <span class="text-[10px] font-mono text-[var(--text-muted)] tabular-nums">${pct}%</span>
              ${
                isRunning
                  ? `<button type="button" data-action="cancel" data-id="${escapeHtml(job.id)}" class="px-2 py-0.5 rounded text-[10px] font-medium bg-rose-500/15 text-rose-300 hover:bg-rose-500/25 border border-rose-500/30 transition">Hủy</button>`
                  : ''
              }
              ${
                isCompleted
                  ? `<button type="button" data-action="open" data-id="${escapeHtml(job.id)}" class="px-2 py-0.5 rounded text-[10px] font-medium bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25 border border-emerald-500/30 transition">Mở kết quả</button>`
                  : ''
              }
            </div>
          </div>
        </div>
      `;
    })
    .join('');

  listEl.querySelectorAll('button[data-action="cancel"]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.getAttribute('data-id');
      btn.disabled = true;
      try {
        await cancelJob(id);
        showToast('Đã gửi yêu cầu hủy tác vụ.', 'info');
      } catch (err) {
        showToast('Không thể hủy tác vụ: ' + err.message, 'error');
      }
    });
  });

  listEl.querySelectorAll('button[data-action="open"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-id');
      const job = getJobById(id);
      if (job) {
        bus.emit('job:open_result', job);
        toggleDrawer(false);
      }
    });
  });
}

export function initJobDrawer() {
  ensureDrawerDom();
  renderJobs();

  bus.on('jobs:list', () => renderJobs());
  bus.on('job:update', () => renderJobs());
  bus.on('job:submitted', () => pulseJobPill(true));

  bus.on('job:completed', (job) => {
    const label = JOB_TYPE_LABELS[job.type] || job.type;
    showToast(`Hoàn tất tác vụ: ${label}`, 'success');
  });

  bus.on('job:failed', (job) => {
    if (job.error === 'Interrupted by server restart') return;
    const label = JOB_TYPE_LABELS[job.type] || job.type;
    showToast(`Tác vụ lỗi (${label}): ${job.error || 'Lỗi không xác định'}`, 'error');
  });

  if (!elapsedTimer) {
    elapsedTimer = setInterval(() => {
      if (isOpen && getActiveJobsCount() > 0) {
        renderJobs();
      }
    }, 1000);
  }
}
