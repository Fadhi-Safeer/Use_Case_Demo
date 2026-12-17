import threading
import time
from pathlib import Path


class AlertManager:

    def __init__(
        self,
        consecutive_threshold: int = 4,
        max_gap_seconds: float = 10.0,
        sound_path: str = "assets/alert.wav",
    ):
        if not isinstance(consecutive_threshold, int) or consecutive_threshold < 2:
            raise ValueError("consecutive_threshold must be an integer >= 2")
        if not isinstance(max_gap_seconds, (int, float)) or max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds must be a positive number")
        sound_file = Path(sound_path)
        if not sound_file.exists():
            raise FileNotFoundError(f"Alert sound not found: {sound_path}")

        self.threshold = consecutive_threshold
        self.max_gap = max_gap_seconds
        self.sound_path = str(sound_file)
        self._lock = threading.Lock()
        self._streak: int = 0
        self._last_threat_ts: float | None = None

    def update(self, is_threat: bool) -> bool:
        now = time.monotonic()
        triggered = False

        with self._lock:
            if is_threat:
                if self._last_threat_ts is not None:
                    gap = now - self._last_threat_ts
                    if gap > self.max_gap:
                        self._streak = 0
                self._streak += 1
                self._last_threat_ts = now
                if self._streak >= self.threshold:
                    triggered = True
            else:
                self._streak = 0
                self._last_threat_ts = None

        return triggered

    def configure(self, consecutive_threshold: int, max_gap_seconds: float) -> None:
        """Update sensitivity. Call only between sessions (at /start_live)."""
        if not isinstance(consecutive_threshold, int) or isinstance(consecutive_threshold, bool) or consecutive_threshold < 2:
            raise ValueError("consecutive_threshold must be an integer >= 2")
        if not isinstance(max_gap_seconds, (int, float)) or max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds must be a positive number")
        with self._lock:
            self.threshold = consecutive_threshold
            self.max_gap = float(max_gap_seconds)

    def reset(self) -> None:
        """Clear streak state — call at session start/stop so a streak never
        carries across sessions."""
        with self._lock:
            self._streak = 0
            self._last_threat_ts = None
