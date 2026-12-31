"""Ensure the zero-SAT verifier is strictly isolated from SAT/encoder modules."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

FORBIDDEN = {
    "pysat",
    "pindakaas",
    "scipy",
    "ortools",
    "clingo",
    "encoder",
    "solver",
    "totalizer",
    "hall",
}
VERIFIER_PATH = Path(__file__).resolve().parent.parent / "pn_tsm" / "verifier.py"


def test_verifier_ast_has_no_forbidden_imports() -> None:
    tree = ast.parse(VERIFIER_PATH.read_text(encoding="utf-8"), filename=str(VERIFIER_PATH))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = set(alias.name.split("."))
                found.update(parts & FORBIDDEN)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                parts = set(node.module.split("."))
                found.update(parts & FORBIDDEN)
            for alias in node.names:
                if alias.name in FORBIDDEN:
                    found.add(alias.name)
    assert not found, f"verifier.py imports forbidden modules: {sorted(found)}"


def test_verifier_imports_without_sat_packages_in_subprocess() -> None:
    repo_root = str(VERIFIER_PATH.parent.parent)
    code = f"""
import importlib.abc
import sys

FORBIDDEN = {sorted(FORBIDDEN)!r}

class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        parts = fullname.split(".")
        if any(p in FORBIDDEN for p in parts):
            raise ImportError(f"Blocked forbidden import: {{fullname}}")
        return None

sys.meta_path.insert(0, Blocker())
sys.path.insert(0, {repo_root!r})

# Load verifier directly without triggering pn_tsm/__init__.py (which imports encoder/solver)
import types
import importlib.util
pkg = types.ModuleType("pn_tsm")
pkg.__path__ = [{str(VERIFIER_PATH.parent)!r}]
sys.modules["pn_tsm"] = pkg

spec_m = importlib.util.spec_from_file_location("pn_tsm.model", {str(VERIFIER_PATH.parent / "model.py")!r})
mod_m = importlib.util.module_from_spec(spec_m)
sys.modules["pn_tsm.model"] = mod_m
spec_m.loader.exec_module(mod_m)

spec_v = importlib.util.spec_from_file_location("pn_tsm.verifier", {str(VERIFIER_PATH)!r})
mod_v = importlib.util.module_from_spec(spec_v)
sys.modules["pn_tsm.verifier"] = mod_v
spec_v.loader.exec_module(mod_v)

# Smoke-test verify_solution and brute_force_solve with zero SAT libs loaded
inst = mod_m.PNTSMInstance.create(
    M=(0,), W=(0,), E=((0, 0),),
    U_M={{(0, 0): 10}}, U_W={{(0, 0): 10}},
    theta_M={{0: 0}}, theta_W={{0: 0}},
)
rep = mod_v.verify_solution(inst, frozenset({{(0, 0)}}), variant="A", reported_objective=1)
assert rep.ok, rep.errors
bf = mod_v.brute_force_solve(inst, variant="A")
assert bf.is_sat and bf.optimal_objective == 1
print("ISOLATION_OK")
"""
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "ISOLATION_OK" in proc.stdout
