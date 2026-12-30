"""22.12: библиотеката с модели (model_library.py, model_library_dialog.py и бутоните в Model)."""
import base64
import gzip
import hashlib
import json
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
trimesh = pytest.importorskip("trimesh")

from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pracing_mr import model_history, model_library as ml, report, wheel_mesh  # noqa: E402
from pracing_mr import model_library_dialog as dlgs  # noqa: E402
from test_gui import window  # noqa: E402,F401


def ring(radius=0.15):
    t = trimesh.creation.torus(radius, 0.012, major_sections=40, minor_sections=10)
    return wheel_mesh.Mesh(np.asarray(t.vertices) - [0, 0, 0.012], np.asarray(t.faces))


def obj_file(path, radius=0.15):
    wheel_mesh.write_obj(ring(radius), path)
    return path


def jpeg(color="red"):
    QApplication.instance() or QApplication([])
    img = QImage(400, 300, QImage.Format_RGB32)
    img.fill(QColor(color))
    return dlgs.photo_jpeg(img)


class Site:
    """Репото с моделите като речник път -> байтове; брои какво е искано."""

    def __init__(self, tmp_path, models=(("simagic-gt-neo-a1b2c3", "Simagic", "GT Neo", 0.15),
                                         ("moza-ks-d4e5f6", "MOZA", "KS", 0.14))):
        self.files, self.asked, rows = {}, [], []
        for mid, brand, model, radius in models:
            body = ml.share_payload(obj_file(tmp_path / "src.obj", radius), jpeg(), "0.22.0", brand, model,
                                    "With paddles")
            gz, photo = base64.b64decode(body["obj_gz"]), base64.b64decode(body["photo_jpg"])
            self.files[f"models/{mid}/wheel.obj.gz"], self.files[f"models/{mid}/photo.jpg"] = gz, photo
            rows.append({"id": mid, **{k: body[k] for k in (*ml.LIMITS, "size_mm", "triangles")}, "date": "2026-12-22",
                         "obj_sha256": hashlib.sha256(gz).hexdigest(),
                         "photo_sha256": hashlib.sha256(photo).hexdigest()})
        self.rows = rows
        self.publish()

    def publish(self):
        self.files["index.json"] = json.dumps({"format": 1, "models": self.rows}).encode()

    def get(self, url, limit):
        name = url.removeprefix("x:/")
        self.asked.append(name)
        if name not in self.files:
            raise ml.LibraryError("no connection to GitHub")
        return self.files[name]


@pytest.fixture
def site(tmp_path):
    return Site(tmp_path)


@pytest.fixture
def lib(tmp_path, site):
    return ml.Library(tmp_path / "models", "x:", site.get)


def test_list_download_and_offline(lib, site):
    assert [e.title for e in lib.sync()] == ["MOZA KS", "Simagic GT Neo"]
    e = lib.cached()[1]
    path = lib.download(e)
    got = wheel_mesh.read_obj(path)
    assert e.size_mm == pytest.approx(324, abs=1.5) and len(got.faces) == e.triangles
    assert np.abs(got.vertices - ring().vertices).max() < 1e-5          # геометрията не се променя по пътя
    assert set(lib.installed()) == {e.id} and lib.find(path) == e.id
    site.files.clear()                                                  # без мрежа: списъкът и моделът остават
    with pytest.raises(ml.LibraryError):
        lib.sync()
    assert len(lib.cached()) == 2 and lib.obj(e.id).exists()
    lib.remove(e.id)
    assert not lib.installed() and len(lib.cached()) == 2


