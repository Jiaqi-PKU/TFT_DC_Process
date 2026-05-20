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


ROOT = Path(__file__).resolve().parents[1]


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.params = DeviceParameters(
            width_m=length_to_m(1000, "um"),
            length_m=length_to_m(100, "um"),
            ci_f_per_m2=ci_to_f_per_m2(10, "nF/cm^2"),
        )

    def test_parse_linear_transfer(self) -> None:
        curve = parse_b1500_csv(ROOT / "ID-VG Linear [24-443-9-2(2) ; 3_26_2025 10_56_14 PM].csv")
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
        curve = parse_b1500_csv(ROOT / "ID-VG Saturation [24-443-9-2(1) ; 3_26_2025 10_55_21 PM].csv")
        self.assertEqual(curve.curve_type, CurveType.TRANSFER_SATURATION)
        result = analyze_transfer(curve, self.params)
        self.assertIn(result.status, {"ok", "warning"})
        self.assertIsNotNone(result.mobility_m2_per_vs)
        self.assertIsNotNone(result.ss_v_per_dec)

    def test_parse_output_curve(self) -> None:
        curve = parse_b1500_csv(ROOT / "ID-VD [24-443-9-2(1) ; 3_26_2025 10_56_50 PM].csv")
        self.assertEqual(curve.curve_type, CurveType.OUTPUT)
        gate_values = get_output_gate_values(curve)
        self.assertEqual(gate_values, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5])
        segments = split_output_segments(curve)
        self.assertGreaterEqual(len(segments), 12)

    def test_curve_type_detection_does_not_depend_on_file_name_or_setup_title(self) -> None:
        samples = [
            ("ID-VG Linear [24-443-9-2(2) ; 3_26_2025 10_56_14 PM].csv", CurveType.TRANSFER_LINEAR),
            ("ID-VG Saturation [24-443-9-2(1) ; 3_26_2025 10_55_21 PM].csv", CurveType.TRANSFER_SATURATION),
            ("ID-VD [24-443-9-2(1) ; 3_26_2025 10_56_50 PM].csv", CurveType.OUTPUT),
        ]
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for idx, (source_name, expected_type) in enumerate(samples):
                source = ROOT / source_name
                target = tmp_path / f"measurement_{idx}.csv"
                with source.open("r", newline="", encoding="utf-8-sig") as input_file, target.open(
                    "w", newline="", encoding="utf-8-sig"
                ) as output_file:
                    reader = csv.reader(input_file)
                    writer = csv.writer(output_file)
                    for row in reader:
                        if row and row[0].strip() == "SetupTitle":
                            row = ["SetupTitle", "Untitled measurement"]
                        writer.writerow(row)

                curve = parse_b1500_csv(target)
                self.assertEqual(curve.curve_type, expected_type)

    def test_unit_conversion(self) -> None:
        self.assertAlmostEqual(length_to_m(1, "um"), 1e-6)
        self.assertAlmostEqual(ci_to_f_per_m2(10, "nF/cm^2"), 1e-4)
        self.assertAlmostEqual(self.params.threshold_current_a, 1e-9)

    def test_export_processed_dataset_zip(self) -> None:
        with TemporaryDirectory() as tmp:
            store = DataStore(Path(tmp) / "test.sqlite3")
            batch_id = store.create_batch("batch-a")
            curve = parse_b1500_csv(ROOT / "ID-VG Linear [24-443-9-2(2) ; 3_26_2025 10_56_14 PM].csv")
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
            curve = parse_b1500_csv(ROOT / "ID-VG Linear [24-443-9-2(2) ; 3_26_2025 10_56_14 PM].csv")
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


if __name__ == "__main__":
    unittest.main()
