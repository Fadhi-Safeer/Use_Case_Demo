'use strict';

// ── Model selector ────────────────────────────────────────────────────────────

let _currentModelId = '';

async function loadModelSelector() {
  try {
    const data = await fetchActiveModel();
    _currentModelId = data.active_id || '';
    _setPill('setup-model-pill', data.active_label || data.active_id, !!data.ready);
    const sel = document.getElementById('s-active-model');
    if (!sel) return;
    sel.innerHTML = '';
    (data.available || []).forEach(m => {
      const opt = document.createElement('option');
      opt.value = m.id;
      opt.textContent = m.label;
      if (m.id === data.active_id) opt.selected = true;
      sel.appendChild(opt);
    });
  } catch (_) {}
}

// Status pill in a settings section header: label + ok/crit dot
function _setPill(id, text, ok) {
  const pill = document.getElementById(id);
  if (!pill) return;
  pill.children[0].className = 'sys-dot ' + (ok ? 'ok' : 'crit');
  pill.children[1].textContent = text || '—';
}
