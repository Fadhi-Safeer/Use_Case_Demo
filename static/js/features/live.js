'use strict';

// ── Start live ────────────────────────────────────────────────────────────────

async function doStart(useCase) {
  const btn = document.getElementById(`start-btn-${useCase}`);
  btn.disabled = true;

  // Stop any currently running tab
  if (state.activeRunningTab) {
    await _stopLiveForTab(state.activeRunningTab).catch(() => {});
  }

  // For custom, grab the typed prompt
  let userPrompt = '';
  if (useCase === 'custom') {
    userPrompt = document.getElementById('custom-prompt-input').value.trim();
    if (!userPrompt) {
      alert('Enter a prompt first.');
      btn.disabled = false;
      return;
    }
  }

  const interval     = parseFloat(document.getElementById('s-interval').value || '3');
  const alertEnabled = document.getElementById(`alert-enabled-${useCase}`).checked;
  const alertOnYes   = document.getElementById(`alert-on-${useCase}`).value === 'yes';

  try {
    const data = await startLive(useCase, userPrompt, interval, alertEnabled, alertOnYes);
    if (data.error) {
      alert(data.error);
      btn.disabled = false;
      return;
    }

    const ts = state.tabs[useCase];
    ts.liveSessionId  = data.job_id;
    ts.lastSeenSeq    = 0;
    state.activeRunningTab = useCase;

    // Clear results list (+ pinned threat)
    const listEl = document.getElementById(`results-list-${useCase}`);
    listEl.innerHTML = '<div class="empty-state">Waiting for first inference…</div>';
    _unpinThreat(useCase);
    _applyPipelineMode(useCase, data);

    // Show live prompt label
    const promptLabel = data.prompt || userPrompt;
    const short = promptLabel.length > 80 ? promptLabel.slice(0, 77) + '…' : promptLabel;
    const lp = document.getElementById(`${useCase}-live-prompt`);
    if (lp) lp.textContent = short;

    // Start video feed
    const img     = document.getElementById(`feed-img-${useCase}`);
    const offline = document.getElementById(`feed-offline-${useCase}`);
    img.style.display = 'block';
    offline.style.display = 'none';
    img.onerror = () => { img.style.display = 'none'; offline.style.display = 'flex'; };
    img.src = '/video_feed';

    // Switch screens
    document.getElementById(`${useCase}-prompt-screen`).classList.add('hidden');
    document.getElementById(`${useCase}-live-screen`).classList.remove('hidden');

    lucide.createIcons();
    resultsLoop(useCase);

  } catch (e) {
    alert('Request failed: ' + e.message);
    btn.disabled = false;
  }
}


// ── Stop live ─────────────────────────────────────────────────────────────────

async function doStop(useCase) {
  await _stopLiveForTab(useCase).catch(() => {});
}

async function _stopLiveForTab(useCase) {
  stopAlarm();
  await stopLive().catch(() => {});

  const ts = state.tabs[useCase];
  ts.liveSessionId   = null;
  ts.lastSeenSeq     = 0;
  state.activeRunningTab = null;

  // Stop video
  const img = document.getElementById(`feed-img-${useCase}`);
  if (img) { img.src = ''; img.style.display = 'none'; }
  const offline = document.getElementById(`feed-offline-${useCase}`);
  if (offline) offline.style.display = 'none';

  // Hide analyzing indicator
  const ind = document.getElementById(`${useCase}-analyzing`);
  if (ind) ind.classList.remove('visible');

  // Switch back to prompt screen
  document.getElementById(`${useCase}-live-screen`).classList.add('hidden');
  document.getElementById(`${useCase}-prompt-screen`).classList.remove('hidden');

  const btn = document.getElementById(`start-btn-${useCase}`);
  if (btn) btn.disabled = false;

  lucide.createIcons();
}


// ── Clear results ─────────────────────────────────────────────────────────────

function clearResults(useCase) {
  _unpinThreat(useCase);
  const listEl = document.getElementById(`results-list-${useCase}`);
  if (listEl) listEl.innerHTML = '<div class="empty-state">Waiting for first inference…</div>';
  state.tabs[useCase].lastSeenSeq = 0;
}


// Detector mode: widen the results column and show a pipeline chip over the video
function _applyPipelineMode(useCase, startData) {
  const screen = document.getElementById(`${useCase}-live-screen`);
  const main = screen.querySelector('.live-main');
  const isDet = startData.pipeline === 'detector_vlm';
  main.classList.toggle('det-mode', isDet);
  const overlay = screen.querySelector('.cam-overlay');
  let chip = overlay.querySelector('.cam-pipe');
  if (isDet) {
    if (!chip) { chip = document.createElement('span'); chip.className = 'cam-pipe'; overlay.appendChild(chip); }
    const d = startData.detector || {};
    chip.textContent = `DET+VLM · ${String(d.device || '').toUpperCase()}`;
  } else if (chip) {
    chip.remove();
  }
}
