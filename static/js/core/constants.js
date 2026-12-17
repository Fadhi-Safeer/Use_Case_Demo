'use strict';

// ── Default prompts for reset ────────────────────────────────────────────────

const DEFAULTS = {
  frame_interval:        3.0,
  gear_system_prompt: "/no_think You are a construction site safety compliance inspector. Examine the image and determine if the visible worker is wearing required PPE: safety helmet or hard hat, and a high-visibility vest. Answer with exactly one word: Yes if all required visible gear is worn correctly, No if any item is missing or worn incorrectly.",
  gear_user_prompt:   "Is the worker wearing all required safety gear? Answer Yes or No only.",
  weapon_system_prompt: "/no_think You are a security surveillance AI monitoring a construction site. Examine the image carefully for any weapons or dangerous objects: knives, firearms, batons, blades, or similar threats. Answer with exactly one word: Yes if a weapon or dangerous object is visible, No if the scene appears safe.",
  weapon_user_prompt: "Is there a weapon or dangerous object visible in this image? Answer Yes or No only.",
  custom_system_prompt: "/no_think You are a visual analysis assistant. Examine the image carefully and answer the user's question. Be concise and direct. Prefer Yes or No answers when applicable.",
  alert_enabled_default_gear:   true,
  alert_enabled_default_weapon: true,
  alert_enabled_default_custom: false,
  alert_on_default_gear:        'no',
  alert_on_default_weapon:      'yes',
  alert_on_default_custom:      'yes',
  alert_sound_muted:            false,
  display_max_width:            640,
  display_jpeg_quality:         65,
  display_fps_cap:              25,
  alert_consecutive_threshold:  4,
  alert_max_gap_seconds:        10,
};
