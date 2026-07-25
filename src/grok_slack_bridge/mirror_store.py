from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Mirror:
    session_id: str
    cwd: str
    channel: str
    thread_ts: str
    enabled: bool = True
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    owner_user_id: str | None = None


class MirrorStore:
    """session_id → Slack thread mirror mapping."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.path = state_dir / "mirrors.json"
        self._lock = threading.RLock()
        self._mirrors: dict[str, Mirror] = {}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for key, value in (raw.get("mirrors") or {}).items():
            try:
                self._mirrors[key] = Mirror(**value)
            except TypeError:
                continue

    def _save(self) -> None:
        payload: dict[str, Any] = {
            "mirrors": {k: asdict(v) for k, v in self._mirrors.items()},
        }
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def get(self, session_id: str) -> Mirror | None:
        with self._lock:
            return self._mirrors.get(session_id)

    def get_enabled(self, session_id: str) -> Mirror | None:
        m = self.get(session_id)
        if m and m.enabled:
            return m
        return None

    def upsert(self, mirror: Mirror) -> Mirror:
        with self._lock:
            mirror.updated_at = _now_iso()
            self._mirrors[mirror.session_id] = mirror
            self._save()
            return mirror

    def disable(self, session_id: str | None = None) -> list[Mirror]:
        """Disable one session or all. Returns disabled mirrors."""
        with self._lock:
            disabled: list[Mirror] = []
            if session_id:
                m = self._mirrors.get(session_id)
                if m and m.enabled:
                    m.enabled = False
                    m.updated_at = _now_iso()
                    disabled.append(m)
            else:
                for m in self._mirrors.values():
                    if m.enabled:
                        m.enabled = False
                        m.updated_at = _now_iso()
                        disabled.append(m)
            if disabled:
                self._save()
            return disabled

    def list_enabled(self) -> list[Mirror]:
        with self._lock:
            return [m for m in self._mirrors.values() if m.enabled]

    def find_by_thread(self, channel: str, thread_ts: str) -> Mirror | None:
        with self._lock:
            for m in self._mirrors.values():
                if m.enabled and m.channel == channel and m.thread_ts == thread_ts:
                    return m
            return None
