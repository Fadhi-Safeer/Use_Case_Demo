'use strict';

// Cached alert defaults, refreshed by loadSettingsIntoForm() / saveSettings()
let _alertDefaults = {
  gear:   { enabled: DEFAULTS.alert_enabled_default_gear,   on: DEFAULTS.alert_on_default_gear },
  weapon: { enabled: DEFAULTS.alert_enabled_default_weapon, on: DEFAULTS.alert_on_default_weapon },
  custom: { enabled: DEFAULTS.alert_enabled_default_custom, on: DEFAULTS.alert_on_default_custom },
  soundMuted: DEFAULTS.alert_sound_muted,
};


// ── Settings page ─────────────────────────────────────────────────────────────

function loadSettingsIntoForm(data) {
  const set = (id, val) => { const el = document.getElementById(id); if (el) el.value = val; };
  set('s-interval',      data.frame_interval    || 3);
  set('s-gear-sys',      data.gear_system_prompt   || '');
  set('s-gear-user',     data.gear_user_prompt     || '');
  set('s-weapon-sys',    data.weapon_system_prompt || '');
  set('s-weapon-user',   data.weapon_user_prompt   || '');
  set('s-custom-sys',    data.custom_system_prompt || '');

  // Alert defaults
  const setChecked = (id, val) => { const el = document.getElementById(id); if (el) el.checked = !!val; };
  setChecked('alert-enabled-default-gear',   data.alert_enabled_default_gear   ?? DEFAULTS.alert_enabled_default_gear);
  setChecked('alert-enabled-default-weapon', data.alert_enabled_default_weapon ?? DEFAULTS.alert_enabled_default_weapon);
  setChecked('alert-enabled-default-custom', data.alert_enabled_default_custom ?? DEFAULTS.alert_enabled_default_custom);
  set('alert-on-default-gear',   data.alert_on_default_gear   || DEFAULTS.alert_on_default_gear);
  set('alert-on-default-weapon', data.alert_on_default_weapon || DEFAULTS.alert_on_default_weapon);
  set('alert-on-default-custom', data.alert_on_default_custom || DEFAULTS.alert_on_default_custom);
  setChecked('alert-sound-muted', data.alert_sound_muted ?? DEFAULTS.alert_sound_muted);
  set('s-alert-threshold', data.alert_consecutive_threshold ?? DEFAULTS.alert_consecutive_threshold);
  set('s-alert-gap',       data.alert_max_gap_seconds       ?? DEFAULTS.alert_max_gap_seconds);
  set('s-display-width',   data.display_max_width    ?? DEFAULTS.display_max_width);
  set('s-display-quality', data.display_jpeg_quality ?? DEFAULTS.display_jpeg_quality);
  set('s-display-fps',     data.display_fps_cap      ?? DEFAULTS.display_fps_cap);
  _updateAlertDefaultsFromSettings(data);
  _applyAlertDefaultsToSessionControls();

  loadCameraSelector();
}

function _updateAlertDefaultsFromSettings(data) {
  _alertDefaults = {
    gear:   { enabled: data.alert_enabled_default_gear   ?? DEFAULTS.alert_enabled_default_gear,
              on:      data.alert_on_default_gear        || DEFAULTS.alert_on_default_gear },
    weapon: { enabled: data.alert_enabled_default_weapon ?? DEFAULTS.alert_enabled_default_weapon,
              on:      data.alert_on_default_weapon      || DEFAULTS.alert_on_default_weapon },
    custom: { enabled: data.alert_enabled_default_custom ?? DEFAULTS.alert_enabled_default_custom,
              on:      data.alert_on_default_custom      || DEFAULTS.alert_on_default_custom },
    soundMuted: data.alert_sound_muted ?? DEFAULTS.alert_sound_muted,
  };
}

// Apply cached alert defaults to the per-session controls on each prompt screen
function _applyAlertDefaultsToSessionControls() {
  ['gear', 'weapon', 'custom'].forEach(uc => {
    const d = _alertDefaults[uc];
    const enabledEl = document.getElementById(`alert-enabled-${uc}`);
    const onEl      = document.getElementById(`alert-on-${uc}`);
    const row       = document.getElementById(`alert-trigger-row-${uc}`);
    if (enabledEl) enabledEl.checked = !!d.enabled;
    if (onEl) onEl.value = d.on;
    if (row && enabledEl) row.style.display = enabledEl.checked ? '' : 'none';
  });
}

// ── Per-model params (Image Size, Max Tokens, TRT sampling) ────────────────────
// Only the active model's fields render; keyed by models.json `params` dict.
const _paramFieldMap = {
  image_size:  { id: 's-image-size',  parse: v => parseInt(v) },
  num_predict: { id: 's-num-predict', parse: v => parseInt(v) },
  max_tokens:  { id: 's-max-tokens',  parse: v => parseInt(v) },
  temperature: { id: 's-temperature', parse: v => parseFloat(v) },
  top_p:       { id: 's-top-p',       parse: v => parseFloat(v) },
  top_k:       { id: 's-top-k',       parse: v => parseInt(v) },
};
let _currentParamsModelId = '';
let _currentParamsAllowed = new Set();

