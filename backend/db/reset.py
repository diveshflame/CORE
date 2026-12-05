"""Destructive database reset-to-seed script for C.O.R.E.

Drops all tables, recreates schema, and re-runs the idempotent seed dataset.
Requires explicit ``--yes`` flag to prevent accidental execution.

Run from repository root:
    python -m backend.db.reset --yes
"""

from __future__ import annotations

import argparse
import sys

from backend.db.models import Base
from backend.db.seed import seed_all
from backend.db.session import SessionLocal, engine, init_db


def reset_to_seed() -> dict[str, int]:
    """Drop all tables, recreate schema, and seed fresh simulated factory data."""
    Base.metadata.drop_all(bind=engine)
    init_db()
    with SessionLocal() as session:
        return seed_all(session)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="DESTRUCTIVE: Drop all C.O.R.E. database tables and re-seed from scratch."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm destructive reset of all database tables.",
    )
    args = parser.parse_args(argv)
    if not args.yes:
        print(
            "Refusing to run destructive reset without --yes flag.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    counts = reset_to_seed()
    summary = ", ".join(f"{table}={count}" for table, count in counts.items())
    print(f"Reset and re-seeded C.O.R.E. database successfully: {summary}")


if __name__ == "__main__":
    main()
