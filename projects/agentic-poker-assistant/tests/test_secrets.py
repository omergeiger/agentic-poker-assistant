"""secrets.py (D4, D9, AC-32, FR-39): env first, file fallback, never touches os.environ."""
import os

import pytest

from poker_assistant import secrets as sec
from poker_assistant.agent import build_agent
from poker_assistant.config import load_config
from poker_assistant.secrets import NO_KEY_MESSAGE, NoApiKeyError, load_api_key, parse_env_file, require_api_key

FAKE = "sk-" + "ant-test-" + "x" * 20   # fake value, never a real key


def write(tmp_path, text):
    f = tmp_path / "k.env"
    f.write_text(text)
    return f


def test_env_wins_over_file(tmp_path):
    f = write(tmp_path, f"{sec.KEY_NAME}=from-file\n")
    assert load_api_key({sec.KEY_NAME: FAKE}, f) == FAKE


def test_file_fallback_parses_quotes_comments_export(tmp_path):
    f = write(tmp_path, f"# c\n\nOTHER=1\nexport {sec.KEY_NAME}=\"{FAKE}\"\n")
    assert load_api_key({}, f) == FAKE
    assert parse_env_file("A='b'\nC=d=e\n") == {"A": "b", "C": "d=e"}


def test_no_key_returns_none_and_require_raises_clear_message(tmp_path):
    assert load_api_key({}, tmp_path / "missing.env") is None
    assert load_api_key({sec.KEY_NAME: "  "}, write(tmp_path, f"{sec.KEY_NAME}=\n")) is None
    with pytest.raises(NoApiKeyError) as e:
        require_api_key({}, tmp_path / "missing.env")
    assert str(e.value) == NO_KEY_MESSAGE and sec.KEY_NAME in NO_KEY_MESSAGE and sec.KEY_FILE_VAR in NO_KEY_MESSAGE
    assert ".secrets" not in NO_KEY_MESSAGE and "Projects" not in NO_KEY_MESSAGE


def test_no_default_key_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert sec.DEFAULT_SECRETS_FILE is None
    assert sec.key_file_path({}) is None
    assert load_api_key({}) is None


def test_key_file_named_by_env_var(tmp_path):
    f = write(tmp_path, f"{sec.KEY_NAME}={FAKE}\n")
    assert load_api_key({sec.KEY_FILE_VAR: str(f)}) == FAKE
    assert load_api_key({sec.KEY_FILE_VAR: str(tmp_path / "missing.env")}) is None
    assert load_api_key({sec.KEY_NAME: "from-env", sec.KEY_FILE_VAR: str(f)}) == "from-env"   # env var wins
    assert load_api_key({sec.KEY_FILE_VAR: str(tmp_path / "missing.env")}, f) == FAKE        # explicit argument wins


def test_os_environ_unchanged_by_loading(tmp_path):
    f = write(tmp_path, f"{sec.KEY_NAME}={FAKE}\n")
    before = dict(os.environ)
    assert load_api_key({}, f) == FAKE
    assert dict(os.environ) == before


def test_build_agent_live_without_key_fails_clearly(tmp_path):
    with pytest.raises(NoApiKeyError):
        build_agent(load_config(env={}), env={}, secrets_file=tmp_path / "none.env")


def test_build_agent_live_passes_key_explicitly_and_not_to_environ(tmp_path, monkeypatch):
    f = write(tmp_path, f"{sec.KEY_NAME}={FAKE}\n")
    before = dict(os.environ)
    agent = build_agent(load_config(env={}), env={}, secrets_file=f)     # builds a client object, makes no request
    assert dict(os.environ) == before
    assert agent.tracer._secret == FAKE
    assert agent.llm._client.api_key == FAKE
    assert agent.llm._client.max_retries == 0


def test_mock_mode_without_llm_is_a_config_error():
    from poker_assistant.config import ConfigError
    with pytest.raises(ConfigError):
        build_agent(load_config(env={"PSA_LLM": "mock"}))
