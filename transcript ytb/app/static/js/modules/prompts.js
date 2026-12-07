import { apiFetch } from '../core/api.js';
import { bus, refreshIcons, showToast } from '../core/bus.js';

let currentPromptImgUrl = '';
let currentPromptAssetRef = null;
let selectedPromptStyle = 'commercial';
let initialized = false;

function assetRefToUrl(ref) {
  if (!ref || !ref.source || !ref.session_id) return '';
  const map = {
    scenes: '/scenes',
    captures: '/captures',
    watermark_clean: '/watermark-clean',
    downloads: '/downloads',
  };
  const prefix = map[ref.source];
  if (!prefix || !ref.filename) return '';
  return `${prefix}/${ref.session_id}/${ref.filename}`;
}

export function setPromptStyle(style) {
  selectedPromptStyle = style;
  ['commercial', 'ugc', 'cinematic', 'macro'].forEach((s) => {
    const btn = document.getElementById(`promptStyleBtn-${s}`);
    if (btn) {
      btn.classList.toggle('active', s === style);
    }
  });
}

export function openPromptModal(imgUrl, assetRef = null) {
  currentPromptAssetRef = assetRef;
  currentPromptImgUrl = imgUrl || assetRefToUrl(assetRef);
  document.getElementById('promptModalImg').src = currentPromptImgUrl;
  document.getElementById('promptOutputArea').classList.add('hidden');
  document.getElementById('promptCustomSubject').value = '';
  const modal = document.getElementById('promptModal');
  modal.classList.remove('hidden');
  setPromptStyle('commercial');
  refreshIcons(modal);
}

export function closePromptModal() {
  const modal = document.getElementById('promptModal');
  if (modal) modal.classList.add('hidden');
}

export async function executeGeneratePrompt() {
  if (!currentPromptImgUrl && !currentPromptAssetRef) return;

  const btn = document.getElementById('btnGeneratePrompt');
  btn.disabled = true;
  btn.innerHTML = `<i data-lucide="loader-2" stroke-width="1.75" class="w-4 h-4 animate-spin"></i><span>Đang phân tích hình ảnh...</span>`;
  refreshIcons(btn);

  const subject = document.getElementById('promptCustomSubject').value.trim();
  const formData = new FormData();
  if (currentPromptAssetRef) {
    formData.append('asset_ref', JSON.stringify(currentPromptAssetRef));
  } else {
    formData.append('image_url', currentPromptImgUrl);
  }
  formData.append('style_preset', selectedPromptStyle);
  if (subject) formData.append('custom_subject', subject);

  try {
    const data = await apiFetch('/api/prompts/generate', {
      method: 'POST',
      body: formData,
    });

    document.getElementById('promptPositiveText').value = data.positive_prompt;
    document.getElementById('promptNegativeText').value = data.negative_prompt;
    document.getElementById('promptMotionText').value = data.camera_motion_prompt;

    const tagsContainer = document.getElementById('promptMetricsTags');
    const vm = data.visual_metrics || {};
    tagsContainer.innerHTML = `
      <span class="ui-badge ui-badge-accent !py-0.5 !text-[11px]">${data.engine_used}</span>
      ${vm.orientation ? `<span class="ui-badge ui-badge-success !py-0.5 !text-[11px]">${vm.orientation}</span>` : ''}
      ${vm.lighting_style ? `<span class="ui-badge !bg-[var(--bg-elevated)] !border !border-[var(--border)] !py-0.5 !text-[11px]">${vm.lighting_style.split(',')[0]}</span>` : ''}
    `;

    const outArea = document.getElementById('promptOutputArea');
    outArea.classList.remove('hidden');
    showToast('Đã tạo Prompt thành công', 'success');
    refreshIcons(outArea);
  } catch (err) {
    console.error(err);
    showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="sparkles" stroke-width="1.75" class="w-4 h-4"></i><span>Phân tích cảnh & Tạo Prompt</span>`;
    refreshIcons(btn);
  }
}

export function copyPositivePrompt() {
  const text = document.getElementById('promptPositiveText').value;
  if (!text) return;
  navigator.clipboard.writeText(text);
  showToast('Đã sao chép Positive Prompt cho ComfyUI', 'success');
}

export function copyNegativePrompt() {
  const text = document.getElementById('promptNegativeText').value;
  if (!text) return;
  navigator.clipboard.writeText(text);
  showToast('Đã sao chép Negative Prompt', 'success');
}

export function copyMotionPrompt() {
  const text = document.getElementById('promptMotionText').value;
  if (!text) return;
  navigator.clipboard.writeText(text);
  showToast('Đã sao chép Camera Motion Prompt', 'success');
}

export function initPromptsModule() {
  if (initialized) return;
  initialized = true;
  bus.on('asset:handoff', ({ targetTab, assetRef }) => {
    if (targetTab !== 'prompts' || !assetRef) return;
    openPromptModal(assetRefToUrl(assetRef), assetRef);
  });
}

export function registerPromptGlobals() {
  Object.assign(window, {
    openPromptModal,
    closePromptModal,
    setPromptStyle,
    executeGeneratePrompt,
    copyPositivePrompt,
    copyNegativePrompt,
    copyMotionPrompt,
  });
}
