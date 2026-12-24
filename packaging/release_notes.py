"""20.12: the notes of one version from CHANGELOG.md, for the GitHub release (.github/workflows/release.yml).

Studio shows the "- " lines at the start of the release text before it updates (studio/pracing_mr/updates.py).
Usage: python packaging/release_notes.py <version> [CHANGELOG.md]. Exit code 1 if the version has no lines.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# SignPath Foundation: the download pages link to the code signing policy. Not a "- " line: Studio does not show it.
FOOTER = ("[Code signing policy](https://github.com/pstefanov89/PRacing-MR#code-signing-policy) | "
          "[Privacy](https://github.com/pstefanov89/PRacing-MR#privacy)")


def section(text: str, version: str) -> list[str]:
    """The "- " lines under "## <version>", up to the next "## "."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip() == version
            continue
        if inside and line.strip().startswith("- ") and line.strip()[2:].strip():
            out.append(line.strip())
    return out


def main(argv: list[str]) -> int:
    version = argv[1].strip()
    path = Path(argv[2]) if len(argv) > 2 else ROOT / "CHANGELOG.md"
    lines = section(path.read_text(encoding="utf-8"), version)
    if not lines:
        print(f"CHANGELOG.md has no lines for {version}: add a '## {version}' section", file=sys.stderr)
        return 1
    sys.stdout.write("\n".join(lines) + "\n\n" + FOOTER + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
