import unittest

from urban_microclimate.config import SimulationConfig


class ConfigTests(unittest.TestCase):
    def test_minute_hour_day_are_supported_with_substeps(self):
        counts = []
        for unit in ("minute", "hour", "day"):
            config = SimulationConfig.from_dict(
                {
                    "time": {"value": 1, "unit": unit, "steps": 1},
                    "inputs": {"wind_m_s": [0.2, 0.0, 0.0]},
                    "grid": {"dx_m": 100.0, "dy_m": 100.0, "dz_m": 20.0},
                }
            )
            report = config.stability_report()
            self.assertLessEqual(report["advection_cfl"], config.physics.cfl_limit)
            counts.append(report["internal_substeps"])
        self.assertLessEqual(counts[0], counts[1])
        self.assertLess(counts[1], counts[2])

    def test_unstable_step_is_rejected_when_substeps_disabled(self):
        config = SimulationConfig.from_dict(
            {"time": {"value": 1, "unit": "day", "steps": 1, "auto_substep": False}}
        )
        with self.assertRaisesRegex(ValueError, "unstable"):
            config.stability_report()

    def test_unknown_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown"):
            SimulationConfig.from_dict({"mystery": 1})


if __name__ == "__main__":
    unittest.main()
