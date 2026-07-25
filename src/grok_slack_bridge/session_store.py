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
class ThreadSession:
    channel: str
    thread_ts: str
    session_id: str | None
    cwd: str
    owner_user_id: str
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    last_stop_reason: str | None = None
    message_count: int = 0

    @property
    def key(self) -> str:
        return f"{self.channel}:{self.thread_ts}"


class SessionStore:
    """JSON-backed map from Slack thread → Grok session."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.path = state_dir / "sessions.json"
        self._lock = threading.RLock()
        self._threads: dict[str, ThreadSession] = {}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        threads = raw.get("threads", {})
        for key, value in threads.items():
            self._threads[key] = ThreadSession(**value)

    def _save(self) -> None:
        payload: dict[str, Any] = {
            "threads": {k: asdict(v) for k, v in self._threads.items()},
        }
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(self.path)

    @staticmethod
    def make_key(channel: str, thread_ts: str) -> str:
        return f"{channel}:{thread_ts}"

    def get(self, channel: str, thread_ts: str) -> ThreadSession | None:
        with self._lock:
            return self._threads.get(self.make_key(channel, thread_ts))

    def upsert(self, session: ThreadSession) -> ThreadSession:
        with self._lock:
            session.updated_at = _now_iso()
            self._threads[session.key] = session
            self._save()
            return session

    def set_session_id(
        self, channel: str, thread_ts: str, session_id: str, stop_reason: str | None
    ) -> None:
        with self._lock:
            key = self.make_key(channel, thread_ts)
            current = self._threads.get(key)
            if not current:
                return
            current.session_id = session_id
            current.last_stop_reason = stop_reason
            current.updated_at = _now_iso()
            self._save()

    def bump_message(self, channel: str, thread_ts: str) -> None:
        with self._lock:
            key = self.make_key(channel, thread_ts)
            current = self._threads.get(key)
            if not current:
                return
            current.message_count += 1
            current.updated_at = _now_iso()
            self._save()
