'use strict';

// ── Model selector ────────────────────────────────────────────────────────────

let _currentModelId = '';

async function loadModelSelector() {
  try {
    const data = await fetchActiveModel();
    _currentModelId = data.active_id || '';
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
