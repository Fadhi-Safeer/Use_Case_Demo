'use strict';

// ── Settings → Pipeline (detector gate before the VLM) ─────────────────────────
// Pipeline keys are saved only through POST /settings/pipeline, which health-checks
// the detector first (nothing is persisted when the check fails).

const _PIPE_UCS = [
  { id: 'gear',   title: 'Gear Validation',  icon: 'hard-hat' },
  { id: 'weapon', title: 'Weapon Detection', icon: 'shield-alert' },
  { id: 'custom', title: 'Custom Scene/Object', icon: 'scan-eye' },
];

let _pipe = { settings: null, classes: [], models: [], detector: null };

function _pipeUcHtml(uc) {
  return `
  <div class="settings-section" data-pipe-uc="${uc.id}">
    <div class="settings-section-header ${uc.id}-header"><i data-lucide="${uc.icon}"></i> ${uc.title} — Pipeline</div>
    <div class="settings-grid">
      <div class="settings-field full-width" style="grid-column:1/-1">
        <label class="field-label" for="pipe-mode-${uc.id}">Pipeline</label>
        <select class="field-control" id="pipe-mode-${uc.id}">
          <option value="vlm_only">VLM only</option>
          <option value="detector_vlm">Detector + VLM</option>
        </select>
        <span class="field-helper">Detector + VLM: the VLM runs only when a selected class is detected.</span>
      </div>
      <div class="settings-field full-width pipe-det-fields" style="grid-column:1/-1">
        <label class="field-label">Detector classes</label>
        <details class="pipe-class-picker" id="pipe-classes-${uc.id}">
          <summary><span class="pipe-chips" id="pipe-chips-${uc.id}"></span><span class="pipe-edit">edit</span></summary>
          <div class="pipe-class-pop">
            <input type="search" class="field-control" id="pipe-class-search-${uc.id}" placeholder="Search 80 COCO classes…">
            <div class="pipe-class-list" id="pipe-class-list-${uc.id}"></div>
          </div>
        </details>
        <span class="field-helper">Gate passes if any selected class is found.</span>
      </div>
      <div class="settings-field pipe-det-fields">
        <label class="field-label" for="pipe-crop-${uc.id}">Crop strategy</label>
        <select class="field-control" id="pipe-crop-${uc.id}">
          <option value="none">None — full frame (detector only gates)</option>
          <option value="union">Union — one crop around all targets</option>
          <option value="independent">Independent — one VLM call per target</option>
        </select>
      </div>
      <div class="settings-field pipe-det-fields" id="pipe-pad-field-${uc.id}">
        <label class="field-label" for="pipe-pad-${uc.id}">Crop padding</label>
        <select class="field-control" id="pipe-pad-${uc.id}">
          <option value="context">Context — more surroundings (default)</option>
          <option value="tight">Tight — close to the box</option>
        </select>
      </div>
    </div>
  </div>`;
}

function _pipeChips(uc) {
  const picked = _pipeSelectedClasses(uc);
  const el = document.getElementById(`pipe-chips-${uc}`);
  el.innerHTML = picked.length
    ? picked.slice(0, 8).map(c => `<span class="pipe-chip-tag">${escHtml(c)}</span>`).join('') +
      (picked.length > 8 ? `<span class="pipe-chip-tag">+${picked.length - 8}</span>` : '')
    : '<span class="pipe-chip-none">none selected</span>';
}

function _pipeSelectedClasses(uc) {
  return Array.from(document.querySelectorAll(`#pipe-class-list-${uc} input:checked`)).map(i => i.value);
}

function _pipeApplyVisibility(uc) {
  const mode = document.getElementById(`pipe-mode-${uc}`).value;
  const crop = document.getElementById(`pipe-crop-${uc}`).value;
  const sec  = document.querySelector(`[data-pipe-uc="${uc}"]`);
  sec.querySelectorAll('.pipe-det-fields').forEach(f => { f.style.display = mode === 'detector_vlm' ? '' : 'none'; });
  document.getElementById(`pipe-pad-field-${uc}`).style.display =
    (mode === 'detector_vlm' && crop !== 'none') ? '' : 'none';
}