def test_bad_rows_and_files_do_not_reach_the_layer(lib, site):
    good = site.rows[0]
    site.rows += [{**good, "id": "../../evil"}, {**good, "id": "a\n"}, {**good, "id": "x", "size_mm": float("inf")},
                  {**good, "id": "no-hash", "obj_sha256": "zz"}, "text", None]
    site.publish()
    assert [e.id for e in lib.sync()] == ["moza-ks-d4e5f6", good["id"]]
    e = lib.cached()[1]

    def swap(obj: bytes):
        gz = gzip.compress(obj)
        site.files[f"models/{e.id}/wheel.obj.gz"] = gz
        e.obj_sha256 = hashlib.sha256(gz).hexdigest()

    site.files[f"models/{e.id}/wheel.obj.gz"] += b"x"                   # подменен файл: сумата не е от списъка
    with pytest.raises(ml.LibraryError, match="not the one in the list"):
        lib.download(e)
    for obj, why in ((b"v 0 0 0\nv 0.3 0 0\nv 0 0.3 0\nf 1 2 9\n", "damaged"), (b"v nan 0 0\nf 1 1 1\n", "damaged"),
                     (b"v 0 0 0\nv 30 0 0\nv 0 30 0\nf 1 2 3\n", "size of a wheel"), (b"", "empty"),
                     (b"\0" * (ml.MAX_OBJ + 1), "too big")):
        swap(obj)
        with pytest.raises(ml.LibraryError, match=why):
            lib.download(e)
    assert not lib.installed()


def test_payload_is_public_so_nothing_personal(tmp_path):
    src = obj_file(tmp_path / "w.obj")
    body = ml.share_payload(src, jpeg(), "0.22.0", " Simagic ", "GT\nNeo", "a  b\nc\x07", "")
    assert set(body) == {"version", "brand", "model", "description", "author", "email", "license", "size_mm",
                         "triangles", "obj_gz", "photo_jpg"}                          # без номера на инсталацията
    assert (body["brand"], body["model"], body["description"]) == ("Simagic", "GT Neo", "a b\nc")
    ml.check_obj(ml.gunzip(base64.b64decode(body["obj_gz"])))
    assert ml.share_payload(src, jpeg(), "0.22.0", "a", "b", email=" me@example.com ")["email"] == "me@example.com"
    with pytest.raises(ml.LibraryError, match="e-mail"):
        ml.share_payload(src, jpeg(), "0.22.0", "a", "b", email="me at example")
    assert "email" not in ml.Entry.__dataclass_fields__                  # в списъка няма къде да се появи
    for args in (("", "x"), ("x", " ")):
        with pytest.raises(ml.LibraryError, match="brand and the model"):
            ml.share_payload(src, jpeg(), "0.22.0", *args)