async function loadModelParamsIntoForm(modelId) {
  if (!modelId) return;
  try {
    const data = await fetchModelParams(modelId);
    const allowed = new Set(data.allowed_keys || []);
    document.querySelectorAll('#s-model-params-grid [data-param-key]').forEach(field => {
      field.style.display = allowed.has(field.dataset.paramKey) ? '' : 'none';
    });
    Object.entries(data.params || {}).forEach(([key, val]) => {
      const map = _paramFieldMap[key];
      const el = map && document.getElementById(map.id);
      if (el) el.value = val;
    });
    const labelEl = document.getElementById('s-model-params-label');
    if (labelEl) labelEl.textContent = ({ trt: '(TensorRT)', hf: '(Transformers)' }[data.runtime] || '(GGUF)');
    _currentParamsModelId = data.model_id || modelId;
    _currentParamsAllowed = allowed;
  } catch (_) {}
}

async function saveModelParams() {
  if (!_currentParamsModelId) return;
  const params = {};
  _currentParamsAllowed.forEach(key => {
    const map = _paramFieldMap[key];
    const el = map && document.getElementById(map.id);
    if (!el) return;
    const parsed = map.parse(el.value);
    if (Number.isNaN(parsed)) {
      throw new Error(`${map.id.replace('s-', '').replace(/-/g, ' ')} must be a number`);
    }
    params[key] = parsed;
  });
  if (Object.keys(params).length === 0) return;
  const res = await postModelParams(_currentParamsModelId, params);
  if (res.status === 'error' || res.error) {
    throw new Error(res.message || res.error || 'Failed to save model params');
  }
}

async function resetModelParamsToDefaults() {
  if (!_currentParamsModelId) return;
  await postModelParams(_currentParamsModelId, null, /* reset */ true);
  await loadModelParamsIntoForm(_currentParamsModelId);
}

function loadPromptPreviews(data) {
  const gp = document.getElementById('gear-prompt-preview');
  const wp = document.getElementById('weapon-prompt-preview');
  if (gp) gp.textContent = data.gear_user_prompt   || '—';
  if (wp) wp.textContent = data.weapon_user_prompt || '—';
}

async function saveSettings() {
  const val = id => document.getElementById(id).value;
  const payload = {
    frame_interval:        parseFloat(val('s-interval')),
    gear_system_prompt:    val('s-gear-sys'),
    gear_user_prompt:      val('s-gear-user'),
    weapon_system_prompt:  val('s-weapon-sys'),
    weapon_user_prompt:    val('s-weapon-user'),
    custom_system_prompt:  val('s-custom-sys'),
    alert_enabled_default_gear:   document.getElementById('alert-enabled-default-gear').checked,
    alert_enabled_default_weapon: document.getElementById('alert-enabled-default-weapon').checked,
    alert_enabled_default_custom: document.getElementById('alert-enabled-default-custom').checked,
    alert_on_default_gear:        val('alert-on-default-gear'),
    alert_on_default_weapon:      val('alert-on-default-weapon'),
    alert_on_default_custom:      val('alert-on-default-custom'),
    alert_sound_muted:            document.getElementById('alert-sound-muted').checked,
    alert_consecutive_threshold:  parseInt(val('s-alert-threshold'), 10),
    alert_max_gap_seconds:        parseFloat(val('s-alert-gap')),
    display_max_width:            parseInt(val('s-display-width'), 10),
    display_jpeg_quality:         parseInt(val('s-display-quality'), 10),
    display_fps_cap:              parseInt(val('s-display-fps'), 10),
  };

  try {
    const data = await postSettings(payload);
    await saveModelParams();
    loadPromptPreviews(data);
    _updateAlertDefaultsFromSettings(data);
    if (data.rejected) {
      // Server kept the old value for these; resync the form and tell the user
      loadSettingsIntoForm(data);
      alert('Some values were rejected:\n' +
        Object.entries(data.rejected).map(([k, v]) => `${k}: ${v}`).join('\n'));
    } else {
      showToast();
    }
  } catch (e) {
    alert('Save failed: ' + e.message);
  }
}

async function resetSettings() {
  loadSettingsIntoForm(DEFAULTS);
  await resetModelParamsToDefaults();
}

function showToast() {
  const t = document.getElementById('settings-toast');
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2200);
}

function _setSessionButtonsDisabled(disabled) {
  ['gear', 'weapon', 'custom'].forEach(uc => {
    const btn = document.getElementById(`start-btn-${uc}`);
    if (btn) btn.disabled = disabled;
  });
  const imp = document.getElementById('improve-prompt-btn');
  if (imp) imp.disabled = disabled;
}


// ── Export / import ───────────────────────────────────────────────────────────

async function exportSettings() {
  const data = await fetchSettings();
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'vlm-settings.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function importSettings(file) {
  try {
    const parsed = JSON.parse(await file.text());
    const data = await postSettings(parsed);
    loadSettingsIntoForm(data);
    loadPromptPreviews(data);
    if (data.rejected) {
      alert('Imported with rejected values:\n' +
        Object.entries(data.rejected).map(([k, v]) => `${k}: ${v}`).join('\n'));
    } else {
      showToast();
    }
  } catch (e) {
    alert('Import failed: ' + e.message);
  }
}
