"""Unit tests for the e2e sim configuration helper."""

import configparser
from pathlib import Path

import pytest
import yaml

from tests.e2e.sim_harness import (
    _INCH_VCP_LINEAR_SETTINGS,
    prepare_sim_dir,
)

INCH_FACTOR = 1.0 / 25.4


def _parse_ini(sim_dir):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string((sim_dir / "plasmac" / "plasmac_sim.ini").read_text())
    return parser


def test_prepare_sim_dir_metric(tmp_path):
    sim_dir = prepare_sim_dir(tmp_path / "mm", units="mm")
    parser = _parse_ini(sim_dir)

    assert parser["DISPLAY"]["DISPLAY"] == "dummy"
    assert parser["TRAJ"]["LINEAR_UNITS"] == "mm"
    assert parser["PLASMAC"]["MACHINE"] == "A120"
    assert parser["PLASMAC"]["PRESSURE"] == "bar"
    assert parser["PLASMAC"].getfloat("SLAT_TOP") == pytest.approx(-65.0)
    assert parser["RS274NGC"]["RS274NGC_STARTUP_CODE"] == "o<metric_startup> call"
    assert parser["AXIS_X"].getfloat("MIN_LIMIT") == pytest.approx(-2.001)
    assert parser["AXIS_X"].getfloat("MAX_LIMIT") == pytest.approx(1200.001)

    assert parser["EMCIO"]["TOOL_TABLE"] == "tool.tbl"
    assert "DB_PROGRAM" not in parser["EMCIO"]
    assert Path(parser["DISPLAY"]["PROGRAM_PREFIX"]) == sim_dir.parent / "nc_files"
    assert Path(parser["RS274NGC"]["PARAMETER_FILE"]) == sim_dir / "plasmac" / "sim.var"
    assert not (sim_dir / "plasmac" / "inch_startup.ngc").exists()

    custom = yaml.safe_load((sim_dir / "plasmac" / "custom_config.yml").read_text())
    assert "plasma_leadin_radius" not in (custom.get("settings") or {})


def test_prepare_sim_dir_inch(tmp_path):
    sim_dir = prepare_sim_dir(tmp_path / "inch", units="inch")
    parser = _parse_ini(sim_dir)

    assert parser["EMC"]["MACHINE"] == "Monokrom Plasma - Imperial XYZ"
    assert parser["TRAJ"]["LINEAR_UNITS"] == "inch"
    assert parser["PLASMAC"]["MACHINE"] == "HyperTherm 45"
    assert parser["PLASMAC"]["PRESSURE"] == "psi"
    assert parser["PLASMAC"].getfloat("SLAT_TOP") == pytest.approx(
        -65.0 * INCH_FACTOR, abs=1e-5)
    assert parser["RS274NGC"]["RS274NGC_STARTUP_CODE"] == "o<inch_startup> call"
    assert parser["TRAJ"].getfloat("MAX_LINEAR_VELOCITY") == pytest.approx(
        350.0 * INCH_FACTOR, abs=1e-5)

    for axis, low, high in (
        ("AXIS_X", -2.001, 1200.001),
        ("AXIS_Y", -2.001, 1200.001),
        ("AXIS_Z", -70.001, 0.001),
    ):
        assert parser[axis].getfloat("MIN_LIMIT") == pytest.approx(
            low * INCH_FACTOR, abs=1e-5)
        assert parser[axis].getfloat("MAX_LIMIT") == pytest.approx(
            high * INCH_FACTOR, abs=1e-5)

    startup = (sim_dir / "plasmac" / "inch_startup.ngc").read_text()
    assert "o<inch_startup> sub" in startup
    assert "G20" in startup
    assert "o<inch_startup> endsub" in startup

    custom = yaml.safe_load((sim_dir / "plasmac" / "custom_config.yml").read_text())
    settings = custom["settings"]
    assert settings["plasma_leadin_radius"]["default_value"] == pytest.approx(
        3.0 * INCH_FACTOR, abs=1e-6)
    assert settings["plasma_max_hole_size"]["default_value"] == pytest.approx(
        50.0 * INCH_FACTOR, abs=1e-6)
    assert settings["plasma_small_hole_threshold"]["default_value"] == pytest.approx(
        3.5 * INCH_FACTOR, abs=1e-6)
    for name, metric_value in _INCH_VCP_LINEAR_SETTINGS.items():
        entry = settings[name]
        assert entry["persistent"] is True
        assert entry["default_value"] == pytest.approx(
            metric_value * INCH_FACTOR, abs=1e-6)


def test_prepare_sim_dir_rejects_unknown_units(tmp_path):
    with pytest.raises(ValueError, match="unsupported e2e sim units"):
        prepare_sim_dir(tmp_path / "cm", units="cm")
