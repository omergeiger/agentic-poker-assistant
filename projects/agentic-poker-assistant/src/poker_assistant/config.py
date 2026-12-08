"""Configuration: `config/default.yaml` plus `PSA_*` environment overrides, validated at load (DESIGN section 7).

No other config source exists. The API key is never part of the config (see secrets.py).
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Mapping

import yaml

from .prompts import LIVE_PLAY_POLICIES
from .table_spec import PROJECT_ROOT

DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config" / "default.yaml"
LLM_MODES = ("live", "mock")
THINKING_MODES = ("between_tools", "adaptive")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
BETWEEN_TOOLS_EFFORTS = ("low", "medium", "high")
MEMORY_BACKENDS = ("mcp", "file", "none")
TRACE_SINKS = ("file", "stdout", "both")
DEFAULT_LIVE_PLAY_POLICY = "warn"
KEEP_TURNS = 4   # user turns always kept verbatim by the session bound (DESIGN 4.4)


class ConfigError(ValueError):
    """The configuration is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class Price:
    input_per_mtok: float
    output_per_mtok: float
    cache_read_mult: float
    cache_write_mult: float


@dataclass(frozen=True)
class Config:
    model: str
    max_steps: int
    question_timeout_s: float
    call_timeout_s: float
    max_retries: int
    max_output_tokens: int
    max_input_tokens_total: int
    max_output_tokens_total: int
    thinking_mode: str
    effort: str
    cost_cap_usd: float
    eval_cost_cap_usd: float
    eval_total_cap_usd: float
    price: Price
    tables_dir: Path
    trace_dir: Path
    concepts_file: Path
    native_bin: Path
    eval_spend_file: Path
    golden_set_file: Path
    log_level: str
    llm_mode: str
    memory_file: Path
    memory_max_hands: int
    session_max_turns: int
    session_max_chars: int
    memory_backend: str
    mcp_command: str
    mcp_args: tuple[str, ...]
    mcp_call_timeout_s: float
    root: Path = field(default=PROJECT_ROOT)
    host: str = "127.0.0.1"
    port: int = 8787
    session_ttl_s: float = 3600.0
    trace_sink: str = "file"                            # file | stdout | both (DESIGN_HOSTED 7.5)
    live_play_policy: str = DEFAULT_LIVE_PLAY_POLICY   # refuse | warn (A15); the eval harness always uses refuse
    hosted: bool = False                                # DESIGN_HOSTED: identity from the verified IAP JWT, CSRF header rule
    iap_audience: str = ""                              # `/projects/NUM/locations/REGION/services/NAME`; required when hosted
    rate_per_min: int = 30                              # hosted: requests per minute, whole service (DESIGN_HOSTED 6)
    global_daily_cost_usd: float = 2.00                 # hosted: soft cost budget per UTC day, whole service (DESIGN_HOSTED 6)


IAP_AUDIENCE_RE = re.compile(r"/projects/\d+/locations/[A-Za-z0-9._-]+/services/[A-Za-z0-9._-]+")


def _bool(raw) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    raise ValueError(raw)


