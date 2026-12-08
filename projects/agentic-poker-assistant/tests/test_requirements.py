"""AC-36: Python >= 3.11 and only the listed dependencies; .gitignore hides .env and .venv."""
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"pyyaml", "pytest", "anthropic", "mcp", "cryptography"}   # DESIGN section 6 (anthropic and mcp arrive in increments 3 and 6)


def test_requirements_only_listed_packages_and_pinned():
    names = []
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)==([\w.]+)", line)
        assert m, f"unpinned or malformed requirement: {line}"
        names.append(m.group(1).lower())
    assert names and set(names) <= ALLOWED


def test_python_version_constraint():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert cfg["project"]["requires-python"] == ">=3.11"
    assert sys.version_info >= (3, 11)


def test_gitignore_lists_env_and_venv():
    lines = {l.strip() for l in (ROOT / ".gitignore").read_text().splitlines()}
    assert ".env" in lines and ".venv/" in lines
