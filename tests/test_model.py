import unittest

import numpy as np

from urban_microclimate.config import SimulationConfig
from urban_microclimate.domain import generate_synthetic_domain
from urban_microclimate.model import UrbanMicroclimateModel


class ModelTests(unittest.TestCase):
    def test_temperature_and_evaporation_outputs_are_finite(self):
        config = SimulationConfig.from_dict(
            {
                "seed": 5,
                "grid": {"nx": 7, "ny": 7, "nz": 5, "dx_m": 30, "dy_m": 30, "dz_m": 10},
                "time": {"value": 2, "unit": "minute", "steps": 3},
                "inputs": {"wind_m_s": [0.2, 0.0, 0.0]},
            }
        )
        domain = generate_synthetic_domain(config)
        result = UrbanMicroclimateModel(config, domain).run()
        self.assertEqual(len(result.metrics), 4)
        self.assertTrue(np.all(np.isfinite(domain.air_temperature_c[domain.air])))
        self.assertTrue(np.all((domain.relative_humidity[domain.air] >= 0.02) & (domain.relative_humidity[domain.air] <= 1)))
        self.assertGreater(result.metrics[-1]["cumulative_evaporation_mean_kg_m2"], 0)
        self.assertGreater(result.metrics[-1]["air_temperature_mean_c"], -50)
        self.assertLess(result.metrics[-1]["air_temperature_mean_c"], 80)


if __name__ == "__main__":
    unittest.main()
