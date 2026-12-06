"""Compile the C helper `equity_core` with the system compiler and run its subcommands."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .table_spec import PROJECT_ROOT

NATIVE_SRC = PROJECT_ROOT / "src" / "poker_assistant" / "native" / "equity_core.c"
NATIVE_BIN = PROJECT_ROOT / "data" / "bin" / "equity_core"


def build_native(src: Path = NATIVE_SRC, out: Path = NATIVE_BIN) -> Path:
    """Compile equity_core with `cc -O2 -Wall -Wextra`; any compiler warning or error raises."""
    cc = shutil.which("cc")
    if cc is None:
        raise RuntimeError("no C compiler (cc) found; install the Xcode command line tools")
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [cc, "-O2", "-Wall", "-Wextra", "-o", str(out), str(src), "-lm"],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise RuntimeError(f"equity_core build failed or warned:\n{proc.stderr}")
    return out


def run_native(binary: Path, *args: object, timeout: float = 1800) -> dict:
    """Run one equity_core subcommand and parse its single JSON line."""
    proc = subprocess.run(
        [str(binary), *[str(a) for a in args]], capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"equity_core {' '.join(map(str, args))} failed: {proc.stderr.strip()}")
    return json.loads(proc.stdout)
