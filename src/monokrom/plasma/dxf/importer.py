"""DXF import: entities, units, blocks, layers, and chained contours."""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterable, Optional

import ezdxf
from ezdxf import path as ezpath
from ezdxf.colors import aci2rgb

from .chain import InputSegment, chain_segments
from .geometry import Arc, Circle, Line, Point, Primitive
from .model import (
    Contour,
    DxfModel,
    DxfWarning,
    ImportResult,
    LayerInfo,
    Operation,
)
from .settings import DEFAULT_CHAIN_MM, DEFAULT_FLATTEN_MM

# $INSUNITS code -> (canonical name, millimetres per unit)
INSUNITS_TO_MM = {
    1: ("inch", 25.4),
    2: ("feet", 304.8),
    4: ("mm", 1.0),
    5: ("cm", 10.0),
    6: ("m", 1000.0),
    10: ("yard", 914.4),
}

IGNORE_LAYER_TOKENS = (
    "dim",
    "text",
    "annot",
    "construction",
    "center",
    "centre",
    "hidden",
    "hatch",
    "note",
    "defpoints",
    "ref",
)

CUT_LAYER_TOKENS = (
    "cut",
    "outline",
    "part",
    "profile",
    "contour",
    "plate",
)

IGNORED_ENTITY_TYPES = {
    "TEXT",
    "MTEXT",
    "DIMENSION",
    "LEADER",
    "MLEADER",
    "HATCH",
    "POINT",
    "SOLID",
    "TRACE",
    "ATTDEF",
    "ATTRIB",
    "IMAGE",
    "WIPEOUT",
}

@dataclass
class _ConvertedEntity:
    layer: str
    handle: str
    segments: list[Primitive]


def suggest_operation(layer_name: str, entity_count: int) -> Operation:
    name = layer_name.lower()
    if any(token in name for token in IGNORE_LAYER_TOKENS):
        return Operation.IGNORE
    if entity_count <= 0:
        return Operation.IGNORE
    if any(token in name for token in CUT_LAYER_TOKENS):
        return Operation.CUT
    # Geometry-bearing unknown layers (including "0") default to cut; annotation
    # layers are normally handled by the token list or have no cut geometry.
    return Operation.CUT


def _layer_color(layer) -> str:
    try:
        rgb = layer.rgb
        if rgb is not None:
            return f"#{rgb.r:02x}{rgb.g:02x}{rgb.b:02x}"
    except Exception:
        pass
    try:
        rgb = aci2rgb(layer.color)
        return f"#{rgb.r:02x}{rgb.g:02x}{rgb.b:02x}"
    except Exception:
        return "#ffffff"


def _point_from_vec(vec, scale: float) -> Point:
    return Point(float(vec[0]) * scale, float(vec[1]) * scale)


def _z_is_planar(z) -> bool:
    return abs(float(z)) <= 1e-6


def _default_extrusion(entity) -> bool:
    try:
        extrusion = entity.dxf.get("extrusion", None)
    except Exception:
        extrusion = None
    if extrusion is None:
        return True
    try:
        return (
            abs(float(extrusion[0])) <= 1e-9
            and abs(float(extrusion[1])) <= 1e-9
            and abs(float(extrusion[2]) - 1.0) <= 1e-9
        )
    except Exception:
        return False


def _bulge_segment(
    p1: Point, p2: Point, bulge: float, scale: float
) -> Optional[Primitive]:
    dx = p2.x - p1.x
    dy = p2.y - p1.y
    chord = math.hypot(dx, dy)
    if chord <= 1e-12:
        return None
    if abs(bulge) <= 1e-12:
        return Line(p1, p2)
    theta = 4.0 * math.atan(bulge)
    # theta is the signed included angle; positive is CCW.
    half_tan = math.tan(theta / 2.0)
    if abs(half_tan) <= 1e-12:
        # Semicircle: centre is the chord midpoint.
        cx = (p1.x + p2.x) / 2.0
        cy = (p1.y + p2.y) / 2.0
    else:
        h = (chord / 2.0) / half_tan
        nx = -dy / chord
        ny = dx / chord
        cx = (p1.x + p2.x) / 2.0 + nx * h
        cy = (p1.y + p2.y) / 2.0 + ny * h
    center = Point(cx, cy)
    radius = math.hypot(p1.x - cx, p1.y - cy)
    start_angle = math.atan2(p1.y - cy, p1.x - cx)
    return Arc(center, radius, start_angle, theta)