def test_phone_photo_loses_its_place_and_is_turned(tmp_path):
    QApplication.instance() or QApplication([])
    img = QImage(3000, 2000, QImage.Format_RGB32)
    img.fill(QColor("blue"))
    p = tmp_path / "phone.jpg"
    img.save(str(p), "JPG")
    raw = p.read_bytes()
    # EXIF: завъртяна (Orientation 6) и име на място в него
    tiff = b"MM\0*\0\0\0\x08\0\x02\x01\x0e\0\x02\0\0\0\x0c\0\0\0&\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0SofiaCenter\0"
    exif = b"Exif\0\0" + tiff
    p.write_bytes(raw[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + raw[2:])
    out = dlgs.photo_jpeg(dlgs.load_photo(p))
    assert b"Exif" not in out and b"Sofia" not in out and len(out) <= ml.MAX_PHOTO
    small = QImage.fromData(out)
    assert (small.width(), small.height()) == (600, 900)


def test_dialog_search_download_load(lib):
    QApplication.instance() or QApplication([])
    d = dlgs.LibraryDialog(None, lib)
    d.jobs.wait()
    assert d.list.count() == 2 and "2 shared models" in d.status.text()
    assert not d.list.item(0).icon().isNull()                           # снимките идват сами
    d.search.setText("neo simagic")
    assert d.list.count() == 1 and d.main_button.text() == "Download"
    asked = []
    d.load_requested.connect(asked.append)
    d.on_main()
    d.jobs.wait()
    assert not asked and d.main_button.text() == "Load"                 # свалянето само не сменя нищо
    d.list.itemDoubleClicked.emit(d.list.currentItem())                 # 27.12: двойно щракване зарежда
    assert asked == ["simagic-gt-neo-a1b2c3"]


def test_dialog_shows_strangers_text_as_text(lib, site):
    QApplication.instance() or QApplication([])
    site.rows[0].update(model="<b>x</b>", description='<img src="file:///c:/x">')
    site.publish()
    d = dlgs.LibraryDialog(None, lib)
    d.jobs.wait()
    d.search.setText("<b>")
    from PySide6.QtCore import Qt
    assert d.title.text() == "Simagic <b>x</b>"
    assert all(w.textFormat() == Qt.PlainText for w in (d.title, d.facts, d.description, d.status))


def test_dialog_new_version_and_offline(lib, site, tmp_path):
    QApplication.instance() or QApplication([])
    lib.sync()
    lib.download(lib.cached()[0])
    other = Site(tmp_path, (("moza-ks-d4e5f6", "MOZA", "KS", 0.16),))
    site.files.update({k: v for k, v in other.files.items() if k != "index.json"})
    site.rows[1] = other.rows[0]
    site.publish()
    d = dlgs.LibraryDialog(None, lib, current="moza-ks-d4e5f6")
    d.jobs.wait()
    assert d.selected_id() == "moza-ks-d4e5f6" and d.main_button.text() == "Update"
    assert d.state("moza-ks-d4e5f6") == "Update available" and "1 of yours has an update" in d.status.text()
    d.on_main()
    d.jobs.wait()
    assert d.main_button.text() == "Load" and d.main_button.isEnabled()
    site.files.pop("index.json")
    d.sync()
    d.jobs.wait()
    assert "Showing the last one" in d.status.text() and d.list.count() == 2


def test_load_keeps_my_own_model(window, lib):  # noqa: F811
    files = model_history.default_files()
    obj_file(files.obj, 0.13)
    mine = files.obj.read_bytes()
    for e in lib.sync():
        lib.download(e)
    for mid in ("simagic-gt-neo-a1b2c3", "moza-ks-d4e5f6"):             # два поред: Previous пази само един
        assert window.load_library_model(lib, mid)
        assert files.has_new() and window.save_model_button.isEnabled()
        assert window.on_save_model()
        assert files.obj.read_bytes() == lib.obj(mid).read_bytes()      # точно той, без нов внос
        assert not window.model_dirty()
    own = [e for e in lib.installed().values() if e.mine]
    assert len(own) == 1 and lib.obj(own[0].id).read_bytes() == mine and lib.photo(own[0])
    assert window.load_library_model(lib, own[0].id) and window.on_save_model()
    assert files.obj.read_bytes() == mine


def test_share_needs_a_model_in_the_game(window):  # noqa: F811
    assert window.on_share_model() is None and "No model to share" in window.model_state.text()
    files = model_history.default_files()
    obj_file(files.obj)
    obj_file(files.new_obj, 0.14)
    assert window.on_share_model() is None and "Save the preview" in window.model_state.text()


def test_my_shared_model_is_shown_once(lib, site, tmp_path):
    """30.12 (потребителят): „ако ги имаш локално да не ти ги показва два пъти“."""
    QApplication.instance() or QApplication([])
    mine = lib.keep(obj_file(tmp_path / "w.obj", 0.15))      # същият като споделения GT Neo
    other = lib.keep(obj_file(tmp_path / "o.obj", 0.13))
    d = dlgs.LibraryDialog(None, lib)
    d.jobs.wait()
    assert set(d.entries) == {mine.id, other.id, "moza-ks-d4e5f6"}
    assert d.state(mine.id) == "On this PC, shared" and d.state(other.id) == "On this PC"
    row = {d.list.item(i).data(0x100): i for i in range(d.list.count())}
    d.list.setCurrentRow(row[mine.id])
    assert d.share_button.isHidden()                          # вече е споделен
    d.list.setCurrentRow(row[other.id])
    assert not d.share_button.isHidden()
    d.lib.remove(mine.id)                                     # без моя: пак се вижда споделеният
    d.reload()
    assert "simagic-gt-neo-a1b2c3" in d.entries
    # същите размер и триъгълници, но друга форма: това е чужд модел и остава
    m = ring(0.15)
    m.vertices[:, 2] *= 1.1
    wheel_mesh.write_obj(m, tmp_path / "x.obj")
    lib.keep(tmp_path / "x.obj")
    d.sync()
    d.jobs.wait()
    assert "simagic-gt-neo-a1b2c3" in d.entries and not d.twins
    # споделен без ореола си: файлът е друг, но е запомнен при изпращането
    lib.mark_sent(ml.sha_of(lib.obj(other.id)), site.rows[0]["obj_sha256"])
    d.reload()
    assert "simagic-gt-neo-a1b2c3" not in d.entries and d.twins == {other.id: "simagic-gt-neo-a1b2c3"}


def test_share_dialog(tmp_path):
    QApplication.instance() or QApplication([])
    sent, fail = [], [True]

    def send(body, on_progress):
        on_progress(1, 2)
        if fail:
            fail.pop()
            raise report.ReportError("no connection to pracinglab.com")
        sent.append(body)
        return {"ok": True}
    d = dlgs.ShareDialog(None, obj_file(tmp_path / "wheel.obj"), "0.22.0", send)
    marks = []
    d.sent.connect(marks.append)
    assert d.jpeg.startswith(b"\xff\xd8\xff") and not d.send_button.isEnabled()    # картинка на модела; без съгласие - не
    d.rights.setChecked(True)
    d.on_send()
    assert "brand" in d.status.text() and not sent
    d.brand.setEditText("Simagic")
    d.model.setText("GT Neo")
    d.author.setText("Ivan")
    d.email.setText("ivan@example.com")
    (tmp_path / "bad.jpg").write_bytes(b"not a photo")
    d.on_photo(str(tmp_path / "bad.jpg"))
    assert "cannot be opened" in d.status.text()
    d.on_send()
    d.jobs.wait()
    assert not marks and "Not sent: no connection" in d.status.text() and d.send_button.isEnabled()
    d.on_send()
    d.jobs.wait()
    assert (sent[0]["author"], sent[0]["email"]) == ("Ivan", "ivan@example.com")
    assert marks == [hashlib.sha256(base64.b64decode(sent[0]["obj_gz"])).hexdigest()]
    assert sent[0]["brand"] == "Simagic" and "thank you" in d.status.text() and d.send_button.isHidden()


def test_my_models_are_in_the_list_and_in_share(window, lib, tmp_path):  # noqa: F811
    """27.12 (потребителят): имаше волан в играта и предишен, а списъкът беше празен."""
    from pracing_mr.gui import BEFORE, IN_GAME
    from pracing_mr.settings import ModelSettings
    files = model_history.default_files()
    obj_file(files.obj, 0.13)
    obj_file(files.prev_obj, 0.16)
    before = files.prev_obj.read_bytes()
    window.cfg.model_live = ModelSettings(path=str(tmp_path / "gt_neo.obj"), margin_mm=0)
    d = window.on_library(lib, sync=False)
    assert set(d.local) == {IN_GAME, BEFORE} and d.current == d.selected_id() == IN_GAME
    assert d.title.text() == "My wheel gt_neo"
    assert not d.share_button.isHidden() and not d.remove_button.isEnabled()             # в играта е: не се трие
    assert not d.list.item(0).icon().isNull() and not d.list.item(1).icon().isNull()
    assert not lib.stored()                                                            # само гледането не копира
    # Share от списъка: предишният; в прозореца се сменя, с неговата картинка
    d.list.setCurrentRow([d.list.item(i).data(256) for i in range(2)].index(BEFORE))
    asked = []
    d.share_requested.connect(asked.append)
    d.on_share()
    assert asked == [BEFORE]
    s = window.on_share_model(BEFORE, lib)
    assert "gt_neo" not in s.which.text() and "My wheel" in s.which.text()    # точно избраният, без нов избор
    assert s.obj_path.read_bytes() == before
    s.close()
    # Load на предишния: влиза в библиотеката, защото Save сменя файла му; и този от играта се пази
    assert window.load_library_model(lib, BEFORE) and window.on_save_model()
    assert files.obj.read_bytes() == before
    window.my_models(lib)
    assert len(lib.stored()) == 2 and not lib.own                                      # всеки по веднъж


@pytest.mark.parametrize("size", [(0.33, 0.33), (0.30, 0.17), (0.12, 0.36)])
def test_picture_shows_the_whole_model(tmp_path, size):
    """27.12 (потребителят): в My wheel кръглият волан беше отрязан горе и долу. Кръгъл, широк и висок, и встрани от
    оста: целият е вътре, в средата, и не е дребен."""
    QApplication.instance() or QApplication([])
    m = ring()
    v = m.vertices / np.ptp(m.vertices, axis=0) * [*size, 0.05] + [0.02, -0.03, 0]
    wheel_mesh.write_obj(wheel_mesh.Mesh(v, m.faces), tmp_path / "w.obj")
    img = QImage.fromData(dlgs.render_photo(tmp_path / "w.obj")).convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, : 3 * img.width()]
    a = a.reshape(img.height(), img.width(), 3).astype(int)
    ys, xs = np.nonzero(a[..., 0] - a[..., 1] > 60)                          # лилавото на модела
    gaps = xs.min(), img.width() - 1 - xs.max(), ys.min(), img.height() - 1 - ys.max()
    assert min(gaps) >= 15 and min(gaps) < 45
    assert abs(gaps[0] - gaps[1]) < 8 and abs(gaps[2] - gaps[3]) < 8


