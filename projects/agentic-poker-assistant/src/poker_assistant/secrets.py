"""API key loading (D4, D9, FR-38, FR-39).

The key comes from the process environment or from a local key file outside the repo. It is returned to
the caller and never written to os.environ, a file, a log or a trace.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

KEY_NAME = "ANTHROPIC_API_KEY"
DEFAULT_SECRETS_FILE = Path.home() / ".agentic-poker-assistant.env"
NO_KEY_MESSAGE = ("No Anthropic API key found. Set ANTHROPIC_API_KEY or create "
                  "a local key file outside the repo")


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


def load_api_key(env: Mapping[str, str] | None = None, secrets_file: Path = DEFAULT_SECRETS_FILE) -> str | None:
    """Environment first, then the secrets file; None when neither holds a non-empty key."""
    env = os.environ if env is None else env
    value = env.get(KEY_NAME, "").strip()
    if value:
        return value
    try:
        text = Path(secrets_file).read_text(encoding="utf-8")
    except OSError:
        return None
    return parse_env_file(text).get(KEY_NAME, "").strip() or None


def require_api_key(env: Mapping[str, str] | None = None, secrets_file: Path = DEFAULT_SECRETS_FILE) -> str:
    key = load_api_key(env, secrets_file)
    if key is None:
        raise NoApiKeyError()
    return key