def _convert_polyline_points(
    points: list[tuple[float, float, float]],
    closed: bool,
    scale: float,
) -> list[Primitive]:
    if len(points) < 2:
        return []
    scaled = [Point(p[0] * scale, p[1] * scale) for p in points]
    bulges = [p[2] for p in points]
    segments: list[Primitive] = []
    count = len(scaled) if closed else len(scaled) - 1
    for i in range(count):
        p1 = scaled[i]
        p2 = scaled[(i + 1) % len(scaled)]
        seg = _bulge_segment(p1, p2, bulges[i], scale)
        if seg is not None:
            segments.append(seg)
    return segments


def _resolve_units(doc, source_units: Optional[str]):
    if source_units:
        unit = source_units.lower()
        if unit in ("in", "inch", "inches"):
            return "inch", 25.4, None
        if unit in ("mm", "millimetre", "millimeter", "millimetres", "millimeters"):
            return "mm", 1.0, None
        raise ValueError(f"Unsupported source units: {source_units}")
    insunits = doc.header.get("$INSUNITS", 0)
    try:
        insunits = int(insunits or 0)
    except (TypeError, ValueError):
        insunits = 0
    if insunits in INSUNITS_TO_MM:
        name, factor = INSUNITS_TO_MM[insunits]
        warning = None
        if name not in ("mm", "inch"):
            warning = f"DXF units converted from {name} to millimetres/inches"
        return name, factor, warning
    measurement = doc.header.get("$MEASUREMENT", None)
    try:
        measurement = int(measurement) if measurement is not None else None
    except (TypeError, ValueError):
        measurement = None
    if measurement == 0:
        return "inch", 25.4, "DXF has no $INSUNITS; using $MEASUREMENT = English (inch)"
    if measurement == 1:
        return "mm", 1.0, "DXF has no $INSUNITS; using $MEASUREMENT = Metric (mm)"
    return None, None, None


