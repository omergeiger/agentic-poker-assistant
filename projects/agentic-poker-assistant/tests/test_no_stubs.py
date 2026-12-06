"""Stub check (S-N): no TODO-style markers and no pass-only function bodies in src/ and scripts/; no key material."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKERS = re.compile(r"TODO|FIXME|NotImplementedError|pass  # stub|raise NotImplemented")
KEY_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}")


def py_files(*dirs):
    for d in dirs:
        yield from sorted((ROOT / d).rglob("*.py"))


def test_no_marker_strings_in_src_and_scripts():
    hits = []
    for f in list(py_files("src", "scripts")) + sorted((ROOT / "src").rglob("*.c")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if MARKERS.search(line):
                hits.append(f"{f.relative_to(ROOT)}:{n}")
    assert hits == []


def test_no_pass_only_function_bodies():
    bad = []
    for f in py_files("src", "scripts"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = [b for b in node.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
                if all(isinstance(b, ast.Pass) for b in body) or body == []:
                    bad.append(f"{f.relative_to(ROOT)}:{node.lineno} {node.name}")
    assert bad == []


def test_no_key_material_in_repo_files():
    hits = [str(f.relative_to(ROOT)) for d in ("src", "scripts", "tests", "data/tables")
            for f in sorted((ROOT / d).rglob("*")) if f.is_file() and f.suffix in {".py", ".c", ".csv", ".md", ".json"}
            and KEY_PATTERN.search(f.read_text(encoding="utf-8"))]
    assert hits == []


def test_tests_do_not_read_the_api_key():
    this = Path(__file__).name
    for f in py_files("tests"):
        if f.name != this:
            assert "ANTHROPIC_API_KEY" not in f.read_text(encoding="utf-8"), f.name
