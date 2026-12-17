'use strict';

// ── Tab switching ─────────────────────────────────────────────────────────────

function switchTab(tab) {
  // If switching away from a running tab — stop it first
  if (state.activeRunningTab && state.activeRunningTab !== tab) {
    _stopLiveForTab(state.activeRunningTab).catch(() => {});
  }

  document.querySelectorAll('.nav-tab').forEach(b => b.classList.remove('active'));
  document.querySelectorAll('.tab-page').forEach(p => p.classList.add('hidden'));

  document.querySelector(`.nav-tab[data-tab="${tab}"]`).classList.add('active');
  document.getElementById(`tab-${tab}`).classList.remove('hidden');
  state.activeTab = tab;
  _syncSystemPoll();

  lucide.createIcons();
}


// ── Settings sub-tab switching (scoped to #tab-settings) ───────────────────────

function switchSettingsSubtab(name) {
  document.querySelectorAll('.settings-subtab').forEach(b => b.classList.remove('active'));
  document.querySelectorAll('.settings-subpage').forEach(p => p.classList.add('hidden'));

  document.querySelector(`.settings-subtab[data-subtab="${name}"]`).classList.add('active');
  document.getElementById(`settings-sub-${name}`).classList.remove('hidden');
  _syncSystemPoll();
  if (name === 'pipeline') loadPipelineSettings();

  lucide.createIcons();
}
