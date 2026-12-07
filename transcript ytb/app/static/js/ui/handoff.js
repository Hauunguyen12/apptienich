// Reusable "Send to..." cross-module handoff dropdown & Linked Asset chip
import { emitAssetHandoff, refreshIcons } from '../core/bus.js';

const TARGET_META = {
  whisper: { label: 'Whisper AI', icon: 'mic' },
  scenes: { label: 'Tách Scene', icon: 'scissors' },
  ai_clips: { label: 'AI Viral Clips', icon: 'sparkles' },
  autocrop: { label: 'AutoCrop 9:16', icon: 'smartphone' },
  watermark: { label: 'Xóa Watermark', icon: 'eraser' },
  prompts: { label: 'AI Prompts', icon: 'wand-2' },
};

function encodeAttr(val) {
  return encodeURIComponent(val).replace(/'/g, '%27');
}

function encodeRefAttr(assetRef) {
  return encodeAttr(JSON.stringify(assetRef));
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/**
 * Render a compact "Send to..." dropdown button for any output/history card.
 * @param {object} assetRef - { source, session_id, filename }
 * @param {string[]} targets - e.g. ['whisper', 'scenes', 'ai_clips', 'autocrop', 'watermark']
 * @param {string} label - human-readable label for the linked chip
 */
export function renderSendToMenu(assetRef, targets = [], label = '') {
  if (!assetRef || !targets.length) return '';
  const encodedRef = encodeRefAttr(assetRef);
  const encodedLabel = encodeAttr(label || assetRef.filename || assetRef.session_id || 'Asset');

  const itemsHtml = targets
    .map((t) => {
      const meta = TARGET_META[t] || { label: t, icon: 'arrow-right' };
      return `
        <button type="button"
          onclick="event.stopPropagation(); window._triggerSendTo('${t}', '${encodedRef}', '${encodedLabel}', this)"
          class="w-full px-2.5 py-1.5 text-left text-[11px] text-[var(--text-primary)] hover:bg-[var(--accent-soft)] hover:text-white rounded-[var(--radius-sm)] flex items-center gap-2 transition">
          <i data-lucide="${meta.icon}" stroke-width="1.75" class="w-3.5 h-3.5 text-[var(--accent)] shrink-0"></i>
          <span class="truncate">${escapeHtml(meta.label)}</span>
        </button>
      `;
    })
    .join('');

  return `
    <div class="relative inline-block send-to-wrap" onclick="event.stopPropagation()">
      <button type="button"
        onclick="window._toggleSendToMenu(this, event)"
        title="Gửi sang công cụ khác (không cần tải/upload lại)"
        class="btn-secondary !p-1.5 !rounded-[var(--radius-sm)] text-[var(--accent)] hover:!border-[var(--accent)] flex items-center gap-1">
        <i data-lucide="send" stroke-width="1.75" class="w-3.5 h-3.5"></i>
      </button>
      <div class="send-to-dropdown hidden absolute right-0 bottom-full mb-1.5 w-44 p-1.5 rounded-[var(--radius-md)] bg-[var(--bg-surface)] border border-[var(--border-strong)] shadow-2xl z-40 space-y-0.5">
        <div class="px-2 py-1 text-[9px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">Gửi sang...</div>
        ${itemsHtml}
      </div>
    </div>
  `;
}

/**
 * Render or clear a "Linked Asset" chip inside a target container.
 */
export function renderLinkedAssetChip(containerId, assetRef, label, onClear) {
  const container = document.getElementById(containerId);
  if (!container) return;
  if (!assetRef) {
    container.innerHTML = '';
    container.classList.add('hidden');
    return;
  }

  const display = label || assetRef.filename || assetRef.session_id;
  container.classList.remove('hidden');
  container.innerHTML = `
    <div class="flex items-center justify-between gap-2 px-3 py-2 rounded-[var(--radius-sm)] bg-[var(--accent-soft)] border border-[var(--accent)]/40 text-xs">
      <div class="flex items-center gap-2 min-w-0">
        <i data-lucide="link-2" stroke-width="1.75" class="w-3.5 h-3.5 text-[var(--accent)] shrink-0"></i>
        <span class="px-1.5 py-0.5 rounded bg-black/40 text-[10px] font-mono text-indigo-300 border border-white/10 shrink-0">${escapeHtml(assetRef.source)}</span>
        <span class="text-[var(--text-primary)] font-medium truncate" title="${escapeHtml(display)}">${escapeHtml(display)}</span>
      </div>
      <button type="button" class="linked-asset-clear text-[var(--text-muted)] hover:text-white p-0.5 transition shrink-0" title="Bỏ liên kết asset">
        <i data-lucide="x" stroke-width="1.75" class="w-3.5 h-3.5"></i>
      </button>
    </div>
  `;
  container.querySelector('.linked-asset-clear').addEventListener('click', (e) => {
    e.stopPropagation();
    if (onClear) onClear();
  });
  refreshIcons(container);
}

export function registerHandoffGlobals() {
  window._toggleSendToMenu = (btn, evt) => {
    if (evt) evt.stopPropagation();
    const wrap = btn.closest('.send-to-wrap');
    const menu = wrap ? wrap.querySelector('.send-to-dropdown') : null;
    if (!menu) return;
    const wasHidden = menu.classList.contains('hidden');
    document.querySelectorAll('.send-to-dropdown').forEach((m) => m.classList.add('hidden'));
    if (wasHidden) {
      menu.classList.remove('hidden');
      refreshIcons(menu);
    }
  };

  window._triggerSendTo = (targetTab, encodedRef, encodedLabel, btn) => {
    const menu = btn ? btn.closest('.send-to-dropdown') : null;
    if (menu) menu.classList.add('hidden');
    try {
      const assetRef = JSON.parse(decodeURIComponent(encodedRef));
      const label = decodeURIComponent(encodedLabel);
      emitAssetHandoff({ targetTab, assetRef, label, autoFocus: true });
    } catch (err) {
      console.error('[Handoff] Invalid assetRef:', err);
    }
  };

  document.addEventListener('click', () => {
    document.querySelectorAll('.send-to-dropdown').forEach((m) => m.classList.add('hidden'));
  });
}
