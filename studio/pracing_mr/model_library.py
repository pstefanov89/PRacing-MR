"""22.12 (потребителят): библиотека с модели на волани, които хората споделят от Studio.

Бранчът BRANCH на репото: models/<id>/ = model.json, wheel.obj.gz, photo.jpg; index.json = списъкът (прави го workflow
при мърдж). Studio чете списъка и сваля избраните направо от GitHub. Споделяне: Studio -> pracinglab.com/api/model ->
частното репо -> workflow -> PR към бранча; моделът се вижда за другите чак след преглед и мърдж.

Моделите са като wheel.obj на слоя (метри, оста в 0, лицето към пилота): зареждат се без нов внос. Локално:
%LOCALAPPDATA%/PRacing-MR/models/<id>/ (model.json, wheel.obj, photo.jpg); списъкът и снимките от него: models/_cache.
Всичко от мрежата е чуждо: адресите се правят само от проверено id, файловете се проверяват (размер, SHA-256) и моделът
се чете и записва наново, преди да стигне до слоя.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import urllib.error
import urllib.request
import uuid
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import report, settings, updates, wheel_mesh

BRANCH = "wheel-models"
RAW = f"https://raw.githubusercontent.com/{updates.REPO}/{BRANCH}"
LICENSE = "CC0-1.0"
TIMEOUT_S = 15.0
# същите граници: worker/api.js (сайтът) и tools/build_index.py (бранчът с моделите)
MAX_INDEX = 5_000_000
MAX_GZ = 2_000_000
MAX_OBJ = 12_000_000
MAX_PHOTO = 400_000
MAX_TRIANGLES = 150_000
PHOTO_PX = 900
SIZE_MM = (100.0, 600.0)
LIMITS = {"brand": 40, "model": 60, "description": 600, "author": 40}
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+){0,20}")
SHA = re.compile(r"[0-9a-f]{64}")
BRANDS = ("Asetek", "Cammus", "Conspit", "Cube Controls", "Fanatec", "GSI", "Logitech", "MOZA", "Simagic", "Simucube",
          "Sim-Lab", "Thrustmaster", "VRS", "DIY")


class LibraryError(Exception):
    pass


@dataclass(frozen=True)
class Kind:
    """26.12: същата библиотека и за други предмети. key: редът им в index.json; Studio отпреди тях чете само „models“
    (воланите) и не ги вижда. Файлът на модела винаги се казва wheel.obj(.gz)."""
    name: str
    key: str
    folder: str       # в %LOCALAPPDATA%/PRacing-MR
    title: str
    noun: str
    example: str
    mine: str
    brands: tuple


WHEEL = Kind("wheel", "models", "models", "Wheel models", "wheel", "GT Neo", "My wheel", BRANDS)
SHIFTER = Kind("shifter", "shifters", "shifters", "Shifter models", "shifter", "TH8A", "My shifter",
               ("Fanatec", "Logitech", "MOZA", "Simagic", "SIMSONN", "SHH", "Thrustmaster", "DIY"))
BUTTONBOX = Kind("buttonbox", "buttonboxes", "buttonboxes", "Button box models", "button box", "CB1", "My button box",
                 ("DSD", "Fanatec", "GSI", "Logitech", "MOZA", "PXN", "Simagic", "Sim-Lab", "Thrustmaster", "DIY"))


@dataclass
class Entry:
    id: str
    brand: str = ""
    model: str = ""
    description: str = ""
    author: str = ""
    size_mm: float = 0.0
    triangles: int = 0
    date: str = ""
    obj_sha256: str = ""       # на wheel.obj.gz; "" = само на този компютър (мой)
    photo_sha256: str = ""
    note: str = ""             # 27.12: от потребителя, само на този компютър (Library.set_label)
    ready: bool = False        # 29.12: идва със Studio (Library.add_ready): само се зарежда и изнася

    @property
    def title(self) -> str:
        return f"{self.brand} {self.model}".strip() or self.id

    @property
    def mine(self) -> bool:
        return not self.obj_sha256 and not self.ready


def clean(text, limit: int, lines: bool = False) -> str:
    """Чужд текст: без управляващи знаци, на един ред (освен описанието), до limit знака."""
    t = "".join(c if c.isprintable() or (lines and c == "\n") else " " for c in str(text or ""))
    return "\n".join(" ".join(x.split()) for x in t.split("\n")).strip()[:limit]


def parse_entry(d) -> Entry | None:
    """Ред от index.json или model.json; None = негоден (пропуска се, другите остават)."""
    if not isinstance(d, dict) or not isinstance(d.get("id"), str) or len(d["id"]) > 120 or not ID.fullmatch(d["id"]):
        return None
    try:
        size, tris = float(d.get("size_mm") or 0), int(d.get("triangles") or 0)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(size):
        return None
    text = {k: clean(d.get(k), n, k == "description") for k, n in LIMITS.items()}
    sha = {k: d[k] if isinstance(d.get(k), str) and SHA.fullmatch(d[k]) else "" for k in ("obj_sha256", "photo_sha256")}
    return Entry(d["id"], size_mm=size, triangles=tris, date=clean(d.get("date"), 10), **text, **sha)


def parse_index(data, kind: Kind = WHEEL) -> list[Entry]:
    rows = data.get(kind.key) if isinstance(data, dict) else None
    if rows is None and kind is not WHEEL and isinstance(data, dict):
        return []           # списък отпреди този вид предмети
    if not isinstance(rows, list):
        raise LibraryError("the model list is damaged")
    found = {e.id: e for e in map(parse_entry, rows) if e and e.obj_sha256}
    return sorted(found.values(), key=lambda e: e.title.lower())


def check_obj(data: bytes) -> wheel_mesh.Mesh:
    """Модел от мрежата: чете се само v/f; индексите и мерките трябва да са като на волан (в метри)."""
    verts, faces = [], []
    try:
        for line in data.decode("ascii").splitlines():
            p = line.split()
            if p[:1] == ["v"]:
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif p[:1] == ["f"]:
                a, b, c = p[1:]
                faces.append(tuple(int(x.split("/")[0]) - 1 for x in (a, b, c)))
        v, f = np.array(verts, float), np.array(faces, np.int64)
    except (ValueError, IndexError, OverflowError):
        raise LibraryError("the model file is damaged") from None
    if not len(v) or not len(f) or len(f) > MAX_TRIANGLES:
        raise LibraryError("the model is empty or too detailed")
    if not np.isfinite(v).all() or f.min() < 0 or f.max() >= len(v):
        raise LibraryError("the model file is damaged")
    span = float(np.ptp(v[:, :2], axis=0).max()) * 1000
    if not SIZE_MM[0] <= span <= SIZE_MM[1] or np.abs(v).max() > 1.0:
        raise LibraryError(f"the model is not the size of a wheel or a shifter ({span:.0f} mm)")
    return wheel_mesh.Mesh(v, f)


def gunzip(data: bytes, limit: int = MAX_OBJ) -> bytes:
    """До limit байта: малък файл, който се разгъва до гигабайти, се отказва."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:
            out = g.read(limit + 1)
    except (OSError, EOFError, ValueError, zlib.error):
        raise LibraryError("the model file is damaged") from None
    if len(out) > limit:
        raise LibraryError("the model is too big")
    return out


