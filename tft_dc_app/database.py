from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import AnalysisResult, CurveType, DeviceParameters, RawCurve


class DataStore:
    def __init__(self, db_path: str | Path = "tft_dc_data.sqlite3") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.db_path)
        self.connection.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self.connection.close()

    def create_batch(self, name: str) -> int:
        cursor = self.connection.execute("INSERT INTO batches(name) VALUES (?)", (name,))
        self.connection.commit()
        return int(cursor.lastrowid)

    def update_batch(self, batch_id: int, name: str) -> None:
        self.connection.execute("UPDATE batches SET name=? WHERE id=?", (name, batch_id))
        self.connection.commit()

    def delete_batch(self, batch_id: int) -> None:
        self.connection.execute("UPDATE curves SET batch_id=NULL WHERE batch_id=?", (batch_id,))
        self.connection.execute("DELETE FROM batches WHERE id=?", (batch_id,))
        self.connection.commit()

    def list_batches(self) -> list[sqlite3.Row]:
        return list(self.connection.execute("SELECT id, name, created_at FROM batches ORDER BY name"))

    def save_curve(self, curve: RawCurve, params: DeviceParameters, result: AnalysisResult, batch_id: int | None) -> int:
        existing = self.connection.execute(
            "SELECT id, message FROM curves WHERE file_path=?",
            (str(curve.file_path),),
        ).fetchone()
        payload = (
            str(curve.file_path),
            curve.file_path.name,
            curve.setup_title,
            curve.curve_type.value,
            batch_id,
            json.dumps(curve.columns),
            json.dumps(curve.rows),
            json.dumps(curve.metadata),
            json.dumps(asdict(params)),
            json.dumps(asdict(result)),
            result.vth_v,
            result.gm_max_s,
            result.gm_at_vg_v,
            result.mobility_m2_per_vs,
            result.mobility_cm2_per_vs,
            result.ss_v_per_dec,
            result.vd_v,
            result.status,
            "" if existing is None else existing["message"],
            curve.imported_at,
        )
        if existing:
            curve_id = int(existing["id"])
            self.connection.execute(
                """
                UPDATE curves SET file_name=?, setup_title=?, curve_type=?, batch_id=?,
                columns_json=?, rows_json=?, metadata_json=?, params_json=?, result_json=?,
                vth_v=?, gm_max_s=?, gm_at_vg_v=?, mobility_m2_per_vs=?, mobility_cm2_per_vs=?,
                ss_v_per_dec=?, vd_v=?, status=?, message=?, imported_at=? WHERE id=?
                """,
                payload[1:] + (curve_id,),
            )
        else:
            cursor = self.connection.execute(
                """
                INSERT INTO curves(
                    file_path, file_name, setup_title, curve_type, batch_id, columns_json,
                    rows_json, metadata_json, params_json, result_json, vth_v, gm_max_s,
                    gm_at_vg_v, mobility_m2_per_vs, mobility_cm2_per_vs, ss_v_per_dec, vd_v, status,
                    message, imported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                payload,
            )
            curve_id = int(cursor.lastrowid)
        self.connection.commit()
        return curve_id

    def set_curve_batch(self, curve_ids: list[int], batch_id: int | None) -> None:
        self.connection.executemany(
            "UPDATE curves SET batch_id=? WHERE id=?",
            [(batch_id, curve_id) for curve_id in curve_ids],
        )
        self.connection.commit()

    def update_curve_analysis(self, curve_id: int, params: DeviceParameters, result: AnalysisResult) -> None:
        self.connection.execute(
            """
            UPDATE curves SET params_json=?, result_json=?, vth_v=?, gm_max_s=?, gm_at_vg_v=?,
            mobility_m2_per_vs=?, mobility_cm2_per_vs=?, ss_v_per_dec=?, vd_v=?, status=?
            WHERE id=?
            """,
            (
                json.dumps(asdict(params)),
                json.dumps(asdict(result)),
                result.vth_v,
                result.gm_max_s,
                result.gm_at_vg_v,
                result.mobility_m2_per_vs,
                result.mobility_cm2_per_vs,
                result.ss_v_per_dec,
                result.vd_v,
                result.status,
                curve_id,
            ),
        )
        self.connection.commit()

    def update_curve_message(self, curve_id: int, message: str) -> None:
        self.connection.execute("UPDATE curves SET message=? WHERE id=?", (message, curve_id))
        self.connection.commit()

    def delete_curves(self, curve_ids: list[int]) -> None:
        self.connection.executemany("DELETE FROM curves WHERE id=?", [(curve_id,) for curve_id in curve_ids])
        self.connection.commit()

    def list_curves(self, batch_id: int | None = None, curve_type: CurveType | None = None, text: str = "") -> list[sqlite3.Row]:
        clauses: list[str] = []
        params: list[Any] = []
        if batch_id is not None:
            clauses.append("curves.batch_id=?")
            params.append(batch_id)
        if curve_type is not None and curve_type != CurveType.UNKNOWN:
            clauses.append("curves.curve_type=?")
            params.append(curve_type.value)
        if text:
            clauses.append("(curves.file_name LIKE ? OR curves.setup_title LIKE ?)")
            params.extend([f"%{text}%", f"%{text}%"])
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        return list(
            self.connection.execute(
                f"""
                SELECT curves.*, batches.name AS batch_name
                FROM curves
                LEFT JOIN batches ON batches.id = curves.batch_id
                {where}
                ORDER BY curves.id ASC
                """,
                params,
            )
        )

    def get_curve(self, curve_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            """
            SELECT curves.*, batches.name AS batch_name
            FROM curves
            LEFT JOIN batches ON batches.id = curves.batch_id
            WHERE curves.id=?
            """,
            (curve_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Curve {curve_id} not found")
        data = dict(row)
        data["columns"] = json.loads(data["columns_json"])
        data["rows"] = json.loads(data["rows_json"])
        data["metadata"] = json.loads(data["metadata_json"])
        data["params"] = json.loads(data["params_json"])
        data["result"] = json.loads(data["result_json"])
        if data["result"].get("mobility_cm2_per_vs") is None and data["result"].get("mobility_m2_per_vs") is not None:
            data["result"]["mobility_cm2_per_vs"] = data["result"]["mobility_m2_per_vs"] * 1e4
        if data["result"].get("ss_v_per_dec") is None:
            data["result"]["ss_v_per_dec"] = data.get("ss_v_per_dec")
        return data

    def _init_schema(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS curves (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT NOT NULL UNIQUE,
                file_name TEXT NOT NULL,
                setup_title TEXT NOT NULL,
                curve_type TEXT NOT NULL,
                batch_id INTEGER REFERENCES batches(id) ON DELETE SET NULL,
                columns_json TEXT NOT NULL,
                rows_json TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                params_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                vth_v REAL,
                gm_max_s REAL,
                gm_at_vg_v REAL,
                mobility_m2_per_vs REAL,
                mobility_cm2_per_vs REAL,
                ss_v_per_dec REAL,
                vd_v REAL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                imported_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(curves)")
        }
        if "ss_v_per_dec" not in columns:
            self.connection.execute("ALTER TABLE curves ADD COLUMN ss_v_per_dec REAL")
        self.connection.commit()
