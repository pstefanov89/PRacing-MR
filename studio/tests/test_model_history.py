"""Предложение / Приложи / Назад за модела на волана (model_history)."""
from pracing_mr.model_history import ModelFiles


def files(tmp_path, obj="A", pose="pa"):
    f = ModelFiles(tmp_path / "wheel.obj", tmp_path / "wheel_pose.txt")
    if obj is not None:
        f.obj.write_text(obj)
    if pose is not None:
        f.pose.write_text(pose)
    return f


def test_names_live_next_to_the_real_files(tmp_path):
    f = files(tmp_path)
    assert (f.new_obj.name, f.new_pose.name) == ("wheel_new.obj", "wheel_new_pose.txt")
    assert (f.prev_obj.name, f.prev_pose.name) == ("wheel_prev.obj", "wheel_prev_pose.txt")


def test_scan_proposal_apply_then_back_and_forth(tmp_path):
    f = files(tmp_path)
    f.new_obj.write_text("B")
    f.new_pose.write_text("pb")
    assert f.preview_obj() == f.new_obj and f.preview_pose() == f.new_pose
    assert f.obj.read_text() == "A"  # играта още вижда стария
    assert f.apply()
    assert (f.obj.read_text(), f.pose.read_text()) == ("B", "pb") and not f.has_new()
    assert f.back() == "restored"
    assert (f.obj.read_text(), f.pose.read_text()) == ("A", "pa")
    assert f.back() == "restored"  # второ натискане: обратно
    assert (f.obj.read_text(), f.pose.read_text()) == ("B", "pb")


def test_generate_proposal_keeps_pose_and_back_discards(tmp_path):
    f = files(tmp_path)
    f.new_obj.write_text("B")  # „Генерирай“: само мешът
    assert f.preview_pose() == f.pose
    assert f.back() == "discarded"
    assert not f.has_new() and f.obj.read_text() == "A"
    f.new_obj.write_text("C")
    f.apply()
    assert (f.obj.read_text(), f.pose.read_text()) == ("C", "pa")
    f.pose.write_text("pa-moved")  # местене в раздел Позиция след това
    assert f.back() == "restored"
    assert (f.obj.read_text(), f.pose.read_text()) == ("A", "pa")


def test_nothing_to_do_and_first_model(tmp_path):
    f = files(tmp_path, obj=None, pose=None)
    assert not f.apply() and f.back() == ""
    f.new_obj.write_text("B")
    f.new_pose.write_text("pb")
    assert f.apply()
    assert f.obj.read_text() == "B" and not f.prev_obj.exists()
    assert f.back() == ""  # няма предишен
