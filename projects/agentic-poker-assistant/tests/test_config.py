"""config.py: defaults, env overrides, validation, ask counting and the budget consistency check (AC-2, ADR-8)."""
from pathlib import Path

import pytest

from poker_assistant.config import ConfigError, check_eval_budget, count_asks, load_config, with_overrides

ROOT = Path(__file__).resolve().parent.parent


def test_defaults_from_yaml():
    cfg = load_config(env={})
    assert cfg.model == "claude-sonnet-5-5"
    assert (cfg.max_steps, cfg.max_retries, cfg.max_output_tokens) == (8, 2, 800)
    assert cfg.cost_cap_usd == 0.08 and cfg.eval_cost_cap_usd == 4.5 and cfg.eval_total_cap_usd == 5.0
    assert cfg.tables_dir == ROOT / "data" / "tables"
    assert cfg.llm_mode == "live"
    assert cfg.max_input_tokens_total == 60000 and cfg.max_output_tokens == 800
    assert (cfg.thinking_mode, cfg.effort) == ("between_tools", "medium")


def test_env_overrides_model_and_numbers_and_price():
    cfg = load_config(env={"PSA_MODEL": "other-model", "PSA_MAX_STEPS": "3", "PSA_COST_CAP": "0.05",
                           "PSA_PRICE_INPUT_PER_MTOK": "1.5"})
    assert (cfg.model, cfg.max_steps, cfg.cost_cap_usd, cfg.price.input_per_mtok) == ("other-model", 3, 0.05, 1.5)


def test_no_model_literal_in_src():
    """AC-2: the model id lives only in config/default.yaml."""
    hits = [str(f) for f in (ROOT / "src").rglob("*.py") if "claude-sonnet" in f.read_text(encoding="utf-8")
            or "claude-opus" in f.read_text(encoding="utf-8") or "claude-haiku" in f.read_text(encoding="utf-8")]
    assert hits == []
    assert "claude-sonnet-5-5" in (ROOT / "config" / "default.yaml").read_text()


@pytest.mark.parametrize("env", [{"PSA_MAX_STEPS": "0"}, {"PSA_COST_CAP": "-1"}, {"PSA_MAX_STEPS": "abc"},
                                 {"PSA_LLM": "maybe"}, {"PSA_MAX_RETRIES": "-1"}, {"PSA_MODEL": " "},
                                 {"PSA_EVAL_CAP": "6"}, {"PSA_THINKING": "disabled"}, {"PSA_EFFORT": "extreme"},
                                 {"PSA_EFFORT": "max"}, {"PSA_PRICE_OUTPUT_PER_MTOK": "0"}])
def test_invalid_values_rejected(env):
    with pytest.raises(ConfigError):
        load_config(env=env)


def test_thinking_and_effort_overrides():
    cfg = load_config(env={"PSA_THINKING": "adaptive", "PSA_EFFORT": "max"})
    assert (cfg.thinking_mode, cfg.effort) == ("adaptive", "max")
    assert load_config(env={"PSA_EFFORT": "low"}).effort == "low"


def test_missing_key_and_bad_file(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("model: x\n")
    with pytest.raises(ConfigError, match="missing"):
        load_config(env={}, path=p)
    with pytest.raises(ConfigError):
        load_config(env={}, path=tmp_path / "nope.yaml")


def test_asks_counted_from_golden_set_and_budget_consistent():
    asks = count_asks(ROOT / "eval" / "golden_set.yaml")
    assert asks == 54
    cfg = load_config(env={})
    assert check_eval_budget(cfg) == pytest.approx(4.32)     # 54 x 0.08 <= 4.50


def test_budget_check_fails_when_cap_too_high():
    cfg = with_overrides(load_config(env={}), cost_cap_usd=0.09)
    with pytest.raises(ConfigError, match="exceeds"):
        check_eval_budget(cfg)


def test_count_asks_with_turns(tmp_path):
    p = tmp_path / "g.yaml"
    p.write_text("- {id: a, turns: []}\n- {id: b, turns: [x, y]}\n- {id: c}\n")
    assert count_asks(p) == 1 + 3 + 1


def test_price_defaults_consistent_with_cap():
    """A worst-case call (full input budget is not needed): one capped output plus a 20k-token input fits the cap."""
    cfg = load_config(env={})
    worst = 1e-6 * (20000 * cfg.price.input_per_mtok + cfg.max_output_tokens * cfg.price.output_per_mtok)
    assert worst < cfg.cost_cap_usd
