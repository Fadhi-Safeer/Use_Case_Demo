'use strict';

// ── Init ──────────────────────────────────────────────────────────────────────

function init() {
  // Stop any orphaned session from previous visit
  fetch('/stop_live', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  }).catch(() => {});

  // Load settings from backend → populate form + prompt previews
  fetchSettings().then(data => {
    loadSettingsIntoForm(data);
    loadPromptPreviews(data);
  }).catch(() => {
    loadSettingsIntoForm(DEFAULTS);
    loadPromptPreviews(DEFAULTS);
  });

  // Model selector
  loadModelSelector().then(() => {
    _refreshApplyButton();
    loadModelParamsIntoForm(_currentModelId);
  });

  // Camera selector
  loadCameraSelector().then(_refreshApplyButton);

  // Setup tab — selection-only dropdowns + Apply
  ['s-active-model', 's-active-camera'].forEach(id => {
    const sel = document.getElementById(id);
    if (sel) sel.addEventListener('change', _refreshApplyButton);
  });
  document.getElementById('setup-apply-btn').addEventListener('click', _onSetupApply);

  // Pipeline settings tab
  initPipelineTab();

  // Tab buttons
  document.querySelectorAll('.nav-tab').forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  // Settings sub-tab buttons (default: setup)
  document.querySelectorAll('.settings-subtab').forEach(btn => {
    btn.addEventListener('click', () => switchSettingsSubtab(btn.dataset.subtab));
  });

  // Start buttons
  ['gear', 'weapon', 'custom'].forEach(uc => {
    document.getElementById(`start-btn-${uc}`)
      .addEventListener('click', () => doStart(uc));
    document.getElementById(`stop-btn-${uc}`)
      .addEventListener('click', () => doStop(uc));
  });

  // Improve prompt button (custom tab only)
  document.getElementById('improve-prompt-btn').addEventListener('click', async () => {
    const textarea = document.getElementById('custom-prompt-input');
    const rawPrompt = textarea.value.trim();
    if (!rawPrompt) return;
    const btn = document.getElementById('improve-prompt-btn');
    btn.disabled = true;
    btn.innerText = 'Improving…';
    try {
      const improved = await improvePrompt(rawPrompt);
      textarea.value = improved;
    } catch (e) {
      alert(e.message);
    } finally {
      btn.disabled = false;
      btn.innerText = 'Improve';
    }
  });

  // Settings page
  document.getElementById('settings-save-btn').addEventListener('click', saveSettings);
  document.getElementById('settings-reset-btn').addEventListener('click', resetSettings);
  ['general', 'alerts'].forEach(n => {
    document.getElementById(`settings-save-btn-${n}`).addEventListener('click', saveSettings);
  });
  document.getElementById('settings-export-btn').addEventListener('click', () => exportSettings().catch(e => alert('Export failed: ' + e.message)));
  const importFile = document.getElementById('settings-import-file');
  document.getElementById('settings-import-btn').addEventListener('click', () => importFile.click());
  importFile.addEventListener('change', () => {
    if (importFile.files[0]) importSettings(importFile.files[0]);
    importFile.value = '';
  });

  // Alert toggle → show/hide trigger row
  ['gear', 'weapon', 'custom'].forEach(uc => {
    const toggle = document.getElementById(`alert-enabled-${uc}`);
    const row    = document.getElementById(`alert-trigger-row-${uc}`);
    if (toggle && row) {
      const sync = () => row.style.display = toggle.checked ? '' : 'none';
      sync();
      toggle.addEventListener('change', sync);
    }
  });

  // Stop on page unload
  window.addEventListener('beforeunload', () => {
    navigator.sendBeacon('/stop_live', '{}');
  });

  state.activeTab = 'home';
  pollLoop();
  lucide.createIcons();
}

document.addEventListener('DOMContentLoaded', init);
