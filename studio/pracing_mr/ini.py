"""Файловете с настройки (17.12: .ini вместо .txt): една секция [име] и редове `ключ = стойност`; празни редове и
редове с ; или # отпред се пропускат. Огледало на layer/include/pracing/ini.h (същият текст, байт по байт).

Форматите пишат редове „ключ стойност“ и ги обвиват с ini_text; парсерите получават редовете от ini_lines.
"""
from __future__ import annotations


def ini_text(section: str, lines: str) -> str:
    """„ключ стойност“ на ред -> текст на .ini: [section] и `ключ = стойност`."""
    out = [f"[{section}]"]
    for line in lines.splitlines():
        line = line.strip()
        if not line:
            continue
        key, _, value = line.partition(" ")
        out.append(f"{key} = {value.strip()}" if value.strip() else f"{key} =")
    return "\n".join(out) + "\n"


def ini_lines(text: str, section: str) -> str:
    """Текст на .ini -> редове „ключ стойност“ от секцията. ValueError: няма я или ред без `=`.
    Други секции и ключове без стойност се пропускат."""
    out: list[str] = []
    found = inside = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line[0] == "[":
            if line[-1] != "]":
                raise ValueError(f"broken section line: {line!r}")
            inside = line[1:-1].strip() == section
            found = found or inside
            continue
        key, eq, value = line.partition("=")
        if not eq:
            raise ValueError(f"line without '=': {line!r}")
        if not inside:
            continue
        key, value = key.strip(), value.strip()
        if not key:
            raise ValueError(f"line without a key: {line!r}")
        if value:
            out.append(f"{key} {value}")
    if not found:
        raise ValueError(f"no [{section}] section")
    return "".join(line + "\n" for line in out)
