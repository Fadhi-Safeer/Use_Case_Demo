'use strict';

// ── Setup tab — deferred Apply flow ─────────────────────────────────────────

function _refreshApplyButton() {
  const modelSel = document.getElementById('s-active-model');
  const camSel   = document.getElementById('s-active-camera');
  const btn      = document.getElementById('setup-apply-btn');
  if (!modelSel || !camSel || !btn) return;
  const changed = modelSel.value !== _currentModelId || camSel.value !== _currentCameraId;
  btn.hidden   = !changed;
  btn.disabled = !changed;
}

function _setupOptionLabel(sel, value) {
  const opt = Array.from(sel.options).find(o => o.value === value);
  return opt ? opt.textContent : value;
}

async function _onSetupApply() {
  const modelSel = document.getElementById('s-active-model');
  const camSel   = document.getElementById('s-active-camera');
  const newModelId = modelSel.value;
  const newCamId   = camSel.value;

  const modelChanged  = newModelId !== _currentModelId;
  const cameraChanged = newCamId   !== _currentCameraId;
  if (!modelChanged && !cameraChanged) return;

  let camHealth = null;
  if (cameraChanged) {
    try {
      camHealth = await fetchCameraHealth(newCamId);
    } catch (_) {
      camHealth = { accessible: false };
    }
  }

  _openSetupConfirm({ modelChanged, cameraChanged, newModelId, newCamId, camHealth });
}

function _openSetupConfirm(ctx) {
  const overlay = document.getElementById('setup-confirm-overlay');
  const body    = document.getElementById('setup-confirm-body');
  const actions = document.getElementById('setup-confirm-actions');
  const modelSel = document.getElementById('s-active-model');
  const camSel    = document.getElementById('s-active-camera');

  let html = '';
  if (ctx.modelChanged) {
    const from = _setupOptionLabel(modelSel, _currentModelId);
    const to   = _setupOptionLabel(modelSel, ctx.newModelId);
    html += `<div class="setup-confirm-row" id="setup-row-model">
      <div class="row-title">Model: ${from} → ${to}</div>
      <div class="row-note">Reloading takes ~30s and will stop any live session.</div>
    </div>`;
  } else {
    html += `<div class="setup-confirm-row" id="setup-row-model"><div class="row-title">Model: no change</div></div>`;
  }

  if (ctx.cameraChanged) {
    const from = _setupOptionLabel(camSel, _currentCameraId);
    const to   = _setupOptionLabel(camSel, ctx.newCamId);
    const badge = (ctx.camHealth && ctx.camHealth.accessible)
      ? '<span class="setup-confirm-badge ok">✅ Accessible</span>'
      : '<span class="setup-confirm-badge warn">⚠️ Not accessible — camera may be offline</span>';
    html += `<div class="setup-confirm-row" id="setup-row-camera">
      <div class="row-title">Camera: ${from} → ${to}</div>
      <div class="row-note">${badge}</div>
    </div>`;
  } else {
    html += `<div class="setup-confirm-row" id="setup-row-camera"><div class="row-title">Camera: no change</div></div>`;
  }

  body.innerHTML = html;
  actions.innerHTML = `<button class="btn-reset" id="setup-confirm-cancel">Cancel</button>
                        <button class="btn-save" id="setup-confirm-ok">Confirm</button>`;
  document.getElementById('setup-confirm-cancel').addEventListener('click', _onSetupCancel);
  document.getElementById('setup-confirm-ok').addEventListener('click', () => _onSetupConfirm(ctx));

  overlay.hidden = false;
}

function _onSetupCancel() {
  document.getElementById('s-active-model').value  = _currentModelId;
  document.getElementById('s-active-camera').value = _currentCameraId;
  document.getElementById('setup-confirm-overlay').hidden = true;
  _refreshApplyButton();
}

async function _stopRunningSessionAndDrain(runningUc) {
  await _stopLiveForTab(runningUc).catch(() => {});
  for (let i = 0; i < 20; i++) {
    try {
      const s = await fetchStatus();
      if (!s.live_mode) break;
    } catch (_) {}
    await new Promise(r => setTimeout(r, 500));
  }
}

async function _applyModelSwitch(newId) {
  const runningUc = state.activeRunningTab;
  if (runningUc) {
    const ok = confirm('A live session is currently running. Switching models will stop it. Continue?');
    if (!ok) return { ok: false, message: 'cancelled' };
    await _stopRunningSessionAndDrain(runningUc);
  }

  _setSessionButtonsDisabled(true);
  try {
    const res = await postActiveModel(newId);
    if (res.status === 'ready') {
      _currentModelId = res.active_id;
      return { ok: true, active_id: res.active_id, active_label: res.active_label };
    }
    return { ok: false, message: res.message || 'Switch failed' };
  } catch (err) {
    return { ok: false, message: 'Network error: ' + err.message };
  } finally {
    _setSessionButtonsDisabled(false);
  }
}

async function _applyCameraSwitch(newId) {
  const sel = document.getElementById('s-active-camera');
  try {
    const res = await postActiveCamera(newId);
    if (res.status === 'ready') {
      _currentCameraId = res.active_id;
      _setCamLabels(_setupOptionLabel(sel, res.active_id));
      return { ok: true, active_id: res.active_id };
    }
    _currentCameraId = res.active_id;
    return {
      ok: false,
      message: res.message || 'Switch failed',
      active_id: res.active_id,
      active_label: _setupOptionLabel(sel, res.active_id),
    };
  } catch (err) {
    return { ok: false, message: 'Network error: ' + err.message, active_id: _currentCameraId,
             active_label: _setupOptionLabel(sel, _currentCameraId) };
  }
}

async function _onSetupConfirm(ctx) {
  document.getElementById('setup-confirm-cancel').disabled = true;
  document.getElementById('setup-confirm-ok').disabled = true;

  const modelRow  = document.getElementById('setup-row-model');
  const cameraRow = document.getElementById('setup-row-camera');

  if (ctx.modelChanged) {
    modelRow.querySelector('.row-title').textContent = 'Switching model… this may take ~30s';
    const res = await _applyModelSwitch(ctx.newModelId);
    modelRow.querySelector('.row-title').textContent = res.ok
      ? 'Model: ✓ Ready'
      : `Model: ✗ Failed: ${res.message}`;
  }

  if (ctx.cameraChanged) {
    cameraRow.querySelector('.row-title').textContent = 'Switching camera…';
    const res = await _applyCameraSwitch(ctx.newCamId);
    cameraRow.querySelector('.row-title').textContent = res.ok
      ? 'Camera: ✓ Ready'
      : `Camera: ✗ Failed: ${res.message} — reverted to ${res.active_label}`;
  }

  const actions = document.getElementById('setup-confirm-actions');
  actions.innerHTML = `<button class="btn-save" id="setup-confirm-close">Close</button>`;
  document.getElementById('setup-confirm-close').addEventListener('click', _onSetupClose);
}

function _onSetupClose() {
  document.getElementById('setup-confirm-overlay').hidden = true;
  Promise.all([loadModelSelector(), loadCameraSelector()]).then(() => {
    _refreshApplyButton();
    loadModelParamsIntoForm(_currentModelId);
  });
}
