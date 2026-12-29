"""Contract, geometry and golden tests for all 14 quickshape generators."""

import math
import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from quickshape_test_utils import MockCheckWidget, make_mock_mainwindow

SHAPE_NAMES = (
    "circle",
    "rectangle",
    "donut",
    "convex_rectangle",
    "lifting_lug",
    "u_lug",
    "pipe_flange",
    "pipe_saddle",
    "exhaust_flange",
    "n_square",
    "l_gusset",
    "angle_gusset",
    "truss_support",
    "web_stiffener",
)

GOLDEN_DIR = Path(__file__).parent / "golden" / "quickshapes"

WORD_RE = re.compile(
    r"([XYZIJKR])([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
)


def _generate(index, metric, overrides=None):
    with patch("qtpyvcp.utilities.info.Info") as mock_info:
        mock_info.return_value.getIsMachineMetric.return_value = metric
        from monokrom.plasma.shape_generator import ShapeGeneratorService

        lines, error = ShapeGeneratorService(make_mock_mainwindow(overrides)).generate(index)
    assert error is None
    return lines


def _magic_line(lines):
    matches = [line for line in lines if line.strip().startswith("(o=")]
    assert len(matches) == 1, matches
    return matches[0]


def _magic_fields(lines):
    line = _magic_line(lines).strip()
    assert line.startswith("(o=") and line.endswith(")")
    content = line[1:-1]
    fields = {}
    for item in content.split(", "):
        key, value = item.split("=", 1)
        fields[key] = value
    return fields


def _geometry_moves(lines):
    """Yield (code, words, start_xy) for every generated G0-G3 move."""
    x = y = 0.0
    for line in lines:
        code = line.split("(")[0].split(";")[0].strip()
        match = re.match(r"G([0-3])(?:\s|$)", code)
        if not match:
            continue
        g_code = int(match.group(1))
        words = {
            letter: float(value)
            for letter, value in WORD_RE.findall(code)
        }
        yield g_code, words, (x, y)
        if "X" in words:
            x = words["X"]
        if "Y" in words:
            y = words["Y"]


@pytest.mark.parametrize("metric", [True, False], ids=["mm", "inch"])
@pytest.mark.parametrize("index", range(len(SHAPE_NAMES)),
                         ids=SHAPE_NAMES)
def test_shape_contract(index, metric):
    lines = _generate(index, metric)
    text = "".join(lines)

    assert text.strip()
    for line in lines:
        assert line.endswith("\n"), (index, metric, repr(line))

    assert text.count(";begin pre-amble") == 1
    assert text.count(";end post-amble") == 1

    if metric:
        assert re.search(r"\bG21\b", text)
        assert not re.search(r"\bG20\b", text)
        assert " G64 P0.025 Q0.025 (tracking tolerances: 0.025mm)\n" in text
    else:
        assert re.search(r"\bG20\b", text)
        assert not re.search(r"\bG21\b", text)
        assert " G64 P0.000984 Q0.000984 (tracking tolerances: 0.000984in)\n" in text

    fields = _magic_fields(lines)
    assert list(fields) == [
        "o", "kw", "ph", "pd", "ch", "fr", "mt", "th",
        "ca", "cv", "pe", "jh", "jd", "na", "mc",
    ]
    assert fields["o"] == "0"
    assert fields["kw"] == "2"
    assert fields["ph"] == "5"
    assert fields["pd"] == "10"
    assert fields["ch"] == "20"
    assert fields["fr"] == "100"
    assert fields["mt"] == "3"
    assert fields["th"] == "0"
    assert fields["ca"] == "80"
    assert fields["cv"] == "40"
    assert fields["pe"] == "0"
    assert fields["jh"] == "0"
    assert fields["jd"] == "0"
    assert fields["na"] == "Test Process"
    assert fields["mc"] == "ms"
    assert "cm" not in fields and "gp" not in fields

    assert text.count("M3 $0 S1") >= 1
    assert text.count("M3 $0 S1") == text.count("M5 $0")
    assert " M5 $-1 (backup stop)\n" in text
    assert " M159 P601 Q0 (Reset pierce mode to normal)\n" in text
    assert lines[-1].strip().startswith("M30")


@pytest.mark.parametrize("metric", [True, False], ids=["mm", "inch"])
@pytest.mark.parametrize("index", range(len(SHAPE_NAMES)),
                         ids=SHAPE_NAMES)
def test_shape_arc_geometry(index, metric):
    lines = _generate(index, metric)
    for g_code, words, (start_x, start_y) in _geometry_moves(lines):
        if g_code not in (2, 3):
            continue
        i = words.get("I", 0.0)
        j = words.get("J", 0.0)
        end_x = words.get("X", start_x)
        end_y = words.get("Y", start_y)
        center_x = start_x + i
        center_y = start_y + j
        r_start = math.hypot(start_x - center_x, start_y - center_y)
        r_end = math.hypot(end_x - center_x, end_y - center_y)
        assert r_start > 0, (index, metric, g_code, words)
        assert abs(r_start - r_end) <= 0.01, (
            index, metric, g_code, r_start, r_end, words)
        if "X" not in words and "Y" not in words:
            assert "I" in words or "J" in words
            assert end_x == start_x and end_y == start_y


def test_thc_flag_reflects_widget():
    lines = _generate(
        0, True, {"thc_enabled": MockCheckWidget(True)})
    assert _magic_fields(lines)["th"] == "1"


@pytest.mark.parametrize("metric", [True, False], ids=["mm", "inch"])
@pytest.mark.parametrize("index", range(len(SHAPE_NAMES)),
                         ids=SHAPE_NAMES)
def test_shape_golden(index, metric):
    lines = _generate(index, metric)
    text = "".join(lines)
    suffix = "mm" if metric else "inch"
    path = GOLDEN_DIR / f"{index}_{SHAPE_NAMES[index]}_{suffix}.ngc"

    if os.environ.get("UPDATE_GOLDEN"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    assert path.exists(), f"missing golden file {path}; run UPDATE_GOLDEN=1"
    assert path.read_text() == text
