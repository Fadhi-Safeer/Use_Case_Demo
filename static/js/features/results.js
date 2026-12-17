'use strict';

/**
 * Determine pass/fail from a Yes/No result text, respecting use-case polarity.
 *
 * Gear   : Yes → PASS (green),  No → FAIL (red)
 * Weapon : Yes → FAIL (red),    No → PASS (green)   ← inverted
 * Custom : Yes → PASS (green),  No → FAIL (red)
 *
 * @returns {'pass'|'fail'|'unknown'}
 */
function parseResultState(resultText, useCase) {
  if (!resultText) return 'unknown';
  const t = resultText.toLowerCase().trim();
  const isYes = t === 'yes' || t.startsWith('yes');
  const isNo  = t === 'no'  || t.startsWith('no');

  if (!isYes && !isNo) return 'unknown';

  if (useCase === 'weapon') {
    return isYes ? 'fail' : 'pass';   // weapon present = danger
  }
  return isYes ? 'pass' : 'fail';     // gear present = pass; custom yes = pass
}

function resultStateBadge(resultState, useCase) {
  if (resultState === 'pass') {
    const label = useCase === 'weapon' ? 'CLEAR' : 'PASS';
    return `<span class="result-state-badge badge-pass"><i data-lucide="check-circle"></i> ${label}</span>`;
  }
  if (resultState === 'fail') {
    const label = useCase === 'weapon' ? 'THREAT' : 'FAIL';
    return `<span class="result-state-badge badge-fail"><i data-lucide="x-circle"></i> ${label}</span>`;
  }
  return `<span class="result-state-badge badge-unknown">—</span>`;
}

/**
 * Render the inner HTML of a result card.
 * @param {Object} job
 * @param {string} useCase - 'gear'|'weapon'|'custom'
 */
function renderCard(job, useCase) {
  if (job.pipeline === 'detector_vlm' && job.status === 'done') return renderDetCard(job, useCase);
  const thumb = job.thumb
    ? `<img class="card-thumb" src="data:image/jpeg;base64,${job.thumb}" alt="frame">`
    : `<div class="card-thumb-ph">${escHtml(job.status)}</div>`;

  const elapsed = job.elapsed != null ? `<span class="ctag">${job.elapsed}s</span>` : '';
  const ts      = job.timestamp ? `<span class="ctag">${escHtml(job.timestamp)}</span>` : '';

  let bodyHtml = '';
  let stateBadge = '';

  if (job.status === 'queued' || job.status === 'processing') {
    bodyHtml = `<div class="card-result pending">Analyzing…</div>`;
    stateBadge = `<span class="ctag ctag-amber">${escHtml(job.status)}</span>`;
  } else if (job.status === 'cancelled') {
    bodyHtml = `<div class="card-result pending">Cancelled</div>`;
    stateBadge = `<span class="ctag">CANCELLED</span>`;
  } else if (job.status === 'error') {
    bodyHtml = `<div class="card-result error-text">${escHtml(job.result || '')}</div>`;
    stateBadge = `<span class="result-state-badge badge-fail">ERROR</span>`;
  } else {
    // Done — determine pass/fail
    const rs = parseResultState(job.result, useCase);
    stateBadge = resultStateBadge(rs, useCase);
    bodyHtml = `<div class="card-result">${escHtml(job.result || '')}</div>`;
  }

  return `
    <div class="card-top">
      ${thumb}
      <div class="card-meta">
        <div class="card-tags">
          ${stateBadge}
          ${elapsed}
          ${ts}
        </div>
      </div>
    </div>
    <div class="card-body">${bodyHtml}</div>`;
}

/**
 * Compute the CSS class for a completed card (pass/fail/unknown/error/queued/processing).
 */
function cardClass(job, useCase) {
  if (job.pipeline === 'detector_vlm' && job.status === 'done') return `result-card det ${job.is_threat ? 'fail' : 'pass'}`;
  if (job.status === 'error')     return 'result-card error';
  if (job.status === 'cancelled') return 'result-card';
  if (job.status === 'queued' || job.status === 'processing') return 'result-card processing';
  const rs = parseResultState(job.result, useCase);
  return `result-card ${rs}`;
}

/**
 * Prepend a new card to a results list.
 */
