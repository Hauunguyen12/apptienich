import { bus, refreshIcons, showToast, state } from './core/bus.js';
import { startJobClient } from './core/jobs.js';
import { registerHandoffGlobals } from './ui/handoff.js';
import { initJobDrawer } from './ui/job_drawer.js';

import { closeLightbox, initScenesModule, registerSceneGlobals } from './modules/scenes.js';
import { initTranscriptsModule, registerTranscriptGlobals } from './modules/transcripts.js';
import { initWhisperModule, registerWhisperGlobals } from './modules/whisper.js';
import { initDownloaderModule, loadDownloadHistory, registerDownloaderGlobals } from './modules/downloader.js';
import { initCaptureModule, loadCaptureHistory, registerCaptureGlobals } from './modules/capture.js';
import { closeAiShortsModal, initAiClipsModule, registerAiClipsGlobals } from './modules/ai_clips.js';
import { closeAutoCropModal, initAutocropModule, registerAutocropGlobals } from './modules/autocrop.js';
import { initWatermarkModule, registerWatermarkGlobals } from './modules/watermark.js';
import { closePromptModal, initPromptsModule, registerPromptGlobals } from './modules/prompts.js';
import { closeStorageModal, initStorageModule, registerStorageGlobals } from './modules/storage.js';
import { closePipelinesModal, initPipelinesModule, registerPipelineGlobals } from './modules/pipelines.js';

const TAB_IDS = ['scenes', 'downloader', 'transcript', 'whisper', 'capture', 'watermark'];

const TAB_INITS = {
  scenes: initScenesModule,
  downloader: initDownloaderModule,
  transcript: initTranscriptsModule,
  whisper: initWhisperModule,
  capture: initCaptureModule,
  watermark: initWatermarkModule,
};

export function switchTab(tabId) {
  if (!TAB_IDS.includes(tabId)) return;
  state.activeTab = tabId;

  TAB_IDS.forEach((t) => {
    const tabEl = document.getElementById(`tab-${t}`);
    const btnEl = document.getElementById(`tabBtn-${t}`);
    if (tabEl) tabEl.classList.toggle('hidden', t !== tabId);
    if (btnEl) btnEl.classList.toggle('active', t === tabId);
  });

  if (TAB_INITS[tabId] && !state.initializedTabs.has(tabId)) {
    state.initializedTabs.add(tabId);
    TAB_INITS[tabId]();
  }

  if (tabId === 'capture') {
    loadCaptureHistory();
  } else if (tabId === 'downloader') {
    loadDownloadHistory();
  }

  refreshIcons();
}

// Register inline HTML globals immediately
registerSceneGlobals();
registerTranscriptGlobals();
registerWhisperGlobals();
registerDownloaderGlobals();
registerCaptureGlobals();
registerAiClipsGlobals();
registerAutocropGlobals();
registerWatermarkGlobals();
registerPromptGlobals();
registerStorageGlobals();
registerPipelineGlobals();
registerHandoffGlobals();
window.switchTab = switchTab;
window.showToast = showToast;

document.addEventListener('DOMContentLoaded', () => {
  refreshIcons();

  // Core always-on modules & SSE job queue
  initStorageModule();
  initPromptsModule();
  initAutocropModule();
  initAiClipsModule();
  initScenesModule();
  state.initializedTabs.add('scenes');

  // Register background job listeners for all tabs
  initTranscriptsModule();
  initWhisperModule();
  initDownloaderModule();
  initCaptureModule();
  initWatermarkModule();
  initPipelinesModule();

  startJobClient();
  initJobDrawer();

  bus.on('tab:switch', (tabId) => switchTab(tabId));

  // Global keyboard navigation: 1-6 to switch tabs, Esc to close modals
  window.addEventListener('keydown', (e) => {
    const activeEl = document.activeElement;
    const tag = activeEl ? activeEl.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || (activeEl && activeEl.isContentEditable)) {
      return;
    }

    if (e.key === 'Escape') {
      closeStorageModal();
      closeLightbox();
      closePromptModal();
      closeAutoCropModal();
      closeAiShortsModal();
      closePipelinesModal();
      return;
    }

    const tabKeyMap = {
      '1': 'scenes',
      '2': 'downloader',
      '3': 'transcript',
      '4': 'whisper',
      '5': 'capture',
      '6': 'watermark',
    };

    if (tabKeyMap[e.key]) {
      e.preventDefault();
      switchTab(tabKeyMap[e.key]);
    }
  });
});
