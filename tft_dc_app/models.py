from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class CurveType(StrEnum):
    TRANSFER_LINEAR = "transfer_linear"
    TRANSFER_SATURATION = "transfer_saturation"
    OUTPUT = "output"
    UNKNOWN = "unknown"


class SweepDirection(StrEnum):
    FORWARD = "forward"
    REVERSE = "reverse"
    ALL = "all"


@dataclass(frozen=True)
class DeviceParameters:
    width_m: float
    length_m: float
    ci_f_per_m2: float
    iref_factor_a: float = 1e-10 

    @property
    def width_over_length(self) -> float:
        return self.width_m / self.length_m

    @property
    def threshold_current_a(self) -> float:
        return self.iref_factor_a * self.width_over_length


@dataclass
class RawCurve:
    file_path: Path
    setup_title: str
    curve_type: CurveType
    columns: list[str]
    rows: list[dict[str, float]]
    metadata: dict[str, Any] = field(default_factory=dict)
    imported_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class CurveSegment:
    label: str
    direction: SweepDirection
    bias_value: float | None
    x_name: str
    y_name: str
    rows: list[dict[str, float]]


@dataclass
class AnalysisResult:
    vth_v: float | None = None
    gm_max_s: float | None = None
    gm_at_vg_v: float | None = None
    mobility_m2_per_vs: float | None = None
    ss_v_per_dec: float | None = None
    vd_v: float | None = None
    status: str = "ok"
    message: str = ""

    @property
    def mobility_cm2_per_vs(self) -> float | None:
        if self.mobility_m2_per_vs is None:
            return None
        return self.mobility_m2_per_vs * 1e4
