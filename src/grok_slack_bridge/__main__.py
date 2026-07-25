from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from .envutil import load_project_env


def _setup_logging() -> None:
    level_name = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level_name, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def cmd_serve(_args: argparse.Namespace) -> int:
    from .config import Config
    from .slack_app import Bridge

    config = Config.from_env(require_app_token=True)
    if config.allow_all_users:
        logging.getLogger(__name__).warning(
            "ALLOW_ALL_USERS=1 — any workspace member can drive Grok on this host"
        )
    if "--always-approve" in config.grok_extra_args or any(
        a.startswith("bypassPermissions") or a == "--yolo" for a in config.grok_extra_args
    ):
        logging.getLogger(__name__).warning(
            "GROK_EXTRA_ARGS enables unattended tool approval — "
            "Slack messages can run tools on this machine"
        )
    if not config.remote_channel:
        logging.getLogger(__name__).warning(
            "SLACK_REMOTE_CHANNEL is unset — `remote on` will fail until set"
        )
    Bridge(config).run()
    return 0


def cmd_remote_on(args: argparse.Namespace) -> int:
    from .config import Config
    from .remote import RemoteError, remote_on

    config = Config.from_env(require_app_token=False)
    cwd = Path(args.cwd).expanduser().resolve() if args.cwd else Path.cwd()
    try:
        mirror = remote_on(
            config,
            session_id=args.session_id,
            cwd=cwd,
        )
    except RemoteError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"remote ON\n"
        f"  session: {mirror.session_id}\n"
        f"  cwd:     {mirror.cwd}\n"
        f"  slack:   channel={mirror.channel} thread_ts={mirror.thread_ts}"
    )
    return 0


def cmd_remote_off(args: argparse.Namespace) -> int:
    from .config import Config
    from .remote import remote_off

    config = Config.from_env(require_app_token=False)
    disabled = remote_off(config, session_id=args.session_id)
    if not disabled:
        print("remote: nothing was enabled")
        return 0
    for m in disabled:
        print(f"remote OFF  session={m.session_id}")
    return 0


def cmd_remote_status(_args: argparse.Namespace) -> int:
    from .config import Config
    from .remote import remote_status

    config = Config.from_env(require_app_token=False)
    mirrors = remote_status(config)
    if not mirrors:
        print("remote: no active mirrors")
        return 0
    for m in mirrors:
        print(
            f"ON  session={m.session_id}\n"
            f"    cwd={m.cwd}\n"
            f"    channel={m.channel} thread_ts={m.thread_ts}"
        )
    return 0


def cmd_grok(args: argparse.Namespace) -> int:
    """Launch grok with GROK_SLACK_REMOTE=1 so SessionStart enables mirror."""
    import shutil

    from .config import Config

    # Prefer configured binary; fall back to PATH
    try:
        config = Config.from_env(require_app_token=False)
        grok_bin = config.grok_bin
    except SystemExit:
        grok_bin = os.environ.get("GROK_BIN", "grok")

    if not os.path.isabs(grok_bin) and not shutil.which(grok_bin):
        # common install location
        home_grok = Path.home() / ".grok" / "bin" / "grok"
        if home_grok.is_file():
            grok_bin = str(home_grok)

    env = os.environ.copy()
    env["GROK_SLACK_REMOTE"] = "1"
    # Re-exec as grok — replace this process
    argv = [grok_bin, *args.grok_args]
    logging.getLogger(__name__).info("exec %s (GROK_SLACK_REMOTE=1)", " ".join(argv))
    os.execvpe(grok_bin, argv, env)
    return 1  # unreachable


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="grok-slack-bridge",
        description="Grok ↔ Slack bridge (remote mirror + Socket Mode bot)",
    )
    sub = p.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Run Socket Mode bridge (default)")
    serve.set_defaults(func=cmd_serve)

    remote = sub.add_parser("remote", help="Control PC-session → Slack mirroring")
    remote_sub = remote.add_subparsers(dest="remote_cmd", required=True)

    on = remote_sub.add_parser("on", help="Mirror the current (or given) Grok session to Slack")
    on.add_argument("--session-id", help="Grok session UUID (default: active TUI session)")
    on.add_argument(
        "--cwd",
        help="Working directory to match / use (default: process cwd)",
    )
    on.set_defaults(func=cmd_remote_on)

    off = remote_sub.add_parser("off", help="Stop mirroring")
    off.add_argument("--session-id", help="Only disable this session (default: all)")
    off.set_defaults(func=cmd_remote_off)

    st = remote_sub.add_parser("status", help="Show active mirrors")
    st.set_defaults(func=cmd_remote_status)

    grok = sub.add_parser(
        "grok",
        help="Start grok with Slack remote auto-enabled (pass through all grok flags)",
    )
    grok.add_argument(
        "grok_args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded to grok (use -- before flags if needed)",
    )
    grok.set_defaults(func=cmd_grok)

    return p


def main(argv: list[str] | None = None) -> None:
    load_project_env()
    _setup_logging()

    argv = list(sys.argv[1:] if argv is None else argv)
    # Default subcommand: serve (backward compatible)
    if not argv or argv[0].startswith("-"):
        argv = ["serve", *argv]

    # `grok-slack-bridge grok --resume x` — strip a lone leading -- from remainder
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "command", None) == "grok" and args.grok_args[:1] == ["--"]:
        args.grok_args = args.grok_args[1:]

    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        raise SystemExit(2)
    raise SystemExit(func(args))


if __name__ == "__main__":
    main()
