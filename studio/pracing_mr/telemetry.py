"""19.12: анонимни данни за употребата - само ако човекът е казал „да“ (Studio пита при първото пускане; About).

Какво: случаен номер на инсталацията (не е свързан с човека), версията, компютърът (sysinfo.summary), игрите от
лога на слоя и основните настройки. Без име, пътища, IP (сайтът не го пази), без контакт. Веднъж на ден, при
пускане на Studio, във фонова нишка; грешка - тихо (следващия път пак).
"""
from __future__ import annotations

import datetime as dt
import threading
import uuid

from . import fov, hands, layer_quality, report, settings, sysinfo


def new_install_id() -> str:
    return str(uuid.uuid4())


def payload(cfg, version: str, data_dir=None) -> dict:
    d = data_dir or settings.data_dir()
    logs = [d / n for n in report.LOG_FILES]
    s: dict = {"beta": cfg.beta, "wheel_model": bool(cfg.model.path), "buttons_bound": len(cfg.buttons),
               "wheel_visible": cfg.wheel_visible, "hands_visible": cfg.hands_visible}
    q = layer_quality.load(d / "layer.ini")
    if q:
        s.update(msaa=q.msaa, edge=q.edge, hide_game_hands=q.hide_hands)
    c = fov.load(d / "fov.ini")
    if c:
        s.update(fov_crop=c.active, fov_outer=round(c.outer, 2), fov_inner=round(c.inner, 2), fov_up=round(c.up, 2),
                 fov_down=round(c.down, 2), fov_window=c.window_active)
    h = hands.load(d / "hands.ini")
    if h:
        s.update(hands_mode=h.mode)
    return {"install_id": cfg.install_id, "version": version, "system": sysinfo.summary(version, logs),
            "games": sorted(sysinfo.from_layer_logs(logs)["games"]), "settings": s}


def due(cfg, today: dt.date) -> bool:
    # без ключ (пуснато от кода) сайтът така или иначе отказва: не се праща
    return (cfg.telemetry is True and bool(cfg.install_id) and cfg.telemetry_sent != today.isoformat()
            and report.can_send())


def send_if_due(cfg, version: str, save, post=report.post_json, today: dt.date | None = None,
                data_dir=None) -> threading.Thread | None:
    """Пуска пращането във фонова нишка, ако е разрешено и днес не е пращано. save() записва датата."""
    today = today or dt.date.today()
    if not due(cfg, today):
        return None
    body = payload(cfg, version, data_dir)

    def run():
        try:
            if post(f"{report.API}/telemetry", body).get("ok"):
                cfg.telemetry_sent = today.isoformat()
                save()
        except Exception:  # noqa: BLE001 - без интернет и т.н.: следващия път
            pass
    t = threading.Thread(target=run, name="pracing-telemetry", daemon=True)
    t.start()
    return t