def test_downloaded_model_is_not_offered_again(window, lib):  # noqa: F811
    e = lib.sync()[0]
    lib.download(e)
    files = model_history.default_files()
    files.obj.parent.mkdir(parents=True, exist_ok=True)
    files.obj.write_bytes(lib.obj(e.id).read_bytes())
    assert window.on_share_model(library=lib) is None and "already shared" in window.model_state.text()
    d = window.on_library(lib, sync=False)
    assert d.current == e.id and d.share_button.isHidden()
    assert not d.edit_button.isHidden() and not d.remove_button.isEnabled()
    d.close()


def test_kept_model_is_shared_without_the_margin(window, lib, tmp_path):  # noqa: F811
    from dataclasses import asdict, replace
    source = obj_file(tmp_path / "mine.obj")
    files = model_history.default_files()
    m = replace(window.cfg.model, path=str(source), size_mm=324.0, margin_mm=6.0, auto_orient=False)
    window._pool.submit(window.importer.run, m.path, m.options(), files.obj).result()
    kept = lib.keep(files.obj, source=asdict(m))
    s = window.on_share_model(kept.id, lib)
    size = [np.ptp(wheel_mesh.read_obj(p).vertices[:, 0]) * 1000 for p in (files.obj, s.obj_path)]
    assert size[0] - size[1] == pytest.approx(12, abs=2.5)
    s.close()
    obj_file(source, 0.11)                      # на същия път вече е друг волан: праща се този, който се вижда
    out = window.obj_to_share(files.obj, replace(m, size_mm=250.0))
    assert out == files.obj


