"""Tests for the models derived from the three reference papers.

Author: Rajib Dash
"""

import unittest

from green_6g_ran import app_energy, energy_domains, lean_signaling


class LeanSignalingTests(unittest.TestCase):
    def test_sleep_state_needs_a_gap_longer_than_its_transition(self):
        model = lean_signaling.BSPowerModel()
        self.assertEqual(lean_signaling.gap_energy(model, 6), ("micro sleep", 330))
        self.assertEqual(lean_signaling.gap_energy(model, 50), ("light sleep", 1340))
        self.assertEqual(lean_signaling.gap_energy(model, 51), ("deep sleep", 1051))

    def test_idle_power_falls_with_signalling_period(self):
        nr = lean_signaling.idle_power(20)
        lean = lean_signaling.idle_power(160)
        # 2 ms x 280 + 1 ms x 110 active, then 17 ms light or 157 ms deep sleep.
        self.assertEqual((nr.sleep_state, nr.average_power), ("light sleep", 1185 / 20))
        self.assertEqual((lean.sleep_state, lean.average_power), ("deep sleep", 1827 / 160))
        powers = [
            lean_signaling.idle_power(period).average_power
            for period in (20, 40, 80, 160, 320, 640, 1280)
        ]
        self.assertEqual(powers, sorted(powers, reverse=True))
        self.assertGreater(powers[-1], lean_signaling.BSPowerModel().deep_sleep_power)
        with self.assertRaises(ValueError):
            lean_signaling.idle_power(2)

    def test_silent_nodes_and_traffic_load(self):
        self.assertAlmostEqual(
            lean_signaling.network_idle_power(160, 0.5), 0.5 * 1827 / 160 + 0.5
        )
        with self.assertRaises(ValueError):
            lean_signaling.network_idle_power(160, 1.5)
        total, idle_share = lean_signaling.power_at_load(0.06, 20)
        self.assertAlmostEqual(total, 0.06 * 280 + 0.94 * 59.25)
        self.assertAlmostEqual(idle_share, 0.94 * 59.25 / total)


class EnergyDomainTests(unittest.TestCase):
    def test_layered_combination(self):
        self.assertEqual(energy_domains.domain_saving("time", "low"), 0.20)
        self.assertEqual(energy_domains.domain_saving("spatial", "high"), 0.35)
        self.assertAlmostEqual(
            energy_domains.combined_saving(bound="low"), 1 - 0.80 * 0.85 * 0.80 * 0.80
        )
        self.assertAlmostEqual(
            energy_domains.combined_saving(bound="high"), 1 - 0.70 * 0.75 * 0.65 * 0.70
        )
        self.assertAlmostEqual(energy_domains.combined_saving(("time", "time")), 0.20)

        def domains_needed(bound):
            roadmap = energy_domains.layered_roadmap(bound)
            return next(
                index + 1 for index, (_, value) in enumerate(roadmap)
                if value >= energy_domains.TARGET_SAVING
            )

        self.assertEqual((domains_needed("low"), domains_needed("high")), (4, 3))

    def test_pa_efficiency_and_invalid_input(self):
        self.assertAlmostEqual(energy_domains.pa_supply_saving(0.40, 0.65), 1 - 0.40 / 0.65)
        for call in (
            lambda: energy_domains.pa_supply_saving(0.0, 0.5),
            lambda: energy_domains.domain_saving("orbit"),
            lambda: energy_domains.domain_saving("time", "mid"),
        ):
            with self.assertRaises(ValueError):
                call()


class ApplicationEnergyTests(unittest.TestCase):
    def setUp(self):
        self.gnb = app_energy.NodeMeasurement(
            "gNB", 6000.0, 1_000_000, {"video": 500_000, "sensor": 100_000}
        )
        self.upf = app_energy.NodeMeasurement(
            "UPF", 9000.0, 1_500_000, {"video": 500_000, "sensor": 100_000}
        )

    def test_energy_is_shared_by_packet_count(self):
        self.assertEqual(
            app_energy.attribute_energy(self.gnb), {"video": 3000.0, "sensor": 600.0}
        )
        totals = app_energy.application_energy([self.gnb, self.upf])
        self.assertEqual(totals, {"video": 6000.0, "sensor": 1200.0})

    def test_scaling_factor_shifts_energy_without_creating_any(self):
        shares = app_energy.attribute_energy(self.gnb, {"video": 2.0})
        self.assertAlmostEqual(shares["video"], 4000.0)
        self.assertAlmostEqual(shares["sensor"], 400.0)
        self.assertLess(sum(shares.values()), self.gnb.dynamic_energy_j)
        with self.assertRaises(ValueError):
            app_energy.attribute_energy(self.gnb, {"video": 0})
        with self.assertRaises(ValueError):
            app_energy.NodeMeasurement("gNB", 1.0, 10, {"video": 11})

    def test_carbon_and_telemetry_overhead_against_published_values(self):
        for joules, _, reported in app_energy.PAPER_RESULTS.values():
            grams = app_energy.carbon_grams(joules, app_energy.TESTBED_MIX_G_PER_KWH)
            self.assertAlmostEqual(grams, joules / 3.6e6 * 258.6)
            self.assertAlmostEqual(grams / reported, 1.0, delta=0.02)
        per_packet, per_payload = app_energy.telemetry_overhead()
        self.assertAlmostEqual(per_packet, 0.1183, delta=0.0002)
        self.assertAlmostEqual(per_payload, 0.1402, delta=0.0002)


if __name__ == "__main__":
    unittest.main()
