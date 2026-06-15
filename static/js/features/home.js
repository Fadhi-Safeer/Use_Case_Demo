'use strict';

// ── Home page update ──────────────────────────────────────────────────────────

function updateHomePage(statusData, historyJobs) {
  const camEl = document.getElementById('home-camera-val');
  if (camEl) {
    const ok = statusData.camera_ok;
    camEl.textContent = ok ? 'Online' : 'Offline';
    camEl.className   = 'home-status-val ' + (ok ? 'online' : 'offline');
  }

  if (historyJobs) {
    const vlmEl = document.getElementById('home-vlm-val');
    if (vlmEl) {
      const hasError = historyJobs.some(j => j.result && j.result.startsWith('[ERROR]'));
      vlmEl.textContent = hasError ? 'Unreachable' : 'Online';
      vlmEl.className   = 'home-status-val ' + (hasError ? 'offline' : 'online');
    }

    const latEl = document.getElementById('home-latency-val');
    if (latEl) {
      const done = historyJobs.filter(j => j.status === 'done' && j.elapsed != null);
      const last = done.length ? done[done.length - 1] : null;
      latEl.textContent = last ? `${last.elapsed} s` : '—';
    }
  }
}
