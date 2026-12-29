"""Unit tests for ShapeGeneratorService."""

import pytest
from unittest.mock import patch

from quickshape_test_utils import (
    MockCheckWidget,
    MockComboWidget,
    MockFilterService,
    MockLabel,
    MockValueWidget,
    make_mock_mainwindow as _make_mock_mainwindow,
)


class TestShapeGeneratorServiceDispatch:
    """Tests for ShapeGeneratorService.generate() dispatch."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_0(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(0)
        assert error is None
        assert len(lines) > 0

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_1(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(1)
        assert error is None
        assert len(lines) > 0

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_2(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(2)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_3(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(3)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_4(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(4)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_5(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(5)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_6(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(6)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_7(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(7)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_8(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(8)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_9(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(9)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_10(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(10)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_11(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(11)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_12(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(12)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_shape_index_13(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(13)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_invalid_shape_index(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(99)
        assert error is not None
        assert "Unknown shape index" in error
        assert lines == []

    @patch("qtpyvcp.utilities.info.Info")
    def test_negative_shape_index(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(-1)
        assert error is not None


class TestShapeGeneratorServiceLiftingLug:
    """Tests for lifting_lug via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_rb_too_small_returns_error(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id4_dbl_rb": MockValueWidget(10)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(4)
        assert error is not None
        assert "rb is too small" in error

    @patch("qtpyvcp.utilities.info.Info")
    def test_valid_rb_returns_no_error(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(4)
        assert error is None


class TestShapeGeneratorServiceCommon:
    """Tests for shared behavior across all shapes."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_all_shapes_return_tuple(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        for i in range(14):
            result = service.generate(i)
            assert isinstance(result, tuple), f"Shape {i} did not return a tuple"
            assert len(result) == 2, f"Shape {i} tuple has wrong length"

    @patch("qtpyvcp.utilities.info.Info")
    def test_success_shapes_have_lines(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        for i in range(14):
            lines, error = service.generate(i)
            if error is None:
                assert len(lines) > 0, f"Shape {i} returned empty lines list"

    def test_service_stores_main_window(self):
        mw = _make_mock_mainwindow()
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        service = ShapeGeneratorService(mw)
        assert service.main_window is mw


class TestShapeGeneratorServiceCircle:
    """Tests for circle via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_circle_uses_diameter(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id0_dbl_diam": MockValueWidget(200)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(0)
        assert error is None
        assert len(lines) > 0

    @patch("qtpyvcp.utilities.info.Info")
    def test_circle_with_small_diameter(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id0_dbl_diam": MockValueWidget(10)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(0)
        assert error is None


class TestShapeGeneratorServiceRectangle:
    """Tests for rectangle via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_rectangle_dimensions(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id1_dbl_width": MockValueWidget(150), "id1_dbl_height": MockValueWidget(75)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(1)
        assert error is None


class TestShapeGeneratorMagicMaterialContract:
    """Tests for the magic-material values emitted by ShapeGeneratorService."""

    @staticmethod
    def _fields(lines):
        import re
        line = next(line for line in lines if "(o=" in line)
        match = re.search(r"\(([^()]*)\)", line)
        return {
            key: value
            for key, value in (
                item.strip().split("=", 1) for item in match.group(1).split(",")
            )
        }

    @patch("qtpyvcp.utilities.info.Info")
    def test_uses_process_name_thickness_and_material_code(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        lines, error = ShapeGeneratorService(_make_mock_mainwindow()).generate(0)
        assert error is None
        fields = self._fields(lines)
        assert fields["na"] == "Test Process"
        assert fields["mc"] == "ms"
        assert fields["mt"] == "3"
        assert fields["th"] == "0"
        assert "cm" not in fields
        assert "gp" not in fields

    @patch("qtpyvcp.utilities.info.Info")
    def test_thc_enabled_sets_thc_flag(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow({"thc_enabled": MockCheckWidget(True)})
        lines, error = ShapeGeneratorService(mw).generate(0)
        assert error is None
        assert self._fields(lines)["th"] == "1"

    @patch("qtpyvcp.utilities.info.Info")
    def test_missing_material_code_omits_mc(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow(
            {"process_filter_service": MockFilterService(None)})
        lines, error = ShapeGeneratorService(mw).generate(0)
        assert error is None
        assert "mc" not in self._fields(lines)

    @patch("qtpyvcp.utilities.info.Info")
    def test_none_process_name_omits_na(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow({"param_name": MockLabel("NONE")})
        lines, error = ShapeGeneratorService(mw).generate(0)
        assert error is None
        assert "na" not in self._fields(lines)


class TestShapeGeneratorUnitAwareness:
    """Lead-in and tracking tolerance must follow the machine units."""

    @staticmethod
    def _first_point(lines, code):
        import re
        pattern = re.compile(code + r" X(" + r"[-+]?(?:\d+\.?\d*|\.\d+)" +
                             r") Y(" + r"[-+]?(?:\d+\.?\d*|\.\d+)" + r")")
        for line in lines:
            match = pattern.search(line)
            if match:
                return float(match.group(1)), float(match.group(2))
        raise AssertionError("no %s XY line in %r" % (code, lines))

    @staticmethod
    def _radius(point):
        return (point[0] ** 2 + point[1] ** 2) ** 0.5

    @pytest.mark.parametrize("metric,expected_g64,forbidden", [
        (True, "G64 P0.025 Q0.025", "G64 P0.000984"),
        (False, "G64 P0.000984 Q0.000984", "G64 P0.025"),
    ])
    @patch("qtpyvcp.utilities.info.Info")
    def test_circle_leadin_and_units(self, mock_info, metric, expected_g64, forbidden):
        mock_info.return_value.getIsMachineMetric.return_value = metric
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        lines, error = ShapeGeneratorService(_make_mock_mainwindow()).generate(0)
        assert error is None
        text = "".join(lines)
        assert expected_g64 in text
        assert forbidden not in text
        if metric:
            assert "G21" in text and "G20" not in text
            expected_leadin = 4.0
        else:
            assert "G20" in text and "G21" not in text
            expected_leadin = 4.0 / 25.4
        start = self._first_point(lines, "G0")
        # Circle diameter is 100 (mock default); lead-in starts on the -135
        # degree ray at radius diameter/2 + leadin.
        assert self._radius(start) - 50.0 == pytest.approx(expected_leadin, abs=1e-4)

    @patch("qtpyvcp.utilities.info.Info")
    def test_all_shapes_receive_unit_aware_leadin(self, mock_info, monkeypatch):
        metric = False
        mock_info.return_value.getIsMachineMetric.return_value = metric
        from monokrom.plasma import quickshapes as qs
        from monokrom.plasma.shape_generator import ShapeGeneratorService

        names = (
            "circle", "rectangle", "donut", "convex_rectangle", "lifting_lug",
            "u_lug", "pipe_flange", "pipe_saddle", "exhaust_flange",
            "n_square", "L_gusset", "angle_gusset", "truss_support",
            "web_stiffener",
        )
        recorded = []

        def recorder(name):
            def call(*args, **kwargs):
                recorded.append((name, kwargs.get("leadin")))
                return kwargs.get("lines", []), None
            return call

        for name in names:
            monkeypatch.setattr(qs, name, recorder(name))

        service = ShapeGeneratorService(_make_mock_mainwindow())
        for index in range(14):
            recorded.clear()
            lines, error = service.generate(index)
            assert error is None
            assert len(recorded) == 1
            assert recorded[0][1] == pytest.approx(4.0 / 25.4)


class TestShapeGeneratorLineTermination:
    @patch("qtpyvcp.utilities.info.Info")
    def test_all_generated_lines_end_with_newline(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        service = ShapeGeneratorService(_make_mock_mainwindow())
        for index in range(14):
            lines, error = service.generate(index)
            assert error is None
            for line in lines:
                assert line.endswith("\n"), (index, repr(line))
                if line.count("\n") > 1:
                    # The magic-material header is deliberately two lines in
                    # one string: ";\n;begin material setup\n".
                    assert line == ";\n;begin material setup\n", (index, repr(line))


class TestShapeGeneratorServiceDonut:
    """Tests for donut via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_donut_outer_larger_than_inner(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(2)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_donut_with_smart_hole(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"chkb_hole_detect_enable": MockCheckWidget(True)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(2)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_donut_has_single_preamble_metric(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        lines, error = ShapeGeneratorService(_make_mock_mainwindow()).generate(2)
        assert error is None
        text = "".join(lines)
        assert text.count(";begin pre-amble") == 1
        assert "G21" in text
        assert "G20" not in text

    @patch("qtpyvcp.utilities.info.Info")
    def test_donut_has_single_preamble_inch(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = False
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        lines, error = ShapeGeneratorService(_make_mock_mainwindow()).generate(2)
        assert error is None
        text = "".join(lines)
        assert text.count(";begin pre-amble") == 1
        assert "G20" in text
        assert "G21" not in text


class TestShapeGeneratorServicePipeFlange:
    """Tests for pipe_flange via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_pipe_flange_round_holes(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        mw = _make_mock_mainwindow()
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(6)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_pipe_flange_square_holes(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id6_combo_hole": MockComboWidget("Square")}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(6)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_pipe_flange_different_hole_count(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id6_int_holes": MockValueWidget(8)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(6)
        assert error is None


class TestShapeGeneratorServiceN_Square:
    """Tests for n_square via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_n_square_round_center_hole(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id9_combo_ch": MockComboWidget("Round")}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(9)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_n_square_rect_center_hole(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id9_combo_ch": MockComboWidget("Rectangle")}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(9)
        assert error is None

    @patch("qtpyvcp.utilities.info.Info")
    def test_n_square_with_fillet(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id9_dbl_fr": MockValueWidget(5)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(9)
        assert error is None


class TestShapeGeneratorServiceAngleGusset:
    """Tests for angle_gusset via ShapeGeneratorService."""

    @patch("qtpyvcp.utilities.info.Info")
    def test_angle_gusset_pair(self, mock_info):
        mock_info.return_value.getIsMachineMetric.return_value = True
        from monokrom.plasma.shape_generator import ShapeGeneratorService
        overrides = {"id11_chk_pair": MockCheckWidget(True), "id11_dbl_xoffset": MockValueWidget(50)}
        mw = _make_mock_mainwindow(overrides)
        service = ShapeGeneratorService(mw)
        lines, error = service.generate(11)
        assert error is None