function addCard(listEl, job, useCase) {
  const empty = listEl.querySelector('.empty-state');
  if (empty) empty.remove();

  if (job.status === 'skipped') { _addSkipRow(listEl, job); return; }

  const card = document.createElement('div');
  card.className = cardClass(job, useCase);
  card.id = 'card-' + job.id;
  card.innerHTML = renderCard(job, useCase);
  listEl.insertBefore(card, listEl.firstChild);
  if (job.pipeline === 'detector_vlm' && job.status === 'done') {
    if (job.is_threat) _pinThreat(useCase, job); else _unpinThreat(useCase);
  }
  lucide.createIcons();
}


// ── Detector-mode rendering ───────────────────────────────────────────────────

function _shortAnswer(t) {
  t = (t || '').replace(/\s+/g, ' ').trim();
  return t.length > 22 ? t.slice(0, 21) + '…' : t;
}

function _detBoxesHtml(job) {
  const dets = job.detections || [];
  let html = '';
  if (job.union_box_n) {
    const [x1, y1, x2, y2] = job.union_box_n;
    html += `<div class="det-union" style="left:${x1*100}%;top:${y1*100}%;width:${(x2-x1)*100}%;height:${(y2-y1)*100}%"></div>`;
  }
  // draw small boxes last so they sit on top
  const order = dets.map((d, i) => i).sort((a, b) => {
    const A = dets[a].box_n, B = dets[b].box_n;
    return (B[2]-B[0])*(B[3]-B[1]) - (A[2]-A[0])*(A[3]-A[1]);
  });
  for (const i of order) {
    const d = dets[i], [x1, y1, x2, y2] = d.box_n;
    const cls = !d.judged ? 'unjudged' : (d.is_threat ? 'threat' : 'clear');
    const label = `${escHtml(d.label)} ${d.conf}` + (d.judged && d.result ? ` · ${escHtml(_shortAnswer(d.result))}` : '');
    html += `<div class="det-box ${cls}" style="left:${x1*100}%;top:${y1*100}%;width:${(x2-x1)*100}%;height:${(y2-y1)*100}%">` +
            `<span class="det-label">${label}</span></div>`;
  }
  return html;
}

function _detFrameHtml(job) {
  const answers = encodeURIComponent(JSON.stringify(
    (job.detections || []).map(d => ({ label: d.label, conf: d.conf, judged: d.judged, result: d.result, is_threat: d.is_threat }))));
  return `<div class="det-frame" data-answers="${answers}" title="Click to enlarge">
      <img src="/history/frame/${encodeURIComponent(job.id)}" alt="frame" onerror="this.style.display='none'">
      ${_detBoxesHtml(job)}
    </div>`;
}

function renderDetCard(job, useCase) {
  const n = (job.detections || []).length;
  const badge = resultStateBadge(job.is_threat ? 'fail' : 'pass', useCase);
  const calls = job.vlm_calls > 1 ? `<span class="ctag">${job.vlm_calls} VLM calls</span>` : '';
  return `
    <div class="card-top">
      <div class="card-meta">
        <div class="card-tags">
          ${badge}
          <span class="ctag">${n} target${n === 1 ? '' : 's'}</span>
          <span class="ctag">det ${job.detector_ms ?? '—'} ms</span>
          <span class="ctag">VLM ${job.elapsed ?? '—'}s</span>
          ${calls}
          <span class="ctag">${escHtml(job.timestamp || '')}</span>
        </div>
      </div>
    </div>
    <div class="card-body">${_detFrameHtml(job)}</div>`;
}

// Consecutive "no target" frames collapse into one counting row
function _addSkipRow(listEl, job) {
  const first = listEl.firstElementChild;
  if (first && first.classList.contains('skip-row')) {
    const n = (parseInt(first.dataset.count, 10) || 1) + 1;
    first.dataset.count = n;
    first.textContent = `No target ×${n} · last ${job.timestamp || ''}`;
    return;
  }
  const row = document.createElement('div');
  row.className = 'skip-row';
  row.dataset.count = 1;
  row.textContent = `No target · ${job.timestamp || ''} · ${job.detector_ms ?? '—'} ms`;
  listEl.insertBefore(row, listEl.firstChild);
}

