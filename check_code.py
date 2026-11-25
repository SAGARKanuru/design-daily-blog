#!/usr/bin/env python3
"""Make sure every code example in every post really runs.

For each post, the ```python blocks are run in order in one shared module,
so later blocks can use classes from earlier ones. An ```output block holds
the exact text the python blocks above it should print (counted since the
previous ```output block). This check compares the two, so the output shown
to readers stays accurate.

    python check_code.py           # check every post
    python check_code.py 07 12     # check only posts whose names start with 07 or 12
"""
import contextlib
import io
import re
import sys
import traceback
import types
from pathlib import Path

FENCE = re.compile(r"^```(\w+)[^\n]*\n(.*?)^```[ \t]*$", re.S | re.M)


def check(path: Path) -> list[str]:
    errors: list[str] = []
    module = types.ModuleType(f"post_{path.stem.replace('-', '_')}")
    sys.modules[module.__name__] = module
    captured = io.StringIO()
    for n, (lang, code) in enumerate(FENCE.findall(path.read_text(encoding="utf-8")), 1):
        if lang == "python":
            try:
                with contextlib.redirect_stdout(captured):
                    exec(compile(code, f"{path.name}[block {n}]", "exec"), module.__dict__)
            except Exception:
                errors.append(f"block {n} raised:\n{traceback.format_exc(limit=3)}")
                return errors
        elif lang == "output":
            got, want = captured.getvalue().strip(), code.strip()
            if got != want:
                errors.append(f"block {n} output mismatch\n--- expected ---\n{want}\n--- actual ---\n{got}")
            captured = io.StringIO()
    return errors


def main() -> int:
    prefixes = sys.argv[1:]
    posts = sorted(Path(__file__).resolve().parent.joinpath("posts").glob("*.md"))
    if prefixes:
        posts = [p for p in posts if p.name.startswith(tuple(prefixes))]
    failed = 0
    for path in posts:
        errors = check(path)
        status = "ok" if not errors else "FAIL"
        print(f"{status:4} {path.name}")
        for e in errors:
            print("     " + e.replace("\n", "\n     "))
        failed += bool(errors)
    print(f"\n{len(posts) - failed}/{len(posts)} posts passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
