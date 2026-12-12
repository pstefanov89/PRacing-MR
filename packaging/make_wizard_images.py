"""Картинките на инсталатора (Inno Setup, WizardStyle=modern) от логото на Studio, в цветовете на Pit Wall.

    python packaging/make_wizard_images.py      (пише packaging/wizard/*.bmp; в git, билдът не ги прави)

WizardImageFile: лентата отляво на първата и последната страница (164x314 при 100%, 2x за 200%).
WizardSmallImageFile: квадратчето горе вдясно на другите страници (55x55, 2x). Inno избира по мащаба на екрана.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "studio" / "pracing_mr" / "assets"
OUT = Path(__file__).resolve().parent / "wizard"
BG = (0x0F, 0x11, 0x14)       # theme.BG
PANEL = (0x16, 0x19, 0x1E)    # theme.PANEL
ACCENT = (0xFF, 0x7A, 0x2E)   # theme.ACCENT


def side_image(scale: int) -> Image.Image:
    w, h = 164 * scale, 314 * scale
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w - 1, h - 1], fill=PANEL)
    d.rectangle([w - 3 * scale, 0, w - 1, h - 1], fill=ACCENT)   # оранжевата линия като в менюто на Studio
    logo = Image.open(ASSETS / "logo.png").convert("RGBA")
    size = 120 * scale
    logo = logo.resize((size, size), Image.LANCZOS)
    img.paste(logo, ((w - 3 * scale - size) // 2, (h - size) // 3), logo)
    return img


def small_image(scale: int) -> Image.Image:
    s = 55 * scale
    img = Image.new("RGB", (s, s), (255, 255, 255))   # фонът на горната лента на modern е бял
    logo = Image.open(ASSETS / "emblem.png").convert("RGBA").resize((s, s), Image.LANCZOS)
    img.paste(logo, (0, 0), logo)
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for scale, suffix in ((1, "100"), (2, "200")):
        side_image(scale).save(OUT / f"side_{suffix}.bmp")
        small_image(scale).save(OUT / f"small_{suffix}.bmp")
    print("wrote", sorted(p.name for p in OUT.glob("*.bmp")))


if __name__ == "__main__":
    main()
