'use strict';

async function fetchStatus() {
  const r = await fetch('/status');
  return r.json();
}

async function fetchHistory() {
  const r = await fetch('/history');
  return r.json();
}

async function fetchSettings() {
  const r = await fetch('/settings');
  return r.json();
}

async function postSettings(data) {
  const r = await fetch('/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  return r.json();
}

/**
 * @param {string}  useCase      - 'gear' | 'weapon' | 'custom'
 * @param {string}  prompt       - user prompt (only used for 'custom')
 * @param {number}  interval     - seconds between frames
 * @param {boolean} alertEnabled - whether alerts fire
 * @param {boolean} alertOnYes   - true = "Yes" triggers alert; false = "No" triggers alert
 */
async function startLive(useCase, prompt, interval, alertEnabled, alertOnYes) {
  const r = await fetch('/start_live', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      use_case: useCase,
      prompt,
      interval_seconds: interval,
      alert_enabled: alertEnabled,
      alert_on_yes:  alertOnYes,
    }),
  });
  return r.json();
}

async function stopLive() {
  const r = await fetch('/stop_live', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  return r.json();
}

async function fetchActiveModel() {
  const r = await fetch('/settings/model');
  return r.json();
}

async function postActiveModel(model_id) {
  const r = await fetch('/settings/model', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model_id }),
  });
  return r.json();
}

async function improvePrompt(rawPrompt) {
  const r = await fetch('/improve_prompt', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt: rawPrompt }),
  });
  const data = await r.json();
  if (data.error) throw new Error(data.error);
  return data.improved_prompt;
}
