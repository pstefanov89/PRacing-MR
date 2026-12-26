"""New models from Studio (python tools/collect.py <inbox>, run by .github/workflows/wheel-models.yml in main):
each good one becomes a pull request to this branch. One that already had a pull request is not offered again."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

from build_index import ROOT, entry

BASE = "wheel-models"
INBOX_REPO = "pstefanov89/PRacing-MR-reports"
OWNER = "pstefanov89"     # mentioned in each pull request: GitHub sends an e-mail
MAX_OPEN = 20       # a flood waits in the inbox, not in the list of pull requests
BOT = ("-c", "user.name=github-actions[bot]", "-c",
       "user.email=41898282+github-actions[bot]@users.noreply.github.com")


def run(*cmd) -> str:
    return subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def text(info: dict, repo: str) -> str:
    """A stranger's text goes in a code block: no mentions, links or pictures of theirs."""
    mid = info["id"]
    shown = json.dumps(info, indent=2, ensure_ascii=False).replace("`", "'")
    return (f"@{OWNER}, a new model to check.\n\n![photo](https://raw.githubusercontent.com/{repo}/share/{mid}/models/{mid}/photo.jpg)\n\n"
            f"```json\n{shown}\n```\n\nMerge = everyone sees it in Studio. Close = refused.\n\n"
            f"E-mail of the sender, if given (private): https://github.com/{INBOX_REPO}/blob/main/model-contacts/{mid}.txt\n")


def main(inbox: Path) -> int:
    folders = sorted(p for p in inbox.glob("*") if p.is_dir() and (p / "model.json").exists())
    pulls = json.loads(run("gh", "pr", "list", "--base", BASE, "--state", "all", "--limit", "5000",
                           "--json", "headRefName,state"))
    seen = {p["headRefName"] for p in pulls}
    free = MAX_OPEN - sum(p["state"] == "OPEN" for p in pulls)
    repo = run("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    for src in folders:
        branch = f"share/{src.name}"
        if branch in seen or (ROOT / "models" / src.name).exists():
            continue
        try:
            info = entry(src)
            kind = json.loads((src / "model.json").read_text(encoding="utf-8")).get("kind", "wheel").capitalize()
        except (ValueError, OSError, EOFError, KeyError, TypeError, AttributeError) as e:
            print(f"skipped {src.name!r}: {e}".replace("::", ": :"))
            continue
        if free <= 0:
            print("too many open pull requests; the rest wait")
            break
        free -= 1
        run("git", "checkout", "-q", "-B", branch, f"origin/{BASE}")
        shutil.copytree(src, ROOT / "models" / src.name)
        run("git", "add", "--", f"models/{src.name}")
        run("git", *BOT, "commit", "-q", "-m", f"Add {src.name}")
        run("git", "push", "-q", "--force", "origin", branch)
        title = " ".join("".join(c if c not in "@#`<>" else " " for c in f"{info['brand']} {info['model']}").split())
        run("gh", "pr", "create", "--base", BASE, "--head", branch, "--title", f"{kind} model: {title}",
            "--body", text(info, repo))
        run("git", "checkout", "-q", "-B", BASE, f"origin/{BASE}")
        print(f"offered {src.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
