"""G-code emission for DXF-derived toolpaths."""
from __future__ import annotations

from typing import Optional

from . import geometry
from .geometry import Arc, Circle, Line, Point, Primitive
from .model import CutStyle, ProcessSnapshot, Toolpath, ToolpathCut
from .. import quickshapes as qs


def _fmt(value: float) -> str:
    rounded = round(float(value), 5)
    if abs(rounded) < 5e-6:
        rounded = 0.0
    text = f"{rounded:.5f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


class _Emitter:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.current = Point(0.0, 0.0)

    def rapid(self, point: Point) -> None:
        self.lines.append(f"G0 X{_fmt(point.x)} Y{_fmt(point.y)}\n")
        self.current = point

    def linear(self, point: Point) -> None:
        self.lines.append(f"G1 X{_fmt(point.x)} Y{_fmt(point.y)}\n")
        self.current = point

    def arc(self, arc: Arc) -> None:
        code = "G3" if arc.sweep >= 0.0 else "G2"
        i = arc.center.x - self.current.x
        j = arc.center.y - self.current.y
        end = geometry.primitive_end(arc)
        self.lines.append(
            f"{code} X{_fmt(end.x)} Y{_fmt(end.y)} I{_fmt(i)} J{_fmt(j)}\n"
        )
        self.current = end

    def circle(self, circle: Circle) -> None:
        code = "G3" if circle.ccw else "G2"
        i = circle.center.x - self.current.x
        j = circle.center.y - self.current.y
        # No X/Y means a full circle ending at the current point, matching the
        # existing quickshape style and the preprocessor's hole recogniser.
        self.lines.append(f"{code} I{_fmt(i)} J{_fmt(j)}\n")
        # The position does not change after a full circle.

    def primitive(self, primitive: Primitive) -> None:
        if isinstance(primitive, Line):
            self.linear(primitive.end)
        elif isinstance(primitive, Arc):
            self.arc(primitive)
        else:
            self.circle(primitive)

    def primitives(self, segments: list[Primitive]) -> None:
        for segment in segments:
            # On a chained contour make sure the arc/line starts where the
            # previous primitive ended; tiny chaining tolerances are snapped
            # by emitting to the primitive's end from the current point.
            self.primitive(segment)


def emit_gcode(toolpath: Toolpath, process: ProcessSnapshot) -> list[str]:
    """Emit a complete G-code program for ``toolpath``.

    The output follows the quickshape conventions: a preamble, a magic material
    comment declaring compensated geometry (``kcomp=1``), one torch cut block
    per toolpath cut, and the standard postamble.
    """
    emitter = _Emitter()
    lines = emitter.lines
    qs.preamble(lines, metric=process.metric)
    qs.magic_material(
        kw=process.kerf,
        ph=process.pierce_height,
        pd=process.pierce_delay,
        ch=process.cut_height,
        fr=process.feed_rate,
        mt=process.thickness if process.thickness > 0 else 1,
        th=process.thc_on,
        ca=process.cut_amps,
        cv=process.cut_volts,
        pe=process.pause_at_end,
        jh=0,
        jd=0,
        na=process.process_name,
        mc=process.material_code,
        kerf_compensated=True,
        lines=lines,
    )

    for cut in toolpath.cuts:
        if not cut.segments:
            continue
        if cut.cut_style is CutStyle.PERFORATE and cut.cut_runs:
            for run in cut.cut_runs:
                if not run:
                    continue
                emitter.rapid(geometry.primitive_start(run[0]))
                qs.start_cut(lines)
                emitter.primitives(run)
                qs.stop_cut(lines)
            continue
        if cut.cut_style is CutStyle.TABS and cut.cut_runs:
            run_leads = cut.run_leads or []
            for index, run in enumerate(cut.cut_runs):
                if not run:
                    continue
                lead_in = None
                lead_out = None
                if index < len(run_leads):
                    lead_in, lead_out = run_leads[index]
                if lead_in is not None and lead_in.segments:
                    emitter.rapid(
                        geometry.primitive_start(lead_in.segments[0])
                    )
                    qs.start_cut(lines)
                    emitter.primitives(lead_in.segments)
                else:
                    emitter.rapid(geometry.primitive_start(run[0]))
                    qs.start_cut(lines)
                emitter.primitives(run)
                if lead_out is not None and lead_out.segments:
                    emitter.primitives(lead_out.segments)
                qs.stop_cut(lines)
            continue
        if cut.closed:
            if len(cut.segments) == 1 and isinstance(cut.segments[0], Circle):
                circle = cut.segments[0]
                start = geometry.primitive_point_at(circle, cut.start_fraction)
                if cut.kerf_compensated:
                    path: Optional[list[Primitive]] = None
                    end_point = start
                    full_circle = circle
                else:
                    # Keep an uncompensated circle from being mistaken for a
                    # compensated hole by the smart-hole preprocessor.
                    direction = 1.0 if circle.ccw else -1.0
                    start_angle = direction * geometry.TAU * cut.start_fraction
                    half_sweep = direction * geometry.pi
                    path = [
                        Arc(circle.center, circle.radius, start_angle, half_sweep),
                        Arc(
                            circle.center,
                            circle.radius,
                            start_angle + half_sweep,
                            half_sweep,
                        ),
                    ]
                    full_circle = None
                    end_point = start
            else:
                path = geometry.rotate_closed_path(cut.segments, cut.start_fraction)
                full_circle = None
                start = geometry.primitive_start(path[0])
                end_point = geometry.primitive_end(path[-1])
        else:
            path = list(cut.segments)
            full_circle = None
            start = geometry.primitive_start(path[0])
            end_point = geometry.primitive_end(path[-1])

        if cut.lead_in is not None and cut.lead_in.segments:
            pierce = geometry.primitive_start(cut.lead_in.segments[0])
            emitter.rapid(pierce)
            qs.start_cut(lines)
            emitter.primitives(cut.lead_in.segments)
        else:
            emitter.rapid(start)
            qs.start_cut(lines)

        if full_circle is not None:
            emitter.circle(full_circle)
        elif path is not None:
            emitter.primitives(path)

        if cut.lead_out is not None and cut.lead_out.segments:
            emitter.primitives(cut.lead_out.segments)

        qs.stop_cut(lines)

    qs.postamble(lines)
    return lines
