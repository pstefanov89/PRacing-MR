"""24.12: the version is chosen when a pull request is merged, not when it is written (.github/workflows/release.yml).

Before: every open pull request had its own number in VERSION. Merged in another order, a lower number came out after a
higher one, and Studio never offered it. Now a pull request only adds changes/<name>.md (see changes/README.md): what
is new and how big it is. The next version = the last released one (git tag) plus the biggest step of the files added
since then. Nothing is written back to main: the build stamps the number into its own copy.

    python packaging/next_version.py plan                       -> version=, since=, changes= (for $GITHUB_OUTPUT)
    python packaging/next_version.py plan-beta                  -> the same for a beta: 0.20.0-beta.1, -beta.2, ...
    python packaging/next_version.py stamp <version> <since>    -> VERSION, __version__, a CHANGELOG.md section
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = ("fix", "feature", "major")   # from the smallest


class ChangeError(Exception):
    pass


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root, check=True, capture_output=True,
                          encoding="utf-8").stdout


def last_release(tags: list[str]) -> str:
    """The highest stable tag (v0.19.1); betas (v0.20.0-beta.1) are not releases."""
    found = [tuple(int(x) for x in m.groups()) for t in tags if (m := re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", t.strip()))]
    if not found:
        raise ChangeError("no release tag (vX.Y.Z): was the repository fetched with its tags?")
    return "v%d.%d.%d" % max(found)


def parse_change(text: str, name: str) -> tuple[str, list[str]]:
    """One file: the step and its "- " lines. Anything else is an error: better in the pull request than in a release."""
    lines = [x.strip() for x in text.lstrip("\ufeff").splitlines() if x.strip()]
    if not lines or lines[0] not in STEPS:
        raise ChangeError(f"{name}: the first line must be one of: {', '.join(STEPS)}")
    notes = lines[1:]
    if not notes or any(not x.startswith("- ") for x in notes):
        raise ChangeError(f"{name}: after '{lines[0]}' it needs lines that start with '- '")
    return lines[0], notes


def new_changes(root: Path, since: str) -> list[tuple[str, list[str]]]:
    """The files in changes/ that the last release did not have, the biggest step first."""
    names = git(root, "diff", "--name-only", "--no-renames", "--diff-filter=A", since, "HEAD", "--", "changes")
    out = []
    for name in sorted(names.splitlines()):
        if name.endswith(".md") and name != "changes/README.md":
            out.append(parse_change((root / name).read_text(encoding="utf-8"), name))
    return sorted(out, key=lambda c: -STEPS.index(c[0]))


def bump(version: str, step: str) -> str:
    major, minor, patch = (int(x) for x in version.lstrip("v").split("."))
    if step == "major":
        return f"{major + 1}.0.0"
    return f"{major}.{minor + 1}.0" if step == "feature" else f"{major}.{minor}.{patch + 1}"


def next_beta(version: str, tags: list[str]) -> str:
    """21.12: a beta of an open pull request: the first free number after the tagged betas of this version."""
    pattern = re.compile(rf"v{re.escape(version)}-beta\.(\d+)")
    used = [int(m.group(1)) for t in tags if (m := pattern.fullmatch(t.strip()))]
    return f"{version}-beta.{max(used, default=0) + 1}"


def plan(root: Path = ROOT, beta: bool = False) -> dict[str, str]:
    """The next version; without new files it is the last release itself and changes=0 (nothing to publish)."""
    tags = git(root, "tag", "--list", "v*").splitlines()
    since = last_release(tags)
    changes = new_changes(root, since)
    version = bump(since, changes[0][0]) if changes else since.lstrip("v")
    if beta and changes:
        version = next_beta(version, tags)
    return {"version": version, "since": since, "changes": str(len(changes))}


def stamp(version: str, since: str, root: Path = ROOT) -> None:
    """Only in the build's copy: the number (both places) and the lines as a "## <version>" section at the top."""
    notes = [line for _step, lines in new_changes(root, since) for line in lines]
    if not notes:
        raise ChangeError(f"no new files in changes/ since {since}")
    init = root / "studio" / "pracing_mr" / "__init__.py"
    text, n = re.subn(r'__version__ = "[^"]*"', f'__version__ = "{version}"', init.read_text(encoding="utf-8"))
    if n != 1:
        raise ChangeError(f"no __version__ line in {init}")
    log = root / "CHANGELOG.md"
    head, mark, rest = log.read_text(encoding="utf-8").partition("\n## ")
    if not mark:
        raise ChangeError("CHANGELOG.md has no '## <version>' section")
    log.write_text(f"{head}\n## {version}\n\n" + "\n".join(notes) + "\n" + mark + rest, encoding="utf-8", newline="\n")
    init.write_text(text, encoding="utf-8", newline="\n")
    (root / "VERSION").write_text(version + "\n", encoding="ascii", newline="\n")


def main(argv: list[str]) -> int:
    try:
        if argv[1:] in (["plan"], ["plan-beta"]):
            print("\n".join(f"{k}={v}" for k, v in plan(beta=argv[1] == "plan-beta").items()))
            return 0
        if len(argv) == 4 and argv[1] == "stamp":
            stamp(argv[2], argv[3])
            return 0
    except ChangeError as e:
        print(f"::error::{e}")
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
