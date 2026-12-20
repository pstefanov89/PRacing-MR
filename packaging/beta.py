"""21.12: a beta (pre-release) from an open pull request, before it is merged (.github/workflows/release.yml).

The user tests a new feature on the installed Studio: with the beta program on (About), Studio offers the beta as an
update. A bug is fixed in the same PR and the next beta is built; the real version comes out only after the merge.

    python packaging/beta.py next <version> [tags...]  -> the next beta: 0.20.0-beta.1, -beta.2, ...
    python packaging/beta.py set <version>              -> writes VERSION and studio/pracing_mr/__init__.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "studio" / "pracing_mr" / "__init__.py"


def next_beta(version: str, tags: list[str]) -> str:
    """The first free number after the betas of this version that are already tagged (v0.20.0-beta.N)."""
    base = version.strip().split("-")[0]
    pattern = re.compile(rf"^v?{re.escape(base)}-beta\.(\d+)$")
    used = [int(m.group(1)) for t in tags if (m := pattern.match(t.strip()))]
    return f"{base}-beta.{max(used, default=0) + 1}"


def set_version(version: str, root: Path = ROOT) -> None:
    """VERSION and __version__ together (test_version checks that they match)."""
    (root / "VERSION").write_text(version + "\n", encoding="ascii", newline="\n")
    init = root / "studio" / "pracing_mr" / "__init__.py"
    text = init.read_text(encoding="utf-8")
    new, n = re.subn(r'__version__ = "[^"]*"', f'__version__ = "{version}"', text)
    if n != 1:
        raise ValueError(f"no __version__ line in {init}")
    init.write_text(new, encoding="utf-8")


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "next":
        print(next_beta(argv[2], argv[3:]))
        return 0
    if len(argv) == 3 and argv[1] == "set":
        set_version(argv[2].strip())
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
