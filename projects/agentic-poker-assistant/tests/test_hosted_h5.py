"""Hosted H5 (DESIGN_HOSTED 13, AC-46): local container check. Mocked and static tests run everywhere (no Docker, no network,
no key); the real build/run/remove only runs when PSA_CONTAINER_CHECK=1 and a Docker daemon is reachable."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import container_check as cc  # noqa: E402

from poker_assistant.jwt_verify import JwtVerifier  # noqa: E402

DOCKERFILE = (ROOT / "Dockerfile").read_text()


def test_dockerfile_has_hosted_runtime_properties():
    assert "PSA_MEMORY_BACKEND=none" in DOCKERFILE and "PSA_TRACE_SINK=stdout" in DOCKERFILE
    assert "PSA_HOST=0.0.0.0" in DOCKERFILE and "EXPOSE 8787" in DOCKERFILE
    assert "USER psa" in DOCKERFILE and "HEALTHCHECK" in DOCKERFILE
    assert "VOLUME" not in DOCKERFILE                                    # no /data volume in hosted mode (H4)
    assert 'CMD ["python", "-m", "poker_assistant", "serve"]' in DOCKERFILE
    code = "\n".join(ln for ln in DOCKERFILE.splitlines() if not ln.lstrip().startswith("#"))
    assert "API_KEY" not in code and "PSA_HOSTED" not in code and "PSA_LLM" not in code   # set at run time only


def test_dockerignore_keeps_secrets_and_state_out_of_the_image():
    ignored = (ROOT / ".dockerignore").read_text().split()
    for entry in (".env", ".venv/", "data/memory/", "data/traces/", "tests/"):
        assert entry in ignored


def test_mint_token_verifies_with_the_injected_key_and_sitecustomize_patch(tmp_path):
    priv = ec.generate_private_key(ec.SECP256R1())
    token, jwk = cc.mint(priv)
    v = JwtVerifier(cc.AUDIENCE, fetch=lambda: [jwk])
    assert v.verify(token)["email"] == cc.EMAIL
    token2, jwk2 = cc.mint(ec.generate_private_key(ec.SECP256R1()), kid="other")
    assert JwtVerifier(cc.AUDIENCE, fetch=lambda: [jwk, jwk2]).verify(token2)["email"] == cc.EMAIL
    assert jwk["kid"] != jwk2["kid"]


def test_sitecustomize_makes_a_default_verifier_use_the_mounted_keys(tmp_path):
    priv = ec.generate_private_key(ec.SECP256R1())
    token, jwk = cc.mint(priv)
    (tmp_path / "keys.json").write_text(json.dumps([jwk]))
    code = cc.SITECUSTOMIZE.replace("/psa_test/keys.json", str(tmp_path / "keys.json"))
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    script = code + (f"\nv = jwt_verify.JwtVerifier({cc.AUDIENCE!r})\nprint(v.verify({token!r})['email'])\n")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == cc.EMAIL


def test_check_logs_requires_verified_user_and_no_token():
    line = json.dumps({"event": "answer", "user": cc.EMAIL.lower()})
    cc.check_logs(line + "\nServing on http://0.0.0.0:8787\n", "TOKEN")
    with pytest.raises(cc.CheckFailed):
        cc.check_logs(json.dumps({"event": "answer"}), "TOKEN")
    with pytest.raises(cc.CheckFailed):
        cc.check_logs(line + "\nleaked TOKEN here", "TOKEN")
    with pytest.raises(cc.CheckFailed):
        cc.check_logs("{not json", "TOKEN")


def test_main_reports_docker_absence_without_failing(monkeypatch, capsys):
    monkeypatch.setattr(cc, "docker_available", lambda: False)
    assert cc.main([]) == 2
    assert "not available" in capsys.readouterr().out


def test_main_cleans_up_when_a_step_fails(monkeypatch, capsys):
    calls = []

    def fake_docker(*args, timeout=120, check=True):
        calls.append(args)
        if args[0] == "run":
            raise cc.CheckFailed("boom")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(cc, "docker_available", lambda: True)
    monkeypatch.setattr(cc, "docker", fake_docker)
    assert cc.main([]) == 1
    verbs = [c[0] for c in calls]
    assert verbs[:2] == ["build", "run"] and "rmi" in verbs                  # image removed even though run failed
    assert "rm" not in verbs                                                    # nothing started, nothing to remove
    assert "FAIL: boom" in capsys.readouterr().out


def test_main_removes_container_after_a_failed_flow(monkeypatch, capsys):
    calls = []

    def fake_docker(*args, timeout=120, check=True):
        calls.append(args)
        out = "0.0.0.0:49153\n" if args[0] == "port" else ""
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    def bad_call(*a, **k):
        raise cc.CheckFailed("flow failed")

    monkeypatch.setattr(cc, "docker_available", lambda: True)
    monkeypatch.setattr(cc, "docker", fake_docker)
    monkeypatch.setattr(cc, "call", lambda *a, **k: (200, {}))
    monkeypatch.setattr(cc, "run_flow", bad_call)
    assert cc.main([]) == 1
    assert any(c[:2] == ("rm", "-f") for c in calls) and any(c[0] == "rmi" for c in calls)


def test_container_has_no_key_and_runs_mock_only(monkeypatch):
    """The run command passes PSA_LLM=mock and never forwards the API key (static check of the script)."""
    src = (ROOT / "scripts" / "container_check.py").read_text()
    assert "PSA_LLM=mock" in src and '"-e", "ANTHRO' not in src
    assert "docker\", \"push\"" not in src and '"push"' not in src


@pytest.mark.skipif(os.environ.get("PSA_CONTAINER_CHECK") != "1" or not cc.docker_available(),
                    reason="set PSA_CONTAINER_CHECK=1 with a running Docker daemon for the real container check")
def test_real_container_flow_and_cleanup():
    started = time.time()
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "container_check.py")], capture_output=True, text=True,
                         timeout=600)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "PASS: container check" in out.stdout and "container removed" in out.stdout
    left = subprocess.run(["docker", "ps", "-a", "-q", "--filter", "name=psa-h5-"], capture_output=True, text=True)
    assert left.stdout.strip() == ""
    assert time.time() - started < 600


# -- H5 follow-ups (architect review, cycle 39) ----------------------------------------------------------------------------

def test_dockerfile_never_ships_the_test_override():
    assert "sitecustomize" not in DOCKERFILE and "psa_test" not in DOCKERFILE


def _fake_flow_docker(calls, user="psa", env="PSA_LLM=mock\n", left=""):
    def fake_docker(*args, timeout=120, check=True):
        calls.append(args)
        out = ""
        if args[0] == "port":
            out = "0.0.0.0:49153\n"
        elif args[0] == "inspect":
            out = user + "\n" if "Config.User" in args[2] else env
        elif args[0] == "ps":
            out = left
        elif args[0] == "logs":
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"user": cc.EMAIL.lower()}) + "\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")
    return fake_docker


def _patch_ok(monkeypatch, fake):
    monkeypatch.setattr(cc, "docker_available", lambda: True)
    monkeypatch.setattr(cc, "docker", fake)
    monkeypatch.setattr(cc, "call", lambda *a, **k: (200, {}))
    monkeypatch.setattr(cc, "run_flow", lambda *a, **k: None)


def test_main_passes_with_psa_user_clean_env_and_no_leftover(monkeypatch, capsys):
    calls = []
    _patch_ok(monkeypatch, _fake_flow_docker(calls))
    assert cc.main([]) == 0
    assert any(c[0] == "inspect" and "Config.User" in c[2] for c in calls)
    assert "PASS: container check" in capsys.readouterr().out


def test_main_fails_when_the_container_user_is_not_psa(monkeypatch, capsys):
    _patch_ok(monkeypatch, _fake_flow_docker([], user="root"))
    assert cc.main([]) == 1
    assert "non-root user psa" in capsys.readouterr().out


@pytest.mark.parametrize("var", ["ANTHROPIC_FOO=1", "ANTHROPIC=1"])
def test_main_fails_on_any_anthropic_prefixed_variable(monkeypatch, capsys, var):
    _patch_ok(monkeypatch, _fake_flow_docker([], env=f"PSA_LLM=mock\n{var}\n"))
    assert cc.main([]) == 1
    assert "ANTHROPIC" in capsys.readouterr().out


def test_main_exits_non_zero_when_a_container_is_left_over(monkeypatch, capsys):
    _patch_ok(monkeypatch, _fake_flow_docker([], left="abc123\n"))
    assert cc.main([]) == 3                       # the flow passed, but cleanup found a container
    assert "STILL PRESENT" in capsys.readouterr().out
