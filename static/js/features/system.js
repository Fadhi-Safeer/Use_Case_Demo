'use strict';

// Polls GET /system every 3 s, only while Settings → System is visible.

const _SYS_POLL_MS = 3000;
const _SYS_RAM_WARN_MB = 800;
const _SYS_TEMP_WARN_C = 80;
let _sysTimer = null;

function _sysVisible() {
  const page = document.getElementById('settings-sub-system');
  return state.activeTab === 'settings' && page && !page.classList.contains('hidden');
}

function _syncSystemPoll() {
  if (_sysVisible()) {
    if (_sysTimer === null) _sysTick();
  } else if (_sysTimer !== null) {
    clearTimeout(_sysTimer);
    _sysTimer = null;
  }
}

async function _sysTick() {
  _sysTimer = -1;  // mark in-flight so _syncSystemPoll doesn't double-start
  try {
    _renderSystem(await fetchSystem());
  } catch (_) { /* transient — keep last values */ }
  if (_sysVisible()) {
    _sysTimer = setTimeout(_sysTick, _SYS_POLL_MS);
  } else {
    _sysTimer = null;
  }
}

function _sysSet(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function _fmtUptime(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m ${s % 60}s`;
}

// level from percentage with warn/crit thresholds
function _lvl(v, warn, crit) { return v >= crit ? 'crit' : v >= warn ? 'warn' : 'ok'; }

function _setMeter(id, pct, valText, level) {
  const m = document.getElementById(id);
  if (!m) return;
  m.dataset.level = level;
  document.getElementById(`${id}-val`).textContent = valText;
  document.getElementById(`${id}-bar`).style.width = `${Math.max(0, Math.min(100, pct))}%`;
}

function _setDot(id, level) {
  const el = document.getElementById(id);
  if (el) el.className = 'sys-dot ' + (level || '');
}

const _sysLatency = [];

function _drawSpark() {
  const line = document.getElementById('sys-spark-line');
  if (!line) return;
  if (_sysLatency.length < 2) { line.setAttribute('points', ''); return; }
  const max = Math.max(..._sysLatency), min = Math.min(..._sysLatency);
  const span = Math.max(1, max - min);
  const step = 100 / (_SYS_SPARK_N - 1);
  const off = (_SYS_SPARK_N - _sysLatency.length) * step;
  line.setAttribute('points', _sysLatency
    .map((v, i) => `${(off + i * step).toFixed(1)},${(28 - ((v - min) / span) * 26).toFixed(1)}`)
    .join(' '));
}
const _SYS_SPARK_N = 30;

function _renderSystem(d) {
  const dash = v => (v === null || v === undefined) ? '—' : v;
  _sysSet('sys-ip', dash(d.ip));
  _sysSet('sys-uptime', _fmtUptime(d.app_uptime_s));

  // live badge
  const badge = document.getElementById('sys-live-badge');
  badge.classList.toggle('running', !!d.live.running);
  _sysSet('sys-live', d.live.running ? 'running' : 'idle');

  // memory (used = total - available)
  if (d.mem) {
    const used = d.mem.total_mb - d.mem.available_mb;
    const pct = used / d.mem.total_mb * 100;
    const lvl = d.mem.available_mb < _SYS_RAM_WARN_MB ? 'crit' : _lvl(pct, 75, 90);
    _setMeter('sys-ram', pct,
      `${(used / 1024).toFixed(1)} / ${(d.mem.total_mb / 1024).toFixed(1)} GB · ${d.mem.available_mb} MB free`, lvl);
  } else _setMeter('sys-ram', 0, '—', 'ok');
  _sysSet('sys-swap', d.swap_used_mb == null ? '—' : `${d.swap_used_mb} MB`);

  if (d.gpu_load_pct == null) _setMeter('sys-gpu', 0, '—', 'ok');
  else _setMeter('sys-gpu', d.gpu_load_pct, `${d.gpu_load_pct}%`, _lvl(d.gpu_load_pct, 90, 98));

  // temperatures — rebuild rows (small, static count)
  const temps = document.getElementById('sys-temps');
  temps.innerHTML = '';
  Object.entries(d.temps || {}).forEach(([name, c]) => {
    const m = document.createElement('div');
    m.className = 'sys-meter';
    m.dataset.level = c >= _SYS_TEMP_WARN_C ? 'crit' : c >= 65 ? 'warn' : 'ok';
    const head = document.createElement('div');
    head.className = 'sys-meter-head';
    const l = document.createElement('span'); l.className = 'sys-label'; l.textContent = name;
    const v = document.createElement('span'); v.className = 'sys-meter-val'; v.textContent = `${c} °C`;
    head.append(l, v);
    const bar = document.createElement('div'); bar.className = 'sys-bar';
    const fill = document.createElement('div'); fill.className = 'sys-bar-fill';
    fill.style.width = `${Math.max(0, Math.min(100, c))}%`;   // scale 0–100 °C
    bar.appendChild(fill);
    m.append(head, bar);
    temps.appendChild(m);
  });

  // runtime cards
  if (d.model) {
    _sysSet('sys-model', d.model.active_label || '—');
    _setDot('sys-model-dot', d.model.ready ? 'ok' : 'crit');
  } else { _sysSet('sys-model', '—'); _setDot('sys-model-dot', ''); }
  if (d.camera) {
    _sysSet('sys-camera', `${dash(d.camera.active_id)} · ${d.camera.ok ? 'streaming' : 'no frames'}`);
    _setDot('sys-camera-dot', d.camera.ok ? 'ok' : 'crit');
  } else { _sysSet('sys-camera', '—'); _setDot('sys-camera-dot', ''); }

  const ms = v => v == null ? '—' : `${v} ms`;
  _sysSet('sys-queue', String(d.live.queue_depth));
  _sysSet('sys-queue-peak', String(d.live.queue_peak));
  _sysSet('sys-latency-last', ms(d.live.last_latency_ms));
  _sysSet('sys-latency-avg', ms(d.live.avg_latency_ms));
  _sysSet('sys-cancelled', String(d.live.cancelled_count));
  _sysSet('sys-history', String(d.history_len));

  if (d.live.last_latency_ms != null) {
    _sysLatency.push(d.live.last_latency_ms);
    if (_sysLatency.length > _SYS_SPARK_N) _sysLatency.shift();
  }
  _drawSpark();
}
