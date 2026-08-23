import unittest

import numpy as np

from urban_microclimate.config import SimulationConfig
from urban_microclimate.domain import generate_synthetic_domain, hash_arrays


class DomainTests(unittest.TestCase):
    def test_synthetic_inputs_are_reproducible_and_voxelized(self):
        config = SimulationConfig.from_dict({"seed": 123, "grid": {"nx": 8, "ny": 7, "nz": 5}})
        first = generate_synthetic_domain(config)
        second = generate_synthetic_domain(config)
        self.assertEqual(hash_arrays(first.arrays_for_hash())[0], hash_arrays(second.arrays_for_hash())[0])
        self.assertEqual(first.air.shape, (5, 7, 8))
        self.assertTrue(np.all(first.air == ~first.solid))
        self.assertEqual(np.count_nonzero(first.surface, axis=0).max(), 1)
        self.assertGreater(np.count_nonzero(first.surface), 0)

    def test_seed_changes_building_input_hash(self):
        one = generate_synthetic_domain(SimulationConfig.from_dict({"seed": 1}))
        two = generate_synthetic_domain(SimulationConfig.from_dict({"seed": 2}))
        self.assertNotEqual(hash_arrays(one.arrays_for_hash())[0], hash_arrays(two.arrays_for_hash())[0])


if __name__ == "__main__":
    unittest.main()
