from __future__ import annotations

import argparse
import asyncio
import json
import sys

from alembic import command
from alembic.config import Config

from vpn_bot.config import load_settings
from vpn_bot.db.session import init_db


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vpn-bot", description="Telegram VPN sales bot")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="Run the bot")
    run.add_argument("--mode", choices=("polling", "webhook"), default=None)

    db = commands.add_parser("db", help="Database operations")
    db.add_argument("action", choices=("upgrade",))

    commands.add_parser("healthcheck", help="Print machine-readable configuration health")
    return parser


def _db_upgrade() -> None:
    settings = load_settings(load_env_file=True)
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", settings.db_url)
    command.upgrade(config, "head")
    asyncio.run(init_db(settings))


def _healthcheck() -> int:
    settings = load_settings(load_env_file=True)
    payload = {
        "ok": True,
        "environment": settings.env,
        "database_configured": bool(settings.db_url),
        "telegram_configured": settings.has_telegram_token,
        "provisioner": settings.provisioner,
        "three_x_ui_configured": settings.has_three_x_ui_credentials,
        "update_mode": settings.update_mode,
    }
    print(json.dumps(payload, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    if args.command == "db":
        _db_upgrade()
        return
    if args.command == "healthcheck":
        raise SystemExit(_healthcheck())
    if args.command == "run":
        if args.mode:
            # main reads the setting; the CLI override is intentionally process-local.
            import os

            os.environ["VPN_BOT_UPDATE_MODE"] = args.mode
        from vpn_bot.main import main as run_main

        run_main()
        return
    raise SystemExit(2)


if __name__ == "__main__":  # pragma: no cover
    main(sys.argv[1:])
