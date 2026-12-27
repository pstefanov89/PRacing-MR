"""Checks every model in models/ and writes index.json, the list PRacing MR Studio reads.

    python tools/build_index.py --check    only check (pull requests)
    python tools/build_index.py            check and write index.json (after a merge)

Only the Python standard library. The limits are the same as in Studio (studio/pracing_mr/model_library.py).
"""
import gzip
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"model.json": 10_000, "wheel.obj.gz": 2_000_000, "photo.jpg": 400_000}
MAX_OBJ = 12_000_000
MAX_TRIANGLES = 150_000
TEXT = {"brand": 40, "model": 60, "description": 600, "author": 40}
LICENSE = "CC0-1.0"
KINDS = {"wheel": "models", "shifter": "shifters", "buttonbox": "buttonboxes"}   # its list in index.json; a Studio without shifters reads only "models"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def check_obj(gz: bytes) -> int:
    """-> triangles; vertices in metres, the size of a steering wheel."""
    with gzip.open(io.BytesIO(gz)) as f:
        data = f.read(MAX_OBJ + 1)
    need(len(data) <= MAX_OBJ, "wheel.obj is too big")
    v, faces = [], []
    for n, line in enumerate(data.decode("ascii").splitlines(), 1):
        p = line.split()
        if not p or p[0].startswith("#"):
            continue
        need(len(p) == 4 and p[0] in ("v", "f"), f"wheel.obj line {n}: only v and f with three values")
        if p[0] == "v":
            v.append(tuple(map(float, p[1:])))
        else:
            faces.append(tuple(map(int, p[1:])))
    need(v and 0 < len(faces) <= MAX_TRIANGLES, "no triangles or too many")
    need(all(math.isfinite(x) and abs(x) <= 1 for p in v for x in p), "a vertex is too far")
    need(all(1 <= i <= len(v) for f in faces for i in f), "a triangle without a vertex")
    span = 1000 * max(max(p[k] for p in v) - min(p[k] for p in v) for k in (0, 1))
    need(100 <= span <= 600, f"{span:.0f} mm is not a steering wheel, a shifter or a button box")
    return len(faces)


def entry(folder: Path) -> dict:
    need(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+){0,20}", folder.name), "bad folder name")
    names = {p.name for p in folder.iterdir()}
    need(names == set(FILES), f"the files must be exactly {', '.join(sorted(FILES))}")
    raw = {}
    for name, limit in FILES.items():
        p = folder / name
        need(p.is_file() and not p.is_symlink(), f"{name} is not a file")
        need(p.stat().st_size <= limit, f"{name} is over {limit:,} bytes")
        raw[name] = p.read_bytes()
    info = json.loads(raw["model.json"].decode("utf-8"))
    need(info.get("id") == folder.name, "the id is not the folder name")
    need(info.get("license") == LICENSE, f"the license is not {LICENSE}")
    for k, limit in TEXT.items():
        need(isinstance(info.get(k), str) and len(info[k]) <= limit, f"{k}: text up to {limit} characters")
    need(info.get("kind", "wheel") in KINDS, "unknown kind")
    need(info["brand"].strip() and info["model"].strip(), "brand and model are needed")
    need(isinstance(info.get("size_mm"), (int, float)) and 100 <= info["size_mm"] <= 900, "bad size_mm")
    need(isinstance(info.get("date"), str) and re.fullmatch(r"\d{4}-\d\d-\d\d", info["date"]), "bad date")
    need(raw["photo.jpg"].startswith(b"\xff\xd8\xff"), "photo.jpg is not a JPEG")
    return {**{k: info[k] for k in ("id", *TEXT, "size_mm", "date")}, "triangles": check_obj(raw["wheel.obj.gz"]),
            "obj_sha256": hashlib.sha256(raw["wheel.obj.gz"]).hexdigest(),
            "photo_sha256": hashlib.sha256(raw["photo.jpg"]).hexdigest()}


def main(check: bool) -> int:
    lists, bad = {key: [] for key in KINDS.values()}, 0
    for folder in sorted(p for p in (ROOT / "models").glob("*") if p.is_dir()):
        try:
            found = entry(folder)
            kind = json.loads((folder / "model.json").read_text(encoding="utf-8")).get("kind", "wheel")
            lists[KINDS[kind]].append(found)
        except (ValueError, OSError, EOFError, KeyError, TypeError, AttributeError) as e:
            bad += 1
            print(f"BAD {folder.name}: {e}")
    print(f"{sum(map(len, lists.values()))} good, {bad} bad")
    if not check:       # a bad one is left out, the others stay available
        text = json.dumps({"format": 1, **lists}, indent=1, ensure_ascii=False) + "\n"
        (ROOT / "index.json").write_text(text, encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