# key -> (env var, caster)
_ENV = {
    "model": ("PSA_MODEL", str), "max_steps": ("PSA_MAX_STEPS", int), "question_timeout_s": ("PSA_TIMEOUT_S", float),
    "call_timeout_s": ("PSA_CALL_TIMEOUT_S", float), "max_retries": ("PSA_MAX_RETRIES", int),
    "max_output_tokens": ("PSA_MAX_OUT", int), "max_input_tokens_total": ("PSA_MAX_IN_TOTAL", int),
    "max_output_tokens_total": ("PSA_MAX_OUT_TOTAL", int),
    "thinking_mode": ("PSA_THINKING", str), "effort": ("PSA_EFFORT", str), "cost_cap_usd": ("PSA_COST_CAP", float),
    "eval_cost_cap_usd": ("PSA_EVAL_CAP", float), "eval_total_cap_usd": ("PSA_EVAL_TOTAL_CAP", float),
    "tables_dir": ("PSA_TABLES_DIR", str), "trace_dir": ("PSA_TRACE_DIR", str),
    "concepts_file": ("PSA_CONCEPTS_FILE", str), "native_bin": ("PSA_NATIVE_BIN", str),
    "eval_spend_file": ("PSA_EVAL_SPEND_FILE", str), "golden_set_file": ("PSA_GOLDEN_SET", str),
    "log_level": ("PSA_LOG_LEVEL", str), "llm_mode": ("PSA_LLM", str),
    "memory_file": ("PSA_MEMORY_FILE", str), "memory_max_hands": ("PSA_MEMORY_HANDS", int),
    "session_max_turns": ("PSA_SESSION_MAX_TURNS", int), "session_max_chars": ("PSA_SESSION_MAX_CHARS", int),
    "memory_backend": ("PSA_MEMORY_BACKEND", str), "mcp_command": ("PSA_MCP_COMMAND", str),
    "mcp_args": ("PSA_MCP_ARGS", None), "mcp_call_timeout_s": ("PSA_MCP_TIMEOUT_S", float),
    "trace_sink": ("PSA_TRACE_SINK", str), "host": ("PSA_HOST", str), "port": ("PSA_PORT", int), "session_ttl_s": ("PSA_SESSION_TTL_S", float),
    "hosted": ("PSA_HOSTED", _bool), "iap_audience": ("PSA_IAP_AUDIENCE", str),
    "rate_per_min": ("PSA_RATE_PER_MIN", int), "global_daily_cost_usd": ("PSA_GLOBAL_DAILY_COST_USD", float),
}
_PRICE_ENV = {"input_per_mtok": "PSA_PRICE_INPUT_PER_MTOK", "output_per_mtok": "PSA_PRICE_OUTPUT_PER_MTOK",
              "cache_read_mult": "PSA_PRICE_CACHE_READ_MULT", "cache_write_mult": "PSA_PRICE_CACHE_WRITE_MULT"}
_POSITIVE = ["max_steps", "question_timeout_s", "call_timeout_s", "max_output_tokens", "max_input_tokens_total",
             "max_output_tokens_total", "cost_cap_usd", "eval_cost_cap_usd", "eval_total_cap_usd", "session_max_turns",
             "session_max_chars", "mcp_call_timeout_s", "session_ttl_s", "rate_per_min", "global_daily_cost_usd"]


def _args(raw) -> tuple[str, ...]:
    """`mcp_args`: a YAML list, or a shell-style string from `PSA_MCP_ARGS`."""
    if isinstance(raw, str):
        return tuple(shlex.split(raw))
    if isinstance(raw, (list, tuple)) and all(isinstance(a, str) for a in raw):
        return tuple(raw)
    raise ValueError("expected a list of strings")


