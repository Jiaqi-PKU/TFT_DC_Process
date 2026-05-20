from __future__ import annotations

import math
from typing import Iterable

import numpy as np

from .models import AnalysisResult, CurveSegment, CurveType, DeviceParameters, RawCurve, SweepDirection
from .parser import get_constant_vd, get_output_gate_values


def split_transfer_segments(curve: RawCurve) -> list[CurveSegment]:
    return _split_by_turning_point(curve.rows, "VG", "ID")


def split_output_segments(curve: RawCurve) -> list[CurveSegment]:
    base_segments = _split_by_turning_point(curve.rows, "VD", "ID")
    gate_values = get_output_gate_values(curve)
    grouped: list[CurveSegment] = []
    pair_count = 2
    for idx, segment in enumerate(base_segments):
        gate_idx = idx // pair_count
        gate = gate_values[gate_idx] if gate_idx < len(gate_values) else None
        direction = SweepDirection.FORWARD if idx % pair_count == 0 else SweepDirection.REVERSE
        label = f"VG={gate:g} V {direction.value}" if gate is not None else f"segment {idx + 1}"
        grouped.append(
            CurveSegment(
                label=label,
                direction=direction,
                bias_value=gate,
                x_name="VD",
                y_name="ID",
                rows=segment.rows,
            )
        )
    return grouped


def analyze_transfer(curve: RawCurve, params: DeviceParameters) -> AnalysisResult:
    if curve.curve_type not in {CurveType.TRANSFER_LINEAR, CurveType.TRANSFER_SATURATION}:
        return AnalysisResult(status="skipped", message="Not a transfer curve")

    segment = _best_forward_transfer_segment(curve)
    vg = np.array([row["VG"] for row in segment.rows if "VG" in row and "ID" in row], dtype=float)
    ids = np.array([row["ID"] for row in segment.rows if "VG" in row and "ID" in row], dtype=float)
    if len(vg) < 3:
        return AnalysisResult(status="error", message="Not enough transfer points")

    order = np.argsort(vg)
    vg = vg[order]
    ids = ids[order]
    vg, ids = _collapse_duplicate_x(vg, ids)
    abs_ids = np.abs(ids)
    iref = params.threshold_current_a
    vth = fixed_current_vth(vg, abs_ids, iref)

    gm_max, gm_at_vg = _max_fitted_slope(vg, abs_ids)
    ss = subthreshold_swing(vg, abs_ids)

    vd = get_constant_vd(curve)
    mobility = None
    messages: list[str] = []
    if vth is None:
        messages.append(f"ID does not cross Iref={iref:.3e} A")

    if params.width_m <= 0 or params.length_m <= 0 or params.ci_f_per_m2 <= 0:
        messages.append("Invalid W/L/Ci")
    elif curve.curve_type == CurveType.TRANSFER_LINEAR:
        if vd is None or math.isclose(vd, 0.0):
            messages.append("VD is missing or zero")
        else:
            mobility = params.length_m / (params.width_m * params.ci_f_per_m2 * abs(vd)) * gm_max
    else:
        positive = abs_ids > 0
        if positive.sum() < 3:
            messages.append("Not enough positive ID points for sqrt(ID)")
        else:
            sqrt_id = np.sqrt(abs_ids[positive])
            vg_pos = vg[positive]
            slope, _ = _max_fitted_slope(vg_pos, sqrt_id)
            mobility = 2 * params.length_m / (params.width_m * params.ci_f_per_m2) * slope * slope

    return AnalysisResult(
        vth_v=vth,
        gm_max_s=gm_max,
        gm_at_vg_v=gm_at_vg,
        mobility_m2_per_vs=mobility,
        ss_v_per_dec=ss,
        vd_v=vd,
        status="ok" if not messages else "warning",
        message="; ".join(messages),
    )


def fixed_current_vth(vg: np.ndarray, ids: np.ndarray, iref: float) -> float | None:
    if len(vg) != len(ids) or len(vg) < 2:
        return None
    diff = ids - iref
    exact = np.where(np.isclose(diff, 0.0, rtol=1e-6, atol=max(iref * 1e-9, 1e-18)))[0]
    if len(exact):
        return float(vg[int(exact[0])])
    for idx in range(len(diff) - 1):
        left = diff[idx]
        right = diff[idx + 1]
        if left == 0:
            return float(vg[idx])
        if left * right < 0:
            span = ids[idx + 1] - ids[idx]
            if math.isclose(span, 0.0):
                return float(vg[idx])
            ratio = (iref - ids[idx]) / span
            return float(vg[idx] + ratio * (vg[idx + 1] - vg[idx]))
    return None


