#!/usr/bin/env python3

"""Tests for the models derived from the reference papers and 3GPP study reports.

Author: Rajib Dash

Expected values are hand calculations from the published parameters:
TR 38.864 clause 5.1 (base station), TR 38.840 clause 8.1 (UE), Table 5 of
the survey, and Section 3 of the application-energy paper.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran import app_energy, bs_power, energy_domains, lean_signaling, metrics, ue_power


class BSPowerTests(unittest.TestCase):
    """Scaling of base-station power and choice of sleep state and configuration."""

    def setUp(self):
        """Use the default model: TR 38.864 Category 1, Set 1."""
        self.model = bs_power.BSPowerModel()

    def test_active_power_scales_with_antennas_bandwidth_and_psd(self):
        """Downlink power follows P3 + s_a (A D + s_f s_p (1 - A) D) with D = 225.

        P3 = 55, P4 = 280, A = 0.4, so the antenna part is 90 and the
        power-amplifier part 135.
        """
        self.assertEqual(self.model.dl_power(), 280.0)
        self.assertAlmostEqual(self.model.dl_power(antennas=0.5), 167.5)
        self.assertAlmostEqual(self.model.dl_power(bandwidth=0.5), 212.5)
        self.assertAlmostEqual(self.model.dl_power(0.25, 0.5, 0.5), 55 + 0.25 * (90 + 0.25 * 135))
        self.assertAlmostEqual(self.model.ul_power(0.5), 82.5)
        self.assertAlmostEqual(self.model.carriers_power(280.0, 3), 280 * 2.4)
        for call in (lambda: self.model.dl_power(antennas=0.0), lambda: self.model.dl_power(psd=1.5),
                     lambda: self.model.ul_power(2.0), lambda: self.model.carriers_power(280.0, 0)):
            with self.assertRaises(ValueError):
                call()

    def test_reduced_pa_efficiency_applies_below_half_load(self):
        """The two-value efficiency factor 0.76 raises the PA part when s_f s_p < 0.5."""
        model = bs_power.BSPowerModel(reduced_pa_efficiency=True)
        self.assertAlmostEqual(model.dl_power(bandwidth=0.25), 55 + 90 + 0.25 / 0.76 * 135)
        self.assertAlmostEqual(model.dl_power(bandwidth=0.5), 212.5)

    def test_sleep_state_needs_a_gap_longer_than_its_transition(self):
        """A sleep state is used only for gaps longer than its transition time.

        Light sleep needs more than 6 ms and deep sleep more than 50 ms.
        Energy is power x gap plus the transition energy (90 and 1000).
        """
        self.assertEqual(bs_power.gap_energy(self.model, 6), ("micro sleep", 330))
        self.assertEqual(bs_power.gap_energy(self.model, 50), ("light sleep", 1340))
        self.assertEqual(bs_power.gap_energy(self.model, 51), ("deep sleep", 1051))

    def test_latency_bound_limits_sleep_depth(self):
        """A wake-up bound excludes sleep states with a longer transition time."""
        self.assertEqual(bs_power.gap_energy(self.model, 157, 10)[0], "light sleep")
        self.assertEqual(bs_power.gap_energy(self.model, 157, 0), ("micro sleep", 157 * 55))

    def test_best_configuration_meets_the_capacity_at_lowest_power(self):
        """The cheapest setting with antennas x bandwidth >= demand is chosen.

        For a quarter of the capacity, a quarter of the antennas at full
        bandwidth (111.25) beats half of each (133.75) and full antennas at a
        quarter of the bandwidth (178.75).
        """
        self.assertEqual(bs_power.best_configuration(self.model, 0.25), (0.25, 1.0, 111.25))
        self.assertEqual(bs_power.best_configuration(self.model, 0.6), (1.0, 1.0, 280.0))
        with self.assertRaises(ValueError):
            bs_power.best_configuration(self.model, 0.0)


class LeanSignalingTests(unittest.TestCase):
    """Idle-cell power against period, node share, latency bound, demand and load."""

    def test_idle_power_falls_with_signalling_period(self):
        """Average idle power equals the hand calculation and falls with the period.

        Active energy is 2 ms x 280 + 1 ms x 110 = 670, followed by 17 ms of
        light sleep (20 ms period) or 157 ms of deep sleep (160 ms period).
        """
        nr = lean_signaling.idle_power(20)
        lean = lean_signaling.idle_power(160)
        self.assertEqual((nr.sleep_state, nr.average_power), ("light sleep", 1185 / 20))
        self.assertEqual((lean.sleep_state, lean.average_power), ("deep sleep", 1827 / 160))
        powers = [
            lean_signaling.idle_power(period).average_power
            for period in (20, 40, 80, 160, 320, 640, 1280)
        ]
        self.assertEqual(powers, sorted(powers, reverse=True))
        self.assertGreater(powers[-1], bs_power.BSPowerModel().deep_sleep_power)
        with self.assertRaises(ValueError):
            lean_signaling.idle_power(2)

    def test_latency_bound_and_on_demand_signalling(self):
        """A latency bound raises idle power; unrequested bursts lower it.

        With a 10 ms bound a 160 ms period uses light sleep
        (670 + 157 x 25 + 90); with 1 ms only micro sleep is left.  With no
        request the cell only listens: 110 + 19 x 25 + 90 over 20 ms.
        """
        self.assertAlmostEqual(lean_signaling.idle_power(160, max_wake_ms=10).average_power, 4685 / 160)
        self.assertAlmostEqual(lean_signaling.idle_power(160, max_wake_ms=1).average_power, 9305 / 160)
        self.assertAlmostEqual(lean_signaling.idle_power(20, max_wake_ms=1).average_power, 1605 / 20)
        self.assertAlmostEqual(lean_signaling.idle_power(20, dl_probability=0.0).average_power, 33.75)
        self.assertAlmostEqual(lean_signaling.idle_power(20, dl_probability=0.5).average_power, 46.5)
        with self.assertRaises(ValueError):
            lean_signaling.idle_power(20, dl_probability=1.1)

    def test_silent_nodes_and_traffic_load(self):
        """Silent nodes sit in deep sleep; load adds active power to the idle part."""
        self.assertAlmostEqual(
            lean_signaling.network_idle_power(160, 0.5), 0.5 * 1827 / 160 + 0.5
        )
        with self.assertRaises(ValueError):
            lean_signaling.network_idle_power(160, 1.5)
        total, idle_share = lean_signaling.power_at_load(0.06, 20)
        self.assertAlmostEqual(total, 0.06 * 280 + 0.94 * 59.25)
        self.assertAlmostEqual(idle_share, 0.94 * 59.25 / total)
        self.assertAlmostEqual(
            lean_signaling.power_at_load(0.5, 20, antennas=0.5)[0], 0.5 * 167.5 + 0.5 * 59.25
        )

    def test_daily_saving_is_bounded_by_the_idle_saving(self):
        """Over a loaded day the saving is positive but below the zero-load saving."""
        idle_saving = 1 - (1827 / 160) / 59.25
        self.assertEqual(lean_signaling.daily_saving(20), 0.0)
        self.assertAlmostEqual(lean_signaling.daily_saving(160, profile=[0.0]), idle_saving)
        self.assertTrue(0.0 < lean_signaling.daily_saving(160) < idle_saving)


class EnergyDomainTests(unittest.TestCase):
    """The survey what-if and the physical four-domain evaluation."""

    def test_layered_combination(self):
        """Domains multiply the remaining energy; the target needs four or three domains.

        Largest low-bound savings per domain are 20%, 15%, 20% and 20%; the
        high bounds are 30%, 25%, 35% and 30%.
        """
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
        """PA supply saving is 1 - old/new efficiency; bad input is rejected."""
        self.assertAlmostEqual(energy_domains.pa_supply_saving(0.40, 0.65), 1 - 0.40 / 0.65)
        for call in (
            lambda: energy_domains.pa_supply_saving(0.0, 0.5),
            lambda: energy_domains.domain_saving("orbit"),
            lambda: energy_domains.domain_saving("time", "mid"),
        ):
            with self.assertRaises(ValueError):
                call()

    def test_physical_domain_contributions(self):
        """Each domain lowers power and all together give the lowest power.

        At 6% utilisation the baseline is 0.06 x 280 + 0.94 x 80.25 and the
        combined case 0.06 x 94.375 + 0.94 x 11.41875, where 94.375 is a
        quarter of the antennas with halved PSD.
        """
        rows = energy_domains.domain_contributions(0.06)
        powers = [power for _, power in rows]
        self.assertAlmostEqual(powers[0], 0.06 * 280 + 0.94 * 80.25)
        self.assertAlmostEqual(powers[-1], 0.06 * 94.375 + 0.94 * 1827 / 160)
        self.assertTrue(all(power < powers[0] for power in powers[1:]))
        self.assertEqual(min(powers), powers[-1])


class UEPowerTests(unittest.TestCase):
    """UE power under DRX, the wake-up signal and a narrow monitoring BWP."""

    def test_bwp_scaling(self):
        """PDCCH-only power scales as 0.4 + 0.6 (X - 20) / 80 for the defined bandwidths."""
        self.assertAlmostEqual(ue_power.bwp_scaling(20), 0.4)
        self.assertAlmostEqual(ue_power.bwp_scaling(100), 1.0)
        self.assertAlmostEqual(ue_power.bwp_scaling(10), 0.325)
        with self.assertRaises(ValueError):
            ue_power.bwp_scaling(30)

    def test_power_without_traffic_matches_hand_calculation(self):
        """With no traffic the average power is the duty cycle of each configuration.

        Per 160 ms cycle: DRX is 8 slots x 100 plus 152 ms deep sleep
        (152 + 450); the wake-up signal leaves 1 slot x 100 plus 159 ms
        (159 + 450); a 20 MHz monitoring BWP scales that slot to 40.
        """
        run = lambda config: ue_power.simulate(config, 0.0, slots=1600).average_power
        self.assertAlmostEqual(run(ue_power.CONTINUOUS), 100.0)
        self.assertAlmostEqual(run(ue_power.DRXConfig()), (800 + 602) / 160)
        self.assertAlmostEqual(run(ue_power.DRXConfig(wake_up_signal=True)), (100 + 609) / 160)
        self.assertAlmostEqual(
            run(ue_power.DRXConfig(wake_up_signal=True, monitoring_bwp_mhz=20)), (40 + 609) / 160
        )

    def test_drx_trades_delay_for_power(self):
        """DRX lowers power and adds delay; the same seed gives the same result."""
        continuous = ue_power.simulate(ue_power.CONTINUOUS, 0.01, slots=20000, seed=2)
        drx = ue_power.simulate(ue_power.DRXConfig(), 0.01, slots=20000, seed=2)
        self.assertEqual(continuous.mean_delay_ms, 0.0)
        self.assertGreater(drx.mean_delay_ms, 0.0)
        self.assertLess(drx.average_power, continuous.average_power)
        self.assertLess(drx.awake_fraction, 1.0)
        self.assertEqual(drx, ue_power.simulate(ue_power.DRXConfig(), 0.01, slots=20000, seed=2))

    def test_uplink_energy_and_invalid_configuration(self):
        """Uplink energy is power x transmit time; impossible settings are rejected.

        A 14-symbol slot at 30 kHz lasts 0.5 ms: 700 x 0.5 = 350 at 23 dBm.
        """
        self.assertAlmostEqual(ue_power.uplink_energy(14, True), 350.0)
        self.assertAlmostEqual(ue_power.uplink_energy(4, False), 250 * 4 * 0.5 / 14)
        for call in (
            lambda: ue_power.uplink_energy(15, True),
            lambda: ue_power.DRXConfig(on_duration_ms=200),
            lambda: ue_power.simulate(arrival_probability=2.0),
        ):
            with self.assertRaises(ValueError):
                call()


class ApplicationEnergyTests(unittest.TestCase):
    """Packet-proportional energy attribution, carbon and telemetry overhead."""

    def setUp(self):
        """Two nodes with a video and a sensor application and untraced traffic."""
        self.gnb = app_energy.NodeMeasurement(
            "gNB", 6000.0, 1_000_000, {"video": 500_000, "sensor": 100_000}
        )
        self.upf = app_energy.NodeMeasurement(
            "UPF", 9000.0, 1_500_000, {"video": 500_000, "sensor": 100_000}
        )

    def test_energy_is_shared_by_packet_count(self):
        """An application gets its packet share of each node's energy, summed over nodes."""
        self.assertEqual(
            app_energy.attribute_energy(self.gnb), {"video": 3000.0, "sensor": 600.0}
        )
        totals = app_energy.application_energy([self.gnb, self.upf])
        self.assertEqual(totals, {"video": 6000.0, "sensor": 1200.0})

    def test_scaling_factor_shifts_energy_without_creating_any(self):
        """A per-stream weight moves energy between applications, never above the total.

        With video weighted 2 the gNB denominator is 1,000,000 + 100,000 +
        400,000 untraced packets, giving 4000 J and 400 J.
        """
        shares = app_energy.attribute_energy(self.gnb, {"video": 2.0})
        self.assertAlmostEqual(shares["video"], 4000.0)
        self.assertAlmostEqual(shares["sensor"], 400.0)
        self.assertLess(sum(shares.values()), self.gnb.dynamic_energy_j)
        with self.assertRaises(ValueError):
            app_energy.attribute_energy(self.gnb, {"video": 0})
        with self.assertRaises(ValueError):
            app_energy.NodeMeasurement("gNB", 1.0, 10, {"video": 11})

    def test_carbon_and_telemetry_overhead_against_published_values(self):
        """Carbon and IOAM overhead agree with the paper's numbers within rounding.

        The paper reports 0.90 g and 2.17 g; its stated factor of 258.6 g/kWh
        gives values 1.3% higher, so a 2% tolerance is used.
        """
        for joules, _, reported in app_energy.PAPER_RESULTS.values():
            grams = app_energy.carbon_grams(joules, app_energy.TESTBED_MIX_G_PER_KWH)
            self.assertAlmostEqual(grams, joules / 3.6e6 * 258.6)
            self.assertAlmostEqual(grams / reported, 1.0, delta=0.02)
        per_packet, per_payload = app_energy.telemetry_overhead()
        self.assertAlmostEqual(per_packet, 0.1183, delta=0.0002)
        self.assertAlmostEqual(per_payload, 0.1402, delta=0.0002)

    def test_measurements_are_read_from_csv(self):
        """A CSV export gives the same attribution as objects built in code.

        Rows of one node that disagree, and files without the required
        columns, are rejected.
        """
        header = "node,dynamic_energy_j,total_packets,application,application_packets\n"
        with tempfile.TemporaryDirectory() as folder:
            good, bad, wrong = (Path(folder) / name for name in ("good.csv", "bad.csv", "wrong.csv"))
            good.write_text(header + "gNB,6000,1000000,video,500000\ngNB,6000,1000000,sensor,100000\n"
                            "UPF,9000,1500000,video,500000\nUPF,9000,1500000,sensor,100000\n")
            bad.write_text(header + "gNB,6000,1000000,video,500000\ngNB,7000,1000000,sensor,1\n")
            wrong.write_text("node,energy\ngNB,6000\n")
            nodes = app_energy.read_measurements(str(good))
            self.assertEqual(nodes, [self.gnb, self.upf])
            for path in (bad, wrong):
                with self.assertRaises(ValueError):
                    app_energy.read_measurements(str(path))


class MetricTests(unittest.TestCase):
    """Derived energy-efficiency metrics."""

    def test_metrics(self):
        """Each metric equals its definition and rejects a non-positive denominator.

        Time-weighted saving: 1 - (1 x 50 + 3 x 50) / (1 x 100 + 3 x 50) = 0.2.
        """
        self.assertAlmostEqual(metrics.time_weighted_saving([100, 50], [50, 50], [1, 3]), 0.2)
        self.assertEqual(metrics.area_energy_efficiency(1e6, 10, 2), 5e4)
        self.assertEqual(metrics.joules_per_bit(10, 5), 2)
        self.assertEqual(metrics.bits_per_joule(10, 5), 2)
        self.assertAlmostEqual(metrics.kwh_per_terabyte(3.6e6, 1e12), 1.0)
        for call in (
            lambda: metrics.time_weighted_saving([1], [1, 2]),
            lambda: metrics.area_energy_efficiency(1, 1, 0),
            lambda: metrics.joules_per_bit(1, 0),
            lambda: metrics.bits_per_joule(1, 0),
            lambda: metrics.saving(0, 1),
        ):
            with self.assertRaises(ValueError):
                call()


if __name__ == "__main__":
    unittest.main()
