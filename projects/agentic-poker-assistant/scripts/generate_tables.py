"""Generate the statistics tables, MANIFEST.json and run all validation checks (exit non-zero on any failure).

Usage:
  .venv/bin/python scripts/generate_tables.py                   build into data/tables, then validate
  .venv/bin/python scripts/generate_tables.py --out DIR         build into another directory
  .venv/bin/python scripts/generate_tables.py --validate-only [--tables-dir DIR]
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from poker_assistant.native_build import build_native  # noqa: E402
from poker_assistant.table_build import TRIALS_PER_HAND, generate_all  # noqa: E402
from poker_assistant.table_spec import DEFAULT_SOURCE_DIR, DEFAULT_TABLES_DIR  # noqa: E402
from poker_assistant.table_validation import run_validation  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_TABLES_DIR, help="output directory (default data/tables)")
    ap.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    ap.add_argument("--validate-only", action="store_true", help="skip generation, validate existing CSVs")
    ap.add_argument("--tables-dir", type=Path, default=None, help="directory to validate with --validate-only")
    ap.add_argument("--trials", type=int, default=TRIALS_PER_HAND, help="Monte Carlo trials per hand (testing only)")
    args = ap.parse_args(argv)

    if args.validate_only:
        return run_validation(args.tables_dir or args.out, args.source_dir)
    start = time.time()
    try:
        binary = build_native()
        generate_all(args.out, binary, args.source_dir, trials=args.trials, log=print)
    except Exception as exc:
        print(f"generation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"generated in {time.time() - start:.1f}s")
    return run_validation(args.out, args.source_dir)


if __name__ == "__main__":
    sys.exit(main())
