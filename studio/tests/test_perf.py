"""Панелът с производителността (24.12): perf.ini (golden, общ с test_layer.cpp) и огледалото на списъка от perf.h."""
import re
from pathlib import Path

import pytest

from pracing_mr import perf

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests_golden" / "perf.ini"


def test_golden_roundtrip():
    text = GOLDEN.read_bytes().decode("ascii")
    p = perf.parse_perf(text)
    assert p.on and p.head and p.cockpit == perf.Place(-0.45, -0.2, 0.9, 5.0, -12.5, 20.0) and p.front == perf.Place(0.12, -0.08, 0.8, 0.0, 7.0, -3.0)
    assert p.over == "5min" and [k for k, _t in perf.OVER] == ["30s", "5min", "session"]
    assert p.show == {"fps", "cpu_core", "gpu_temp", "vram", "graph"} and perf.view_name(p.show) == "Custom"
    assert perf.format_perf(p) == text


def test_same_items_views_and_defaults_as_the_layer():
    h = (ROOT / "layer" / "include" / "pracing" / "perf.h").read_text(encoding="utf-8")
    table = h[h.index("PerfItems() {"):h.index("return t;")]
    assert re.findall(r'\{"(\w+)", "([^"]+)"\}', table) == [(n, label) for n, label, _group in perf.ITEMS]

    def mask(name):
        body = re.search(rf"constexpr uint32_t {name} = (.*?);", h, re.S).group(1)
        enum = [e.strip() for e in h[h.index("enum PerfItem {") + 15:h.index("kPerfItemCount\n")].split(",") if e.strip()]
        items = {perf.NAMES[enum.index(e)] for e in re.findall(r"PerfBit\((\w+)\)", body)}
        return items | (mask("kPerfSmall") if "kPerfSmall" in body else set())
    assert mask("kPerfSmall") == perf.SMALL and mask("kPerfMedium") == perf.MEDIUM

    p = perf.Perf()
    body = re.search(r"PerfPlace cockpit\{(.*?)\}, front\{(.*?)\};", h)
    for text, place in zip(body.groups(), (p.cockpit, p.front)):
        assert [float(x.strip(" f")) for x in text.split(",")] == [place.x, place.y, place.z]
    for name, value in (("size_m", p.size_m), ("opacity", p.opacity)):
        assert float(re.search(rf"\b{name} = (-?[\d.]+)f", h).group(1)) == value, name


@pytest.mark.parametrize("bad", ["", "[layer]\non = 1\n", "[perf]\nfixed_to = moon\n", "[perf]\nhead = 1\n",
                                 "[perf]\nsize = nan\n", "[perf]\nover = 1h\n", "[perf]\ncockpit = 1 2 far\n"])
def test_broken_file(bad, tmp_path):
    with pytest.raises(ValueError):
        perf.parse_perf(bad)
    (tmp_path / "perf.ini").write_text(bad, encoding="ascii")
    assert perf.load(tmp_path / "perf.ini") is None


def test_newer_file_and_limits():
    p = perf.parse_perf("[perf]\nsize = 500\ncockpit = 30.0 -15.0\nfuture = a b\nshow = fps from_the_future\n")
    assert p.size_m == perf.SIZE[1] and p.cockpit == perf.Perf().cockpit and p.show == {"fps"}
    assert "show = none" in perf.format_perf(perf.Perf(show=frozenset()))
