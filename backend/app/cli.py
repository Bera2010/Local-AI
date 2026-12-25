from __future__ import annotations

import argparse
import getpass
import sys

from app.config import get_settings
from app.db import backup_db, connect, init_db
from app.security.auth import create_invite, set_credential


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local AI Studio Admin CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db", help="Initialize SQLite database and seed models")

    creds = sub.add_parser("set-credentials", help="Set user passcode and/or admin password")
    creds.add_argument("--role", choices=["user", "admin"], required=True)
    creds.add_argument("--secret", help="Secret value (omit to prompt securely)")

    inv = sub.add_parser("create-invite", help="Create a one-time or limited invite code")
    inv.add_argument("--label", required=True)
    inv.add_argument("--max-uses", type=int, default=1)
    inv.add_argument("--expires-hours", type=int, default=72)

    sub.add_parser("backup-db", help="Create an online SQLite backup")

    args = parser.parse_args(argv)
    settings = get_settings()
    init_db(settings)

    if args.cmd == "init-db":
        print(f"Database initialized at {settings.db_path}")
        return 0

    conn = connect(settings)
    try:
        if args.cmd == "set-credentials":
            secret = args.secret or getpass.getpass(f"Enter new {args.role} secret: ")
            set_credential(conn, args.role, secret)
            print(f"Updated credentials for role='{args.role}'.")
            return 0

        if args.cmd == "create-invite":
            raw_code, row = create_invite(
                conn,
                label=args.label,
                max_uses=args.max_uses,
                expires_hours=args.expires_hours,
            )
            print(f"Invite created: id={row['id']} label={row['label']} max_uses={row['max_uses']}")
            print(f"CODE (shown once): {raw_code}")
            return 0

        if args.cmd == "backup-db":
            filename, size = backup_db(settings)
            print(f"Backup created: {filename} ({size} bytes)")
            return 0
    finally:
        conn.close()
    return 1


if __name__ == "__main__":
    sys.exit(main())
