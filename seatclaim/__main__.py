"""Initialize workshops without starting the HTTP server."""
import argparse
import sqlite3

from seatclaim import db


def main():
    parser = argparse.ArgumentParser(description="Seatclaim workshop management")
    subcommands = parser.add_subparsers(dest="command", required=True)
    init = subcommands.add_parser("init-workshop")
    init.add_argument("workshop_id")
    init.add_argument("--capacity", required=True, type=int)
    args = parser.parse_args()
    try:
        db.init_workshop(db.db_path(), args.workshop_id, args.capacity)
    except (ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(f"Workshop {args.workshop_id} initialized (capacity {args.capacity})")


if __name__ == "__main__":
    main()
