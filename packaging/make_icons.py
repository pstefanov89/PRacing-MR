"""Иконите на Studio от логото (packaging/art/logo_source.png, 1024x1024, кръг на тъмен фон).

Пуска се на ръка при ново лого (нужен е Pillow): python packaging/make_icons.py
Пише studio/pracing_mr/assets/: logo.png (кръгът, прозрачни ъгли), emblem.png (само воланът: прозорецът и менюто)
и pracing.ico (exe и инсталаторът). Размерите до 64 са емблемата: целият надпис там не се чете.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packaging" / "art" / "logo_source.png"
OUT = ROOT / "studio" / "pracing_mr" / "assets"
EMBLEM = (288, 268, 736, 620)      # воланът с колата и зъбното колело (в пиксели на 1024)


def circle(img: Image.Image) -> Image.Image:
    """Само кръгът: ъглите (и знакът на генератора долу вдясно) стават прозрачни."""
    img = img.convert("RGBA")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse((6, 6, img.width - 7, img.height - 7), fill=255)
    img.putalpha(mask)
    return img


def square(img: Image.Image) -> Image.Image:
    s = max(img.size)
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(img, ((s - img.width) // 2, (s - img.height) // 2))
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    src = Image.open(SRC)
    full = circle(src)
    full.resize((256, 256), Image.LANCZOS).save(OUT / "logo.png")
    emblem = square(src.convert("RGBA").crop(EMBLEM))
    emblem_c = circle(emblem.resize((256, 256), Image.LANCZOS))
    emblem_c.save(OUT / "emblem.png")
    sizes = {s: (emblem_c if s <= 64 else full).resize((s, s), Image.LANCZOS) for s in (16, 24, 32, 48, 64, 128, 256)}
    sizes[256].save(OUT / "pracing.ico", format="ICO", sizes=[(s, s) for s in sizes],
                    append_images=[sizes[s] for s in sizes if s != 256])
    print("ok:", OUT)


if __name__ == "__main__":
    main()
