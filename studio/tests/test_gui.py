"""Смоук тест на GUI без екран (QT_QPA_PLATFORM=offscreen): прозорецът се отваря, контролите сменят настройките,
внасянето пише модела, бутоните местят позата във файла, който слоят следи."""
# 10.12: Studio е на английски: очакваните текстове в проверките са преведени (същите съобщения).
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
trimesh = pytest.importorskip("trimesh")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pracing_mr import placement, settings, shm, wheel_mesh  # noqa: E402
from pracing_mr.engine import Engine  # noqa: E402
from pracing_mr.gui import MainWindow  # noqa: E402
from pracing_mr.settings import StudioSettings  # noqa: E402
from test_joystick import FakeApi  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    eng = Engine(cfg, block=shm.SharedBlock(), api=FakeApi())
    win = MainWindow(cfg, eng, settings_path=tmp_path / "studio.json")
    yield win
    win.close()
    app.processEvents()


def test_default_engine_finds_wheel(tmp_path, monkeypatch):
    """Studio без подаден Engine (като pracing-studio): двигателят трябва да има api и да намери базата.
    Преди: Engine без api -> source "none", /wheel за очилата казваше „няма волан“, а менюто го виждаше."""
    import pracing_mr.gui as gui
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(gui.joystick, "default_api", lambda: FakeApi())
    monkeypatch.setattr(gui.shm, "SHM_NAME", f"PRacingMR.Test.{os.getpid()}.default_engine")
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    cfg.steering.device_name = "Simagic Alpha"
    win = MainWindow(cfg, settings_path=tmp_path / "studio.json")
    try:
        st = win.engine.step(now=1.0)
        assert st.source == "Simagic Alpha" and st.connected
    finally:
        win.close()
        app.processEvents()


def test_lists_devices_and_selects_wheel(window):
    # 16.12: без „Simulation“: само устройствата; без запазено се взема първото (FakeApi: Simagic Alpha на #1)
    combo = window.source_combo
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert not any("Simulation" in t for t in labels) and "Simagic Alpha" in labels[0]
    assert window.cfg.steering.device_name == "Simagic Alpha"
    combo.setCurrentIndex(1)
    assert window.cfg.steering.device_name != "Simagic Alpha"
    combo.setCurrentIndex(0)
    assert window.cfg.steering.device_name == "Simagic Alpha"
    window.engine.step(now=1.0)
    window.tick()
    assert window.axis_bars["X"].value() == 500  # 32768 от 65535
    assert window.axis_bars["Z"].value() == 1000


def test_no_wheel_connected_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    api = FakeApi()
    api.caps = lambda i: None
    win = MainWindow(StudioSettings(), Engine(StudioSettings(), block=shm.SharedBlock(), api=api),
                     settings_path=tmp_path / "studio.json")
    try:
        assert win.source_combo.count() == 1 and "No wheel found" in win.source_combo.itemText(0)
        assert win.cfg.steering.device_name == ""
    finally:
        win.close()
        app.processEvents()


def test_calibration_widgets_drive_engine(window):
    window.lock_spin.setValue(540)
    window.visible_check.setChecked(False)
    st = window.cfg.steering
    assert (st.lock_deg, window.cfg.wheel_visible) == (540, False)
    window.engine._source.api.positions[0]["X"] = 65535
    window.engine.step(now=1.0)
    d = window.engine.block.read()
    assert d["angle_deg"] == pytest.approx(270, abs=0.01) and d["delay_ms"] == 0   # 10.12: без забавяне
    # Скрит волан = без бита на волана; ръцете (OBJ_HANDS, v0.3) са отделна отметка и остават включени.
    assert d["visible_mask"] == 1 << shm.OBJ_HANDS
    window.save_settings()
    assert StudioSettings.load(window.settings_path).steering.lock_deg == 540


def ring_file(tmp_path, name="волан.stl"):
    """Рим 330 мм в сантиметри (както от друга програма), лицето към +z."""
    f = tmp_path / name
    m = trimesh.creation.torus(major_radius=15.0, minor_radius=1.5)
    m.export(f)
    return f


def test_import_writes_proposal_then_apply(window, tmp_path):
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    window.size_spin.setValue(310)
    window.axis_y_spin.setValue(-12)
    window.margin_spin.setValue(0)
    window.auto_orient_check.setChecked(False)
    assert window.on_import()
    # нов модел е предложение; в играта (wheel.obj) отива чак с „Приложи“
    # 11.12: „Apply to game“ стана „Save to game“ (същото: прегледът отива в играта)
    assert not settings.wheel_obj_path().exists() and window.save_model_button.isEnabled()
    assert "NOT in the game" in window.model_state.text()
    import re
    info = window.mesh_info.text()
    scale = float(re.search(r"file: ([0-9.]+) mm per unit", info).group(1))
    assert "triangles" in info and abs(scale - 310 / 33) < 1e-3   # 310 мм / 33 см
    assert len(window.model_view.view.f) and not window.wheel_view.polys  # Волан = моделът в играта (още няма)
    assert window.on_apply_model()
    assert settings.wheel_obj_path().exists() and window.wheel_view.polys and not window.save_model_button.isEnabled()
    assert window.cfg.model_live == window.cfg.model and not window.model_form.title_label.text().endswith("*")
    m = window.cfg.model
    assert (m.size_mm, m.axis_y_mm, m.auto_orient) == (310, -12, False)
    v = wheel_mesh.read_obj(settings.wheel_obj_path()).vertices * 1000
    assert abs(v[:, 0].max() - 155) < 2 and abs(v[:, 1].max() - 167) < 2     # оста е 12 мм под центъра
    window.save_settings()
    assert StudioSettings.load(window.settings_path).model == m


def test_revert_and_previous_model(window, tmp_path):
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    window.size_spin.setValue(300)
    window.on_import()
    window.on_apply_model()
    first = wheel_mesh.read_obj(settings.wheel_obj_path()).vertices[:, 0].max()
    window.size_spin.setValue(350)
    window.on_import()
    window.on_revert_model()                      # не ти харесва: махнато, в играта е старият
    assert wheel_mesh.read_obj(settings.wheel_obj_path()).vertices[:, 0].max() == first
    assert window.size_spin.value() == 300        # Revert връща и настройките
    window.size_spin.setValue(350)
    window.on_import()
    window.on_apply_model()
    assert wheel_mesh.read_obj(settings.wheel_obj_path()).vertices[:, 0].max() > first
    big = settings.wheel_obj_path().read_bytes()
    # 27.12 (потребителят): преди отиваше направо в играта; вече само преглед, до Save
    assert window.on_previous_model() == "preview" and "NOT in the game" in window.model_state.text()
    assert settings.wheel_obj_path().read_bytes() == big and window.save_model_button.isEnabled()
    assert window.on_save_model()
    assert wheel_mesh.read_obj(settings.wheel_obj_path()).vertices[:, 0].max() == first


