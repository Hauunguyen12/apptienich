// Global SSE Job Queue client with exponential backoff auto-reconnect and initial hydration
import { apiFetch } from './api.js';
import { bus } from './bus.js';

const jobMap = new Map();
let eventSource = null;
let reconnectAttempt = 0;
let reconnectTimer = null;
let started = false;

export function getJobsList() {
  return [...jobMap.values()].sort((a, b) => {
    const ta = a.created_at || '';
    const tb = b.created_at || '';
    return tb.localeCompare(ta);
  });
}

export function getJobById(jobId) {
  return jobMap.get(jobId) || null;
}

export function getActiveJobsCount() {
  let count = 0;
  for (const j of jobMap.values()) {
    if (j.status === 'running' || j.status === 'queued') count += 1;
  }
  return count;
}

function upsertJob(job) {
  if (!job || !job.id) return;
  const prev = jobMap.get(job.id);
  jobMap.set(job.id, job);
  bus.emit('job:update', job);
  bus.emit('jobs:list', getJobsList());

  if ((!prev || prev.status !== 'completed') && job.status === 'completed') {
    bus.emit('job:completed', job);
  } else if ((!prev || prev.status !== 'failed') && job.status === 'failed') {
    bus.emit('job:failed', job);
  }
}

export async function hydrateJobs() {
  try {
    const data = await apiFetch('/api/jobs?limit=50');
    const items = data.jobs || [];
    jobMap.clear();
    for (const j of items) {
      jobMap.set(j.id, j);
    }
    bus.emit('jobs:list', getJobsList());
  } catch (err) {
    console.warn('[Jobs] Failed to hydrate initial jobs:', err);
  }
}

function connectSSE() {
  if (eventSource) {
    try {
      eventSource.close();
    } catch (_) {}
    eventSource = null;
  }

  eventSource = new EventSource('/api/jobs/stream');

  eventSource.addEventListener('open', () => {
    reconnectAttempt = 0;
  });

  eventSource.addEventListener('job_update', (evt) => {
    try {
      const job = JSON.parse(evt.data);
      upsertJob(job);
    } catch (err) {
      console.error('[Jobs] Invalid SSE payload:', err);
    }
  });

  eventSource.addEventListener('error', () => {
    try {
      eventSource.close();
    } catch (_) {}
    eventSource = null;
    const delayMs = Math.min(30000, 1000 * Math.pow(2, reconnectAttempt));
    reconnectAttempt += 1;
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectSSE, delayMs);
  });
}

export async function cancelJob(jobId) {
  const res = await apiFetch(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
  });
  if (res && res.job) {
    upsertJob(res.job);
  }
  return res;
}

export function trackSubmittedJob(jobId, type = 'job') {
  if (!jobId) return;
  if (!jobMap.has(jobId)) {
    upsertJob({
      id: jobId,
      type,
      status: 'queued',
      progress: 0,
      stage: 'queued',
      message: 'Đang chờ xử lý...',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
  }
  bus.emit('job:submitted', { id: jobId, type });
}

export function startJobClient() {
  if (started) return;
  started = true;
  hydrateJobs();
  connectSSE();
}
