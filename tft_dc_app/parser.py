from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .models import CurveType, RawCurve


def parse_b1500_csv(path: str | Path) -> RawCurve:
    file_path = Path(path)
    rows = _read_csv_rows(file_path)
    metadata: dict[str, Any] = {}
    setup_title = ""
    data_columns: list[str] = []
    data_rows: list[dict[str, float]] = []

    for row in rows:
        if not row:
            continue
        key = row[0].strip()
        values = [cell.strip() for cell in row[1:]]
        if key == "SetupTitle":
            setup_title = values[0] if values else ""
        elif key == "TestParameter" and values:
            metadata[values[0]] = values[1:]
        elif key == "DataName":
            data_columns = [value for value in values if value]
        elif key == "DataValue" and data_columns:
            parsed = _parse_data_value(data_columns, values)
            if parsed is not None:
                data_rows.append(parsed)

    if not data_columns:
        raise ValueError(f"No DataName row found in {file_path.name}")
    if not data_rows:
        raise ValueError(f"No DataValue rows found in {file_path.name}")

    return RawCurve(
        file_path=file_path,
        setup_title=setup_title,
        curve_type=detect_curve_type(setup_title, data_columns, metadata, data_rows),
        columns=data_columns,
        rows=data_rows,
        metadata=metadata,
    )


def detect_curve_type(
    setup_title: str,
    columns: list[str],
    metadata: dict[str, Any] | None = None,
    rows: list[dict[str, float]] | None = None,
) -> CurveType:
    metadata = metadata or {}
    rows = rows or []
    variable_axis = _primary_variable_axis(metadata)
    if variable_axis == "VD":
        return CurveType.OUTPUT
    if _metadata_int_from_map(metadata, "Measurement.Secondary.Count") not in {None, 0, 1}:
        return CurveType.OUTPUT
    if variable_axis == "VG":
        return _transfer_type_from_bias(metadata)

    graph_x_axis = _metadata_first(metadata, "Output.Graph.XAxis.Data")
    if graph_x_axis == "VD":
        return CurveType.OUTPUT
    if graph_x_axis == "VG":
        return _transfer_type_from_bias(metadata)

    inferred_axis = _data_axis_from_rows(columns, rows)
    if inferred_axis == "VD":
        return CurveType.OUTPUT
    if inferred_axis == "VG":
        return _transfer_type_from_bias(metadata)

    normalized = setup_title.lower().replace(" ", "")
    if "id-vglinear" in normalized:
        return CurveType.TRANSFER_LINEAR
    if "id-vgsaturation" in normalized:
        return CurveType.TRANSFER_SATURATION
    if "id-vd" in normalized:
        return CurveType.OUTPUT
    if "VG" in columns and "ID" in columns:
        return CurveType.TRANSFER_LINEAR
    if "VD" in columns and "ID" in columns:
        return CurveType.OUTPUT
    return CurveType.UNKNOWN


def _primary_variable_axis(metadata: dict[str, Any]) -> str | None:
    names = metadata.get("Channel.VName") or []
    funcs = metadata.get("Channel.Func") or []
    for name, func in zip(names, funcs):
        if str(func).strip().upper() == "VAR1":
            normalized = str(name).strip().upper()
            if normalized in {"VG", "VD"}:
                return normalized
    return None


def _transfer_type_from_bias(metadata: dict[str, Any]) -> CurveType:
    vd = _constant_voltage_for_channel(metadata, "VD")
    if vd is None:
        return CurveType.TRANSFER_LINEAR
    return CurveType.TRANSFER_LINEAR if abs(vd) <= 0.2 else CurveType.TRANSFER_SATURATION


def _constant_voltage_for_channel(metadata: dict[str, Any], channel_name: str) -> float | None:
    names = metadata.get("Channel.VName") or []
    funcs = metadata.get("Channel.Func") or []
    sources = metadata.get("Measurement.Bias.Source") or []
    target = channel_name.strip().upper()
    for idx, name in enumerate(names):
        if str(name).strip().upper() != target:
            continue
        if idx < len(funcs) and str(funcs[idx]).strip().upper() not in {"CONST", ""}:
            return None
        if idx >= len(sources):
            return None
        try:
            return float(sources[idx])
        except (TypeError, ValueError):
            return None
    return None


def _metadata_first(metadata: dict[str, Any], key: str) -> str | None:
    values = metadata.get(key)
    if not values:
        return None
    value = str(values[0]).strip().upper()
    return value or None


def _metadata_int_from_map(metadata: dict[str, Any], key: str) -> int | None:
    values = metadata.get(key)
    if not values:
        return None
    try:
        return int(float(values[0]))
    except (TypeError, ValueError):
        return None


def _data_axis_from_rows(columns: list[str], rows: list[dict[str, float]]) -> str | None:
    if "VD" in columns and "VG" not in columns:
        return "VD"
    if "VG" in columns and "VD" not in columns:
        return "VG"
    if not rows:
        return None
    spans: dict[str, float] = {}
    for axis in ("VD", "VG"):
        values = [row[axis] for row in rows if axis in row]
        if values:
            spans[axis] = max(values) - min(values)
    if spans.get("VD", 0) > spans.get("VG", 0):
        return "VD"
    if spans.get("VG", 0) > spans.get("VD", 0):
        return "VG"
    return None


def get_constant_vd(curve: RawCurve) -> float | None:
    values = curve.metadata.get("Measurement.Bias.Source")
    if not values:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


def get_output_gate_values(curve: RawCurve) -> list[float]:
    start = _metadata_float(curve, "Measurement.Secondary.Start")
    count = _metadata_int(curve, "Measurement.Secondary.Count")
    step = _metadata_float(curve, "Measurement.Secondary.Step")
    if start is None or count is None or step is None or count <= 0:
        return []
    return [start + idx * step for idx in range(count)]


def _read_csv_rows(path: Path) -> list[list[str]]:
    encodings = ("utf-8-sig", "utf-8", "gbk", "latin1")
    last_error: Exception | None = None
    for encoding in encodings:
        try:
            with path.open("r", newline="", encoding=encoding) as handle:
                return list(csv.reader(handle))
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error:
        raise last_error
    return []


def _parse_data_value(columns: list[str], values: list[str]) -> dict[str, float] | None:
    if len(values) < len(columns):
        return None
    parsed: dict[str, float] = {}
    try:
        for column, raw_value in zip(columns, values):
            parsed[column] = float(raw_value)
    except ValueError:
        return None
    return parsed


def _metadata_float(curve: RawCurve, key: str) -> float | None:
    values = curve.metadata.get(key)
    if not values:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


def _metadata_int(curve: RawCurve, key: str) -> int | None:
    value = _metadata_float(curve, key)
    if value is None:
        return None
    return int(value)
