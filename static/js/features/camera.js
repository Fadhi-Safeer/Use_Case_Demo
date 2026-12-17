'use strict';

// ── Camera selector ───────────────────────────────────────────────────────────

let _currentCameraId = '';

function _setCamLabels(label) {
  document.querySelectorAll('[data-cam-label]').forEach(el => { el.textContent = label; });
}

function _camSuffix(type) {
  if (type === 'usb')  return ' (Wired)';
  if (type === 'rtsp') return ' (Wireless)';
  return '';
}

async function loadCameraSelector() {
  try {
    const data = await fetchActiveCamera();
    _currentCameraId = data.active_id || '';
    _setCamLabels((data.active_label || '') + _camSuffix(data.active_type));
    _setPill('setup-camera-pill', (data.active_label || '') + _camSuffix(data.active_type), state.camera.ok !== false);
    const sel = document.getElementById('s-active-camera');
    if (!sel) return;
    sel.innerHTML = '';
    (data.available || []).forEach(c => {
      const opt = document.createElement('option');
      opt.value = c.id;
      opt.textContent = c.label + _camSuffix(c.type);
      if (c.id === data.active_id) opt.selected = true;
      sel.appendChild(opt);
    });
  } catch (_) {}
}
