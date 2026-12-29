"""Shared mocks and deterministic widgets for quickshape unit tests."""

from unittest.mock import MagicMock


class MockValueWidget:
    """Mock a Qt widget that has a .value() method returning an int/float."""

    def __init__(self, val):
        self._val = val

    def value(self):
        return self._val


class MockCheckWidget:
    """Mock a Qt checkbox widget with .isChecked()."""

    def __init__(self, checked=False):
        self.checked = checked

    def isChecked(self):
        return self.checked


class MockComboWidget:
    """Mock a Qt combo box with .currentText()."""

    def __init__(self, text="Round"):
        self._text = text

    def currentText(self):
        return self._text


class MockLabel:
    """Mock a Qt label with .text()."""

    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text


class MockFilterService:
    """Mock process filter service exposing a selected material code."""

    def __init__(self, code="ms"):
        self.code = code

    def get_current_cut(self):
        if self.code is None:
            return []
        material = type("Material", (), {"code": self.code})()
        cut = type("Cut", (), {"material": material})()
        return [cut]


def make_mock_mainwindow(overrides=None):
    """Build a mock MainWindow-like object with all required widgets."""
    mw = MagicMock()
    defaults = {
        "param_name": MockLabel("Test Process"),
        "thc_enabled": MockCheckWidget(False),
        "_material_thickness": 3.0,
        "process_filter_service": MockFilterService("ms"),
        "param_kerfwidth": MockValueWidget(2),
        "quickshape_internal_kerf": MockValueWidget(0),
        "chkb_hole_detect_enable": MockCheckWidget(False),
        "param_pierceheight": MockValueWidget(5),
        "param_piercedelay": MockValueWidget(10),
        "param_cutheight": MockValueWidget(20),
        "param_cutfeedrate": MockValueWidget(100),
        "param_cutamps": MockValueWidget(80),
        "param_cutvolts": MockValueWidget(40),
        "param_pauseatend": MockValueWidget(0),
        # Shape 0 - circle
        "id0_dbl_diam": MockValueWidget(100),
        # Shape 1 - rectangle
        "id1_dbl_width": MockValueWidget(100),
        "id1_dbl_height": MockValueWidget(50),
        # Shape 2 - donut
        "id2_dbl_inner_diam": MockValueWidget(60),
        "id2_dbl_outer_diam": MockValueWidget(100),
        # Shape 3 - convex_rectangle
        "id3_dbl_width": MockValueWidget(100),
        "id3_dbl_height": MockValueWidget(50),
        # Shape 4 - lifting_lug
        "id4_dbl_w1": MockValueWidget(80),
        "id4_dbl_d1": MockValueWidget(20),
        "id4_dbl_h1": MockValueWidget(60),
        "id4_dbl_h2": MockValueWidget(10),
        "id4_dbl_d2": MockValueWidget(12),
        "id4_dbl_rb": MockValueWidget(50),
        "id4_chk_pair": MockCheckWidget(False),
        "id4_dbl_separation": MockValueWidget(20),
        # Shape 5 - u_lug
        "id5_dbl_w1": MockValueWidget(40),
        "id5_dbl_w2": MockValueWidget(20),
        "id5_dbl_h": MockValueWidget(60),
        # Shape 6 - pipe_flange
        "id6_dbl_od": MockValueWidget(200),
        "id6_dbl_pcd": MockValueWidget(150),
        "id6_int_holes": MockValueWidget(6),
        "id6_dbl_hd": MockValueWidget(10),
        "id6_combo_hole": MockComboWidget("Round"),
        "id6_dbl_id": MockValueWidget(50),
        # Shape 7 - pipe_saddle
        "id7_dbl_w": MockValueWidget(100),
        "id7_dbl_h": MockValueWidget(80),
        "id7_dbl_pd": MockValueWidget(50),
        "id7_dbl_o": MockValueWidget(20),
        # Shape 8 - exhaust_flange
        "id8_dbl_id": MockValueWidget(100),
        "id8_dbl_wt": MockValueWidget(20),
        "id8_dbl_pcd": MockValueWidget(80),
        "id8_dbl_bd": MockValueWidget(10),
        "id8_dbl_sw": MockValueWidget(15),
        "id8_int_nb": MockValueWidget(3),
        # Shape 9 - n_square
        "id9_dbl_w": MockValueWidget(100),
        "id9_dbl_h": MockValueWidget(80),
        "id9_int_hhn": MockValueWidget(2),
        "id9_dbl_hs": MockValueWidget(30),
        "id9_int_vhn": MockValueWidget(2),
        "id9_dbl_vs": MockValueWidget(30),
        "id9_dbl_hd": MockValueWidget(8),
        "id9_dbl_fr": MockValueWidget(0),
        "id9_combo_ch": MockComboWidget("None"),
        # Shape 10 - l_gusset
        "id10_dbl_w": MockValueWidget(100),
        "id10_dbl_h": MockValueWidget(80),
        "id10_dbl_w1": MockValueWidget(30),
        "id10_dbl_h1": MockValueWidget(20),
        # Shape 11 - angle_gusset
        "id11_dbl_w": MockValueWidget(100),
        "id11_dbl_h": MockValueWidget(80),
        "id11_dbl_c1": MockValueWidget(20),
        "id11_dbl_c2": MockValueWidget(30),
        "id11_dbl_a": MockValueWidget(45),
        "id11_chk_pair": MockCheckWidget(False),
        "id11_dbl_xoffset": MockValueWidget(0),
        "id11_dbl_yoffset": MockValueWidget(0),
        # Shape 12 - truss_support
        "id12_dbl_w": MockValueWidget(100),
        "id12_dbl_h": MockValueWidget(80),
        "id12_dbl_w1": MockValueWidget(30),
        "id12_dbl_h1": MockValueWidget(20),
        # Shape 13 - web_stiffener
        "id13_dbl_w": MockValueWidget(100),
        "id13_dbl_h": MockValueWidget(80),
        "id13_dbl_c": MockValueWidget(30),
    }

    for name, widget in defaults.items():
        setattr(mw, name, widget)

    if overrides:
        for name, widget in overrides.items():
            setattr(mw, name, widget)

    return mw

