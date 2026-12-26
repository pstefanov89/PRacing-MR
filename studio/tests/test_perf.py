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
    assert p.on and p.head and p.cockpit == (-25.0, -10.5) and p.head_at == (8.0, -6.0)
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
    for name, value in (("cockpit_side", p.cockpit[0]), ("cockpit_up", p.cockpit[1]), ("head_side", p.head_at[0]),
                        ("head_up", p.head_at[1]), ("distance_m", p.distance_m), ("width_deg", p.width_deg),
                        ("opacity", p.opacity)):
        assert float(re.search(rf"\b{name} = (-?[\d.]+)f", h).group(1)) == value, name


@pytest.mark.parametrize("bad", ["", "[layer]\non = 1\n", "[perf]\nfixed_to = moon\n", "[perf]\nhead = 1\n",
                                 "[perf]\nwidth = nan\n", "[perf]\nover = 1h\n", "[perf]\ndistance = far\n"])
def test_broken_file(bad, tmp_path):
    with pytest.raises(ValueError):
        perf.parse_perf(bad)
    (tmp_path / "perf.ini").write_text(bad, encoding="ascii")
    assert perf.load(tmp_path / "perf.ini") is None


def test_newer_file_and_limits():
    p = perf.parse_perf("[perf]\nwidth = 500\nfuture = a b\nshow = fps from_the_future\n")
    assert p.width_deg == perf.WIDTH[1] and p.show == {"fps"}
    assert "show = none" in perf.format_perf(perf.Perf(show=frozenset()))
