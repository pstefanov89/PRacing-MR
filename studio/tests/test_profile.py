import json
import pytest
from wheelxr.profile import Profile, SceneObject, Pose, ProfileError


def make():
    return Profile(name="acc", objects=[
        SceneObject(id="wheel", model="gt_neo", rotates_with_wheel=True),
        SceneObject(id="shifter", model="shifter", visible=False),
    ])


def test_roundtrip(tmp_path):
    p = make()
    f = tmp_path / "p.json"
    p.save(f)
    q = Profile.load(f)
    assert q.to_dict() == p.to_dict()


def test_visible_mask_and_toggle():
    p = make()
    assert p.visible_mask() == 0b01
    assert p.toggle("shifter") is True
    assert p.visible_mask() == 0b11
    p.set_visible("wheel", False)
    assert p.visible_mask() == 0b10


def test_duplicate_ids_rejected():
    p = Profile(objects=[SceneObject("a", "m"), SceneObject("a", "m")])
    with pytest.raises(ProfileError):
        p.validate()


def test_bad_quaternion_rejected():
    p = Profile(objects=[SceneObject("a", "m", pose=Pose(rotation=(0, 0, 0, 2)))])
    with pytest.raises(ProfileError):
        p.validate()


def test_bad_opacity_rejected():
    with pytest.raises(ProfileError):
        Profile(objects=[SceneObject("a", "m", opacity=1.5)]).validate()


def test_malformed_dict_and_json(tmp_path):
    with pytest.raises(ProfileError):
        Profile.from_dict({"objects": [{"id": "x"}]})  # няма model
    f = tmp_path / "bad.json"
    f.write_text("{not json")
    with pytest.raises(ProfileError):
        Profile.load(f)


def test_unsupported_schema():
    d = make().to_dict()
    d["schema_version"] = 99
    with pytest.raises(ProfileError):
        Profile.from_dict(d)


def test_unknown_object_keyerror():
    with pytest.raises(KeyError):
        make().get("nope")
