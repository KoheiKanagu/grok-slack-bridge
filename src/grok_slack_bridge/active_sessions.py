from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class ActiveSession:
    session_id: str
    pid: int | None
    cwd: str
    opened_at: str | None

    @property
    def opened_sort_key(self) -> str:
        return self.opened_at or ""


def grok_home() -> Path:
    return Path(os.environ.get("GROK_HOME", Path.home() / ".grok")).expanduser()


def read_active_sessions(path: Path | None = None) -> list[ActiveSession]:
    p = path or (grok_home() / "active_sessions.json")
    if not p.exists():
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[ActiveSession] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        sid = item.get("session_id")
        if not sid:
            continue
        out.append(
            ActiveSession(
                session_id=str(sid),
                pid=int(item["pid"]) if item.get("pid") is not None else None,
                cwd=str(item.get("cwd") or ""),
                opened_at=str(item["opened_at"]) if item.get("opened_at") else None,
            )
        )
    return out


def pick_active_session(
    *,
    cwd: Path | None = None,
    session_id: str | None = None,
) -> ActiveSession | None:
    """Pick a live TUI session. Prefer exact session_id, then cwd match, then newest."""
    sessions = read_active_sessions()
    if not sessions:
        return None
    if session_id:
        for s in sessions:
            if s.session_id == session_id:
                return s
        return None
    if cwd is not None:
        cwd_res = cwd.resolve()
        matched = [s for s in sessions if s.cwd and Path(s.cwd).resolve() == cwd_res]
        if matched:
            return max(matched, key=lambda s: s.opened_sort_key)
    return max(sessions, key=lambda s: s.opened_sort_key)


def process_alive(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