def test_import_reports_bad_file(window, tmp_path):
    assert not window.on_import() and "Choose the model file" in window.mesh_info.text()
    window.model_path_edit.setText(str(tmp_path / "missing.obj"))
    assert not window.on_import()
    assert window.mesh_info.text().startswith("Error") and not window.save_model_button.isEnabled()


def test_pracingxr_buttons(window, monkeypatch):
    from pracing_mr import layer_install as li
    state = {"entries": []}
    monkeypatch.setattr(li, "registered", lambda hive=None, key=li.IMPLICIT_KEY: list(state["entries"]))
    monkeypatch.setattr(li, "copy_layer", lambda src=None: li.install_dir() / f"{li.LAYER}.json")

    def elevate(args):
        state["entries"] = [(args[1], 0)] if args[0] == "register" else []
        return 0
    assert window.inject_button.text() == "Inject PRacingXR" and window.remove_button.text() == "Remove PRacingXR"
    assert window.on_layer(True, elevate)
    assert "PRacingXR: injected" in window.layer_label.text() and window.remove_button.isEnabled()
    assert window.on_layer(False, elevate)
    assert "not injected" in window.layer_label.text() and not window.remove_button.isEnabled()
    assert not window.on_layer(True, lambda args: 1)  # UAC отказ / грешка: съобщение, без срив
    assert "Error" in window.layer_label.text()


def test_old_layer_copy_updated_on_its_own(window, monkeypatch):
    """12.12: нов Studio, старо копие на слоя -> обновява се само; ако играта го държи, един ред какво ще стане."""
    from pracing_mr import layer_install as li
    monkeypatch.setattr(li, "status", lambda: li.Status([(str(li.install_dir() / f"{li.LAYER}.json"), 0)],
                                                        li.install_dir() / f"{li.LAYER}.json"))
    monkeypatch.setattr(li, "refresh_copy", lambda: True)
    window.refresh_layer_status()
    assert window.layer_note.text() == "Layer updated. Takes effect the next time the game starts."

    def busy():
        raise li.LayerInstallError("the DLL is in use")
    monkeypatch.setattr(li, "refresh_copy", busy)
    window.refresh_layer_status()
    assert "copied when the game is closed" in window.layer_note.text()
    monkeypatch.setattr(li, "refresh_copy", lambda: False)                # същото: без съобщение
    window.refresh_layer_status()
    assert window.layer_note.isHidden()


def test_position_shows_pose_and_points_to_the_overlay(window):
    # 14.12: бутоните за местене (и стъпката) са махнати: местенето е от overlay-а в играта; остават числата
    assert not hasattr(window, "move_buttons") and not hasattr(window, "nudge") and not hasattr(window, "step_combo")
    window.reload_pose()
    assert "in the overlay" in window.pose_label.text()
    placement.save(placement.WheelPlacement(0.02, 1, -0.5, 0, -5, scale=0.97), settings.wheel_pose_path())
    window.reload_pose()
    assert "x 20" in window.pose_label.text() and "size 97.0 %" in window.pose_label.text()


def test_mouse_wheel_does_not_change_unfocused_fields(window):
    # 10.12: скролване на страницата над поле (запаса на ръцете) не го сменя; след клик (фокус) - сменя
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    spin = window.hands_margin_spin
    spin.setValue(0.0)

    def wheel():
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(spin, ev)
    wheel()
    assert spin.value() == 0.0
    assert spin.focusPolicy() == Qt.FocusPolicy.StrongFocus or not spin.isVisible()
    window.show()
    spin.setFocus()
    QApplication.processEvents()
    if spin.hasFocus():  # offscreen може да не дава фокус
        wheel()
        assert spin.value() == -0.5


def test_hands_follow_the_layer_keys(window):
    # 10.12: слоят сменя hands.ini (клавишите в играта); Studio го показва и не го връща при следваща промяна
    import os
    from pracing_mr import hands
    window.hands_margin_spin.setValue(2.0)
    hands.save(hands.HandStyle(margin_mm=-9.0), settings.hands_path())
    st = settings.hands_path().stat()
    os.utime(settings.hands_path(), ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))  # друг запис, друго време
    window.slow_tick()
    assert window.hands_margin_spin.value() == -9.0
    assert hands.load(settings.hands_path()).margin_mm == -9.0  # самото показване не пише
    window.hands_hold_spin.setValue(500)
    assert hands.load(settings.hands_path()) == hands.HandStyle(margin_mm=-9.0, hold_ms=500)


def test_controls_rows_stay_at_the_top(window):
    """19.12: в голям прозорец редовете с клавишите падаха в дъното (мрежата се разтягаше по височината)."""
    window.resize(1280, 800)
    window.show()
    window.show_page("controls")
    QApplication.processEvents()
    first = window.bindings_tab.key_buttons["wheel_toggle"]
    last = window.bindings_tab.key_buttons["recenter"]
    y0 = first.mapTo(window.bindings_tab, first.rect().topLeft()).y()
    y1 = last.mapTo(window.bindings_tab, last.rect().topLeft()).y()
    # измерено на 1280x800: преди първият ред беше на ~440 px, редовете през 44 px; сега първият е под заглавката
    assert y0 < 150 and y1 - y0 < 5 * 60


def test_hands_controls(window):
    from pracing_mr import hands
    assert window.hands_check.isChecked() and window.hands_margin_spin.value() == hands.HandStyle().margin_mm
    window.hands_check.setChecked(False)
    assert window.cfg.hands_visible is False
    window.engine.step(now=1.0)
    assert window.engine.block.read()["visible_mask"] & (1 << shm.OBJ_HANDS) == 0
    window.hands_margin_spin.setValue(9.5)
    assert hands.load(settings.hands_path()).margin_mm == 9.5  # файлът, който слоят следи
    # Виртуални ръце: цветът и плътността се включват само в този режим; всичко се пише заедно, без да губи запаса
    assert not window.hands_color_button.isEnabled()
    window.hands_mode_combo.setCurrentIndex(window.hands_mode_combo.findData("silhouette"))
    assert window.hands_color_button.isEnabled() and window.hands_opacity_spin.isEnabled()
    window.set_hands_color((30, 32, 40))
    window.hands_opacity_spin.setValue(60)
    assert window.hands_opacity_spin.maximum() == 70  # над 0.7 силуетът е просто бял
    assert hands.load(settings.hands_path()) == hands.HandStyle(margin_mm=9.5, mode="silhouette", color=(30, 32, 40),
                                                                opacity=0.6)
    assert "30, 32, 40" in window.hands_color_button.text()
    window.save_settings()
    assert StudioSettings.load(window.settings_path).hands_visible is False


