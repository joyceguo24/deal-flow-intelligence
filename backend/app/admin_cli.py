"""Operator commands. Firms are created by the operator, not by sign-up.

python -m app.admin_cli create-firm "Example Ventures" --admin-email a@x.test --admin-name "A"
    (the password is read from ADMIN_PASSWORD, never from the command line)
python -m app.admin_cli seed       # SEED_ADMIN_EMAIL / SEED_ADMIN_PASSWORD; safe to repeat
python -m app.admin_cli list-firms
"""

import argparse
import os
import sys
from decimal import Decimal

from sqlalchemy import select

from app.config import get_settings
from app.db import session_scope
from app.models import Firm, User
from app.services.firms import FirmConfigError, create_firm, create_user


def _create(name: str, email: str, admin_name: str, password: str) -> str:
    with session_scope() as db:
        if db.scalar(select(User.id).where(User.email == email.lower())) is not None:
            return f"A user {email} already exists; nothing created."
        budget = Decimal(str(get_settings().default_monthly_budget_usd))
        firm = create_firm(db, name, monthly_budget_usd=budget)
        create_user(db, firm.id, email=email, name=admin_name, role="admin", password=password)
        return (
            f"Created firm {firm.name} ({firm.id}) with admin {email}.\n"
            f"Intake address: deals+{firm.inbound_token}@{get_settings().inbound_email_domain}"
        )


def _cmd_create(args: argparse.Namespace) -> str:
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        raise FirmConfigError("Set ADMIN_PASSWORD in the environment.")
    return _create(args.name, args.admin_email, args.admin_name, password)


def _cmd_seed(_: argparse.Namespace) -> str:
    settings = get_settings()
    email, password = settings.seed_admin_email, settings.seed_admin_password
    if not email or not password:
        return "SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD are not set; nothing to seed."
    return _create(settings.seed_firm_name, email, "Admin", password)


def _cmd_list(_: argparse.Namespace) -> str:
    with session_scope() as db:
        firms = db.scalars(select(Firm).order_by(Firm.created_at)).all()
        return "\n".join(f"{f.id}  {f.name}" for f in firms) or "No firms."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.admin_cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-firm")
    create.add_argument("name")
    create.add_argument("--admin-email", required=True)
    create.add_argument("--admin-name", default="Admin")
    create.set_defaults(handler=_cmd_create)
    commands.add_parser("seed").set_defaults(handler=_cmd_seed)
    commands.add_parser("list-firms").set_defaults(handler=_cmd_list)
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(args.handler(args) + "\n")
    except FirmConfigError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
