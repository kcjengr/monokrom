"""Data model for DXF import, toolpath generation, and persistence."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from .geometry import Circle, Line, Arc, Primitive


class Operation(str, Enum):
    CUT = "cut"
    IGNORE = "ignore"
    MARK = "mark"  # reserved for V2


class Role(str, Enum):
    OUTER = "outer"
    HOLE = "hole"
    OPEN = "open"


class LeadType(str, Enum):
    NONE = "none"
    LINE_TANGENT = "line_tangent"
    LINE_ANGLED = "line_angled"
    ARC_CW = "arc_cw"
    ARC_CCW = "arc_ccw"
    OVERBURN = "overburn"


class PlacementMode(str, Enum):
    DXF_ORIGIN = "dxf_origin"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    CENTER = "center"
    CUSTOM_OFFSET = "custom_offset"


class CutStyle(str, Enum):
    NORMAL = "normal"
    PERFORATE = "perforate"
    TABS = "tabs"


class PerforatePlacement(str, Enum):
    ENDS = "ends"
    CENTER = "center"


@dataclass
class PerforateSettings:
    """Perforation parameters. Lengths are in machine units."""

    cut_size: float = 20.0
    cut_count: int = 0
    placement: PerforatePlacement = PerforatePlacement.CENTER


@dataclass
class CutStyleOverride:
    style: CutStyle = CutStyle.NORMAL
    perforate: PerforateSettings = field(default_factory=PerforateSettings)

    def is_empty(self) -> bool:
        # A CutStyleOverride object is an explicit style choice. Inheriting the
        # layer/global default is represented by ``None`` on the owner.
        return False


@dataclass
class Placement:
    mode: PlacementMode = PlacementMode.DXF_ORIGIN
    offset_x: float = 0.0
    offset_y: float = 0.0


@dataclass(frozen=True)
class LeadSettings:
    """Lead-in/lead-out defaults. All lengths are in machine units."""

    lead_in_enabled: bool = True
    lead_in_type: LeadType = LeadType.LINE_TANGENT
    lead_in_length: float = 4.0
    lead_in_radius: float = 4.0
    lead_in_angle: float = 45.0  # degrees, used by line_angled
    lead_in_sweep: float = 90.0  # degrees, used by arc leads
    lead_out_enabled: bool = False
    lead_out_type: LeadType = LeadType.NONE
    lead_out_length: float = 4.0
    lead_out_radius: float = 4.0
    lead_out_sweep: float = 90.0
    overburn_length: float = 0.0


@dataclass
class LeadOverride:
    enabled: Optional[bool] = None
    type: Optional[LeadType] = None
    length: Optional[float] = None
    radius: Optional[float] = None
    angle: Optional[float] = None
    sweep: Optional[float] = None

    def is_empty(self) -> bool:
        return all(
            value is None
            for value in (
                self.enabled,
                self.type,
                self.length,
                self.radius,
                self.angle,
                self.sweep,
            )
        )


@dataclass
class ContourOverride:
    operation: Optional[Operation] = None
    role: Optional[Role] = None
    reversed: bool = False
    ignored: bool = False
    anchor_fraction: Optional[float] = None
    lead_in: Optional[LeadOverride] = None
    lead_out: Optional[LeadOverride] = None
    cut_style: Optional[CutStyleOverride] = None
    tabs: list[float] = field(default_factory=list)
    tab_leads: bool = False

    def is_empty(self) -> bool:
        return (
            self.operation is None
            and self.role is None
            and not self.reversed
            and not self.ignored
            and self.anchor_fraction is None
            and (self.lead_in is None or self.lead_in.is_empty())
            and (self.lead_out is None or self.lead_out.is_empty())
            and self.cut_style is None
            and not self.tabs
            and not self.tab_leads
        )


@dataclass
class LayerDefaults:
    lead_in: Optional[LeadOverride] = None
    lead_out: Optional[LeadOverride] = None
    cut_style: Optional[CutStyleOverride] = None

    def is_empty(self) -> bool:
        return (
            (self.lead_in is None or self.lead_in.is_empty())
            and (self.lead_out is None or self.lead_out.is_empty())
            and self.cut_style is None
        )


@dataclass
class DxfWarning:
    code: str
    message: str
    layer: Optional[str] = None
    contour_id: Optional[str] = None
    handles: tuple[str, ...] = ()
    point: Optional[tuple[float, float]] = None


@dataclass
class LayerInfo:
    name: str
    color: str = "#ffffff"
    entity_count: int = 0
    suggested_operation: Operation = Operation.CUT
    operation: Operation = Operation.CUT
    source_index: int = 0
    no_kerf_compensation: bool = False
    defaults: LayerDefaults = field(default_factory=LayerDefaults)


@dataclass
class Contour:
    id: str
    layer: str
    segments: list[Primitive]
    closed: bool
    source_handles: tuple[str, ...] = ()
    index: int = 0
    operation: Operation = Operation.CUT
    role: Role = Role.OPEN
    depth: Optional[int] = None
    skipped: bool = False


@dataclass
class DxfModel:
    source_path: str
    source_units: str  # "mm" or "inch"
    machine_metric: bool
    layers: list[LayerInfo]
    contours: list[Contour]
    warnings: list[DxfWarning] = field(default_factory=list)
    flatten_tolerance: float = 0.05

    def layer_map(self) -> dict[str, LayerInfo]:
        return {layer.name: layer for layer in self.layers}


@dataclass
class ImportResult:
    model: Optional[DxfModel] = None
    requires_units: bool = False
    warnings: list[DxfWarning] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class Lead:
    segments: list[Primitive] = field(default_factory=list)
    pierce_point: Optional[tuple[float, float]] = None
    valid: bool = True
    warnings: list[str] = field(default_factory=list)


@dataclass
class ToolpathCut:
    contour_id: str
    layer: str
    segments: list[Primitive]
    role: Role
    closed: bool
    order_index: int = 0
    start_fraction: float = 0.0
    lead_in: Optional[Lead] = None
    lead_out: Optional[Lead] = None
    warnings: list[str] = field(default_factory=list)
    depth: int = 0
    contour_index: int = 0
    kerf_compensated: bool = True
    cut_style: CutStyle = CutStyle.NORMAL
    cut_runs: Optional[list[list[Primitive]]] = None
    cut_gaps: Optional[list[list[Primitive]]] = None
    run_leads: Optional[list[tuple[Optional[Lead], Optional[Lead]]]] = None
    tabs: list[float] = field(default_factory=list)
    tab_width: float = 0.0
    tab_primary: int = 0
    perforate_count: int = 0
    perforate_gap: float = 0.0


@dataclass
class Toolpath:
    cuts: list[ToolpathCut] = field(default_factory=list)
    warnings: list[DxfWarning] = field(default_factory=list)


@dataclass
class ProcessSnapshot:
    metric: bool = True
    kerf: float = 1.5
    process_name: Optional[str] = None
    material_code: Optional[str] = None
    pierce_height: float = 0.0
    pierce_delay: float = 0.0
    cut_height: float = 0.0
    feed_rate: float = 0.0
    thickness: float = 0.0
    thc_on: int = 0
    cut_amps: float = 0.0
    cut_volts: float = 0.0
    pause_at_end: float = 0.0


@dataclass
class GenerationSettings:
    chaining_tolerance: float = 0.01
    flatten_tolerance: float = 0.05
    collision_flatten_tolerance: float = 0.05
    lead_settings: LeadSettings = field(default_factory=LeadSettings)
    tab_width: float = 5.0


@dataclass
class LoadResult:
    model: Optional[DxfModel] = None
    requires_units: bool = False
    error: Optional[str] = None