// Most recent threat stays pinned above the list until a clear frame arrives
function _pinThreat(useCase, job) {
  const pin = document.getElementById(`threat-pin-${useCase}`);
  if (!pin) return;
  pin.innerHTML = `<div class="threat-pin-label"><i data-lucide="siren"></i> Last threat · ${escHtml(job.timestamp || '')}</div>
    <div class="result-card det fail">${renderDetCard(job, useCase)}</div>`;
  pin.hidden = false;
}

function _unpinThreat(useCase) {
  const pin = document.getElementById(`threat-pin-${useCase}`);
  if (pin) { pin.hidden = true; pin.innerHTML = ''; }
}

// Click a frame → lightbox with the answer per box
document.addEventListener('click', e => {
  const frame = e.target.closest('.det-frame');
  if (frame) { _openDetLightbox(frame); return; }
  if (e.target.closest('#det-lightbox')) _closeDetLightbox();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') _closeDetLightbox(); });

function _openDetLightbox(frame) {
  _closeDetLightbox();
  let answers = [];
  try { answers = JSON.parse(decodeURIComponent(frame.dataset.answers || '[]')); } catch (_) {}
  const rows = answers.map(a => {
    const cls = !a.judged ? 'unjudged' : (a.is_threat ? 'threat' : 'clear');
    return `<div class="lb-row ${cls}"><b>${escHtml(a.label)}</b> ${a.conf}` +
           ` — ${a.judged ? escHtml(a.result || '—') : 'not judged (over max boxes)'}</div>`;
  }).join('');
  const lb = document.createElement('div');
  lb.id = 'det-lightbox';
  lb.innerHTML = `<div class="lb-inner">${frame.outerHTML}<div class="lb-list">${rows}</div></div>`;
  document.body.appendChild(lb);
}

function _closeDetLightbox() {
  const lb = document.getElementById('det-lightbox');
  if (lb) lb.remove();
}


// ── Alert sound (played in browser when alert_fired is true) ──────────────────
// Loops continuously once the streak threshold is crossed; silenced by the
// first clear ("done" + !is_threat) result or by the Stop button (live.js).

const alertSound = new Audio('/static/alert.wav');

function startAlarm() {
  if (_alertDefaults.soundMuted) return;
  if (!alertSound.paused) return;   // already looping — don't restart mid-loop
  alertSound.loop = true;
  alertSound.play().catch(e => console.warn('Browser blocked audio:', e));
}

function stopAlarm() {
  alertSound.pause();
  alertSound.currentTime = 0;
}

// ── Results poll loops ────────────────────────────────────────────────────────

async function resultsLoop(useCase) {
  const ts = state.tabs[useCase];
  if (!ts.liveSessionId) return;

  try {
    const hist = await fetchHistory();
    const jobs = hist.jobs || [];

    // Show "analyzing" indicator if any entry for this session is in-flight
    const analyzing = document.getElementById(`${useCase}-analyzing`);
    if (analyzing) {
      const inFlight = jobs.some(
        j => j.session_id === ts.liveSessionId &&
             (j.status === 'processing' || j.status === 'queued')
      );
      analyzing.classList.toggle('visible', inFlight);
    }

    // Render all done/error/cancelled entries not yet shown, in capture order
    const listEl = document.getElementById(`results-list-${useCase}`);
    if (listEl) {
      const newJobs = jobs
        .filter(j => j.session_id === ts.liveSessionId &&
                     j.status !== 'queued' && j.status !== 'processing' &&
                     (j.seq_num || 0) > ts.lastSeenSeq)
        .sort((a, b) => (a.seq_num || 0) - (b.seq_num || 0));

      for (const job of newJobs) {
        ts.lastSeenSeq = job.seq_num || ts.lastSeenSeq;
        addCard(listEl, job, useCase);
        if (job.alert_fired) {
          startAlarm();
          const card = document.getElementById('card-' + job.id);
          if (card) card.classList.add('alert-fired');
        } else if (job.status === 'done' && !job.is_threat) {
          stopAlarm();
        }
      }
    }
  } catch (_) { /* network hiccup */ }

  if (ts.liveSessionId) setTimeout(() => resultsLoop(useCase), 1000);
}
