"""Профилите за полето: вградени (препоръчан за Quest 3), свои (запис, изтриване), разпознаване на текущия."""
from pracing_mr.fov_profiles import BUILTIN, RECOMMENDED, Profiles
import json

from pracing_mr.fov_profiles import FovSettings


def test_recommended_quest3_keeps_horizontal():
    s = BUILTIN[RECOMMENDED]
    # удобството на очите: хоризонтално не се реже (вътрешната страна е за стереото), само отгоре/отдолу
    assert s.crop_out == s.crop_in == 50 and s.crop_top < 50 and s.crop_bottom < 50


def test_custom_save_delete_match(tmp_path):
    p = Profiles(tmp_path / "fov_profiles.json")
    assert p.names()[0] == RECOMMENDED
    mine = FovSettings(crop_out=40, crop_in=50, crop_top=45, crop_bottom=40, color=(10, 20, 30))
    p.save("Моят", mine)
    q = Profiles(tmp_path / "fov_profiles.json")             # от файла
    assert "Моят" in q.names() and q.get("Моят").crop_out == 40 and q.get("Моят").color == (10, 20, 30)
    assert q.match(FovSettings(crop_out=40, crop_in=50, crop_top=45, crop_bottom=40,
                               color=(10, 20, 30))) == "Моят"
    assert q.match(BUILTIN[RECOMMENDED]) == RECOMMENDED
    assert q.match(FovSettings(crop_out=37)) is None
    # стар профил (до 27.11: crop_h = хоризонтално общо): навън = навътре = половината
    old = FovSettings(crop_h=90)
    assert (old.crop_out, old.crop_in, old.crop_h) == (45, 45, 0)
    assert FovSettings(crop_h=75).crop_out == 37.5   # 28.11: с един знак, без закръгляне
    g = q.get(RECOMMENDED)
    g.crop_top = 10
    assert q.get(RECOMMENDED).crop_top == 40                 # копие: вграденият не се променя
    q.delete("Моят")
    assert "Моят" not in Profiles(tmp_path / "fov_profiles.json").names()
    for bad in (RECOMMENDED, ""):
        try:
            q.save(bad, mine)
            assert False
        except ValueError:
            pass


def test_old_profiles_with_helmet_are_read(tmp_path):
    """10.12: каската е махната; стар профил с нея се чете само с полето (не пада, не губи другите)."""
    f = tmp_path / "fov_profiles.json"
    f.write_text(json.dumps({"Каска моя": {"mode": "builtin", "width_deg": 40, "crop_top": 44, "surface": "carbon"},
                             "Моят": {"crop_out": 41}}), encoding="utf-8")
    p = Profiles(f)
    assert p.get("Каска моя").crop_top == 44 and p.get("Моят").crop_out == 41
    assert "Каска (Quest 3)" not in p.names()