def import_dxf(
    path: str,
    machine_metric: bool = True,
    source_units: Optional[str] = None,
    flatten_tolerance: Optional[float] = None,
    chaining_tolerance: Optional[float] = None,
) -> ImportResult:
    """Read a DXF file into a :class:`DxfModel`.

    Coordinates are converted to the machine's active units. ``flatten_tolerance``
    and ``chaining_tolerance`` are in machine units; when omitted they default to
    0.05 mm and 0.01 mm converted to the active units.
    """
    machine_unit_mm = 1.0 if machine_metric else 25.4
    if flatten_tolerance is None:
        flatten_tolerance = DEFAULT_FLATTEN_MM / machine_unit_mm
    if chaining_tolerance is None:
        chaining_tolerance = DEFAULT_CHAIN_MM / machine_unit_mm

    try:
        doc = ezdxf.readfile(path)
    except Exception as exc:  # ezdxf raises several IO/DXF-specific errors
        return ImportResult(error=f"Could not read DXF file: {exc}")

    try:
        unit_name, source_mm, unit_warning = _resolve_units(doc, source_units)
    except ValueError as exc:
        return ImportResult(error=str(exc))
    if unit_name is None:
        return ImportResult(requires_units=True)

    scale = source_mm / machine_unit_mm
    source_flatten_tol = flatten_tolerance / scale
    warnings: list[DxfWarning] = []
    if unit_warning:
        warnings.append(DxfWarning("units", unit_warning))

    items_by_layer: dict[str, list[InputSegment]] = {}
    layer_entity_counts: dict[str, int] = {}
    layer_order: list[str] = []
    for layer in doc.layers:
        name = str(layer.dxf.name)
        layer_order.append(name)

    ignored_counts: dict[tuple[str, str], int] = {}
    unsupported_counts: dict[tuple[str, str], int] = {}
    duplicate_lines = 0
    seen_lines: set[tuple[tuple[float, float], tuple[float, float], str]] = set()
    handle_counter = [0]

    def _next_handle(prefix: str, raw=None) -> str:
        if raw is not None and str(raw):
            return f"{prefix}{raw}"
        handle_counter[0] += 1
        return f"{prefix}auto{handle_counter[0]}"

    def _add_segment(layer: str, handle: str, primitive: Primitive) -> bool:
        if isinstance(primitive, Line):
            a = (round(primitive.start.x, 6), round(primitive.start.y, 6))
            b = (round(primitive.end.x, 6), round(primitive.end.y, 6))
            key = (a, b, layer) if a <= b else (b, a, layer)
            if key in seen_lines:
                nonlocal duplicate_lines
                duplicate_lines += 1
                return False
            seen_lines.add(key)
        items_by_layer.setdefault(layer, []).append(InputSegment(primitive, handle))
        return True

    def _process_entity(
        entity,
        depth: int,
        layer_override: Optional[str],
        handle_prefix: str,
    ) -> None:
        dxftype = entity.dxftype()
        raw_handle = entity.dxf.get("handle", None)
        handle = _next_handle(handle_prefix, raw_handle)
        layer = str(entity.dxf.get("layer", "0") or "0")
        if layer_override is not None and layer == "0":
            layer = layer_override
        if layer not in layer_order:
            layer_order.append(layer)
        if layer not in items_by_layer:
            items_by_layer[layer] = []
        if layer not in layer_entity_counts:
            layer_entity_counts[layer] = 0

        if dxftype == "INSERT":
            try:
                xscale = float(entity.dxf.get("xscale", 1.0))
                yscale = float(entity.dxf.get("yscale", 1.0))
                if abs(abs(xscale) - abs(yscale)) > 1e-9:
                    warnings.append(
                        DxfWarning(
                            "block_scale",
                            "Block insert has non-uniform scaling; arcs may be approximated",
                            layer=layer,
                            handles=(handle,),
                        )
                    )
            except Exception:
                pass
            if depth >= 16:
                warnings.append(
                    DxfWarning(
                        "block_depth",
                        "Block nesting limit reached; insert skipped",
                        layer=layer,
                        handles=(handle,),
                    )
                )
                return
            try:
                children = list(entity.virtual_entities())
            except Exception as exc:
                warnings.append(
                    DxfWarning(
                        "block_error",
                        f"Could not explode block insert: {exc}",
                        layer=layer,
                        handles=(handle,),
                    )
                )
                return
            for child in children:
                _process_entity(child, depth + 1, layer, f"{handle}/")
            return

        if dxftype in IGNORED_ENTITY_TYPES:
            key = (dxftype, layer)
            ignored_counts[key] = ignored_counts.get(key, 0) + 1
            return

        if not _default_extrusion(entity):
            warnings.append(
                DxfWarning(
                    "extrusion",
                    f"{dxftype} entity has non-default extrusion; skipped",
                    layer=layer,
                    handles=(handle,),
                )
            )
            return

        segments: list[Primitive] = []
        try:
            if dxftype == "LINE":
                start = entity.dxf.start
                end = entity.dxf.end
                if not (_z_is_planar(start[2]) and _z_is_planar(end[2])):
                    unsupported_counts[("3D_LINE", layer)] = (
                        unsupported_counts.get(("3D_LINE", layer), 0) + 1
                    )
                    return
                segments = [
                    Line(_point_from_vec(start, scale), _point_from_vec(end, scale))
                ]
            elif dxftype == "ARC":
                center = entity.dxf.center
                if not _z_is_planar(center[2]):
                    unsupported_counts[("3D_ARC", layer)] = (
                        unsupported_counts.get(("3D_ARC", layer), 0) + 1
                    )
                    return
                start_deg = float(entity.dxf.start_angle)
                end_deg = float(entity.dxf.end_angle)
                delta = (end_deg - start_deg) % 360.0
                sweep = math.radians(delta) if delta > 1e-9 else math.tau
                segments = [
                    Arc(
                        _point_from_vec(center, scale),
                        float(entity.dxf.radius) * scale,
                        math.radians(start_deg),
                        sweep,
                    )
                ]
            elif dxftype == "CIRCLE":
                center = entity.dxf.center
                if not _z_is_planar(center[2]):
                    unsupported_counts[("3D_CIRCLE", layer)] = (
                        unsupported_counts.get(("3D_CIRCLE", layer), 0) + 1
                    )
                    return
                segments = [
                    Circle(
                        _point_from_vec(center, scale),
                        float(entity.dxf.radius) * scale,
                    )
                ]
            elif dxftype == "LWPOLYLINE":
                elevation = entity.dxf.get("elevation", 0.0)
                try:
                    elevation_z = getattr(elevation, "z", elevation)
                except Exception:
                    elevation_z = elevation
                if not _z_is_planar(elevation_z):
                    unsupported_counts[("3D_LWPOLYLINE", layer)] = (
                        unsupported_counts.get(("3D_LWPOLYLINE", layer), 0) + 1
                    )
                    return
                points = [
                    (float(x), float(y), float(bulge))
                    for x, y, bulge in entity.get_points("xyb")
                ]
                segments = _convert_polyline_points(
                    points, bool(entity.closed), scale
                )
            elif dxftype == "POLYLINE":
                if getattr(entity, "is_3d_polyline", False) or getattr(
                    entity, "is_poly_face_mesh", False
                ) or getattr(entity, "is_polygon_mesh", False):
                    unsupported_counts[("3D_POLYLINE", layer)] = (
                        unsupported_counts.get(("3D_POLYLINE", layer), 0) + 1
                    )
                    return
                points = []
                for vertex in entity.vertices:
                    location = vertex.dxf.location
                    if not _z_is_planar(location[2]):
                        unsupported_counts[("3D_POLYLINE", layer)] = (
                            unsupported_counts.get(("3D_POLYLINE", layer), 0) + 1
                        )
                        return
                    points.append(
                        (
                            float(location[0]),
                            float(location[1]),
                            float(vertex.dxf.get("bulge", 0.0)),
                        )
                    )
                segments = _convert_polyline_points(
                    points, bool(entity.is_closed), scale
                )
            elif dxftype in ("SPLINE", "ELLIPSE"):
                dxf_path = ezpath.make_path(entity)
                points = [
                    Point(float(v.x) * scale, float(v.y) * scale)
                    for v in dxf_path.flattening(source_flatten_tol)
                ]
                for p1, p2 in zip(points, points[1:]):
                    if math.hypot(p2.x - p1.x, p2.y - p1.y) > 1e-12:
                        segments.append(Line(p1, p2))
            else:
                key = (dxftype, layer)
                unsupported_counts[key] = unsupported_counts.get(key, 0) + 1
                return
        except Exception as exc:
            warnings.append(
                DxfWarning(
                    "entity_error",
                    f"Could not convert {dxftype} entity: {exc}",
                    layer=layer,
                    handles=(handle,),
                )
            )
            return

        if not segments:
            return
        layer_entity_counts[layer] += 1
        for segment in segments:
            _add_segment(layer, handle, segment)

    for entity in doc.modelspace():
        _process_entity(entity, 0, None, "")

    for (dxftype, layer), count in sorted(ignored_counts.items()):
        warnings.append(
            DxfWarning(
                "ignored_entity",
                f"Ignored {count} {dxftype} entities on layer '{layer}'",
                layer=layer,
            )
        )
    for (dxftype, layer), count in sorted(unsupported_counts.items()):
        warnings.append(
            DxfWarning(
                "unsupported_entity",
                f"Skipped {count} unsupported {dxftype} entities on layer '{layer}'",
                layer=layer,
            )
        )
    if duplicate_lines:
        warnings.append(
            DxfWarning(
                "duplicate_geometry",
                f"Removed {duplicate_lines} duplicate line entities",
            )
        )

    layers: list[LayerInfo] = []
    for source_index, name in enumerate(layer_order):
        try:
            layer_obj = doc.layers.get(name)
            color = _layer_color(layer_obj)
        except Exception:
            color = "#ffffff"
        count = layer_entity_counts.get(name, 0)
        suggested = suggest_operation(name, count)
        layers.append(
            LayerInfo(
                name=name,
                color=color,
                entity_count=count,
                suggested_operation=suggested,
                operation=suggested,
                source_index=source_index,
            )
        )

    contours: list[Contour] = []
    contour_index = 0
    for layer_info in layers:
        items = items_by_layer.get(layer_info.name, [])
        if not items:
            continue
        pieces, chain_warnings = chain_segments(items, chaining_tolerance)
        for warning in chain_warnings:
            warnings.append(
                DxfWarning("chain_ambiguous", warning, layer=layer_info.name)
            )
        for ordinal, piece in enumerate(pieces):
            contour_id = _make_contour_id(
                layer_info.name, piece.handles, ordinal, piece.segments
            )
            contours.append(
                Contour(
                    id=contour_id,
                    layer=layer_info.name,
                    segments=piece.segments,
                    closed=piece.closed,
                    source_handles=piece.handles,
                    index=contour_index,
                    operation=layer_info.operation,
                )
            )
            contour_index += 1

    model = DxfModel(
        source_path=str(path),
        source_units=unit_name,
        machine_metric=machine_metric,
        layers=layers,
        contours=contours,
        warnings=warnings,
        flatten_tolerance=flatten_tolerance,
    )
    return ImportResult(model=model, warnings=warnings)


def _make_contour_id(
    layer: str,
    handles: Iterable[str],
    ordinal: int,
    segments: list[Primitive],
) -> str:
    handle_list = list(handles)
    if handle_list:
        signature = f"{layer}|{','.join(handle_list)}|{ordinal}"
    else:
        geometry = []
        for segment in segments:
            if isinstance(segment, Line):
                geometry.append(
                    f"L{segment.start.x:.4f},{segment.start.y:.4f},"
                    f"{segment.end.x:.4f},{segment.end.y:.4f}"
                )
            elif isinstance(segment, Arc):
                geometry.append(
                    f"A{segment.center.x:.4f},{segment.center.y:.4f},"
                    f"{segment.radius:.4f},{segment.start_angle:.4f},{segment.sweep:.4f}"
                )
            else:
                geometry.append(
                    f"C{segment.center.x:.4f},{segment.center.y:.4f},{segment.radius:.4f}"
                )
        signature = f"{layer}|{'/'.join(geometry)}|{ordinal}"
    return hashlib.sha1(signature.encode("utf-8")).hexdigest()[:12]
