"""Входът за компилирането (Nuitka): PRacingStudio.exe. Същото като pracing-studio / python -m pracing_mr.gui.

PRACING_TRACE=<файл>: записва всяка стъпка на зареждането (диагностика, ако exe-то пада при старт без грешка)
и после внася малък модел във всеки формат (дали компилираното trimesh ги чете)."""
import os
import sys


def _trace_imports(path):
    import importlib
    for name in ("numpy", "scipy.spatial", "scipy.ndimage", "skimage.measure", "trimesh",
                 "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "pracing_mr.gui"):
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"import {name}\n")
        importlib.import_module(name)
    with open(path, "a", encoding="utf-8") as f:
        f.write("imports ok\n")
    import tempfile
    import trimesh
    from pracing_mr import model_import
    ring = trimesh.creation.annulus(r_min=150, r_max=165, height=30)
    with tempfile.TemporaryDirectory() as tmp:
        for ext in model_import.EXTENSIONS:
            src = os.path.join(tmp, "m" + ext)
            try:
                ring.export(src)
                res = model_import.Importer().run(src, model_import.ImportOptions(), os.path.join(tmp, "out.obj"))
                msg = f"{ext}: ok, {len(res.mesh.faces)} triangles"
            except Exception as e:  # диагностика: записва и продължава
                msg = f"{ext}: {type(e).__name__}: {e}"
            with open(path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--controllers"]:     # помощният процес за волана и бутоните, без прозорец (joy_process)
        from pracing_mr import joy_process
        raise SystemExit(joy_process.main(sys.argv[2:]))
    if os.environ.get("PRACING_TRACE"):
        _trace_imports(os.environ["PRACING_TRACE"])
    from pracing_mr.gui import main
    raise SystemExit(main())