function _pipeBuildOnce() {
  const cont = document.getElementById('pipe-uc-container');
  if (cont.dataset.built) return;
  cont.dataset.built = '1';
  cont.innerHTML = _PIPE_UCS.map(_pipeUcHtml).join('');

  _PIPE_UCS.forEach(({ id: uc }) => {
    const list = document.getElementById(`pipe-class-list-${uc}`);
    list.innerHTML = _pipe.classes.map(c =>
      `<label class="pipe-class-item"><input type="checkbox" value="${escHtml(c)}"><span>${escHtml(c)}</span></label>`
    ).join('');
    list.addEventListener('change', () => _pipeChips(uc));
    document.getElementById(`pipe-class-search-${uc}`).addEventListener('input', e => {
      const q = e.target.value.trim().toLowerCase();
      list.querySelectorAll('.pipe-class-item').forEach(it => {
        it.style.display = it.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
    ['mode', 'crop'].forEach(k =>
      document.getElementById(`pipe-${k}-${uc}`).addEventListener('change', () => _pipeApplyVisibility(uc)));
  });
}

function _pipeFillForm() {
  const s = _pipe.settings;
  const modelSel = document.getElementById('pipe-model');
  modelSel.innerHTML = _pipe.models.map(m => `<option value="${m.id}">${escHtml(m.label)}</option>`).join('');
  modelSel.value = s.detector_model;
  document.getElementById('pipe-device').value = s.detector_device;
  document.getElementById('pipe-conf').value = s.detector_conf;
  document.getElementById('pipe-conf-val').textContent = Number(s.detector_conf).toFixed(2);
  document.getElementById('pipe-max-boxes').value = String(s.detector_max_boxes);

  _PIPE_UCS.forEach(({ id: uc }) => {
    document.getElementById(`pipe-mode-${uc}`).value = s[`pipeline_${uc}`];
    document.getElementById(`pipe-crop-${uc}`).value = s[`crop_mode_${uc}`];
    document.getElementById(`pipe-pad-${uc}`).value  = s[`crop_padding_${uc}`];
    const want = new Set(s[`detector_classes_${uc}`]);
    document.querySelectorAll(`#pipe-class-list-${uc} input`).forEach(i => { i.checked = want.has(i.value); });
    _pipeChips(uc);
    _pipeApplyVisibility(uc);
  });
}

function _pipeRenderPill() {
  const pill = document.getElementById('pipe-det-pill');
  if (!pill) return;
  const d = _pipe.detector;
  const dot = pill.querySelector('.sys-dot'), txt = pill.querySelector('span:last-child');
  if (d && d.loaded) {
    dot.className = 'sys-dot ok';
    txt.textContent = `Loaded · ${d.model} · ${String(d.device).toUpperCase()}` + (d.last_ms ? ` · ${d.last_ms} ms` : '');
  } else {
    dot.className = 'sys-dot';
    txt.textContent = 'Not loaded';
  }
}

function _pipeLiveGate() {
  const live = !!state.activeRunningTab;
  const btn = document.getElementById('pipe-save-btn');
  const note = document.getElementById('pipe-live-note');
  if (btn) btn.disabled = live;
  if (note) note.hidden = !live;
}

// Short summary under each prompt screen's alert controls
function _pipeRefreshChips() {
  const s = _pipe.settings;
  if (!s) return;
  _PIPE_UCS.forEach(({ id: uc }) => {
    const el = document.getElementById(`pipe-chip-${uc}`);
    if (!el) return;
    if (s[`pipeline_${uc}`] !== 'detector_vlm') { el.textContent = 'Pipeline: VLM only'; return; }
    const crop = s[`crop_mode_${uc}`];
    const cropTxt = crop === 'none' ? 'full frame' : `${crop} · ${s[`crop_padding_${uc}`]}`;
    el.textContent = `Pipeline: ${s.detector_model} (${s.detector_device.toUpperCase()}) → VLM · ` +
      `${s[`detector_classes_${uc}`].join(', ')} · ${cropTxt}`;
  });
}

async function loadPipelineSettings() {
  try {
    const data = await fetchPipeline();
    _pipe = { settings: data.settings, classes: data.classes, models: data.models, detector: data.detector };
    _pipeBuildOnce();
    _pipeFillForm();
    _pipeRenderPill();
    _pipeRefreshChips();
    _pipeLiveGate();
    lucide.createIcons();
  } catch (_) { /* server not ready */ }
}

function _pipeShowResult(kind, html) {
  const el = document.getElementById('pipe-result');
  el.className = `pipe-result ${kind}`;
  el.innerHTML = html;
  el.hidden = false;
}

async function savePipeline() {
  const val = id => document.getElementById(id).value;
  const payload = {
    detector_device:    val('pipe-device'),
    detector_model:     val('pipe-model'),
    detector_conf:      parseFloat(val('pipe-conf')),
    detector_max_boxes: parseInt(val('pipe-max-boxes'), 10),
  };
  for (const { id: uc, title } of _PIPE_UCS) {
    payload[`pipeline_${uc}`]         = val(`pipe-mode-${uc}`);
    payload[`detector_classes_${uc}`] = _pipeSelectedClasses(uc);
    payload[`crop_mode_${uc}`]        = val(`pipe-crop-${uc}`);
    payload[`crop_padding_${uc}`]     = val(`pipe-pad-${uc}`);
    if (payload[`pipeline_${uc}`] === 'detector_vlm' && payload[`detector_classes_${uc}`].length === 0) {
      _pipeShowResult('fail', `⚠️ ${escHtml(title)}: select at least one detector class.`);
      return;
    }
    if (payload[`detector_classes_${uc}`].length === 0) payload[`detector_classes_${uc}`] = ['person'];
  }

  const btn = document.getElementById('pipe-save-btn');
  btn.disabled = true;
  _pipeShowResult('busy', 'Checking detector…');
  try {
    const res = await postPipeline(payload);
    if (res.status === 'ready') {
      _pipe.settings = res.settings;
      _pipe.detector = res.detector;
      const h = res.health;
      if (h) {
        const found = h.detections && Object.keys(h.detections).length
          ? Object.entries(h.detections).map(([k, n]) => `${n} ${k}`).join(', ') : 'nothing';
        _pipeShowResult('ok',
          `✅ ${escHtml(String(h.device).toUpperCase())} ready · ${escHtml(h.model)} · ${h.latency_ms} ms · ` +
          (h.frame_used ? `live frame: ${escHtml(found)}` : 'no camera frame, checked on a blank image'));
      } else {
        _pipeShowResult('ok', '✅ Saved. All use cases are VLM only — detector unloaded.');
      }
      _pipeRenderPill();
      _pipeRefreshChips();
      showToast();
    } else {
      _pipeShowResult('fail', `⚠️ ${escHtml(res.message || res.error || 'Save failed')} — nothing was saved.`);
      await loadPipelineSettings();
    }
  } catch (e) {
    _pipeShowResult('fail', `⚠️ Request failed: ${escHtml(e.message)}`);
  } finally {
    _pipeLiveGate();
  }
}

function initPipelineTab() {
  document.getElementById('pipe-save-btn').addEventListener('click', savePipeline);
  document.getElementById('pipe-conf').addEventListener('input', e => {
    document.getElementById('pipe-conf-val').textContent = Number(e.target.value).toFixed(2);
  });
  // chips on the prompt screens need the saved settings even before the tab is opened
  loadPipelineSettings();
}
