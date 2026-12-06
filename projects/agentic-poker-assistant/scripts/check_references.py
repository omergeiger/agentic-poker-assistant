"""Compare generated tables to independent reference values (data/tables/REFERENCES.md). Exit non-zero on any miss.
Usage: .venv/bin/python scripts/check_references.py [--tables-dir DIR] [--references FILE]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from poker_assistant.reference_checks import run_reference_check  # noqa: E402
from poker_assistant.table_spec import DEFAULT_TABLES_DIR  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tables-dir", type=Path, default=DEFAULT_TABLES_DIR)
    ap.add_argument("--references", type=Path, default=None)
    args = ap.parse_args(argv)
    return run_reference_check(args.tables_dir, args.references)


if __name__ == "__main__":
    sys.exit(main())
