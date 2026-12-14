"""API key loading (D4, D9, FR-38, FR-39).

The key comes from the ANTHROPIC_API_KEY environment variable or, if that is unset, from an optional KEY=VALUE file
named by the POKER_ASSISTANT_KEY_FILE environment variable (kept outside the repo). There is no default file. The key
is returned to the caller and never written to os.environ, a file, a log or a trace.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

KEY_NAME = "ANTHROPIC_API_KEY"
KEY_FILE_VAR = "POKER_ASSISTANT_KEY_FILE"
DEFAULT_SECRETS_FILE: Path | None = None   # no default file: the path comes from KEY_FILE_VAR, or is passed explicitly
NO_KEY_MESSAGE = ("No Anthropic API key found. Set ANTHROPIC_API_KEY, or set POKER_ASSISTANT_KEY_FILE "
                  "to a KEY=VALUE file outside the repo that holds it")


class NoApiKeyError(RuntimeError):
    """A live path was used without a key; the message is the user-facing text."""

    def __init__(self) -> None:
        super().__init__(NO_KEY_MESSAGE)


def parse_env_file(text: str) -> dict[str, str]:
    """Lines `KEY=VALUE`; blank lines and `#` comments skipped; an `export ` prefix and one pair of quotes stripped."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[name] = value
    return out


def key_file_path(env: Mapping[str, str] | None = None, secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> Path | None:
    """The key file to read: the explicit argument, else the path in POKER_ASSISTANT_KEY_FILE, else None."""
    if secrets_file is not None:
        return Path(secrets_file)
    env = os.environ if env is None else env
    named = env.get(KEY_FILE_VAR, "").strip()
    return Path(named).expanduser() if named else None


def load_api_key(env: Mapping[str, str] | None = None, secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> str | None:
    """Environment first, then the key file (if any); None when neither holds a non-empty key."""
    env = os.environ if env is None else env
    value = env.get(KEY_NAME, "").strip()
    if value:
        return value
    secrets_file = key_file_path(env, secrets_file)
    if secrets_file is None:
        return None
    try:
        text = Path(secrets_file).read_text(encoding="utf-8")
    except OSError:
        return None
    return parse_env_file(text).get(KEY_NAME, "").strip() or None


def require_api_key(env: Mapping[str, str] | None = None, secrets_file: Path | None = DEFAULT_SECRETS_FILE) -> str:
    key = load_api_key(env, secrets_file)
    if key is None:
        raise NoApiKeyError()
    return key
