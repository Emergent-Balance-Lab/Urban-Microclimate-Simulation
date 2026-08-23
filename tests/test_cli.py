import json
from pathlib import Path
import tempfile
import unittest

from urban_microclimate.artifacts import sha256_file
from urban_microclimate.cli import execute
from urban_microclimate.service import read_result_metadata


class CliArtifactTests(unittest.TestCase):
    def test_run_writes_complete_hashed_evidence_bundle(self):
        config = {
            "name": "test",
            "seed": 11,
            "grid": {"nx": 6, "ny": 6, "nz": 4, "dx_m": 40, "dy_m": 40, "dz_m": 10},
            "time": {"value": 1, "unit": "minute", "steps": 2},
            "inputs": {"wind_m_s": [0.1, 0.0, 0.0]},
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            run_dir = execute(config_path, root / "runs")
            manifest = read_result_metadata(root / "runs", run_dir.name)
            self.assertEqual(manifest["status"], "COMPLETE")
            self.assertIsNone(manifest["failure_reason"])
            self.assertEqual(manifest["seed"], 11)
            self.assertEqual(len(manifest["config_sha256"]), 64)
            self.assertEqual(len(manifest["input_sha256"]), 64)
            self.assertGreaterEqual(len(manifest["evidence_index"]), 6)
            for item in manifest["evidence_index"]:
                artifact = run_dir / item["path"]
                self.assertTrue(artifact.is_file())
                self.assertEqual(sha256_file(artifact), item["sha256"])

    def test_result_reader_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            read_result_metadata(Path("runs"), "../secret")

    def test_invalid_config_still_preserves_failed_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "bad.json"
            config_path.write_text('{"time": {"unit": "week"}}', encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                execute(config_path, root / "runs")
            run_dir = caught.exception.run_dir
            manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "FAILED")
            self.assertIn("time.unit", manifest["failure_reason"])
            self.assertEqual(len(manifest["source_config_sha256"]), 64)
            self.assertIsNone(manifest["input_sha256"])


if __name__ == "__main__":
    unittest.main()
