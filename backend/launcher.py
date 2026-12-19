"""PyInstaller entry point. Explicit imports keep hidden-import discovery simple."""

from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