def _cast(name: str, caster, raw):
    caster = caster or _args
    try:
        return caster(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{name}: cannot read {raw!r} as {caster.__name__}") from None


def load_config(env: Mapping[str, str] | None = None, path: Path = DEFAULT_CONFIG_FILE, root: Path = PROJECT_ROOT) -> Config:
    """Read the YAML defaults, apply `PSA_*` overrides from `env` (default: the process environment), validate."""
    env = os.environ if env is None else env
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ConfigError(f"cannot read config file {path}: {e}") from None
    if not isinstance(raw, dict):
        raise ConfigError(f"config file {path} must hold a mapping")
    values: dict = {}
    for key, (var, caster) in _ENV.items():
        if key not in raw:
            raise ConfigError(f"config key missing: {key}")
        values[key] = _cast(key, caster, env[var] if var in env else raw[key])
    price_raw = raw.get("price")
    if not isinstance(price_raw, dict) or set(price_raw) != set(_PRICE_ENV):
        raise ConfigError(f"price must hold exactly {sorted(_PRICE_ENV)}")
    values["price"] = Price(**{k: _cast(f"price.{k}", float, env.get(var, price_raw[k])) for k, var in _PRICE_ENV.items()})
    for key in ("tables_dir", "trace_dir", "concepts_file", "native_bin", "eval_spend_file", "golden_set_file", "memory_file"):
        p = Path(values[key])
        values[key] = p if p.is_absolute() else Path(root) / p
    policy = env["PSA_LIVE_PLAY_POLICY"] if "PSA_LIVE_PLAY_POLICY" in env else raw.get("live_play_policy", DEFAULT_LIVE_PLAY_POLICY)
    values["live_play_policy"] = policy if isinstance(policy, str) else repr(policy)
    cfg = Config(root=Path(root), **values)
    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    for name in _POSITIVE:
        if getattr(cfg, name) <= 0:
            raise ConfigError(f"{name} must be positive")
    if not cfg.host.strip():
        raise ConfigError("host must not be empty")
    if not 0 <= cfg.port <= 65535:
        raise ConfigError("port must be between 0 and 65535")
    if cfg.max_retries < 0:
        raise ConfigError("max_retries must be 0 or more")
    if cfg.memory_max_hands < 0:
        raise ConfigError("memory_max_hands must be 0 or more (0 disables storing hands)")
    if cfg.session_max_turns < KEEP_TURNS:
        raise ConfigError(f"session_max_turns must be at least {KEEP_TURNS} (the turns always kept verbatim)")
    if cfg.memory_backend not in MEMORY_BACKENDS:
        raise ConfigError(f"memory_backend must be one of {MEMORY_BACKENDS}")
    if cfg.memory_backend == "mcp" and not cfg.mcp_command.strip():
        raise ConfigError("mcp_command must not be empty while memory_backend is mcp")
    if cfg.hosted and not cfg.iap_audience.strip():
        raise ConfigError("iap_audience (PSA_IAP_AUDIENCE) must be set while hosted is on")
    if cfg.hosted and not IAP_AUDIENCE_RE.fullmatch(cfg.iap_audience):
        raise ConfigError("iap_audience must look like /projects/PROJECT_NUMBER/locations/REGION/services/SERVICE_NAME")
    if cfg.trace_sink not in TRACE_SINKS:
        raise ConfigError(f"trace_sink must be one of {TRACE_SINKS}")
    if not cfg.model.strip():
        raise ConfigError("model must not be empty")
    if cfg.llm_mode not in LLM_MODES:
        raise ConfigError(f"llm_mode must be one of {LLM_MODES}")
    if cfg.live_play_policy not in LIVE_PLAY_POLICIES:
        raise ConfigError(f"live_play_policy must be one of {LIVE_PLAY_POLICIES}, not {cfg.live_play_policy!r}")
    if cfg.thinking_mode not in THINKING_MODES:
        raise ConfigError(f"thinking_mode must be one of {THINKING_MODES}")
    if cfg.effort not in EFFORTS:
        raise ConfigError(f"effort must be one of {EFFORTS}")
    if cfg.thinking_mode == "between_tools" and cfg.effort not in BETWEEN_TOOLS_EFFORTS:
        raise ConfigError(f"effort must be one of {BETWEEN_TOOLS_EFFORTS} while thinking_mode is between_tools")
    p = cfg.price
    if min(p.input_per_mtok, p.output_per_mtok, p.cache_read_mult, p.cache_write_mult) <= 0:
        raise ConfigError("price entries must be positive")
    if cfg.eval_cost_cap_usd > cfg.eval_total_cap_usd:
        raise ConfigError("eval_cost_cap_usd must not exceed eval_total_cap_usd")


def count_asks(golden_set_file: Path) -> int:
    """Asks in one eval run: every golden item plus its replayed prior turns (50 items -> 54 asks today)."""
    try:
        items = yaml.safe_load(Path(golden_set_file).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ConfigError(f"cannot read golden set {golden_set_file}: {e}") from None
    if not isinstance(items, list):
        raise ConfigError("golden set must be a list of items")
    return sum(1 + len(item.get("turns") or []) for item in items)


def check_eval_budget(cfg: Config, asks: int | None = None, ledger: Path | None = None) -> float:
    """Run-level preflight (A14-3). Without a recorded live run: the worst case (asks x per-ask cap) must not exceed the
    abort line, and that worst case is returned. With a ledger holding one or more runs the former A10 rule (remaining
    >= 3 x the last run's cost) is lifted: the run may start, and the worst case is returned for reporting. What stays
    hard is enforced elsewhere in code: the per-call guard against `eval_total_cap_usd`, the abort line, the per-ask cap
    and the spend-file rules (`eval_abort_line` refuses when nothing is left; a corrupt ledger raises `BudgetExhausted`,
    never a reset). Nothing here writes the ledger or calls the API."""
    from .budget import last_run_cost   # budget imports Config from this module
    asks = count_asks(cfg.golden_set_file) if asks is None else asks
    worst = round(asks * cfg.cost_cap_usd, 6)
    last = last_run_cost(ledger) if ledger is not None else None     # also validates the ledger (corrupt -> BudgetExhausted)
    if last is None and worst > cfg.eval_cost_cap_usd:
        raise ConfigError(f"{asks} asks x ${cfg.cost_cap_usd:.2f} = ${worst:.2f} exceeds the eval cap "
                          f"${cfg.eval_cost_cap_usd:.2f}")
    return worst


def with_overrides(cfg: Config, **changes) -> Config:
    """Copy with changed fields (tests, eval harness); re-validated."""
    new = replace(cfg, **changes)
    validate(new)
    return new