def test_gloves_checkbox(window):
    # 24.12: изключена, пише „experimental“; при силует не важи, но изборът се пази
    from pracing_mr import hands
    box = window.gloves_check
    assert not box.isChecked() and box.isEnabled() and "experimental" in box.text()
    box.setChecked(True)
    assert hands.load(settings.hands_path()) == hands.HandStyle(gloves=True)
    window.hands_mode_combo.setCurrentIndex(window.hands_mode_combo.findData("silhouette"))
    assert not box.isEnabled() and hands.load(settings.hands_path()).gloves is True
    window.hands_mode_combo.setCurrentIndex(window.hands_mode_combo.findData("passthrough"))
    assert box.isEnabled() and box.isChecked()
    hands.save(hands.HandStyle(), settings.hands_path())  # изключено от overlay-а в играта
    window._load_hands_widgets()
    assert not box.isChecked()


def test_arms_checkbox(window, monkeypatch):
    # 30.12: изключена, пише „experimental“; работи и при силует. Пусната игра: чак след рестарт
    from pracing_mr import hands
    box, margin = window.arms_check, window.arm_margin_spin
    assert not box.isChecked() and "experimental" in box.text() and not margin.isEnabled() and margin.value() == 5.0
    monkeypatch.setattr(settings, "game_running", lambda: False)
    box.setChecked(True)
    assert hands.load(settings.hands_path()) == hands.HandStyle(arms=True)
    assert margin.isEnabled() and window.restart_banner.isHidden()
    margin.setValue(12.0)
    window.hands_mode_combo.setCurrentIndex(window.hands_mode_combo.findData("silhouette"))
    assert box.isEnabled() and hands.load(settings.hands_path()).arm_margin_mm == 12.0
    monkeypatch.setattr(settings, "game_running", lambda: True)
    box.setChecked(False)
    assert window.restart_banner.isHidden()   # изключването важи веднага
    box.setChecked(True)
    assert not window.restart_banner.isHidden() and "my arms" in window.restart_banner.text()
    hands.save(hands.HandStyle(), settings.hands_path())  # изключено от overlay-а в играта
    window._load_hands_widgets()
    assert not box.isChecked() and not margin.isEnabled() and margin.value() == 5.0


def test_layer_quality_controls(window):
    from pracing_mr import layer_quality as lq
    assert window.layer_msaa_combo.currentData() == 4
    assert not settings.layer_quality_path().exists()  # само отварянето не пише
    window.layer_msaa_combo.setCurrentIndex(window.layer_msaa_combo.findData(2))
    assert lq.load(settings.layer_quality_path()) == lq.LayerQuality(2)
    # 10.12: edge се слага само на ръка във файла; смяната на MSAA не го връща на 3
    lq.save(lq.LayerQuality(2, edge=0), settings.layer_quality_path())
    window.layer_msaa_combo.setCurrentIndex(window.layer_msaa_combo.findData(1))
    assert lq.load(settings.layer_quality_path()) == lq.LayerQuality(1, edge=0)
    assert not hasattr(window, "layer_scale_spin")  # v0.9.1: резолюцията е махната


def test_bindings_tab_keys_and_buttons(window):
    from PySide6.QtCore import Qt
    from pracing_mr import bindings
    from pracing_mr.bindings_tab import combo_from_event, qt_key_name
    tab = window.bindings_tab
    assert tab.key_buttons["wheel_toggle"].text() == "Ctrl+Alt+M"
    # 16.12: стрелките на overlay-а не са в списъка (клавишите им остават), махнатите действия ги няма
    assert set(tab.key_buttons) == set(bindings.NAMES) - bindings.HIDDEN
    # 24.12: + perf_toggle (панелът с производителността), 26.12: + скоростният лост, 27.12: + бутон боксът и краката
    assert list(tab.key_buttons) == ["wheel_toggle", "overlay", "hands_toggle", "pause", "recenter", "perf_toggle",
                                     "shifter_toggle", "buttonbox_toggle", "legs_toggle", "legs_compare"]
    assert not settings.bindings_path().exists()  # само отварянето не пише
    # клавиш: пише bindings.ini, който слоят чете
    tab.set_key("pause", "F9")
    assert bindings.load(settings.bindings_path())["pause"] == "F9"
    assert tab.key_buttons["pause"].text() == "F9"
    tab.reset_keys()
    assert bindings.load(settings.bindings_path()) == bindings.DEFAULTS
    assert combo_from_event(Qt.Key_BracketLeft, Qt.ControlModifier | Qt.AltModifier) == "ctrl+alt+["
    assert qt_key_name(Qt.Key_F12) == "F12" and qt_key_name(Qt.Key_Escape) is None

    # бутон: първият НОВ бутон на някое устройство (вече държан бутон не се брои)
    api = window.engine.api
    api.buttons[3] = 0b1  # бутон 1 на „Generic“ е натиснат още преди записа
    tab.start_button_capture("hands_toggle")
    assert not tab.poll_button_capture()
    api.buttons[3] = 0b1 | 0b1000  # натиска бутон 4
    assert tab.poll_button_capture()
    assert tab.pad_buttons["hands_toggle"].text() == "Generic #4"
    assert window.cfg.button_bindings()["hands_toggle"].button == 4
    window.engine.step(now=1.0)
    assert window.engine.block.read()["actions"] == 1 << bindings.NAMES.index("hands_toggle")
    # без натискане записът свършва сам; × маха бутона
    tab.start_button_capture("pause")
    tab._capture_left = 1
    assert not tab.poll_button_capture() and tab._capture_action is None
    tab.set_button("hands_toggle", None)
    assert "hands_toggle" not in window.cfg.buttons and tab.pad_buttons["hands_toggle"].text() == "—"


