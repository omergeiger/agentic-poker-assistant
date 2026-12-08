import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import functools  # noqa: E402

from poker_assistant import config as _config  # noqa: E402

# A15: the shipped default of live_play_policy is `warn`. Every pre-existing test was written for the refusal behavior
# (D1), so the suite loads configs with `refuse` unless a test sets the policy itself (env var, or with_overrides).
# `load_config.__wrapped__` is the real loader; tests/test_live_play_policy.py checks the shipped default through it.
_real_load_config = _config.load_config


@functools.wraps(_real_load_config)
def _load_config_refuse(env=None, *args, **kw):
    import os
    base = os.environ if env is None else env
    if "PSA_LIVE_PLAY_POLICY" not in base:
        base = {**base, "PSA_LIVE_PLAY_POLICY": "refuse"}
    return _real_load_config(base, *args, **kw)


_config.load_config = _load_config_refuse

from poker_assistant.native_build import build_native  # noqa: E402
from poker_assistant.table_build import generate_all  # noqa: E402
from poker_assistant.table_spec import DEFAULT_SOURCE_DIR, DEFAULT_TABLES_DIR  # noqa: E402


@pytest.fixture(scope="session")
def native_bin(tmp_path_factory) -> Path:
    """equity_core compiled fresh (warnings are errors in build_native) into a temp location."""
    return build_native(out=tmp_path_factory.mktemp("bin") / "equity_core")


@pytest.fixture(scope="session")
def expert_bin(tmp_path_factory) -> Path:
    """The poker-domain-expert's independent evaluator, compiled from scripts/verify_equity.c."""
    out = tmp_path_factory.mktemp("expert") / "veq"
    subprocess.run(["cc", "-O2", "-o", str(out), str(ROOT / "scripts" / "verify_equity.c")],
                   check=True, capture_output=True)
    return out


@pytest.fixture(scope="session")
def generated_dir(tmp_path_factory, native_bin) -> Path:
    """One full generator run into a temp dir (about 30 s), shared by the reproducibility tests."""
    out = tmp_path_factory.mktemp("generated")
    generate_all(out, native_bin, DEFAULT_SOURCE_DIR)
    return out


@pytest.fixture()
def tables_copy(tmp_path) -> Path:
    """A private copy of the committed tables that a test may corrupt."""
    dst = tmp_path / "tables"
    shutil.copytree(DEFAULT_TABLES_DIR, dst)
    return dst


@pytest.fixture(scope="session")
def tools(native_bin):
    """ToolRegistry over the committed tables and the freshly compiled equity_core (increment 2)."""
    from poker_assistant.tools import ToolRegistry
    return ToolRegistry(native_bin=native_bin)