def test_rename_note_and_delete(window, lib, tmp_path, monkeypatch):  # noqa: F811
    """27.12 (потребителят): десен бутон или бутони отстрани: име, бележка, изтриване."""
    from pracing_mr.gui import BEFORE, IN_GAME
    files = model_history.default_files()
    obj_file(files.obj, 0.13)
    obj_file(files.prev_obj, 0.16)
    d = window.on_library(lib, sync=False)

    def choose(mid):
        d.list.setCurrentRow([d.list.item(i).data(256) for i in range(d.list.count())].index(mid))

    def answer(text):
        monkeypatch.setattr(d, "ask", lambda *_a, **_k: text)
    choose(BEFORE)
    assert [a.text() for a in d.menu().actions() if a.text()] == [
        "Load", "Share...", "Export...", "Edit...", "Delete..."]
    answer({"brand": " Simagic ", "model": "GT  <b>Neo</b>", "note": "5 mm halo\nsecond line"})
    next(a for a in d.menu().actions() if a.text() == "Edit...").trigger()
    assert d.selected_id() == BEFORE and d.title.text() == "Simagic GT <b>Neo</b>"
    assert d.brand.findText("Simagic") > 0                              # и филтърът по марка го знае
    assert "Your note: 5 mm halo\nsecond line" in d.description.text()
    assert d.list.currentItem().text().split("\n") == ["Simagic GT <b>Neo</b>", "Before the one in the game", "5 mm halo"]
    d.search.setText("halo")
    assert d.list.count() == 1
    d.search.setText("")
    answer(None)                                                        # Cancel
    d.on_edit()
    assert d.title.text() == "Simagic GT <b>Neo</b>" and "halo" in d.description.text()
    s = window.on_share_model(BEFORE, lib)                              # бележката не се праща
    assert (s.brand.currentText(), s.model.text()) == ("Simagic", "GT <b>Neo</b>")    # от Edit, наготово
    assert "Simagic" in s.which.text() and "halo" not in s.description.toPlainText()
    s.close()
    # изтриване: този в играта не може; предишният - след въпрос, и не се появява пак
    window.my_models(lib)
    choose(IN_GAME)
    assert not d.menu().actions()[-1].isEnabled()
    d.on_remove()
    assert files.obj.exists()
    choose(BEFORE)
    monkeypatch.setattr(d, "confirm", lambda _t: False)
    d.on_remove()
    assert files.prev_obj.exists()
    monkeypatch.setattr(d, "confirm", lambda _t: True)
    d.on_remove()
    assert not files.prev_obj.exists() and list(d.local) == [IN_GAME] and not window.previous_model_button.isEnabled()
    d.close()


