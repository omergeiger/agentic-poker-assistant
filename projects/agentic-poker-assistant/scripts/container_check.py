"""H5 local container check (DESIGN_HOSTED 13, AC-46): build the image, run it hosted with PSA_LLM=mock and a locally signed
test identity token, drive one session flow over HTTP, then stop and remove the container (and the image) in `finally` (D6).

No push, no cloud, no API key: the container gets no ANTHROPIC_API_KEY and PSA_LLM=mock. The IAP token is signed with a key
generated here; a read-only `sitecustomize.py` mounted into the container makes the verifier use that public key instead of
fetching Google's keys, so the product image and code stay untouched.

Usage: python scripts/container_check.py [--keep-image]   (exit 0 = pass, 2 = Docker unavailable, 1 = check failed)
"""
from __future__ import annotations

import argparse
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

AUDIENCE = "/projects/123456789/locations/europe-west1/services/psa-local-check"
EMAIL = "Container.Check@Example.com"
Q = "What are my odds of hitting a flush draw by the river?"
SITECUSTOMIZE = '''\
import json, time
from poker_assistant import jwt_verify
_KEYS = json.load(open("/psa_test/keys.json"))
def _fetch():
    return _KEYS
jwt_verify.JwtVerifier.__init__.__defaults__ = (_fetch, time.time)
'''


class CheckFailed(Exception):
    pass


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def mint(priv, email: str = EMAIL, aud: str = AUDIENCE, kid: str = "local-check") -> tuple[str, dict]:
    """Return (a signed IAP-style ES256 token valid now, the matching JWK)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from poker_assistant.jwt_verify import IAP_ISSUER
    now = int(time.time())
    head = {"alg": "ES256", "kid": kid, "typ": "JWT"}
    claims = {"iss": IAP_ISSUER, "aud": aud, "iat": now - 5, "exp": now + 300, "email": email}
    signing = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(claims).encode())}"
    r, s = decode_dss_signature(priv.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    n = priv.public_key().public_numbers()
    jwk = {"kty": "EC", "crv": "P-256", "alg": "ES256", "kid": kid, "use": "sig",
           "x": b64(n.x.to_bytes(32, "big")), "y": b64(n.y.to_bytes(32, "big"))}
    return f"{signing}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}", jwk


def docker(*args: str, timeout: float = 120, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise CheckFailed(f"docker {' '.join(args[:2])} failed: {proc.stderr.strip()[-400:]}")
    return proc


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return docker("info", timeout=20, check=False).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def call(port: int, method: str, path: str, body=None, token: str | None = None):
    headers = {"Content-Type": "application/json", "X-PSA-Client": "web"}
    if token:
        headers["x-goog-iap-jwt-assertion"] = token
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def expect(cond: bool, what: str, detail: object = "") -> None:
    if not cond:
        raise CheckFailed(f"{what} {detail}".strip())
    print(f"ok   {what}")


def run_flow(port: int, token: str, other_token: str) -> None:
    expect(call(port, "GET", "/health")[0] == 200, "GET /health is 200")
    expect(call(port, "POST", "/session")[0] == 401, "POST /session without identity is 401")
    status, body = call(port, "POST", "/session", token=token)
    expect(status == 201 and body.get("session_id") and body.get("notice"), "POST /session is 201 with session_id and notice", (status, body))
    sid = body["session_id"]
    for i in (1, 2):
        status, reply = call(port, "POST", "/chat", {"session_id": sid, "message": Q}, token)
        expect(status == 200 and isinstance(reply.get("reply"), str) and reply["reply"], f"/chat call {i} is 200 with a reply", (status, reply))
    status, _ = call(port, "POST", "/chat", {"session_id": sid, "message": Q}, other_token)
    expect(status == 404, "another identity gets 404 on this session")
    status, ended = call(port, "POST", "/session/end", {"session_id": sid}, token)
    expect(status == 200 and ended.get("ended") is True, "POST /session/end is 200")
    expect(call(port, "POST", "/chat", {"session_id": sid, "message": Q}, token)[0] == 404, "ended session is 404")


def check_logs(logs: str, token: str) -> None:
    lines = [ln for ln in logs.splitlines() if ln.startswith("{")]
    users = set()
    for ln in lines:
        try:
            users.add(json.loads(ln).get("user"))
        except ValueError:
            raise CheckFailed(f"stdout line is not JSON: {ln[:80]}") from None
    expect(EMAIL.lower() in users, "stdout trace lines are JSON and carry the verified user")
    expect(token not in logs and "sk-ant" not in logs, "no token or key value in container logs")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-image", action="store_true")
    ap.add_argument("--tag", default="poker-assistant:h5-check")
    args = ap.parse_args(argv)
    if not docker_available():
        print("Docker is not available (client missing or daemon not running): container check skipped.")
        return 2
    from cryptography.hazmat.primitives.asymmetric import ec
    priv, other = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    token, jwk = mint(priv)
    other_token, other_jwk = mint(other, email="someone.else@example.com", kid="other")
    name = f"psa-h5-{uuid.uuid4().hex[:8]}"
    tmp = Path(tempfile.mkdtemp(prefix="psa_h5_"))
    built = started = False
    try:
        (tmp / "sitecustomize.py").write_text(SITECUSTOMIZE)
        (tmp / "keys.json").write_text(json.dumps([jwk, other_jwk]))
        tmp.chmod(0o755)
        for f in tmp.iterdir():
            f.chmod(0o644)
        docker("build", "-t", args.tag, str(ROOT), timeout=580)
        built = True
        print(f"ok   image built: {args.tag}")
        docker("run", "-d", "--name", name, "-p", "127.0.0.1::8787", "-v", f"{tmp}:/psa_test:ro",
               "-e", "PSA_LLM=mock", "-e", "PSA_HOSTED=1", "-e", f"PSA_IAP_AUDIENCE={AUDIENCE}",
               "-e", "PYTHONPATH=/app/src:/psa_test", args.tag)
        started = True
        port = int(docker("port", name, "8787/tcp").stdout.strip().splitlines()[0].rsplit(":", 1)[1])
        deadline = time.monotonic() + 60
        while True:
            try:
                if call(port, "GET", "/health")[0] == 200:
                    break
            except (OSError, ValueError):
                pass
            if time.monotonic() > deadline:
                raise CheckFailed("container did not become healthy in 60 s: " + docker("logs", name, check=False).stderr[-300:])
            time.sleep(0.5)
        run_flow(port, token, other_token)
        env = docker("inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", name).stdout
        expect(not any(ln.startswith("ANTHROPIC") for ln in env.splitlines()), "container has no ANTHROPIC* variable")
        user = docker("inspect", "-f", "{{.Config.User}}", name).stdout.strip()
        expect(user == "psa", "container runs as the non-root user psa", user)
        logs = docker("logs", name)
        check_logs(logs.stdout + logs.stderr, token)
        print("PASS: container check")
        rc = 0
    except CheckFailed as e:
        print(f"FAIL: {e}")
        rc = 1
    finally:
        if started:
            docker("rm", "-f", name, check=False)
        if built and not args.keep_image:
            docker("rmi", "-f", args.tag, check=False)
        shutil.rmtree(tmp, ignore_errors=True)
        left = docker("ps", "-a", "-q", "--filter", f"name={name}", check=False).stdout.strip()
        print("cleanup: container removed" if not left else f"cleanup: container {left} STILL PRESENT")
    return 3 if left else rc


if __name__ == "__main__":
    sys.exit(main())
