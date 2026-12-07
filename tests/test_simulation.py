#!/usr/bin/env python3

"""
AUTHOR: Rajib Dash
DESCRIPTION: Unit test code of simulation.py
"""

import unittest
from green_6g_ran import simulation

class SimulationTests(unittest.TestCase):
    def test_sleep_defers_both_directions(self):
        remaining, served, gnb_energy, ue_energy = simulation.step([2, 1], 0)
        self.assertEqual(remaining, [2, 1])
        self.assertEqual(served, [0, 0])
        self.assertEqual((gnb_energy, ue_energy), (0.2, 0.05))

    def test_both_ends_must_be_awake(self):
        for action in (1, 2):
            self.assertEqual(simulation.step([1, 1], action)[1], [0, 0])
        self.assertEqual(simulation.step([2, 1], 3)[:2], ([1, 0], [1, 1]))

    def test_evaluation_conserves_packets_and_reuses_traffic(self):
        baseline = simulation.evaluate(lambda _: 3, seed=42, slots=100)
        sleeping = simulation.evaluate(lambda _: 0, seed=42, slots=100)
        self.assertEqual(baseline["offered"], sleeping["offered"])
        for result in (baseline, sleeping):
            for offered, delivered, queued in zip(
                result["offered"], result["delivered"], result["queued"]
            ):
                self.assertEqual(offered, delivered + queued)
        self.assertEqual(sleeping["delivered"], [0, 0])

    def test_training_is_reproducible(self):
        self.assertEqual(
            simulation.train(seed=7, episodes=5, slots=20),
            simulation.train(seed=7, episodes=5, slots=20),
        )

    def test_learned_policy_compared_with_baseline(self):
        q = simulation.train()
        baseline = simulation.evaluate(lambda _: 3)
        learned = simulation.evaluate(
            lambda s: max(range(len(simulation.ACTIONS)), key=lambda a: q[s][a])
        )
        self.assertEqual(learned["offered"], baseline["offered"])
        self.assertEqual(learned["delivered"], baseline["delivered"])
        self.assertLess(
            learned["gnb_energy"] + learned["ue_energy"],
            baseline["gnb_energy"] + baseline["ue_energy"],
        )


if __name__ == "__main__":
    unittest.main()
