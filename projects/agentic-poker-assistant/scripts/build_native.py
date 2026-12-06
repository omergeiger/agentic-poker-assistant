"""Compile src/poker_assistant/native/equity_core.c into data/bin/equity_core. Run: .venv/bin/python scripts/build_native.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from poker_assistant.native_build import build_native  # noqa: E402


def main() -> int:
    try:
        out = build_native()
    except RuntimeError as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        return 1
    print(f"built {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
