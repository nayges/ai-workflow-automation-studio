"""Command line: migrate, seed the fictional demo, create a real user, reset the e2e database."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from . import db
from .config import get_settings

BACKEND = Path(__file__).resolve().parents[1]


def migrate() -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")


def reset_demo(settings, confirm: str) -> int:
    """TRUNCATE every table and re-seed. Refused outside demo mode or when the typed database name does not match."""
    from sqlalchemy import text
    from . import models  # noqa: F401
    engine = db.get_engine()
    if settings.app_mode != "demo" or engine.url.database != confirm:
        print(f"refused: reset-demo needs APP_MODE=demo and --confirm-database {engine.url.database}", file=sys.stderr)
        return 1
    names = ", ".join(t.name for t in db.Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    print(f"reset {engine.url.database}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("seed")
    cu = sub.add_parser("create-user", help="Create a password user (password from WFSTUDIO_NEW_PASSWORD or prompt)")
    for a in ("--id", "--org", "--email", "--name", "--role"):
        cu.add_argument(a, required=True)
    rs = sub.add_parser("reset-demo", help="Wipe ALL data (demo mode only). Used by the e2e suite.")
    rs.add_argument("--confirm-database", required=True)
    args = p.parse_args(argv)
    settings = get_settings()
    migrate()
    if args.cmd == "migrate":
        print("migrated")
        return 0
    if args.cmd == "reset-demo":
        return reset_demo(settings, args.confirm_database)
    from .models import Organization, User
    from .security import hash_password
    from .services import seed
    with db.session_factory()() as s:
        if args.cmd == "seed":
            print(json.dumps({"created": seed.ensure_demo(s)}))
            return 0
        if args.cmd == "create-user":
            if s.get(Organization, args.org) is None:
                print("unknown organization", file=sys.stderr)
                return 1
            pw = os.environ.get("WFSTUDIO_NEW_PASSWORD") or getpass.getpass("Password: ")
            if len(pw) < 12:
                print("password must be at least 12 characters", file=sys.stderr)
                return 1
            s.add(User(id=args.id, org_id=args.org, email=args.email, name=args.name, role=args.role,
                       password_hash=hash_password(pw, settings.password_hash_iterations)))
            s.commit()
            print(json.dumps({"created": args.id}))
            return 0
    return 2  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
