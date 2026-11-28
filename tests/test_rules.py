import ast
import io
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = [ROOT / "src", ROOT / "tests", ROOT / "parity"]


def sources():
    for d in DIRS:
        if d.exists():
            yield from sorted(p for p in d.rglob("*.py") if ".venv" not in p.parts)


def test_ascii_only():
    bad = [str(p) for p in sources() if any(b > 127 for b in p.read_bytes())]
    assert not bad, bad


def test_no_comments():
    bad = []
    for p in sources():
        toks = tokenize.generate_tokens(io.StringIO(p.read_text()).readline)
        for t in toks:
            if t.type == tokenize.COMMENT:
                bad.append(f"{p}:{t.start[0]}")
    assert not bad, bad


def test_no_docstrings():
    bad = []
    for p in sources():
        tree = ast.parse(p.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if ast.get_docstring(node) is not None:
                    bad.append(f"{p}:{getattr(node, 'lineno', 1)}")
    assert not bad, bad


def test_no_fig_variable_in_src():
    bad = []
    for p in (ROOT / "src").rglob("*.py"):
        tree = ast.parse(p.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "fig":
                bad.append(f"{p}:{node.lineno}")
            if isinstance(node, ast.arg) and node.arg == "fig":
                bad.append(f"{p}:{node.lineno}")
    assert not bad, bad
