from __future__ import annotations

import unittest
import zipfile
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

from tft_dc_app.analysis import analyze_transfer, split_output_segments, split_transfer_segments
from tft_dc_app.database import DataStore
from tft_dc_app.export import export_processed_dataset
from tft_dc_app.models import CurveType, DeviceParameters
from tft_dc_app.parser import get_output_gate_values, parse_b1500_csv
from tft_dc_app.units import ci_to_f_per_m2, length_to_m


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.params = DeviceParameters(
            width_m=length_to_m(1000, "um"),
            length_m=length_to_m(100, "um"),
            ci_f_per_m2=ci_to_f_per_m2(10, "nF/cm^2"),
        )

    def test_parse_linear_transfer(self) -> None:
        with TemporaryDirectory() as tmp:
            path = _write_transfer_csv(Path(tmp) / "measurement.csv", vd=0.1)
            curve = parse_b1500_csv(path)
            self.assertEqual(curve.curve_type, CurveType.TRANSFER_LINEAR)
            self.assertEqual(curve.columns, ["VG", "ID", "IG"])
            self.assertGreater(len(curve.rows), 100)
            segments = split_transfer_segments(curve)
            self.assertGreaterEqual(len(segments), 2)
            result = analyze_transfer(curve, self.params)
            self.assertIn(result.status, {"ok", "warning"})
            self.assertIsNotNone(result.gm_max_s)
            self.assertIsNotNone(result.ss_v_per_dec)

    def test_parse_saturation_transfer(self) -> None:
        with TemporaryDirectory() as tmp:
            path = _write_transfer_csv(Path(tmp) / "measurement.csv", vd=1.0)
            curve = parse_b1500_csv(path)
            self.assertEqual(curve.curve_type, CurveType.TRANSFER_SATURATION)
            result = analyze_transfer(curve, self.params)
            self.assertIn(result.status, {"ok", "warning"})
            self.assertIsNotNone(result.mobility_m2_per_vs)
            self.assertIsNotNone(result.ss_v_per_dec)

    def test_parse_output_curve(self) -> None:
        with TemporaryDirectory() as tmp:
            path = _write_output_csv(Path(tmp) / "measurement.csv")
            curve = parse_b1500_csv(path)
            self.assertEqual(curve.curve_type, CurveType.OUTPUT)
            gate_values = get_output_gate_values(curve)
            self.assertEqual(gate_values, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5])
            segments = split_output_segments(curve)
            self.assertGreaterEqual(len(segments), 12)

    def test_curve_type_detection_does_not_depend_on_file_name_or_setup_title(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            samples = [
                (_write_transfer_csv(tmp_path / "measurement_0.csv", vd=0.1), CurveType.TRANSFER_LINEAR),
                (_write_transfer_csv(tmp_path / "measurement_1.csv", vd=1.0), CurveType.TRANSFER_SATURATION),
                (_write_output_csv(tmp_path / "measurement_2.csv"), CurveType.OUTPUT),
            ]
            for path, expected_type in samples:
                curve = parse_b1500_csv(path)
                self.assertEqual(curve.curve_type, expected_type)

    def test_unit_conversion(self) -> None:
        self.assertAlmostEqual(length_to_m(1, "um"), 1e-6)
        self.assertAlmostEqual(ci_to_f_per_m2(10, "nF/cm^2"), 1e-4)
        self.assertAlmostEqual(self.params.threshold_current_a, 1e-9)

    def test_export_processed_dataset_zip(self) -> None:
        with TemporaryDirectory() as tmp:
            store = DataStore(Path(tmp) / "test.sqlite3")
            batch_id = store.create_batch("batch-a")
            curve = parse_b1500_csv(_write_transfer_csv(Path(tmp) / "measurement.csv", vd=0.1))
            result = analyze_transfer(curve, self.params)
            curve_id = store.save_curve(curve, self.params, result, batch_id)
            output = Path(tmp) / "processed.zip"
            export_processed_dataset([store.get_curve(curve_id)], store.list_batches(), output)
            store.close()

            with zipfile.ZipFile(output) as archive:
                names = set(archive.namelist())
                self.assertIn("curves_summary.csv", names)
                self.assertIn("curve_points.csv", names)
                self.assertIn("device_parameters.csv", names)
                self.assertIn("batches.csv", names)
                self.assertIn("metadata.json", names)
                self.assertIn("batch-a", archive.read("curves_summary.csv").decode("utf-8-sig"))

    def test_update_curve_analysis_replaces_saved_parameters_and_results(self) -> None:
        with TemporaryDirectory() as tmp:
            store = DataStore(Path(tmp) / "test.sqlite3")
            curve = parse_b1500_csv(_write_transfer_csv(Path(tmp) / "measurement.csv", vd=0.1))
            first = analyze_transfer(curve, self.params)
            curve_id = store.save_curve(curve, self.params, first, None)
            updated_params = DeviceParameters(
                width_m=length_to_m(500, "um"),
                length_m=length_to_m(100, "um"),
                ci_f_per_m2=ci_to_f_per_m2(20, "nF/cm^2"),
                iref_factor_a=5e-8,
            )
            updated = analyze_transfer(curve, updated_params)

            store.update_curve_analysis(curve_id, updated_params, updated)
            saved = store.get_curve(curve_id)
            store.close()

            self.assertEqual(saved["params"]["width_m"], updated_params.width_m)
            self.assertEqual(saved["params"]["ci_f_per_m2"], updated_params.ci_f_per_m2)
            self.assertEqual(saved["result"]["vth_v"], updated.vth_v)


def _write_transfer_csv(path: Path, vd: float) -> Path:
    rows: list[list[object]] = [
        ["SetupTitle", "Untitled measurement"],
        ["PrimitiveTest", "I/V Sweep"],
        ["TestParameter", "Channel.VName", "VD", "VG", "VS"],
        ["TestParameter", "Channel.Func", "CONST", "VAR1", "CONST"],
        ["TestParameter", "Measurement.Bias.Source", vd, -2.5, 0],
        ["TestParameter", "Output.Graph.XAxis.Data", "VG"],
        ["DataName", "VG", "ID", "IG"],
    ]
    forward = [round(-2.5 + idx * 0.05, 10) for idx in range(101)]
    for vg in forward + list(reversed(forward)):
        current = 1e-12 + 1e-7 / (1 + 10 ** (-(vg - 0.1) * 2.5))
        rows.append(["DataValue", vg, current, 1e-13])
    _write_csv(path, rows)
    return path


def _write_output_csv(path: Path) -> Path:
    rows: list[list[object]] = [
        ["SetupTitle", "Untitled measurement"],
        ["PrimitiveTest", "I/V Sweep"],
        ["TestParameter", "Channel.VName", "VD", "VG", "VS"],
        ["TestParameter", "Channel.Func", "VAR1", "VAR2", "CONST"],
        ["TestParameter", "Measurement.Secondary.Start", 0],
        ["TestParameter", "Measurement.Secondary.Count", 6],
        ["TestParameter", "Measurement.Secondary.Step", 0.5],
        ["TestParameter", "Measurement.Bias.Source", 0, 0, 0],
        ["TestParameter", "Output.Graph.XAxis.Data", "VD"],
        ["DataName", "VD", "ID", "IG"],
    ]
    forward = [round(idx * 0.2, 10) for idx in range(11)]
    for gate_idx in range(6):
        vg = gate_idx * 0.5
        for vd in forward + list(reversed(forward)):
            rows.append(["DataValue", vd, (vg + 0.1) * vd * 1e-7, 1e-13])
    _write_csv(path, rows)
    return path


def _write_csv(path: Path, rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()
