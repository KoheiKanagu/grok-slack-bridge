from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from .config import Config

log = logging.getLogger(__name__)


@dataclass
class GrokResult:
    text: str
    session_id: str | None
    stop_reason: str | None
    raw: dict | None
    error: str | None = None
    returncode: int = 0


class GrokRunner:
    """Invoke `grok` headless and parse JSON output."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._procs: dict[str, subprocess.Popen[str]] = {}

    def is_busy(self, key: str | None = None) -> bool:
        with self._lock:
            if key is None:
                return bool(self._procs)
            return key in self._procs

    def cancel(self, key: str | None = None) -> bool:
        with self._lock:
            if key is None:
                targets = list(self._procs.values())
            else:
                proc = self._procs.get(key)
                targets = [proc] if proc is not None else []
        if not targets:
            return False
        ok = False
        for proc in targets:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                ok = True
            except OSError as exc:
                log.warning("cancel failed: %s", exc)
        return ok

    def run(
        self,
        *,
        prompt: str,
        cwd: Path,
        session_id: str | None,
        job_key: str,
    ) -> GrokResult:
        cwd = cwd.resolve()
        if not cwd.is_dir():
            return GrokResult(
                text="",
                session_id=session_id,
                stop_reason=None,
                raw=None,
                error=f"cwd does not exist or is not a directory: {cwd}",
                returncode=2,
            )

        # Prompt via file so shell-metacharacters and length are not issues.
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix="grok-slack-prompt-",
            suffix=".txt",
            delete=False,
        ) as tf:
            tf.write(prompt)
            prompt_path = tf.name

        cmd = [
            self.config.grok_bin,
            "--prompt-file",
            prompt_path,
            "--cwd",
            str(cwd),
            "--output-format",
            "json",
        ]
        if session_id:
            cmd.extend(["--resume", session_id])
        if self.config.grok_model:
            cmd.extend(["--model", self.config.grok_model])
        cmd.extend(self.config.grok_extra_args)

        env = os.environ.copy()
        # Avoid interactive prompts hanging the bridge.
        env.setdefault("CI", "1")
        # Stop hook would also mirror this turn — skip to avoid double-post to Slack.
        env["GROK_SLACK_MIRROR_SKIP"] = "1"

        log.info("running grok job_key=%s cwd=%s resume=%s", job_key, cwd, session_id)
        log.debug("cmd=%s", cmd)

        try:
            with self._lock:
                if job_key in self._procs:
                    return GrokResult(
                        text="",
                        session_id=session_id,
                        stop_reason=None,
                        raw=None,
                        error="this thread already has a running Grok job; wait or !cancel",
                        returncode=1,
                    )
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(cwd),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                self._procs[job_key] = proc

            stdout, stderr = proc.communicate()
            code = proc.returncode
        except FileNotFoundError:
            return GrokResult(
                text="",
                session_id=session_id,
                stop_reason=None,
                raw=None,
                error=f"grok binary not found: {self.config.grok_bin}",
                returncode=127,
            )
        except Exception as exc:  # noqa: BLE001 — surface any runner failure to Slack
            return GrokResult(
                text="",
                session_id=session_id,
                stop_reason=None,
                raw=None,
                error=f"failed to run grok: {exc}",
                returncode=1,
            )
        finally:
            with self._lock:
                self._procs.pop(job_key, None)
            try:
                os.unlink(prompt_path)
            except OSError:
                pass

        if code != 0 and not stdout.strip():
            err = (stderr or "").strip() or f"grok exited with code {code}"
            return GrokResult(
                text="",
                session_id=session_id,
                stop_reason=None,
                raw=None,
                error=err,
                returncode=code,
            )

        data, parse_error = _parse_json_output(stdout)
        if parse_error:
            # Fall back to raw stdout so the user still sees something.
            combined = stdout.strip()
            if stderr.strip():
                combined = (combined + "\n\n--- stderr ---\n" + stderr.strip()).strip()
            return GrokResult(
                text=combined or parse_error,
                session_id=session_id,
                stop_reason=None,
                raw=None,
                error=None if combined else parse_error,
                returncode=code,
            )

        if data.get("type") == "error":
            return GrokResult(
                text="",
                session_id=data.get("sessionId") or session_id,
                stop_reason=None,
                raw=data,
                error=str(data.get("message") or data),
                returncode=code or 1,
            )

        text = data.get("text") or ""
        # Include thought only if there is no user-facing text (rare).
        if not text and data.get("thought"):
            text = f"_(reasoning)_\n{data['thought']}"

        if code != 0 and stderr.strip():
            text = (text + "\n\n--- stderr ---\n" + stderr.strip()).strip()

        return GrokResult(
            text=text if text else "_(empty response)_",
            session_id=data.get("sessionId") or session_id,
            stop_reason=data.get("stopReason"),
            raw=data,
            error=None,
            returncode=code,
        )


def _parse_json_output(stdout: str) -> tuple[dict | None, str | None]:
    """Parse grok --output-format json, tolerating leading log noise."""
    text = stdout.strip()
    if not text:
        return None, "empty stdout from grok"

    # Fast path: whole stdout is one JSON object
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data, None
    except json.JSONDecodeError:
        pass

    # Find the last JSON object in stdout (logs may precede it)
    decoder = json.JSONDecoder()
    last_obj: dict | None = None
    idx = 0
    while idx < len(text):
        brace = text.find("{", idx)
        if brace < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, brace)
            if isinstance(obj, dict) and (
                "text" in obj or "sessionId" in obj or obj.get("type") == "error"
            ):
                last_obj = obj
            idx = end
        except json.JSONDecodeError:
            idx = brace + 1

    if last_obj is not None:
        return last_obj, None
    return None, "could not parse JSON from grok stdout"