def test_wheel_view_paints(window, tmp_path):
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    assert window.on_import() and window.on_apply_model()
    window.wheel_view.set_angle(45)
    img = window.wheel_view.grab().toImage()
    assert img.width() > 0
    # рим: центърът е празен, а по хоризонталата през него има рим в цвета на ключа
    y = img.height() // 2
    row = [img.pixelColor(x, y) for x in range(img.width())]
    key = [x for x, c in enumerate(row) if (c.red(), c.green(), c.blue()) == (128, 0, 128)]
    c = img.pixelColor(img.width() // 2, y)
    assert (c.red(), c.green(), c.blue()) != (128, 0, 128)
    assert key and min(key) < img.width() // 3 and max(key) > 2 * img.width() // 3


def test_wheel_tile_draws_the_model_once(window, tmp_path):
    """22.12: плочката рисуваше всички триъгълници на всеки tick (цяло ядро, бавен внос). Измерено с GT Neo:
    54 ms -> 0.2 ms на кадър. Тук: въртенето ползва същата картинка, друг модел или размер прави нова."""
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    assert window.on_import() and window.on_apply_model()
    v = window.wheel_view
    v.set_angle(10)
    v.grab()
    first = v._image
    v.set_angle(95)
    v.grab()
    assert first is not None and v._image is first
    v.setFixedSize(v.width() + 60, v.height() + 60)
    v.grab()
    bigger = v._image
    assert bigger is not first
    window.size_spin.setValue(250)
    assert window.on_import() and window.on_apply_model()
    v.grab()
    assert v._image is not bigger


def test_new_file_says_loading_until_it_is_shown(window, tmp_path, monkeypatch):
    """22.12 (потребителят): новият модел не се виждаше веднага и изглеждаше, че трябва смяна на страницата."""
    from pracing_mr import model_library_dialog
    view = window.model_view.view
    good, bad = ring_file(tmp_path), tmp_path / "broken.obj"
    bad.write_text("not a model")
    for f, faces in ((good, True), (bad, True)):      # счупеният файл: надписът също се маха, старият модел остава
        monkeypatch.setattr(model_library_dialog.QFileDialog, "getOpenFileName", lambda *a, f=f, **k: (str(f), ""))
        window.on_library(sync=False).on_file()
        assert "Loading" in view.busy
        window.poll_preview(wait=True)
        assert view.busy == "" and bool(len(view.f)) == faces
    assert "Error" in window.mesh_info.text()


def test_fov_tab_halves(window):
    # всяка страна е половина (до 50 %, 50 + 50 = цялото поле); 10.12: без каска
    from pracing_mr import fov
    tab = window.fov_tab
    assert not settings.fov_path().exists()
    # 27.11: хоризонталът е навън/навътре поотделно (беше едно „Хоризонтално 75 %“); до всяко реалните градуси
    tab.spins["out"].setValue(30)
    tab.spins["in"].setValue(45)
    tab.spins["top"].setValue(40)  # отрязани 10 % отгоре
    tab.set_color((200, 30, 30))
    assert tab.apply()
    assert tab.v_total.text() == "90.0 %" and tab.h_total.text() == "75.0 %"   # 28.11: с един знак
    assert fov.load(settings.fov_path()) == fov.FovCrop(0.6, 0.9, 0.8, 1.0, (200, 30, 30))
    assert tab.deg["out"].text() == "39.6° of 54.0°" and tab.deg["bottom"].text() == "55.0° of 55.0°"   # Quest 3: atan(tan 54° * 0.6) = 39.55°
    assert tab.spins["top"].maximum() == 50 and tab.spins["top"].minimum() == 10
    assert window.cfg.fov["crop_out"] == 30 and window.cfg.fov["color"] == (200, 30, 30)


def test_fov_saved_in_the_game_overlay_shows_up_in_studio(window):
    # 17.12: Save в таб View на overlay-а пише fov.ini; Studio го хваща в slow_tick() (без нов запис), иначе следващата
    # промяна в Studio връщаше старото поле
    from pracing_mr import fov
    tab = window.fov_tab
    tab.spins["top"].setValue(40)
    assert tab.apply()
    fov.save(fov.FovCrop(0.9, 1.0, 0.4, 0.7, (0, 0, 0)), settings.fov_path())  # като слоя
    window.slow_tick()
    assert (tab.spins["out"].value(), tab.spins["in"].value()) == (45, 50)
    assert (tab.spins["top"].value(), tab.spins["bottom"].value()) == (20, 35)
    assert window.cfg.fov["crop_top"] == 20
    before = settings.fov_path().stat().st_mtime_ns
    window.slow_tick()  # същият файл: нищо не се пише наново
    assert settings.fov_path().stat().st_mtime_ns == before
    tab.spins["bottom"].setValue(30)  # следващата промяна в Studio е върху новото поле
    assert tab.apply() and fov.load(settings.fov_path()).up == 0.4 and fov.load(settings.fov_path()).down == 0.6


def test_fov_tab_removes_old_helmet(window):
    """10.12: каската е махната от Studio; останал helmet.rgba от стара версия се маха (иначе слоят го рисува)."""
    settings.helmet_path().parent.mkdir(parents=True, exist_ok=True)
    settings.helmet_path().write_bytes(b"old")
    assert window.fov_tab.apply() and not settings.helmet_path().exists()


def test_restart_banner_only_while_game_runs(window, monkeypatch):
    tab = window.fov_tab
    monkeypatch.setattr(settings, "game_running", lambda: False)
    tab.spins["out"].setValue(40)
    assert tab.apply() and window.restart_banner.isHidden()  # играта не е пусната: няма какво да се рестартира
    monkeypatch.setattr(settings, "game_running", lambda: True)
    tab.spins["out"].setValue(35)
    assert tab.apply()
    window.layer_msaa_combo.setCurrentIndex(window.layer_msaa_combo.findData(2))
    assert not window.restart_banner.isHidden()
    tab.set_color((1, 2, 3))  # цветът важи веднага: не добавя нищо
    assert tab.apply() and window._restart_items == ["field of view", "edge smoothing"]
    monkeypatch.setattr(settings, "game_running", lambda: False)
    window.slow_tick()  # играта е затворена: лентата изчезва
    assert window.restart_banner.isHidden()



def test_view_tab_shows_game_resolution(window):
    # Колко пиксела ще рисува играта: от полето и резолюцията на очилата, които слоят запомня (display_fov.ini)
    from pracing_mr import fov
    tab = window.fov_tab
    tab.spins["out"].setValue(30)
    tab.spins["in"].setValue(45)
    assert "start the game" in tab.resolution.text()  # още няма display_fov.ini
    settings.display_fov_path().parent.mkdir(parents=True, exist_ok=True)
    settings.display_fov_path().write_text(
        "[display]\nleft = -0.942478 0.698132 0.767945 -0.959931\n"
        "right = -0.698132 0.942478 0.767945 -0.959931\nsize = 3072 3264\n", encoding="ascii")
    tab.spins["top"].setValue(35)
    display = fov.load_display(settings.display_fov_path())
    w, h = fov.game_resolution(display, fov.FovCrop(0.6, 0.9, 0.7, 1.0))
    assert f"{w} × {h} per eye (of 3072 × 3264" in tab.resolution.text()  # обновява се веднага


def test_fov_profile_recommended_writes_fov(window, tmp_path):
    """Профил „Quest 3 (препоръчан)“ от списъка -> полетата и fov.ini (хоризонтално цялото, само отгоре/отдолу)."""
    from pracing_mr import fov
    from pracing_mr.fov_profiles import RECOMMENDED
    tab = window.fov_tab
    i = tab.profile_combo.findText(RECOMMENDED)
    assert i >= 0
    tab.on_profile(i)
    assert tab.apply()
    c = fov.load(settings.fov_path())
    assert c.outer == c.inner == 1.0 and abs(c.up - 0.8) < 1e-6 and abs(c.down - 0.7) < 1e-6
    assert tab.profile_combo.currentText() == RECOMMENDED


def test_optimize_banner_and_button(window, tmp_path, monkeypatch):
    """27.11 (потребителят): Studio само казва, че трябва оптимизация, и бутон я прави."""
    from test_layer_order import fake_elevate, setup_like_27_11
    setup_like_27_11(tmp_path, monkeypatch)
    window.refresh_layer_status()
    assert not window.optimize_button.isHidden() and "reordered" in window.layer_label.text()
    assert window.on_optimize(fake_elevate)
    assert window.optimize_button.isHidden() and "Optimized" in window.layer_label.text()


def test_view_tab_headset_picture_follows_cut(window, tmp_path):
    """28.11: при рамка се вижда картинка на очилата; сменя се с процентите и с картинката от играта."""
    import numpy as np
    tab = window.fov_tab
    tab.update_visible()
    before = tab.preview.pixmap().toImage()
    assert not before.isNull()
    tab.spins["out"].setValue(25)
    after = tab.preview.pixmap().toImage()
    assert after != before
    shot = tmp_path / "кокпит.png"
    from pracing_mr import fov_preview
    assert fov_preview.to_qimage(np.full((90, 160, 3), (0, 200, 0), np.uint8)).save(str(shot), "PNG")
    tab.on_preview_bg(str(shot))
    assert settings.fov_preview_bg_path().exists() and tab.preview.pixmap().toImage() != after


def test_3d_mesh_shows_from_the_front():
    """28.11: 3D мешът (без лице при z = 0) не се виждаше в Studio."""
    import numpy as np
    from pracing_mr import gui
    # куб от -0.1 до -0.2 по z (като хъб зад рима): силуетът не е празен
    v = np.array([[x, y, z] for x in (-0.1, 0.1) for y in (-0.1, 0.1) for z in (-0.1, -0.2)], float)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    polys = gui.front_polygons(wheel_mesh.Mesh(v, f))
    assert polys and max(abs(p).max() for p in polys) == 100.0


def test_view_tab_gaze_pitch_user_setting(window):
    """09.12 (потребителят): колко надолу/нагоре е погледът за foveated се сменя от потребителя; пише се веднага."""
    from pracing_mr import gaze
    tab = window.fov_tab
    assert not tab.gaze_check.isChecked() and not tab.gaze_pitch.isEnabled() and not settings.gaze_path().exists()
    tab.gaze_check.setChecked(True)
    assert tab.gaze_pitch.isEnabled() and gaze.load(settings.gaze_path()) == gaze.Gaze(True, -12.0)
    tab.gaze_pitch.setValue(8)                      # нагоре
    assert gaze.load(settings.gaze_path()) == gaze.Gaze(True, 8.0)
    tab.gaze_pitch.setValue(-25)                    # надолу
    tab.gaze_check.setChecked(False)
    assert gaze.load(settings.gaze_path()) == gaze.Gaze(False, -25.0)
    tab.gaze_check.setChecked(True)
    tab.load()                                      # отново от файла
    assert tab.gaze_check.isChecked() and tab.gaze_pitch.value() == -25


def test_logo_icon_and_layer_card_without_status_text(window):
    """10.12: логото е иконата (прозорец, exe, инсталатор); под „Layer injected“ няма постоянен текст."""
    from pracing_mr import theme
    assert not theme.app_icon().isNull() and not theme.emblem(40).isNull()
    assert {s.width() for s in theme.app_icon().availableSizes()} >= {16, 32, 48, 256}
    window.refresh_layer_status()
    assert window.layer_note.isHidden() and window.layer_label.isHidden()
    window.refresh_layer_status("Takes effect the next time the game starts.")
    assert not window.layer_note.isHidden() and window.layer_note.text().startswith("Takes effect")


def test_recenter_with_the_headset_option(window):
    """28.12 (потребителят): отметката от 10.12 се върна (махната 11.12), вече изключена по подразбиране. Отварянето
    не пише layer.ini, другото в него се пази; действието recenter остава (14.12: wheel_place е махнато)."""
    from pracing_mr import bindings, layer_quality
    assert not window.recenter_headset_check.isChecked() and not settings.layer_quality_path().exists()
    layer_quality.save(layer_quality.LayerQuality(msaa=2), settings.layer_quality_path())
    window.recenter_headset_check.setChecked(True)
    q = layer_quality.load(settings.layer_quality_path())
    assert q.recenter_headset and q.msaa == 2
    assert "recenter" in bindings.NAMES and bindings.DEFAULTS["recenter"] == "ctrl+alt+Space"
    assert "wheel_place" not in bindings.NAMES


def test_hide_hands_writes_layer_txt(window):
    """12.12: „Hide the hands from the game“ (layer.ini hide_hands); по подразбиране вкл., отварянето не пише,
    другото във файла се пази."""
    from pracing_mr import layer_quality
    assert window.hide_hands_check.isChecked() and not settings.layer_quality_path().exists()
    layer_quality.save(layer_quality.LayerQuality(msaa=2), settings.layer_quality_path())
    window.hide_hands_check.setChecked(False)
    q = layer_quality.load(settings.layer_quality_path())
    assert not q.hide_hands and q.msaa == 2


def test_cockpit_page_tiles_and_panels(window):
    """11.12: Cockpit = карта с обектите + панелът на избрания; четири страници вместо шест таба."""
    from pracing_mr import gui
    # 11.12: и About (потребителят: проверка за обновление и за автора)
    # 27.12 (потребителят): панелът с производителността е на своя страница
    assert [k for k, _m, _t in gui.PAGES] == ["cockpit", "view", "perf", "controls", "about"]   # 28.12: без Test drive (потребителят)
    assert window.pages["perf"].isAncestorOf(window.perf_card)
    c = window.cockpit
    assert c.selected == "wheel" and list(c.panels["wheel"].buttons) == ["Input", "Model", "Position", "Visibility"]
    assert c.tiles["wheel"].isAncestorOf(window.wheel_view)   # живият волан е в плочката
    # плочката „Coming soon“: без превключвател, панелът е само обяснение (26.12: беше с лоста, той вече е готов)
    c.tiles["mouse"].clicked.emit("mouse")
    assert c.selected == "mouse" and c.panel_stack.currentWidget() is c.panels["mouse"]
    assert c.tiles["mouse"].switch.isHidden() and c.tiles["mouse"].property("selected")
    assert list(c.panels["shifter"].buttons) == ["Input", "Model", "Position", "Visibility"]
    assert not c.tiles["wheel"].property("selected")
    c.open("wheel", "Position")
    assert c.panels["wheel"].current_section() == "Position"


def test_tile_switch_is_show_in_game(window):
    """Превключвателят на плочката и отметката „Show ... in the game“ са едно и също (двупосочно, пише настройките)."""
    tiles = window.cockpit.tiles
    window.visible_check.setChecked(True)
    assert tiles["wheel"].switch.isChecked()
    tiles["wheel"].switch.click()
    assert not window.visible_check.isChecked() and not window.cfg.wheel_visible
    tiles["hands"].switch.setChecked(not window.hands_check.isChecked())
    assert window.hands_check.isChecked() == tiles["hands"].switch.isChecked() == window.cfg.hands_visible


def test_tile_status_says_what_is_missing(window):
    """Без модел плочката на волана казва това (оранжево); с модел и вход: показан/скрит и лока."""
    window.refresh_tiles()
    assert window.cockpit.tiles["wheel"].status.text().startswith("No model")
    obj = settings.wheel_obj_path()
    obj.parent.mkdir(parents=True, exist_ok=True)
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")
    window.engine.step(now=1.0)
    window.visible_check.setChecked(False)
    window.refresh_tiles()
    assert window.engine.state.connected   # симулацията по подразбиране е „вход“
    assert window.cockpit.tiles["wheel"].status.text() == "Hidden in the game"
    window.visible_check.setChecked(True)
    window.refresh_tiles()
    assert window.cockpit.tiles["wheel"].status.text() == f"Shown · {window.lock_spin.value()}° lock"
    window.hands_check.setChecked(False)
    window.refresh_tiles()
    assert window.cockpit.tiles["hands"].status.text() == "Hidden in the game"


def test_sections_use_the_width(window):
    """11.12 (потребителят): на голям екран картите са една до друга (всичко се вижда), на малък - една под друга."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QResizeEvent
    from pracing_mr.cockpit import Reflow
    from pracing_mr import theme
    r = Reflow([theme.Card("a"), theme.Card("b"), theme.Card("c")], min_col=400)
    for width, cols in ((380, 1), (820, 2), (1300, 3), (2000, 3), (500, 1)):
        r.resizeEvent(QResizeEvent(QSize(width, 600), r.size()))
        assert r.columns == cols, width
    # всички карти са в подредбата и точно веднъж
    placed = [r.row.itemAt(i).layout().itemAt(j).widget() for i in range(r.row.count())
              for j in range(r.row.itemAt(i).layout().count()) if r.row.itemAt(i).layout().itemAt(j).widget()]
    assert sorted(id(c) for c in placed) == sorted(id(c) for c in r.cards)


def test_names_from_the_user(window):
    """11.12: имената, които потребителят поиска; & в менюто не изчезва."""
    assert window.nav_buttons["view"].text() == "Image && performance"
    assert window.nav_buttons["cockpit"].text() == "Cockpit view"
    assert window.fov_tab.gaze_box.findChild(type(window.fov_tab.gaze_check)).text().startswith("Emulate eye tracking")
    assert "legs" in window.cockpit.tiles and window.cockpit.tiles["legs"].obj.name == "Legs & pedals"
    assert {"keyboard", "mouse"} <= set(window.cockpit.tiles)


def test_model_change_shows_star_and_revert_brings_back(window, tmp_path):
    """11.12 (потребителят): промениш нещо -> звездичка, Save / Revert; Revert връща настройките на модела в играта."""
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    window.on_model_option()
    window.size_spin.setValue(300)
    assert window.on_save_model() and settings.wheel_obj_path().exists()
    assert not window.model_form.title_label.text().endswith("*") and not window.revert_model_button.isEnabled()
    window.size_spin.setValue(350)           # промяна: звездичка, прегледът ще се построи сам (таймер)
    assert window.model_form.title_label.text().endswith("*") and window.revert_model_button.isEnabled()
    assert window.preview_timer.isActive()
    window.start_preview()
    assert window._build is not None
    window.poll_preview(wait=True)
    assert model_history_files().has_new()   # прегледът е построен във фона, още не е в играта
    window.on_revert_model()
    assert window.size_spin.value() == 300 and not model_history_files().has_new()
    assert not window.model_form.title_label.text().endswith("*")


def model_history_files():
    from pracing_mr import model_history
    return model_history.default_files()


def test_smoothing_is_percent(window):
    """11.12: изглаждането е в %; 100 % = SMOOTH_MAX_MM, пази се в мм (старите настройки остават)."""
    from pracing_mr import gui
    window.smooth_spin.setValue(50)
    assert window.model_settings_from_widgets().smooth_mm == gui.SMOOTH_MAX_MM / 2
    m = window.model_settings_from_widgets()
    m.smooth_mm = 3.0
    window._model_into_widgets(m)
    assert window.smooth_spin.value() == 75


def test_check_for_updates_says_all_three(window):
    from pracing_mr import __version__
    # 24.12: билдът на PR пуска тестовете с номер като 0.20.0-pr.21.143: сравнява се основата му
    major, minor, patch = (int(x) for x in __version__.split("-")[0].split("."))
    assert window.on_check_updates(fetch=lambda: {"tag_name": f"v{major}.{minor + 1}.0", "html_url": "u"}) == "new"
    assert "is out" in window.update_result.text() and not window.update_button.isHidden()
    assert window.on_check_updates(fetch=lambda: {"tag_name": f"v{__version__}"}) == "latest"
    assert "latest" in window.update_result.text()

    def fail():
        raise OSError("offline")
    assert window.on_check_updates(fetch=fail) == "error"


def test_map_places_from_the_user(window):
    """11.12: ръцете горе вляво, button box горе вдясно, клавиатурата под ръцете; малки клавиатура, мишка, лост."""
    from pracing_mr.cockpit import MAP, OBJECTS
    assert MAP["hands"][:2] == (0, 0) and MAP["buttonbox"][:2] == (0, 2) and MAP["keyboard"][:2] == (1, 0)
    # 11.12 (потребителят): и ръцете, и button box са малки
    assert {o.key for o in OBJECTS if o.compact} == {"hands", "buttonbox", "keyboard", "mouse", "shifter"}


def test_settings_without_a_file_say_so(window):
    """11.12: без 3D файл настройките нямат от какво да строят: казва го и бутонът за модел е оранжев (27.12: „Wheel models...“, файлът се отваря оттам)."""
    window.model_path_edit.setText("")
    window.smooth_spin.setValue(20)
    window.start_preview()
    assert "3D file first" in window.model_state.text() and window._build is None
    assert window.library_button.property("role") == "accent" and window.model_name.text() == "No model yet"


def test_model_in_the_game_becomes_the_source_without_a_file(tmp_path, monkeypatch):
    """11.12 (потребителят): „имам зареден файл, искам него да оптимизирам“: без изходен файл моделът в играта
    става изходен (копие) с настройки, с които излиза същият, и без звездичка (нищо не е променено)."""
    import trimesh as tm
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    ring = tm.creation.annulus(0.13, 0.165, 0.03)
    ring.apply_translation([0.01, -0.02, -0.03])        # оста не е в центъра на кръга
    obj = settings.wheel_obj_path()
    obj.parent.mkdir(parents=True, exist_ok=True)
    wheel_mesh.write_obj(wheel_mesh.Mesh(ring.vertices, ring.faces), obj)
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "s.json")
    try:
        m = win.cfg.model
        assert m.path == str(settings.wheel_source_path()) and settings.wheel_source_path().exists()
        assert m.size_mm == pytest.approx(330, abs=0.5) and (m.margin_mm, m.smooth_mm) == (0, 0)
        assert (m.axis_x_mm, m.axis_y_mm) == pytest.approx((-10, 20), abs=0.5)
        assert not win.model_dirty() and win.model_path_edit.text() == m.path
        win.smooth_spin.setValue(50)                    # вече има от какво да се строи
        assert win.model_dirty() and win.save_model_button.isEnabled()
    finally:
        win.close()
        app.processEvents()


@pytest.mark.parametrize("ext", ["obj", "stl", "ply", "glb"])
def test_export_writes_the_preview_in_mm(window, tmp_path, ext):
    """11.12: Export: моделът като файл, в мм (диаметърът ~ настройката). 27.12: от Wheel models, за избрания модел."""
    import trimesh as tm
    window.model_path_edit.setText(str(ring_file(tmp_path)))
    window.size_spin.setValue(300)
    window.margin_spin.setValue(0)
    window.auto_orient_check.setChecked(False)
    assert window.on_save_model()
    out = tmp_path / f"out.{ext}"
    d = window.on_library(sync=False)
    assert not d.export_button.isHidden() and d.on_export(str(out)) and "Exported" in d.status.text()
    d.close()
    m = tm.load(out, force="mesh")
    assert len(m.faces) > 100 and m.extents[:2].max() == pytest.approx(300, abs=4)


def test_export_without_a_model(window, tmp_path):
    d = window.on_library(sync=False)
    assert not d.on_export(str(tmp_path / "x.obj")) and d.export_button.isHidden() and "Open your own" in d.photo.text()
    d.close()


def test_key_hints_follow_the_controls(tmp_path, monkeypatch):
    # 17.12 (бъг от потребителя): overlay-ът е сменен на Ctrl+F8, а в Cockpit -> Position пишеше Ctrl+F12.
    # Текстовете се четат от bindings.ini при старта и се сменят веднага от Controls; „Reset all keys“ ги връща.
    from pracing_mr import bindings
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    keys = dict(bindings.DEFAULTS, overlay="ctrl+F8", recenter="ctrl+N")
    bindings.save(keys, settings.bindings_path())  # сменено по-рано, Studio пуснато след това
    app = QApplication.instance() or QApplication([])
    win = MainWindow(StudioSettings(), Engine(StudioSettings(), block=shm.SharedBlock(), api=FakeApi()),
                     settings_path=tmp_path / "studio.json")
    try:
        text = win.overlay_hint_label.text()
        assert "Ctrl+F8 opens the overlay, Ctrl+arrows choose" in text and "F12" not in text
    # 28.12: клавишът вече е в средата на изречението, в скоби (новият текст за Recenter)
        assert "(Ctrl+F8)" in win.recenter_hint_label.text() and "(Ctrl+N)" in win.recenter_hint_label.text()
        win.bindings_tab.set_key("overlay", "alt+F9")
        assert "Alt+F9 opens the overlay" in win.overlay_hint_label.text()
        win.bindings_tab.set_key("menu_left", "PageUp")  # стрелките вече не са еднакви: изброени
        assert "Ctrl+Up / Ctrl+Down / PageUp / Ctrl+Right" in win.overlay_hint_label.text()
        win.bindings_tab.reset_keys()
        assert "Ctrl+F12 opens the overlay, Ctrl+arrows" in win.overlay_hint_label.text()
        assert bindings.load(settings.bindings_path()) == bindings.DEFAULTS
    finally:
        win.close()
        app.processEvents()


def test_about_coffee_button_opens_kofi(window, monkeypatch):
    # 20.12: подкрепа само в About (README и .github/FUNDING.yml - същият адрес)
    from pathlib import Path
    from pracing_mr import gui
    opened = []
    monkeypatch.setattr(gui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    window.coffee_button.click()
    assert opened == ["https://ko-fi.com/pracinglab"] == [gui.KOFI]
    root = Path(__file__).resolve().parents[2]
    assert "ko_fi: pracinglab" in (root / ".github" / "FUNDING.yml").read_text(encoding="utf-8")
    assert gui.KOFI in (root / "README.md").read_text(encoding="utf-8")


def test_performance_card_writes_and_follows_the_file(window):
    # 24.12: картата „Performance in the game“: изглед, отметки, двете места поотделно; промяна от overlay-а в играта
    # се вижда, а чакащ запис от Studio не се губи
    from pracing_mr import perf
    c, path = window.perf_card, settings.perf_path()
    assert not path.exists() and not c.on_check.isChecked() and c.view_combo.currentText() == "Medium"
    assert "Ctrl+Alt+F" in c.hint.text()
    c.on_check.setChecked(True)
    c.on_view(2)
    assert all(b.isChecked() for b in c.checks.values())
    c.checks["gpu_power"].setChecked(False)
    assert c.view_combo.currentText() == "Custom"
    c.side_spin.setValue(-40)
    c.where_combo.setCurrentIndex(1)
    assert c.side_spin.value() == 18                        # 27.12: сантиметри; мястото пред погледа е отделно
    c.side_spin.setValue(20)
    c.tilt_spin.setValue(-15)
    c.roll_spin.setValue(25)
    c.save()
    p = perf.load(path)
    assert p.on and p.head and p.cockpit.x == pytest.approx(-0.4) and p.front.x == pytest.approx(0.2)
    assert p.front.tilt == 15 and p.cockpit.tilt == 0       # 29.12: + в Studio и overlay-а = горният край назад
    assert p.front.roll == 25
    assert p.show == perf.FULL - {"gpu_power"} and p.over == "30s"
    c.over_combo.setCurrentIndex(2)                         # 27.12
    c.save()
    assert perf.load(path).over == "session"

    p.head, p.on, p.cockpit = False, False, perf.Place(0.15, 0.05, 0.8, 3.0)      # играта е записала
    perf.save(p, path)
    window.slow_tick()
    assert not c.on_check.isChecked() and c.side_spin.value() == 15 and c.up_spin.value() == 5 and c.turn_spin.value() == 3
    assert not c.save_timer.isActive()                      # прочетеното не се записва обратно
    c.size_spin.setValue(35)                               # чака запис; междувременно файлът е сменен
    perf.save(perf.Perf(), path)
    window.slow_tick()
    assert c.size_spin.value() == 35


@pytest.mark.parametrize("version,shown", [("0.21.0-pr.21.143", True), ("0.21.0", False), ("0.21.0-beta.1", False)])
def test_back_to_official_only_on_a_test_build(tmp_path, monkeypatch, version, shown):
    """26.12 (потребителят): от тестова версия назад с бутон на видно място; без бета програмата Test builds го няма."""
    import time
    import pracing_mr.gui as gui
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(gui, "__version__", version)
    app = QApplication.instance() or QApplication([])
    cfg = StudioSettings()
    win = MainWindow(cfg, Engine(cfg, block=shm.SharedBlock(), api=FakeApi()), settings_path=tmp_path / "studio.json")
    try:
        assert win.test_build_card.isHidden() != shown
        assert win.test_builds_button.isHidden()                     # бета програмата е изключена
        win.on_beta_toggled(True, fetch=lambda: [])
        assert not win.test_builds_button.isHidden()
        win.on_beta_toggled(False, fetch=lambda: [])
        assert win.test_builds_button.isHidden()
        if not shown:
            return
        got = []
        monkeypatch.setattr(win, "update_now", got.append)

        def press(fetch):
            win.on_back_to_official(fetch)
            assert not win.back_button.isEnabled()                   # второ натискане не пуска второ сваляне
            end = time.time() + 5
            while not win.back_button.isEnabled() and time.time() < end:
                app.processEvents()
                time.sleep(0.01)
            assert win.back_button.isEnabled()

        def offline():
            raise OSError("offline")
        press(offline)
        assert not got and "Could not reach" in win.back_note.text() and not win.back_note.isHidden()
        press(lambda: [{"tag_name": "test-pr-9", "prerelease": True}, {"tag_name": "v0.20.0"}, {"tag_name": "v0.19.1"}])
        assert [r.version for r in got] == ["0.20.0"] and win.back_note.isHidden()
    finally:
        win.close()
        app.processEvents()


def test_model_section_loads_the_3d_libraries_once(window, monkeypatch):
    """26.12: библиотеките за модела се зареждат отзад при отваряне на Model, не при пускане и само веднъж."""
    from pracing_mr import gui
    calls = []
    monkeypatch.setattr(gui.model_import, "preload_libs", lambda: calls.append(1) or object())
    window.show_page("controls")
    window.show_page("cockpit")
    window.cockpit.open("wheel", "Position")
    assert calls == []
    window.cockpit.open("wheel", "Model")
    window.cockpit.open("wheel", "Input")
    window.cockpit.open("wheel", "Model")
    assert calls == [1]


def test_newer_official_in_test_builds_page(window):
    """27.12 (потребителят): от Test builds към същото прозорче „какво е ново“ като от Check for updates."""
    from pracing_mr import updates
    rel = updates.Release("99.0.0", "https://example.com", notes=(("99.0.0", ("Something new",)),))
    dlg = window.on_test_builds(fetch=lambda: [])
    dlg.notes_requested.emit(rel)
    assert "99.0.0" in window.whats_new_dialog.title.text() and window._update is None
    window.whats_new_dialog.close()
    dlg.close()


def test_wheel_connected_later_appears_by_itself(window):
    """27.12 (потребителят): „закачих фанатека след пуснато студио и искаше да дам рефреш за да го видя“."""
    api, eng, combo = window.engine.api, window.engine, window.source_combo
    t = [eng._retry_t]

    def wait():
        t[0] += Engine.RETRY_S + 0.1
        eng.step(now=t[0])
        window.slow_tick()
    def off(i):  # noqa: E306
        return api.positions.pop(i)
    wheel, pedals = off(0), off(3)
    window.cfg.steering.device_name = ""
    window.refresh_devices()
    assert "No wheel found" in combo.currentText() and combo.currentData() is None
    api.positions[0] = wheel                                    # включен
    wait()
    assert combo.currentText().startswith("Simagic Alpha") and window.cfg.steering.device_name == "Simagic Alpha"
    eng.step(now=t[0] + 0.01)
    assert eng.state.connected
    # изключен; на неговия номер идва друго устройство: не става волан
    off(0)
    eng.step(now=t[0] + 0.02)
    api.positions[3] = pedals
    window.cfg.steering.device_id = 3
    wait()
    assert combo.currentText() == "Simagic Alpha (not connected)" and not eng.state.connected
    assert [combo.itemText(i) for i in range(combo.count())][0].startswith("Generic")
    api.positions[0] = wheel                                    # и пак: сам, същият
    wait()
    assert combo.currentText().startswith("Simagic Alpha  [#1]") and window.cfg.steering.device_name == "Simagic Alpha"
    n = combo.count()
    window.slow_tick()
    assert combo.count() == n


def test_drawn_wheel_slider_is_shared_with_the_overlay(window, tmp_path):
    # 31.12: „да избирам колко камери, колко картинка“: плъзгачът и overlay-ът ползват един ред в overlay.ini
    from pracing_mr import wheel_color
    shown = []
    window.model_view.set_amount = shown.append
    window.picture_slider.setValue(20)
    assert wheel_color.load_amount() == 0.2 and shown[-1] == 0.2 and window.picture_label.text() == "20 %, rim first"
    wheel_color.save_amount(1.0)                    # от overlay-а в играта
    window._picture_stamp = 0
    window.slow_tick()
    assert window.picture_slider.value() == 100 and shown[-1] == 1.0 and window.picture_label.text() == "all drawn"
    window.picture_slider.setValue(0)
    assert wheel_color.load_amount() == 0.0 and window.picture_label.text() == "cameras only"
