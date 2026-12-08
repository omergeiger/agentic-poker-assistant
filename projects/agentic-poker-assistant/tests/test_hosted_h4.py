"""H4: README hosted API and ops sections state the required facts; the notice text matches the design."""
from pathlib import Path

from poker_assistant.api import HOSTED_NOTICE

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text()
DESIGN = (ROOT / "docs" / "DESIGN_HOSTED.md").read_text()


def test_readme_contains_exact_notice():
    assert HOSTED_NOTICE in README
    assert HOSTED_NOTICE.endswith("The assistant does not remember you between sessions.")


def test_notice_in_readme_and_design_agree():
    assert "> " + HOSTED_NOTICE in README
    assert "> " + HOSTED_NOTICE in DESIGN


def test_readme_states_required_ops_facts():
    for needle in ["A restart resets the counters", "Anthropic Console workspace", "The real cap is", "PSA_LIVE_PLAY_POLICY=refuse",
                   "new revision", "separate `notice` field", "bound to the\n  caller's IAP email", "same 404\n  `session_not_found`",
                   "2.00 USD per UTC day", "30 requests per minute", "one question at a time", "429 `busy`",
                   "503 `service_budget_exceeded`", "Retry-After"]:
        assert needle in README, needle


def test_readme_says_admin_reads_traces():
    flat = " ".join(README.split())
    assert "The admin can read the traces, including question text and the account email, for those 30 days." in flat


def test_notice_precedes_endpoint_list():
    hosted = README[README.index("## Hosted API"):]
    notice = hosted.index("- Notice:")
    for other in ["- Sessions:", "- Limits:", "- `GET /health`"]:
        assert notice < hosted.index(other), other


def test_readme_limits_match_config_defaults():
    from poker_assistant.config import load_config
    cfg = load_config({"PSA_LLM": "mock"})
    assert cfg.rate_per_min == 30 and cfg.global_daily_cost_usd == 2.00


def test_deploy_local_points_to_readme():
    assert "Hosted API" in (ROOT / "docs" / "DEPLOY_LOCAL.md").read_text()
