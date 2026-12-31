"""Main-window service for DXF import, toolpath generation, and G-code output."""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Optional

from qtpyvcp.utilities.logger import getLogger

from .dxf.gcode import emit_gcode
from .dxf.importer import (
    DEFAULT_CHAIN_MM,
    DEFAULT_FLATTEN_MM,
    import_dxf,
)
from .dxf.model import (
    DxfModel,
    GenerationSettings,
    ImportResult,
    LeadSettings,
    ProcessSnapshot,
    Toolpath,
)
from .dxf.pipeline import build_toolpath

LOG = getLogger(__name__)


def machine_unit_mm(metric: bool) -> float:
    return 1.0 if metric else 25.4


def default_generation_settings(metric: bool) -> GenerationSettings:
    unit = machine_unit_mm(metric)
    lead_mm = 4.0 / unit
    return GenerationSettings(
        chaining_tolerance=DEFAULT_CHAIN_MM / unit,
        flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
        collision_flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
        lead_settings=LeadSettings(
            lead_in_enabled=True,
            lead_in_length=lead_mm,
            lead_in_radius=lead_mm,
            lead_out_enabled=False,
            lead_out_length=lead_mm,
            lead_out_radius=lead_mm,
        ),
    )


class DxfService:
    """Coordinates DXF generation with the existing VCP process and load flow."""

    def __init__(self, main_window) -> None:
        self.main_window = main_window

    # -- Process snapshot -----------------------------------------------------

    def get_active_process(self, metric: Optional[bool] = None) -> ProcessSnapshot:
        mw = self.main_window
        if metric is None:
            from qtpyvcp.utilities.info import Info

            metric = bool(Info().getIsMachineMetric())

        def value_of(name, default=0.0):
            widget = getattr(mw, name, None)
            if widget is None:
                return default
            try:
                return float(widget.value())
            except Exception:
                return default

        def text_of(name):
            widget = getattr(mw, name, None)
            if widget is None:
                return None
            try:
                text = str(widget.text()).strip()
            except Exception:
                return None
            return text or None

        process_name = text_of("param_name")
        if process_name is not None and process_name.upper() == "NONE":
            process_name = None

        material_code = None
        service = getattr(mw, "process_filter_service", None)
        getter = getattr(service, "get_current_cut", None)
        if callable(getter):
            try:
                cuts = getter()
                if cuts:
                    code = getattr(getattr(cuts[0], "material", None), "code", None)
                    if code:
                        material_code = str(code)
            except Exception:
                material_code = None

        thickness = getattr(mw, "_material_thickness", 0) or 1
        thc_widget = getattr(mw, "thc_enabled", None)
        thc_on = 0
        if thc_widget is not None:
            try:
                thc_on = 1 if thc_widget.isChecked() else 0
            except Exception:
                thc_on = 0

        return ProcessSnapshot(
            metric=metric,
            kerf=value_of("param_kerfwidth"),
            process_name=process_name,
            material_code=material_code,
            pierce_height=value_of("param_pierceheight"),
            pierce_delay=value_of("param_piercedelay"),
            cut_height=value_of("param_cutheight"),
            feed_rate=value_of("param_cutfeedrate"),
            thickness=float(thickness),
            thc_on=thc_on,
            cut_amps=value_of("param_cutamps"),
            cut_volts=value_of("param_cutvolts"),
            pause_at_end=value_of("param_pauseatend"),
        )

    # -- Import and generation ------------------------------------------------

    def import_file(
        self,
        path: str,
        source_units: Optional[str] = None,
        metric: Optional[bool] = None,
    ) -> ImportResult:
        process = self.get_active_process(metric=metric)
        unit = machine_unit_mm(process.metric)
        return import_dxf(
            path,
            machine_metric=process.metric,
            source_units=source_units,
            flatten_tolerance=DEFAULT_FLATTEN_MM / unit,
            chaining_tolerance=DEFAULT_CHAIN_MM / unit,
        )

    def build_toolpath(
        self,
        model: DxfModel,
        overrides=None,
        settings: Optional[GenerationSettings] = None,
        process: Optional[ProcessSnapshot] = None,
    ) -> tuple[Toolpath, ProcessSnapshot]:
        if process is None:
            process = self.get_active_process(metric=model.machine_metric)
        if settings is None:
            settings = default_generation_settings(process.metric)
        toolpath = build_toolpath(model, process, settings, overrides=overrides)
        return toolpath, process

    def generate_lines(
        self,
        model: DxfModel,
        overrides=None,
        settings: Optional[GenerationSettings] = None,
        process: Optional[ProcessSnapshot] = None,
    ) -> tuple[list[str], Toolpath, ProcessSnapshot]:
        toolpath, process = self.build_toolpath(
            model, overrides=overrides, settings=settings, process=process
        )
        return emit_gcode(toolpath, process), toolpath, process

    # -- Output ---------------------------------------------------------------

    def _load_program(self):
        from qtpyvcp.actions.program_actions import load

        return load

    def load_generated(self, lines: list[str]) -> str:
        with NamedTemporaryFile(mode="w+", suffix=".ngc", delete=False) as temp_file:
            temp_name = temp_file.name
            temp_file.writelines(lines)
        set_openfile = getattr(self.main_window, "set_openfile", None)
        if callable(set_openfile):
            set_openfile(temp_name)
        self._load_program()(temp_name, add_to_recents=False)
        reset = getattr(self.main_window, "reset_vtk_btns", None)
        if callable(reset):
            reset()
        return temp_name

    def export_gcode(self, lines: list[str], path: str) -> str:
        output = Path(os.path.expanduser(path))
        output.write_text("".join(lines), encoding="utf-8")
        LOG.debug("Exported DXF G-code to %s", output)
        return str(output)