def subthreshold_swing(vg: np.ndarray, ids: np.ndarray, min_points: int = 7) -> float | None:
    if len(vg) != len(ids) or len(vg) < 3:
        return None
    positive = np.isfinite(vg) & np.isfinite(ids) & (ids > 0)
    if int(positive.sum()) < 3:
        return None
    x = vg[positive]
    log_ids = np.log10(ids[positive])
    order = np.argsort(x)
    x = x[order]
    log_ids = log_ids[order]
    x, log_ids = _collapse_duplicate_x(x, log_ids)
    if len(x) < 3 or np.ptp(log_ids) <= 0:
        return None

    window = min(max(min_points, 3), len(x))
    best_slope = 0.0
    for start in range(0, len(x) - window + 1):
        stop = start + window
        xw = x[start:stop]
        yw = log_ids[start:stop]
        if np.ptp(xw) <= 0 or np.ptp(yw) <= 0:
            continue
        slope, _ = np.polyfit(xw, yw, 1)
        slope_abs = abs(float(slope))
        if slope_abs > best_slope:
            best_slope = slope_abs
    if best_slope <= 0:
        return None
    return 1.0 / best_slope


def summarize_results(results: Iterable[AnalysisResult]) -> dict[str, float]:
    values = {
        "vth_mean": _mean([result.vth_v for result in results]),
    }
    return values


def _split_by_turning_point(rows: list[dict[str, float]], x_name: str, y_name: str) -> list[CurveSegment]:
    valid = [row for row in rows if x_name in row and y_name in row]
    if not valid:
        return []
    segments: list[list[dict[str, float]]] = []
    current = [valid[0]]
    last_sign = 0
    for previous, row in zip(valid, valid[1:]):
        delta = row[x_name] - previous[x_name]
        sign = 1 if delta > 0 else -1 if delta < 0 else last_sign
        if last_sign and sign and sign != last_sign:
            segments.append(current)
            current = [previous, row]
        else:
            current.append(row)
        if sign:
            last_sign = sign
    if current:
        segments.append(current)

    output: list[CurveSegment] = []
    for idx, segment_rows in enumerate(segments):
        direction = SweepDirection.FORWARD if idx % 2 == 0 else SweepDirection.REVERSE
        output.append(
            CurveSegment(
                label=direction.value,
                direction=direction,
                bias_value=None,
                x_name=x_name,
                y_name=y_name,
                rows=segment_rows,
            )
        )
    return output


def _best_forward_transfer_segment(curve: RawCurve) -> CurveSegment:
    segments = split_transfer_segments(curve)
    if not segments:
        return CurveSegment("all", SweepDirection.ALL, None, "VG", "ID", curve.rows)
    return max(segments, key=lambda segment: max(abs(row.get("ID", 0.0)) for row in segment.rows))


def _mean(values: list[float | None]) -> float:
    valid = [value for value in values if value is not None]
    if not valid:
        return float("nan")
    return float(sum(valid) / len(valid))


def _max_fitted_slope(x: np.ndarray, y: np.ndarray, min_points: int = 7) -> tuple[float, float]:
    if len(x) < 2:
        return 0.0, float("nan")
    y_min = float(np.nanmin(y))
    y_max = float(np.nanmax(y))
    if y_max > y_min:
        lower = y_min + 0.2 * (y_max - y_min)
        upper = y_min + 0.9 * (y_max - y_min)
        active = (y >= lower) & (y <= upper)
        if int(active.sum()) >= max(3, min_points):
            slope, _ = np.polyfit(x[active], y[active], 1)
            return abs(float(slope)), float(np.mean(x[active]))

    window = min(max(min_points, 2), len(x))
    best_slope = 0.0
    best_x = float(x[len(x) // 2])
    for start in range(0, len(x) - window + 1):
        stop = start + window
        xw = x[start:stop]
        yw = y[start:stop]
        if np.ptp(xw) <= 0:
            continue
        slope, _ = np.polyfit(xw, yw, 1)
        slope_abs = abs(float(slope))
        if slope_abs > best_slope:
            best_slope = slope_abs
            best_x = float(np.mean(xw))
    return best_slope, best_x


def _collapse_duplicate_x(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if len(x) == 0:
        return x, y
    unique_x: list[float] = []
    unique_y: list[float] = []
    idx = 0
    while idx < len(x):
        same = np.where(np.isclose(x, x[idx], rtol=1e-10, atol=1e-12))[0]
        same = same[same >= idx]
        stop = int(same[-1]) + 1 if len(same) else idx + 1
        unique_x.append(float(x[idx]))
        unique_y.append(float(np.nanmean(y[idx:stop])))
        idx = stop
    return np.array(unique_x, dtype=float), np.array(unique_y, dtype=float)
