from pathlib import Path

# ── Infrastructure constants ────────────────────────────────────────────────

LLAMA_SERVER_URL  = "http://127.0.0.1:8080"
APP_HOST          = "0.0.0.0"
APP_PORT          = 8000
INFERENCE_TIMEOUT = 30
MODELS_JSON       = Path(__file__).parent.parent / "models.json"

# ── Alert thresholds ─────────────────────────────────────────────────────────

ALERT_CONSECUTIVE_THRESHOLD: int   = 4
ALERT_MAX_GAP_SECONDS:       float = 10.0
ALERT_SOUND_PATH:            str   = "assets/alert.wav"

# ── Prompt defaults ──────────────────────────────────────────────────────────

_GEAR_SYSTEM = (
    "/no_think You are a construction site safety compliance inspector. "
    "Examine the image. If no worker is visible, answer No. "
    "If a worker is visible, check for a safety helmet or hard hat AND "
    "high-visibility vest. Answer Yes only if both are clearly worn. "
    "Answer No if either is missing, worn incorrectly, or if you are unsure. "
)

_GEAR_USER = "Is the worker wearing all required safety gear? Answer Yes or No only."

_WEAPON_SYSTEM = (
    "/no_think You are a security surveillance AI monitoring a construction site. "
    "Examine the image carefully for any weapons or dangerous objects: "
    "knives, firearms, batons, blades, or similar threats. "
    "Answer with exactly one word: Yes if a weapon or dangerous object is visible, "
    "No if the scene appears safe."
)

_WEAPON_USER = "Is there a weapon or dangerous object visible in this image? Answer Yes or No only."

_CUSTOM_SYSTEM = (
    "/no_think You are a visual analysis assistant. "
    "Examine the image carefully "
    "Respond with only the detected item or object names if clearly present, or NONE if not detected or unsure."
    "List detected items separated by commas, no explanation, no sentences."
)

# ── Settings dict ────────────────────────────────────────────────────────────

_settings = {
    "num_predict":              512,
    "max_image_size":           320,
    "frame_interval":           2.0,
    # Per-use-case prompts
    "gear_system_prompt":       _GEAR_SYSTEM,
    "gear_user_prompt":         _GEAR_USER,
    "weapon_system_prompt":     _WEAPON_SYSTEM,
    "weapon_user_prompt":       _WEAPON_USER,
    "custom_system_prompt":     _CUSTOM_SYSTEM,
    # Display feed (dimming) — no resize by default; user opts in via Settings
    "display_max_width":        640,
    "display_jpeg_quality":     65,
    "display_fps_cap":          25,
    # Alert defaults (applied to per-session controls on load/start)
    "alert_enabled_default_gear":   True,
    "alert_enabled_default_weapon": True,
    "alert_enabled_default_custom": False,
    "alert_on_default_gear":        "no",
    "alert_on_default_weapon":      "yes",
    "alert_on_default_custom":      "yes",
    "alert_sound_muted":            False,
}


def cfg(key):
    return _settings[key]


def update_cfg(key, value):
    _settings[key] = value


# ── Use-case map ─────────────────────────────────────────────────────────────

_USE_CASES = {
    "gear": {
        "system_key": "gear_system_prompt",
        "user_key":   "gear_user_prompt",
        "fixed_user": True,   # user prompt comes from settings, not request body
    },
    "weapon": {
        "system_key": "weapon_system_prompt",
        "user_key":   "weapon_user_prompt",
        "fixed_user": True,
    },
    "custom": {
        "system_key": "custom_system_prompt",
        "user_key":   None,
        "fixed_user": False,  # user prompt comes from request body
    },
}