def test_name_stays_with_the_wheel(window, lib):  # noqa: F811
    """Името е на волана: остава, когато се запази в списъка, и когато се запише с друг ореол."""
    from pracing_mr.gui import IN_GAME
    lib = ml.Library()
    files = model_history.default_files()
    source = obj_file(files.obj.with_name("mine.obj"))
    window.choose_model(str(source))
    assert window.on_save_model()
    window.my_models(lib)
    lib.set_label(lib.installed()[IN_GAME], brand="Moza", model="Race wheel", note="n")
    window.margin_spin.setValue(window.margin_spin.value() + 4)
    assert window.on_save_model()
    e = window.my_models(lib).installed()[IN_GAME]
    assert (e.title, e.note) == ("Moza Race wheel", "n")
    kept = lib.keep(files.obj)
    assert lib.installed()[kept.id].title == "Moza Race wheel"
    lib.set_label(lib.installed()[kept.id])
    assert lib.installed()[kept.id].title.startswith("My wheel")
    (lib.root / "labels.json").write_text("[1, 2", encoding="utf-8")    # повреден: без имена, но работи
    assert lib.installed()[kept.id].title.startswith("My wheel")


def test_page_shows_the_name_and_files_open_from_the_list(window, tmp_path):  # noqa: F811
    """27.12 (потребителят): файлът се отваря от Wheel models, а на страницата стои името на модела, не пътят."""
    a, b, c = (obj_file(tmp_path / f"{n}.obj", r) for n, r in (("gt_neo", 0.14), ("ks", 0.15), ("fx", 0.16)))
    d = window.on_library(sync=False)
    d.on_file(str(a))
    assert window.model_name.text() == "My wheel gt_neo" and window.model_name.toolTip() == str(a)
    assert window.on_save_model()
    d = window.on_library(sync=False)
    d.ask = lambda *_a: {"brand": "", "model": "Race <i>wheel</i>", "note": ""}
    d.on_edit()
    d.close()
    assert window.model_name.text() == "Race <i>wheel</i>"
    # още два файла: първият вече не е и предишен, но с името си е в списъка
    for f in (b, c):
        window.on_library(sync=False).on_file(str(f))
        assert window.model_name.text() == f"My wheel {f.stem}" and window.on_save_model()
    titles = sorted(e.title for e in window.my_models().installed().values())
    assert titles == ["My wheel fx", "My wheel ks", "Race <i>wheel</i>"]
    lib = window.my_models()
    kept = next(iter(lib.stored()))
    assert window.load_library_model(lib, kept) and window.model_name.text() == "Race <i>wheel</i>"
    # само настройка на същия волан не пълни списъка
    n = len(window.my_models().stored())
    for margin in (3, 4, 5):
        window.margin_spin.setValue(margin)
        assert window.on_save_model()
    assert len(window.my_models().stored()) <= n + 1


