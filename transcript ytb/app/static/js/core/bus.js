// Lightweight EventBus + shared UI state & object URL lifecycle helpers

const listeners = new Map();

export const state = {
  activeTab: 'scenes',
  initializedTabs: new Set(),
};

export const bus = {
  on(event, fn) {
    if (!listeners.has(event)) listeners.set(event, new Set());
    listeners.get(event).add(fn);
    return () => bus.off(event, fn);
  },

  off(event, fn) {
    const set = listeners.get(event);
    if (set) set.delete(fn);
  },

  emit(event, payload) {
    const set = listeners.get(event);
    if (!set) return;
    for (const fn of [...set]) {
      try {
        fn(payload);
      } catch (err) {
        console.error(`[Bus] Error in listener for "${event}":`, err);
      }
    }
  },
};

export function emitAssetHandoff({ targetTab, assetRef, label = '', autoFocus = true }) {
  bus.emit('asset:handoff', { targetTab, assetRef, label, autoFocus });
}

export function showToast(msg, type = 'info') {
  const toast = document.getElementById('toast');
  const iconEl = document.getElementById('toastIcon');
  const msgEl = document.getElementById('toastMessage') || document.getElementById('toastMsg');
  if (!toast || !iconEl || !msgEl) return;

  msgEl.innerText = msg;
  if (type === 'success') {
    iconEl.className = 'w-7 h-7 rounded-[var(--radius-sm)] bg-[rgba(34,197,94,0.14)] text-[var(--success)] flex items-center justify-center shrink-0';
    iconEl.innerHTML = `<i data-lucide="check" stroke-width="1.75" class="w-4 h-4"></i>`;
  } else if (type === 'warning') {
    iconEl.className = 'w-7 h-7 rounded-[var(--radius-sm)] bg-[rgba(250,204,21,0.14)] text-[var(--warning)] flex items-center justify-center shrink-0';
    iconEl.innerHTML = `<i data-lucide="alert-triangle" stroke-width="1.75" class="w-4 h-4"></i>`;
  } else if (type === 'error') {
    iconEl.className = 'w-7 h-7 rounded-[var(--radius-sm)] bg-[rgba(244,63,94,0.14)] text-[var(--danger)] flex items-center justify-center shrink-0';
    iconEl.innerHTML = `<i data-lucide="alert-circle" stroke-width="1.75" class="w-4 h-4"></i>`;
  } else {
    iconEl.className = 'w-7 h-7 rounded-[var(--radius-sm)] bg-[var(--accent-soft)] text-[var(--accent)] flex items-center justify-center shrink-0';
    iconEl.innerHTML = `<i data-lucide="info" stroke-width="1.75" class="w-4 h-4"></i>`;
  }
  if (window.lucide) window.lucide.createIcons({ root: toast });

  toast.classList.remove('translate-y-20', 'opacity-0', 'pointer-events-none');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => {
    toast.classList.add('translate-y-20', 'opacity-0');
  }, 3500);
}

export function refreshIcons(root = document) {
  if (window.lucide) {
    try {
      window.lucide.createIcons({ root });
    } catch (_) {
      window.lucide.createIcons();
    }
  }
}

// Tracked ObjectURL registry per slot so previews never leak memory
const activeObjectUrls = new Map();

export function createTrackedObjectUrl(slot, blobOrFile) {
  revokeTrackedObjectUrl(slot);
  const url = URL.createObjectURL(blobOrFile);
  activeObjectUrls.set(slot, url);
  return url;
}

export function revokeTrackedObjectUrl(slot) {
  const prev = activeObjectUrls.get(slot);
  if (prev) {
    try {
      URL.revokeObjectURL(prev);
    } catch (_) {}
    activeObjectUrls.delete(slot);
  }
}

// Batch renderer helper (40 items per batch + "Load more" or IntersectionObserver sentinel)
export function renderBatchedList({
  container,
  items,
  batchSize = 40,
  renderItem,
  onBatchAppended = null,
}) {
  if (!container) return;
  container.innerHTML = '';
  if (!items || items.length === 0) return;

  let offset = 0;
  let sentinel = null;
  let observer = null;

  const appendBatch = () => {
    if (sentinel && sentinel.parentNode) {
      sentinel.remove();
    }
    const slice = items.slice(offset, offset + batchSize);
    if (slice.length === 0) {
      if (observer) observer.disconnect();
      return;
    }

    const fragment = document.createDocumentFragment();
    const temp = document.createElement('div');
    temp.innerHTML = slice.map((item, i) => renderItem(item, offset + i)).join('');
    while (temp.firstElementChild) {
      fragment.appendChild(temp.firstElementChild);
    }
    container.appendChild(fragment);
    offset += slice.length;

    if (onBatchAppended) onBatchAppended(container);

    if (offset < items.length) {
      const remaining = items.length - offset;
      sentinel = document.createElement('div');
      sentinel.className = 'col-span-full flex items-center justify-center py-3';
      sentinel.innerHTML = `
        <button type="button" class="btn-secondary !text-xs !py-1.5 !px-4">
          Tải thêm (${remaining} mục còn lại)
        </button>
      `;
      sentinel.querySelector('button').addEventListener('click', appendBatch);
      container.appendChild(sentinel);

      if (observer) {
        observer.observe(sentinel);
      }
    } else if (observer) {
      observer.disconnect();
    }
  };

  if ('IntersectionObserver' in window) {
    observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          appendBatch();
        }
      },
      { rootMargin: '200px' }
    );
  }

  appendBatch();
}
