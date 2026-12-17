'use strict';

async function getJSON(url) {
  const r = await fetch(url);
  return r.json();
}

async function postJSON(url, body) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return r.json();
}

async function fetchStatus() {
  return getJSON('/status');
}

async function fetchHistory() {
  return getJSON('/history');
}

async function fetchSettings() {
  return getJSON('/settings');
}

async function postSettings(data) {
  return postJSON('/settings', data);
}

/**
 * @param {string}  useCase      - 'gear' | 'weapon' | 'custom'
 * @param {string}  prompt       - user prompt (only used for 'custom')
 * @param {number}  interval     - seconds between frames
 * @param {boolean} alertEnabled - whether alerts fire
 * @param {boolean} alertOnYes   - true = "Yes" triggers alert; false = "No" triggers alert
 */
async function startLive(useCase, prompt, interval, alertEnabled, alertOnYes) {
  return postJSON('/start_live', {
    use_case: useCase,
    prompt,
    interval_seconds: interval,
    alert_enabled: alertEnabled,
    alert_on_yes:  alertOnYes,
  });
}

async function stopLive() {
  return postJSON('/stop_live', {});
}

async function fetchActiveModel() {
  return getJSON('/settings/model');
}

async function postActiveModel(model_id) {
  return postJSON('/settings/model', { model_id });
}

async function fetchModelParams(model_id) {
  return getJSON('/settings/model-params?model_id=' + encodeURIComponent(model_id));
}

async function postModelParams(model_id, params, reset) {
  const body = reset ? { model_id, reset: true } : { model_id, params };
  return postJSON('/settings/model-params', body);
}

async function fetchActiveCamera() {
  return getJSON('/settings/camera');
}

async function fetchCameraHealth(camera_id) {
  return getJSON('/settings/camera/healthcheck?camera_id=' + encodeURIComponent(camera_id));
}

async function postActiveCamera(camera_id) {
  return postJSON('/settings/camera', { camera_id });
}

async function fetchSystem() {
  return getJSON('/system');
}

async function improvePrompt(rawPrompt) {
  const data = await postJSON('/improve_prompt', { prompt: rawPrompt });
  if (data.error) throw new Error(data.error);
  return data.improved_prompt;
}

async function fetchPipeline() {
  return getJSON('/settings/pipeline');
}

async function postPipeline(body) {
  return postJSON('/settings/pipeline', body);
}
