from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any, Iterable

from .analysis import split_output_segments, split_transfer_segments
from .models import CurveType, RawCurve


def export_curve_rows(curves: list[dict[str, Any]], path: str | Path) -> None:
    output_path = Path(path)
    fieldnames = [
        "curve_id",
        "file_name",
        "curve_type",
        "batch_name",
        "segment",
        "direction",
        "bias_v",
        "x_name",
        "x",
        "id",
        "ig",
    ]
    with output_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(_iter_curve_point_rows(curves))


def export_processed_dataset(curves: list[dict[str, Any]], batches: Iterable[Any], path: str | Path) -> None:
    output_path = Path(path)
    if output_path.suffix.lower() != ".zip":
        output_path = output_path.with_suffix(".zip")

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("curves_summary.csv", _csv_text(_summary_fields(), _iter_summary_rows(curves)))
        archive.writestr("curve_points.csv", _csv_text(_point_fields(), _iter_curve_point_rows(curves)))
        archive.writestr("device_parameters.csv", _csv_text(_parameter_fields(), _iter_parameter_rows(curves)))
        archive.writestr("batches.csv", _csv_text(_batch_fields(), _iter_batch_rows(batches)))
        archive.writestr("metadata.json", json.dumps(_iter_metadata(curves), ensure_ascii=False, indent=2))


def _summary_fields() -> list[str]:
    return [
        "curve_id",
        "file_name",
        "file_path",
        "setup_title",
        "curve_type",
        "batch_id",
        "batch_name",
        "imported_at",
        "vth_v",
        "gm_max_s",
        "gm_at_vg_v",
        "mobility_m2_per_vs",
        "mobility_cm2_per_vs",
        "ss_mV_per_dec",
        "vd_v",
        "status",
        "message",
    ]


def _point_fields() -> list[str]:
    return [
        "curve_id",
        "file_name",
        "curve_type",
        "batch_name",
        "segment",
        "direction",
        "bias_v",
        "x_name",
        "x",
        "id",
        "ig",
    ]


def _parameter_fields() -> list[str]:
    return ["curve_id", "file_name", "width_m", "length_m", "ci_f_per_m2", "iref_factor_a", "iref_a"]


def _batch_fields() -> list[str]:
    return ["batch_id", "name", "created_at"]


def _iter_summary_rows(curves: list[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for curve in curves:
        result = curve["result"]
        yield {
            "curve_id": curve["id"],
            "file_name": curve["file_name"],
            "file_path": curve["file_path"],
            "setup_title": curve["setup_title"],
            "curve_type": curve["curve_type"],
            "batch_id": curve.get("batch_id") or "",
            "batch_name": curve.get("batch_name") or "",
            "imported_at": curve["imported_at"],
            "vth_v": result.get("vth_v"),
            "gm_max_s": result.get("gm_max_s"),
            "gm_at_vg_v": result.get("gm_at_vg_v"),
            "mobility_m2_per_vs": result.get("mobility_m2_per_vs"),
            "mobility_cm2_per_vs": result.get("mobility_cm2_per_vs"),
            "ss_mV_per_dec": result.get("ss_v_per_dec") * 1000 if result.get("ss_v_per_dec") is not None else None,
            "vd_v": result.get("vd_v"),
            "status": result.get("status"),
            "message": curve.get("message") or "",
        }


def _iter_curve_point_rows(curves: list[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for curve in curves:
        raw = _raw_curve_from_db(curve)
        if raw.curve_type == CurveType.OUTPUT:
            segments = split_output_segments(raw)
        elif raw.curve_type in {CurveType.TRANSFER_LINEAR, CurveType.TRANSFER_SATURATION}:
            segments = split_transfer_segments(raw)
        else:
            segments = []

        if not segments:
            x_name = "VG" if "VG" in curve["columns"] else "VD" if "VD" in curve["columns"] else ""
            rows = [("", "", "", x_name, row) for row in curve["rows"]]
        else:
            rows = [
                (segment.label, segment.direction.value, segment.bias_value, segment.x_name, row)
                for segment in segments
                for row in segment.rows
            ]

        for segment_label, direction, bias, x_name, row in rows:
            yield {
                "curve_id": curve["id"],
                "file_name": curve["file_name"],
                "curve_type": curve["curve_type"],
                "batch_name": curve.get("batch_name") or "",
                "segment": segment_label,
                "direction": direction,
                "bias_v": bias if bias is not None else "",
                "x_name": x_name,
                "x": row.get(x_name, "") if x_name else "",
                "id": row.get("ID", ""),
                "ig": row.get("IG", ""),
            }


def _iter_parameter_rows(curves: list[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for curve in curves:
        params = curve["params"]
        width = params.get("width_m")
        length = params.get("length_m")
        factor = params.get("iref_factor_a")
        iref = ""
        if width and length and factor is not None:
            iref = factor * width / length
        yield {
            "curve_id": curve["id"],
            "file_name": curve["file_name"],
            "width_m": width,
            "length_m": length,
            "ci_f_per_m2": params.get("ci_f_per_m2"),
            "iref_factor_a": factor,
            "iref_a": iref,
        }


def _iter_batch_rows(batches: Iterable[Any]) -> Iterable[dict[str, Any]]:
    for batch in batches:
        yield {
            "batch_id": batch["id"],
            "name": batch["name"],
            "created_at": batch["created_at"],
        }


def _iter_metadata(curves: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema": "tft_dc_processed_export_v1",
        "curve_count": len(curves),
        "curves": [
            {
                "curve_id": curve["id"],
                "file_name": curve["file_name"],
                "metadata": curve["metadata"],
                "columns": curve["columns"],
            }
            for curve in curves
        ],
    }


def _csv_text(fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return "\ufeff" + buffer.getvalue()


def _raw_curve_from_db(data: dict[str, Any]) -> RawCurve:
    return RawCurve(
        file_path=Path(data["file_path"]),
        setup_title=data["setup_title"],
        curve_type=CurveType(data["curve_type"]),
        columns=data["columns"],
        rows=data["rows"],
        metadata=data["metadata"],
        imported_at=data["imported_at"],
    )