def test_opened_file_is_in_the_list_before_save(window, tmp_path, monkeypatch):  # noqa: F811
    """27.12 (потребителят): „зареждам новия модел, но пак не се появява“: влизаше в списъка чак след Save to game."""
    from pracing_mr.gui import BEFORE, IN_GAME, PREVIEW
    files = model_history.default_files()
    a, b, c = (obj_file(tmp_path / f"{n}.obj", r) for n, r in (("one", 0.14), ("two", 0.15), ("three", 0.16)))
    ids = lambda: set(window.my_models().installed())       # noqa: E731
    row = lambda d: d.list.currentItem().text().split("\n")  # noqa: E731
    window.choose_model(str(a))
    d = window.on_library(sync=False)                       # отворен, докато се строи: идва сам
    assert not d.local and window.poll_preview(wait=True)
    assert list(d.local) == [PREVIEW] and row(d) == ["My wheel one", "Preview, not saved"]
    assert d.main_button.text() == "Loaded" and not d.main_button.isEnabled()
    # името от Edit остава и след промяна на настройка, и след Save
    d.ask = lambda *_a: {"brand": "McLaren", "model": "GT3", "note": ""}
    d.on_edit()
    d.close()
    assert window.model_name.text() == "McLaren GT3"
    window.margin_spin.setValue(5)
    window.start_preview()
    assert window.poll_preview(wait=True) and window.my_models().installed()[PREVIEW].title == "McLaren GT3"
    assert window.on_save_model() and ids() == {IN_GAME} and window.model_name.text() == "McLaren GT3"
    # същият волан с друга настройка не е втори модел
    window.margin_spin.setValue(3)
    window.start_preview()
    assert window.poll_preview(wait=True) and ids() == {IN_GAME}
    window.on_revert_model()
    # друг файл: единият, после третият на негово място; докато се строи, старият не стои под новото име
    window.choose_model(str(b))
    assert window.poll_preview(wait=True) and ids() == {IN_GAME, PREVIEW}
    window.choose_model(str(c))
    assert window._build is not None and window.model_name.text() == "My wheel three" and ids() == {IN_GAME}
    assert window.poll_preview(wait=True) and window.my_models().installed()[PREVIEW].title == "My wheel three"
    # Share е за него; Delete го маха, файлът и моделът в играта остават
    s = window.on_share_model(PREVIEW)
    assert s is not None and s.which.text()
    s.close()
    before = files.obj.read_bytes()
    d = window.on_library(sync=False)
    assert d.selected_id() == PREVIEW
    asked = []
    monkeypatch.setattr(d, "confirm", lambda t: asked.append(t) or True)
    d.on_remove()
    d.close()
    assert "stays where it is" in asked[0] and c.exists() and files.obj.read_bytes() == before
    assert ids() == {IN_GAME} and not files.has_new() and window.model_name.text() == "McLaren GT3"
    assert not window.model_dirty()
    # Load на друг от списъка: прегледът отпада; Previous не става „втори преглед“
    window.choose_model(str(b))
    assert window.on_save_model() and window.on_previous_model() == "preview" and ids() == {IN_GAME, BEFORE}
    window.choose_model(str(c))
    assert window.poll_preview(wait=True) and ids() == {IN_GAME, BEFORE, PREVIEW}
    assert window.load_library_model(window.my_models(), PREVIEW) and files.has_new()
    assert window.load_library_model(window.my_models(), BEFORE) and PREVIEW not in ids()


def test_a_thousand_shared_models_and_cancel(tmp_path):
    """27.12 (потребителят): „ако са 1000, ще има да зарежда“. Списъкът е един файл; снимки само за видимите; отказ."""
    import threading
    import time
    QApplication.instance() or QApplication([])
    photo = jpeg()
    rows = [dict(id=f"m-{i:04d}", brand="Test", model=f"{i:04d}", size_mm=300, triangles=9, obj_sha256="a" * 64,
                 photo_sha256=hashlib.sha256(str(i).encode()).hexdigest()) for i in range(1000)]
    asked, gate = [], threading.Event()

    def get(url, _limit):
        if url.endswith("index.json"):
            gate.wait(20)
            return json.dumps({"models": rows}).encode()
        asked.append(url)
        return photo
    lib = ml.Library(tmp_path / "m", "x:", get)
    lib._checked = lambda name, limit, _sha: get(f"x:/models/{name}", limit)
    d = dlgs.LibraryDialog(None, lib)
    d.resize(920, 640)
    assert d.refresh_button.text() == "Cancel" and d.list.count() == 0
    d.refresh_button.click()
    assert d.refresh_button.text() == "Sync" and "Cancelled" in d.status.text()
    gate.set()
    d.jobs.wait()
    assert d.list.count() == 0 and "Cancelled" in d.status.text()       # закъснелият отговор не се показва
    t = time.perf_counter()
    d.refresh_button.click()
    d.jobs.wait()
    assert d.list.count() == 1000 and "1000 shared models" in d.status.text()
    assert 0 < len(asked) < 30 and time.perf_counter() - t < 15
    n = len(asked)
    d.list.scrollToItem(d.list.item(700))
    d.jobs.wait()
    assert n < len(asked) < 60 and not d.list.item(700).icon().isNull()
    assert d.list.item(500).icon().isNull()                             # прескочените не се теглят


