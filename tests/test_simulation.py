#!/usr/bin/env python3

"""Tests for the traffic-aware sleep simulation (green_6g_ran.simulation).

Author: Rajib Dash
"""

import itertools
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran import simulation


class SimulationTests(unittest.TestCase):
    """Slot mechanics, traffic accounting, learning and delay of the sleep model."""

    def test_sleep_defers_both_directions(self):
        """A slot with both nodes asleep serves nothing and costs only sleep energy.

        Sleep energy is 0.2 for the gNB and 0.05 for the UE.
        """
        remaining, served, gnb_energy, ue_energy = simulation.step([2, 1], 0)
        self.assertEqual(remaining, [2, 1])
        self.assertEqual(served, [0, 0])
        self.assertEqual((gnb_energy, ue_energy), (0.2, 0.05))

    def test_both_ends_must_be_awake(self):
        """Packets are served only when the gNB and the UE are both awake.

        Actions 1 and 2 wake one node only; action 3 wakes both and serves one
        packet per direction.
        """
        for action in (1, 2):
            self.assertEqual(simulation.step([1, 1], action)[1], [0, 0])
        self.assertEqual(simulation.step([2, 1], 3)[:2], ([1, 0], [1, 1]))

    def test_evaluation_conserves_packets_and_reuses_traffic(self):
        """Offered packets equal delivered plus queued, and a seed fixes the traffic.

        Always-on and always-asleep policies see identical arrivals; the
        sleeping policy delivers nothing.
        """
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
        """Training twice with one seed gives identical Q-tables."""
        self.assertEqual(
            simulation.train(seed=7, episodes=5, slots=20),
            simulation.train(seed=7, episodes=5, slots=20),
        )

    def test_learned_policy_compared_with_baseline(self):
        """The learned policy delivers the same traffic as always-on with less energy.

        Both are evaluated on the same unseen traffic seed.
        """
        baseline = simulation.evaluate(lambda _: 3)
        learned = simulation.evaluate(simulation.greedy(simulation.train()))
        self.assertEqual(learned["offered"], baseline["offered"])
        self.assertEqual(learned["delivered"], baseline["delivered"])
        self.assertLess(
            learned["gnb_energy"] + learned["ue_energy"],
            baseline["gnb_energy"] + baseline["ue_energy"],
        )

    def test_delay_wake_ups_and_wake_energy_are_accounted(self):
        """Delay is the number of slots a packet waited; each wake-up is charged once.

        Fixed traffic: a downlink packet in slot 0 and an uplink packet in
        slot 2.  The policy sleeps in slots 0-1 and is awake in slots 2-3, so
        the downlink packet waits 2 slots, the uplink packet 0, and each node
        wakes once.  Energy by hand: gNB 0.2 + 0.2 + (2.75 + 1.0) + 2.0;
        UE 0.05 + 0.05 + (1.1 + 0.3) + 0.7.
        """
        arrivals = [(1, 0), (0, 0), (0, 1), (0, 0)]
        actions = itertools.chain([0, 0, 3, 3])
        with mock.patch.object(simulation, "traffic", lambda seed, slots: iter(arrivals)):
            result = simulation.evaluate(lambda _: next(actions), wake_cost=(1.0, 0.3))
        self.assertEqual(result["delivered"], [1, 1])
        self.assertEqual(result["mean_delay"], [2.0, 0.0])
        self.assertEqual(result["max_delay"], [2, 0])
        self.assertEqual(result["wake_ups"], [1, 1])
        self.assertAlmostEqual(result["gnb_energy"], 6.15)
        self.assertAlmostEqual(result["ue_energy"], 2.2)

    def test_wake_cost_extends_the_observation(self):
        """With a wake-up cost the agent also observes which nodes were awake.

        The Q-table grows from 9 queue states to 9 x 4 states.
        """
        plain = simulation.train(seed=3, episodes=2, slots=20)
        costed = simulation.train(seed=3, episodes=2, slots=20, wake_cost=(1.0, 0.3))
        self.assertEqual({len(key) for key in plain}, {2})
        self.assertEqual(len(plain), 9)
        self.assertEqual({len(key) for key in costed}, {4})
        self.assertEqual(len(costed), 36)
        self.assertEqual(simulation.observe([5, 0], 1, True), (2, 0, 0, 1))


if __name__ == "__main__":
    unittest.main()