def fetch(url: str, limit: int, timeout: float = TIMEOUT_S) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "PRacingStudio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise LibraryError("the model library is not available" if e.code == 404 else f"GitHub answered {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LibraryError("no connection to GitHub") from e
    if len(data) > limit:
        raise LibraryError("the file is too big")
    return data


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


IN_GAME = "in-the-game"      # моделът в играта, когато го няма в списъка (Library.add_own)
PREVIEW = "the-preview"     # 27.12: отворен файл, който още не е в играта (в Library.own)


class Library:
    def __init__(self, root: Path | None = None, base: str = RAW, get=fetch, kind: Kind = WHEEL):
        self.kind = kind
        self.root = Path(root) if root else settings.data_dir() / kind.folder
        self.base, self.get = base, get
        self.cache = self.root / "_cache"
        self.own: dict[str, tuple[Entry, Path, Path | None]] = {}      # 27.12: моделът в играта и предишният (add_own)

    # --- списъкът ---
    def cached(self) -> list[Entry]:
        """Последният списък (без мрежа); няма или повреден = празен."""
        try:
            return parse_index(json.loads((self.cache / "index.json").read_text(encoding="utf-8")), self.kind)
        except (OSError, ValueError, LibraryError, RecursionError):
            return []

    def sync(self) -> list[Entry]:
        data = self.get(f"{self.base}/index.json", MAX_INDEX)
        try:
            found = parse_index(json.loads(data.decode("utf-8")), self.kind)
        except (ValueError, RecursionError):
            raise LibraryError("the model list is damaged") from None
        _write(self.cache / "index.json", data)
        try:
            self.match(found)
        except OSError:
            pass                # само не знаем кои мои са споделени
        return found

    # --- 30.12 (потребителят): „ако ги имаш локално да не ти ги показва два пъти“: моят модел, който е и споделен ---
    def sent(self) -> dict[str, str]:
        """SHA-256 на мой файл -> SHA-256 на споделения от него wheel.obj.gz (като в index.json)."""
        try:
            d = json.loads((self.root / "shared.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}

    def mark_sent(self, sha: str, gz_sha: str) -> None:
        if sha:
            _write(self.root / "shared.json", json.dumps({**self.sent(), sha: gz_sha}, indent=2).encode("utf-8"))

    def match(self, online: list[Entry]) -> None:
        """Във фоновата нишка (около секунда за голям модел, веднъж за файл): моите с размера и триъгълниците на
        споделен се сравняват по съдържание. Така се познават и споделените преди shared.json или от друг компютър."""
        for e in [*(x[0] for x in list(self.own.values())), *self.stored().values()]:
            if e.mine and any(o.triangles == e.triangles and abs(o.size_mm - e.size_mm) <= 0.1 for o in online):
                sha = sha_of(self.obj(e.id))
                if sha and sha not in self.sent():
                    try:
                        self.mark_sent(sha, hashlib.sha256(share_gz(wheel_mesh.read_obj(self.obj(e.id)))).hexdigest())
                    except (ValueError, IndexError):
                        continue

    def twins(self, local: dict[str, Entry], online: dict[str, Entry]) -> dict[str, str]:
        """id на мой модел -> id на същия в списъка на споделените."""
        sent = self.sent()
        shared = {e.obj_sha256: e.id for e in online.values()}
        found = {e.id: shared.get(sent.get(self._label_key(e), "")) for e in local.values() if e.mine} if sent else {}
        return {mine: other for mine, other in found.items() if other}

    def add_own(self, mid: str, obj_path: Path, name: str, render=None) -> bool:
        """27.12 (потребителят: „имам модели при мен, но не се появяват“): файл извън библиотеката, който и той е мой
        модел. Показва се в списъка, без да се копира; False = няма го или вече е там."""
        obj_path = Path(obj_path)
        try:
            data = obj_path.read_bytes()
            if self.find(obj_path) or any(p.read_bytes() == data for _e, p, _f in self.own.values()):
                return False
            mesh = wheel_mesh.read_obj(obj_path)
            e = Entry(mid, self.kind.mine, clean(name, LIMITS["model"]), size_mm=size_of(mesh, self.kind), triangles=len(mesh.faces),
                      date=dt.date.fromtimestamp(obj_path.stat().st_mtime).isoformat())
            photo = self.cache / f"own2-{hashlib.sha256(data).hexdigest()}.jpg"
            if render and not photo.exists():
                jpeg = render(obj_path)
                if jpeg:
                    for old in self.cache.glob("own*.jpg"):       # само на сегашните два; own- са отрязаните до 27.12
                        if old not in {f for _e, _p, f in self.own.values()}:
                            old.unlink(missing_ok=True)
                    _write(photo, jpeg)
        except (OSError, ValueError, IndexError):
            return False
        self.own[mid] = (e, obj_path, photo if photo.exists() else None)
        return True

    def add_ready(self, mid: str, mesh: wheel_mesh.Mesh, title: str, note: str = "", render=None) -> None:
        """29.12 (потребителят: „менюто на бутон бокса е различно от това на волана“): готовите модели на Studio са в
        същия списък. Файлът и картинката им се правят тук, в кеша."""
        obj = self.cache / f"{mid}.obj"
        obj.parent.mkdir(parents=True, exist_ok=True)
        tmp = obj.with_suffix(".tmp")
        wheel_mesh.write_obj(mesh, tmp)
        os.replace(tmp, obj)
        photo = self.cache / f"{mid}-{sha_of(obj)[:16]}.jpg"
        if render and not photo.exists():
            for old in self.cache.glob(f"{mid}-*.jpg"):      # с предишните размери
                old.unlink(missing_ok=True)
            jpeg = render(obj)
            if jpeg:
                _write(photo, jpeg)
        e = Entry(mid, "", title, note, size_mm=size_of(mesh, self.kind), triangles=len(mesh.faces), ready=True)
        self.own[mid] = (e, obj, photo if photo.exists() else None)

    def photo(self, e: Entry, online: bool = True) -> Path | None:
        """Снимката: от мрежата (кеш по SHA-256) или на моя модел. None = няма (още)."""
        if e.id in self.own:
            return self.own[e.id][2]
        if e.mine:
            p = self.folder(e.id) / "photo.jpg"
            return p if p.exists() else None
        if not e.photo_sha256:
            return None
        p = self.cache / f"{e.photo_sha256}.jpg"
        if not p.exists():
            if not online:
                return None
            _write(p, self._checked(f"{e.id}/photo.jpg", MAX_PHOTO, e.photo_sha256))
        return p

    def _checked(self, name: str, limit: int, sha: str) -> bytes:
        data = self.get(f"{self.base}/models/{name}", limit)
        if hashlib.sha256(data).hexdigest() != sha:
            raise LibraryError("the downloaded file is not the one in the list; refresh and try again")
        return data

    # --- на компютъра ---
    def folder(self, mid: str) -> Path:
        if not ID.fullmatch(mid):
            raise LibraryError("bad model id")
        return self.root / mid

    def obj(self, mid: str) -> Path:
        return self.own[mid][1] if mid in self.own else self.folder(mid) / "wheel.obj"

    def installed(self) -> dict[str, Entry]:
        found = {**{mid: e for mid, (e, _p, _f) in self.own.items()}, **self.stored()}
        labels = self.labels()
        for e in found.values():
            d = labels.get(self._label_key(e), {}) if labels else {}
            if e.mine and (d.get("brand") or d.get("model")):
                e.brand, e.model = d["brand"], d["model"]
            e.note = d.get("note", "")
        return found

    # --- 27.12 (потребителят): марка и модел на моите, бележка за всички; само на този компютър ---
    def labels(self) -> dict[str, dict]:
        try:
            d = json.loads((self.root / "labels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return {}
        return {k: self._label(v.get("brand"), v.get("model"), v.get("note")) for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}

    @staticmethod
    def _label(brand, model, note) -> dict[str, str]:
        return {"brand": clean(brand, LIMITS["brand"]), "model": clean(model, LIMITS["model"]),
                "note": clean(note, LIMITS["description"], True)}

    def _label_key(self, e: Entry) -> str:
        """Моят модел: по съдържанието на файла (същият е и в играта, и като предишен, и в списъка); чуждият: по id."""
        return sha_of(self.obj(e.id)) if e.mine else e.id

    def label(self, e: Entry) -> dict[str, str]:
        return self.labels().get(self._label_key(e)) or self._label("", "", "")

    def set_label(self, e: Entry, brand: str = "", model: str = "", note: str = "") -> None:
        """Празни марка и модел: пак както е било."""
        key, labels = self._label_key(e), self.labels()
        if not key:
            raise LibraryError("the model file is not there")
        labels[key] = self._label(brand, model, note) if e.mine else self._label("", "", note)
        if not any(labels[key].values()):
            del labels[key]
        self._write_labels(labels)

    def _write_labels(self, labels: dict) -> None:
        _write(self.root / "labels.json", json.dumps(labels, indent=2, ensure_ascii=False).encode("utf-8"))

    def is_preview(self, mid: str) -> bool:
        return mid == PREVIEW and mid in self.own

    def carry_label(self, old: str, new: str) -> None:
        """Същият волан, записан с други настройки (друг файл): името и бележката остават."""
        labels = self.labels()
        if old in labels and new and new not in labels:
            labels[new] = labels[old]
            self._write_labels(labels)

    def stored(self) -> dict[str, Entry]:
        """Само това, което е в папката на библиотеката."""
        out = {}
        for p in sorted(self.root.glob("*/model.json")):
            try:
                e = parse_entry(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError, RecursionError):
                continue
            if e and e.id == p.parent.name and (p.parent / "wheel.obj").exists():
                out[e.id] = e
        return out

    def _describe(self, e: Entry) -> None:
        """model.json последен: без него папката не се брои за модел (прекъснато сваляне)."""
        _write(self.folder(e.id) / "model.json", json.dumps(asdict(e), indent=2, ensure_ascii=False).encode("utf-8"))

    def download(self, e: Entry) -> Path:
        mesh = check_obj(gunzip(self._checked(f"{e.id}/wheel.obj.gz", MAX_GZ, e.obj_sha256)))
        out = self.obj(e.id)
        tmp = out.with_name("wheel.obj.tmp")
        wheel_mesh.write_obj(mesh, tmp)
        os.replace(tmp, out)
        self._describe(e)
        return out

    def remove(self, mid: str) -> None:
        if mid in self.own:
            self.own.pop(mid)[1].unlink(missing_ok=True)
            return
        shutil.rmtree(self.folder(mid), ignore_errors=True)

    def find(self, obj_path: Path) -> str:
        """Кой модел от компютъра е точно този файл („“ = никой)."""
        try:
            want = Path(obj_path).read_bytes()
        except OSError:
            return ""
        for mid in self.stored():
            p = self.folder(mid) / "wheel.obj"
            if p.stat().st_size == len(want) and p.read_bytes() == want:
                return mid
        return ""

    def keep(self, obj_path: Path, photo: bytes = b"", source: dict | None = None,
             name: str = "") -> Entry | None:
        """Моделът в играта като „My wheel“ в списъка, ако го няма там: зареждането на друг да не го изгуби.
        source: файлът и настройките, от които е направен (само тук): споделя се без личния ореол."""
        obj_path = Path(obj_path)
        if not obj_path.exists() or self.find(obj_path):
            return None
        mesh = wheel_mesh.read_obj(obj_path)
        day = dt.date.today().isoformat()
        e = Entry(f"my-{uuid.uuid4().hex[:8]}", self.kind.mine, clean(name, LIMITS["model"]) or day,
                  size_mm=size_of(mesh, self.kind), triangles=len(mesh.faces),
                  date=day)
        _write(self.obj(e.id), obj_path.read_bytes())
        if photo:
            _write(self.folder(e.id) / "photo.jpg", photo)
        if source:
            _write(self.folder(e.id) / "source.json", json.dumps(source).encode("utf-8"))
        self._describe(e)
        return e

    def replace(self, mid: str, obj_path: Path, source: dict, photo: bytes = b"") -> None:
        """Моят модел в списъка, направен наново от същия файл (с верния диаметър); марката и бележката остават.
        Ако същият вече е и друг ред, остава само той."""
        old = self.stored()[mid]
        was = self._label_key(old)
        other = self.find(obj_path)
        self.carry_label(was, sha_of(obj_path))
        if other and other != mid:
            self.remove(mid)
            return
        mesh = wheel_mesh.read_obj(obj_path)
        _write(self.obj(mid), Path(obj_path).read_bytes())
        if photo:
            _write(self.folder(mid) / "photo.jpg", photo)
        _write(self.folder(mid) / "source.json", json.dumps(source).encode("utf-8"))
        old.size_mm, old.triangles = size_of(mesh, self.kind), len(mesh.faces)
        self._describe(old)

    def source(self, mid: str) -> dict | None:
        try:
            d = json.loads((self.folder(mid) / "source.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, LibraryError, RecursionError):
            return None
        return d if isinstance(d, dict) else None


def sha_of(path: Path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def front_size(mesh: wheel_mesh.Mesh) -> float:
    from .model_import import settings_for_existing
    return settings_for_existing(mesh.vertices)["size_mm"]


def size_of(mesh: wheel_mesh.Mesh, kind: Kind) -> float:
    """Диаметърът на волана; височината на лоста и бутон бокса."""
    if kind is WHEEL:
        return front_size(mesh)
    return round(float(np.ptp(mesh.vertices[:, 1])) * 1000, 1)


# --- споделяне ---

def share_gz(mesh: wheel_mesh.Mesh) -> bytes:
    v = "\n".join(f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in mesh.vertices)      # 0.01 мм
    f = "\n".join(f"f {a + 1} {b + 1} {c + 1}" for a, b, c in mesh.faces)
    return gzip.compress(f"# PRacing MR wheel mesh (meters)\n{v}\n{f}\n".encode("ascii"), 9, mtime=0)


def share_payload(obj_path: Path, photo: bytes, version: str, brand: str, model: str, description: str = "",
                  author: str = "", email: str = "", kind: Kind = WHEEL) -> dict:
    """Точно това, което се праща. Без номера на инсталацията: репото е публично. Мейлът (по желание) остава в
    частното репо: в model.json, списъка и PR-а го няма."""
    brand, model = clean(brand, LIMITS["brand"]), clean(model, LIMITS["model"])
    if not brand or not model:
        raise LibraryError("please fill in the brand and the model")
    email = clean(email, 200)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise LibraryError("the e-mail does not look right; fix it or leave it empty")
    if not photo.startswith(b"\xff\xd8\xff") or len(photo) > MAX_PHOTO:
        raise LibraryError("please choose a photo")
    try:
        mesh = check_obj(Path(obj_path).read_bytes())
    except OSError:
        raise LibraryError("there is no model in the game yet") from None
    gz = share_gz(mesh)
    if len(gz) > MAX_GZ:
        raise LibraryError("the model is too detailed to share")
    return {"version": version, "brand": brand, "model": model,
            "description": clean(description, LIMITS["description"], True), "author": clean(author, LIMITS["author"]),
            "email": email, "license": LICENSE, "size_mm": size_of(mesh, kind),
            **({} if kind is WHEEL else {"kind": kind.name}), "triangles": len(mesh.faces),
            "obj_gz": base64.b64encode(gz).decode("ascii"), "photo_jpg": base64.b64encode(photo).decode("ascii")}


def share(body: dict, post=report.post_json, on_progress=None) -> dict:
    res = post(f"{report.API}/model", body, on_progress=on_progress)
    if not res.get("ok"):
        raise report.ReportError(res.get("error") or "the site did not accept the model")
    return res
