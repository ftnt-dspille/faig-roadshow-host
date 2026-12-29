#!/usr/bin/env python3
"""Is every FIXME of the Python chapter fixed? Exit code 0 when it is.

    workshop_fixmes.py ~/pyfortiaigate/examples/workshop

It reads the code and runs nothing. The word FIXME stays in the comments of a script that is fixed, so this looks at
the values that students fill in.
"""
import ast
import sys
from pathlib import Path

VALUES = {"02_red_team.py": "was_blocked", "03_scan_first.py": "DETECTOR", "05_spend_report.py": "rankings", "06_regex_playground.py": "PATTERN"}
PROMPTS = 4  # as they come; a student adds one


def assigned(tree: ast.AST, name: str) -> list:
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]


def counts_hits(tree: ast.AST) -> bool:
    """per_detector[...] is set, or per_detector.update(...) is called."""
    def counter(n: ast.AST) -> bool:
        return isinstance(n, ast.Name) and n.id == "per_detector"
    return any(isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) and counter(n.value)
               or isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update" and counter(n.func.value)
               for n in ast.walk(tree))


def fixed(folder: Path) -> bool:
    try:
        trees = {n: ast.parse((folder / n).read_text()) for n in (*VALUES, "04_who_blocked_me.py")}
    except (OSError, SyntaxError, ValueError):
        return False
    for script, name in VALUES.items():
        values = assigned(trees[script], name)
        if not values or any(isinstance(v, ast.Constant) and v.value in (None, "") for v in values):
            return False
    prompts = assigned(trees["02_red_team.py"], "PROMPTS")
    return bool(prompts) and len(getattr(prompts[-1], "elts", ())) > PROMPTS and counts_hits(trees["04_who_blocked_me.py"])


if __name__ == "__main__":
    raise SystemExit(0 if fixed(Path(sys.argv[1])) else 1)
