from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk.errors import SlackApiError

from .config import Config
from .grok_runner import GrokRunner
from .mirror_store import MirrorStore
from .session_store import SessionStore, ThreadSession
from .slack_post import add_reaction, post_text_to_thread, remove_reaction

log = logging.getLogger(__name__)

# Only Slack-side control command. Everything else is a normal Grok prompt.
CANCEL_RE = re.compile(r"^!cancel\s*$", re.IGNORECASE)


class Bridge:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.store = SessionStore(config.state_dir)
        self.mirrors = MirrorStore(config.state_dir)
        self.runner = GrokRunner(config)
        self._thread_locks: dict[str, threading.Lock] = {}
        self._meta_lock = threading.Lock()
        self._seen_events: dict[str, float] = {}

        self.app = App(token=config.slack_bot_token)
        self._register()

    def _register(self) -> None:
        app = self.app

        @app.event("message")
        def on_message(event, say, client, logger):  # noqa: ANN001
            self._handle_message(event, say, client, logger, from_mention=False)

        @app.event("app_mention")
        def on_mention(event, say, client, logger):  # noqa: ANN001
            self._handle_message(event, say, client, logger, from_mention=True)

    def run(self) -> None:
        self.config.state_dir.mkdir(parents=True, exist_ok=True)
        log.info(
            "starting Socket Mode bridge default_cwd=%s state=%s allowlist=%s",
            self.config.default_cwd,
            self.config.state_dir,
            ",".join(sorted(self.config.allowed_users)),
        )
        if not self.config.slack_app_token:
            raise SystemExit("SLACK_APP_TOKEN is required for serve")
        handler = SocketModeHandler(self.app, self.config.slack_app_token)
        handler.start()

    def _remember_event(self, event_ts: str) -> bool:
        """Return True if this event was already handled."""
        now = time.monotonic()
        with self._meta_lock:
            stale = [k for k, t in self._seen_events.items() if now - t > 120]
            for k in stale:
                del self._seen_events[k]
            if event_ts in self._seen_events:
                return True
            self._seen_events[event_ts] = now
            return False

    def _is_dm(self, event: dict) -> bool:
        if event.get("channel_type") == "im":
            return True
        channel = event.get("channel") or ""
        return channel.startswith("D")

    def _should_accept(self, event: dict, *, from_mention: bool) -> bool:
        if from_mention:
            return True
        if self._is_dm(event):
            return True
        # Channel: only thread replies for known remote/session threads
        thread_ts = event.get("thread_ts")
        ts = event.get("ts")
        channel = event.get("channel")
        if not thread_ts or not channel or thread_ts == ts:
            return False
        if self.store.get(channel, thread_ts) is not None:
            return True
        self.mirrors = MirrorStore(self.config.state_dir)
        return self.mirrors.find_by_thread(channel, thread_ts) is not None

    def _thread_owner(self, channel: str, thread_ts: str) -> str | None:
        """Slack user id (U…) that owns this thread, if known."""
        sess = self.store.get(channel, thread_ts)
        if sess and sess.owner_user_id and sess.owner_user_id.startswith("U"):
            return sess.owner_user_id
        self.mirrors = MirrorStore(self.config.state_dir)
        mirror = self.mirrors.find_by_thread(channel, thread_ts)
        if mirror and mirror.owner_user_id and mirror.owner_user_id.startswith("U"):
            return mirror.owner_user_id
        return None

    def _handle_message(
        self,
        event: dict,
        say,  # noqa: ANN001
        client,  # noqa: ANN001
        logger,  # noqa: ANN001
        *,
        from_mention: bool = False,
    ) -> None:
        if event.get("bot_id") or event.get("subtype") in {
            "bot_message",
            "message_changed",
            "message_deleted",
            "channel_join",
            "channel_leave",
            "message_replied",
        }:
            return

        user = event.get("user")
        if not user:
            return

        channel = event.get("channel")
        ts = event.get("ts")
        if not channel or not ts:
            return

        if not self._should_accept(event, from_mention=from_mention):
            return

        if self._remember_event(ts):
            return

        if not self.config.is_user_allowed(user):
            say(
                text=(
                    "このボットを使う権限がありません"
                    "（`SLACK_ALLOWED_USERS` を確認してください）。"
                ),
                thread_ts=event.get("thread_ts") or ts,
            )
            return

        thread_ts = event.get("thread_ts") or ts
        owner = self._thread_owner(channel, thread_ts)
        if owner and owner != user:
            say(
                text=f"このスレッドのオーナーは <@{owner}> のみ操作できます。",
                thread_ts=thread_ts,
            )
            return

        text = (event.get("text") or "").strip()
        text = re.sub(r"<@[^>]+>", "", text).strip()

        job_key = SessionStore.make_key(channel, thread_ts)
        message_ts = ts

        if not text:
            return

        if CANCEL_RE.match(text):
            if self.runner.cancel(job_key):
                say(text="実行中の Grok を中断しました。", thread_ts=thread_ts)
            else:
                say(
                    text="このスレッドで実行中のジョブはありません。",
                    thread_ts=thread_ts,
                )
            return

        self._dispatch_grok(
            prompt=text,
            user=user,
            channel=channel,
            thread_ts=thread_ts,
            message_ts=message_ts,
            job_key=job_key,
            say=say,
            client=client,
        )

    def _lock_for(self, job_key: str) -> threading.Lock:
        with self._meta_lock:
            lock = self._thread_locks.get(job_key)
            if lock is None:
                lock = threading.Lock()
                self._thread_locks[job_key] = lock
            return lock

    def _dispatch_grok(
        self,
        *,
        prompt: str,
        user: str,
        channel: str,
        thread_ts: str,
        message_ts: str,
        job_key: str,
        say,  # noqa: ANN001
        client,  # noqa: ANN001
    ) -> None:
        lock = self._lock_for(job_key)
        if lock.locked() or self.runner.is_busy(job_key):
            say(
                text=(
                    "このスレッドはまだ実行中です。"
                    "終わるまで待つか `!cancel` してください。"
                ),
                thread_ts=thread_ts,
            )
            return

        def worker() -> None:
            with lock:
                self._run_and_reply(
                    prompt=prompt,
                    user=user,
                    channel=channel,
                    thread_ts=thread_ts,
                    message_ts=message_ts,
                    job_key=job_key,
                    say=say,
                    client=client,
                )

        threading.Thread(target=worker, name=f"grok-{job_key}", daemon=True).start()

    def _run_and_reply(
        self,
        *,
        prompt: str,
        user: str,
        channel: str,
        thread_ts: str,
        message_ts: str,
        job_key: str,
        say,  # noqa: ANN001
        client,  # noqa: ANN001
    ) -> None:
        self.mirrors = MirrorStore(self.config.state_dir)
        mirror = self.mirrors.find_by_thread(channel, thread_ts)
        sess = self.store.get(channel, thread_ts)

        if sess is None and mirror is not None:
            sess = ThreadSession(
                channel=channel,
                thread_ts=thread_ts,
                session_id=mirror.session_id,
                cwd=mirror.cwd,
                owner_user_id=mirror.owner_user_id or user,
            )
            self.store.upsert(sess)

        if sess is None:
            cwd = self.config.default_cwd
            session_id = None
            self.store.upsert(
                ThreadSession(
                    channel=channel,
                    thread_ts=thread_ts,
                    session_id=None,
                    cwd=str(cwd),
                    owner_user_id=user,
                    message_count=0,
                )
            )
        else:
            cwd = Path(sess.cwd)
            session_id = sess.session_id
            if session_id is None and mirror is not None:
                session_id = mirror.session_id
                cwd = Path(mirror.cwd)

        def react(name: str) -> None:
            add_reaction(client, channel=channel, timestamp=message_ts, name=name)

        def unreact(name: str) -> None:
            remove_reaction(client, channel=channel, timestamp=message_ts, name=name)

        react("hourglass_flowing_sand")

        status_msg = say(
            text=(
                f"⏳ Grok 実行中…\n"
                f"• cwd: `{cwd}`\n"
                f"• session: `{session_id or 'new'}`"
            ),
            thread_ts=thread_ts,
        )
        status_ts = (status_msg or {}).get("ts")

        result = self.runner.run(
            prompt=prompt,
            cwd=Path(cwd),
            session_id=session_id,
            job_key=job_key,
        )

        unreact("hourglass_flowing_sand")

        if result.session_id:
            self.store.set_session_id(
                channel, thread_ts, result.session_id, result.stop_reason
            )
        self.store.bump_message(channel, thread_ts)

        if status_ts:
            try:
                client.chat_delete(channel=channel, ts=status_ts)
            except SlackApiError:
                pass

        if result.error and not result.text:
            react("x")
            say(
                text=f"❌ *Grok error*\n```{result.error[:3500]}```",
                thread_ts=thread_ts,
            )
            return

        react("white_check_mark")

        body = result.text
        if result.error:
            body = f"{body}\n\n⚠️ {result.error[:500]}"

        self._post_response(
            client=client,
            channel=channel,
            thread_ts=thread_ts,
            text=body,
        )

    def _post_response(
        self,
        *,
        client,  # noqa: ANN001
        channel: str,
        thread_ts: str,
        text: str,
    ) -> None:
        try:
            first_ts = post_text_to_thread(
                client,
                config=self.config,
                channel=channel,
                thread_ts=thread_ts,
                text=text,
            )
            if first_ts:
                add_reaction(
                    client,
                    channel=channel,
                    timestamp=first_ts,
                    name="white_check_mark",
                )
        except SlackApiError as exc:
            log.error("post_text_to_thread failed: %s", exc)
            try:
                client.chat_postMessage(
                    channel=channel,
                    thread_ts=thread_ts,
                    text=f"投稿に失敗しました: `{exc.response.get('error')}`",
                )
            except SlackApiError:
                pass
