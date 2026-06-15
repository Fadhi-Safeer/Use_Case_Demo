'use strict';

// ── Camera / status poll loop ─────────────────────────────────────────────────

async function pollLoop() {
  try {
    const s = await fetchStatus();
    const camOk = s.camera_ok;
    state.camera.ok = camOk;

    // Update all cam dots
    ['gear', 'weapon', 'custom'].forEach(uc => {
      const dot  = document.getElementById(`cam-dot-${uc}`);
      const text = document.getElementById(`cam-text-${uc}`);
      if (dot)  dot.className  = 'status-dot ' + (camOk ? 'cam-ok' : 'cam-err');
      if (text) text.textContent = camOk ? 'Camera OK' : 'No camera';
    });

    // Nav status pills
    const navDot  = document.getElementById('cam-dot');
    const navText = document.getElementById('cam-text');
    if (navDot)  navDot.className  = 'status-dot ' + (camOk ? 'cam-ok' : 'cam-err');
    if (navText) navText.textContent = camOk ? 'Camera' : 'No cam';

    const busy = s.live_mode;
    const procDot  = document.getElementById('proc-dot');
    const procText = document.getElementById('proc-text');
    if (procDot)  procDot.className  = 'status-dot ' + (busy ? 'busy' : 'idle');
    if (procText) procText.textContent = busy ? 'Analyzing…' : 'Idle';

    // Disable model/camera dropdowns + Apply while a session is live
    const modelSel = document.getElementById('s-active-model');
    if (modelSel) {
      modelSel.disabled = busy;
      modelSel.title = busy ? 'Stop the live session before switching model' : '';
    }
    const camSel = document.getElementById('s-active-camera');
    if (camSel) camSel.disabled = busy;
    _refreshApplyButton();
    const applyBtn = document.getElementById('setup-apply-btn');
    if (applyBtn && busy) applyBtn.disabled = true;

    let homeHist = null;
    if (state.activeTab === 'home') {
      const h = await fetchHistory();
      homeHist = h.jobs || [];
    }
    updateHomePage(s, homeHist);

  } catch (_) { /* network hiccup */ }

  setTimeout(pollLoop, 1000);
}
