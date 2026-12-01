"""`blackbox-server`: run the collector and the UI."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from blackbox.server.app import create_app

DEFAULT_UI = Path(__file__).resolve().parents[3] / "web" / "dist"


def main() -> None:
    parser = argparse.ArgumentParser(description="blackbox collector and UI")
    parser.add_argument("--db", default="blackbox.db", help="SQLite file (default: blackbox.db)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7700)
    parser.add_argument("--ui", default=str(DEFAULT_UI), help="built web UI directory")
    args = parser.parse_args()
    uvicorn.run(create_app(args.db, args.ui), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