def test_empty_shared_list_says_so(tmp_path):
    QApplication.instance() or QApplication([])
    d = dlgs.LibraryDialog(None, ml.Library(tmp_path / "m", "x:", lambda *_a: b'{"models": []}'))
    d.jobs.wait()
    assert "Nobody has shared" in d.status.text()


def test_edit_window(lib):
    """Моят: марка, модел, бележка; чуждият: само бележка (марката и моделът са от автора)."""
    QApplication.instance() or QApplication([])
    d = dlgs.EditDialog(None, ml.Entry("my-1", "My wheel", "x"), {"brand": "Fanatec", "model": "GT3", "note": "a"})
    assert d.values() == {"brand": "Fanatec", "model": "GT3", "note": "a"} and not d.model.isHidden()
    e = lib.sync()[0]
    lib.download(e)
    d = dlgs.EditDialog(None, e, lib.label(e))
    assert d.brand.isHidden() and d.model.isHidden() and not d.note.isHidden()
    lib.set_label(e, brand="Other", model="Other", note="fits")
    got = lib.installed()[e.id]
    assert (got.title, got.note) == (e.title, "fits")


def test_two_models_of_the_same_wheel(tmp_path):
    """27.12 (потребителят): повече от един модел за една марка и модел: личи кой е от кого, новият е първи."""
    QApplication.instance() or QApplication([])
    rows = [dict(id=f"simagic-gt-neo-{k}", brand="Simagic", model="GT Neo", author=who, date=day, size_mm=mm, triangles=9,
                 obj_sha256="a" * 64) for k, who, day, mm in (("a1", "Ivan", "2026-12-01", 300), ("b2", "", "2027-01-05", 301))]
    d = dlgs.LibraryDialog(None, ml.Library(tmp_path / "m", "x:", lambda *_a: json.dumps({"models": rows}).encode()))
    d.jobs.wait()
    assert [d.list.item(i).text().split("\n")[:2] for i in range(2)] == [
        ["Simagic GT Neo", "301 mm"], ["Simagic GT Neo", "300 mm \u00b7 by Ivan"]]
    d.search.setText("neo ivan")
    assert d.list.count() == 1 and d.selected_id().endswith("a1")


@pytest.mark.parametrize("stored", [False, True])
def test_load_the_one_in_the_game_while_another_is_shown(window, lib, tmp_path, stored):  # noqa: F811
    """27.12 (потребителят): кръглият е в играта, гледа се другият като преглед; Load на кръглия беше изключен."""
    files = model_history.default_files()
    for name, r in (("neo", 0.15), ("round", 0.13)):
        window.choose_model(str(obj_file(tmp_path / f"{name}.obj", r)))
        assert window.on_save_model()
    if stored:
        lib.keep(files.obj)
    live = files.obj.read_bytes()
    assert window.on_previous_model() == "preview" and "neo" in window.model_name.text()
    d = window.on_library(lib, sync=False)
    assert d.shown not in ("", d.current)                       # зареден е предишният: за него Load е изключен
    d.list.setCurrentRow([d.list.item(i).data(256) for i in range(d.list.count())].index(d.shown))
    assert d.main_button.text() == "Loaded" and not d.main_button.isEnabled()
    d.list.setCurrentRow([d.list.item(i).data(256) for i in range(d.list.count())].index(d.current))
    assert d.main_button.text() == "Load" and d.main_button.isEnabled()
    d.list.itemDoubleClicked.emit(d.list.currentItem())
    assert "round" in window.model_name.text() and not files.has_new() and not window.model_dirty()
    assert files.obj.read_bytes() == live and len(lib.stored()) == stored
    d = window.on_library(lib, sync=False)
    assert d.selected_id() == d.shown == d.current and d.main_button.text() == "Loaded"
    d.close()
    window.margin_spin.setValue(window.margin_spin.value() + 1)     # има промяна: Load я маха
    d = window.on_library(lib, sync=False)
    assert d.shown == "" and d.main_button.isEnabled()
    d.on_main()
    assert not window.model_dirty()
