"""Tests for the illustrative PUCCH energy and link models.

Author: Rajib Dash
"""

from dataclasses import replace
import unittest

from green_6g_ran import pucch_energy_optimization_sim as basic
from green_6g_ran import pucch_energy_optimization_sim_tdd as tdd


class BasicPUCCHTests(unittest.TestCase):
    def setUp(self):
        self.profile = basic.PUCCHProfile(
            name="PF1",
            pucch_format=1,
            nrof_prbs=1,
            nrof_symbols=14,
            starting_symbol=0,
            intra_slot_hopping=True,
            additional_dmrs=False,
            uci_bits=2,
            modulation="QPSK",
            target_bler=0.01,
        )
        self.numerology = basic.NumerologyConfig(mu=1)
        self.node = basic.RadioNodeParams()

    def test_compression_reduces_energy_and_creates_sleep(self):
        compressed = replace(
            self.profile, nrof_symbols=4, starting_symbol=10,
            intra_slot_hopping=False
        )
        legacy = basic.evaluate_pucch_link_and_energy(
            self.profile, self.numerology, self.node, 122
        )
        short = basic.evaluate_pucch_link_and_energy(
            compressed, self.numerology, self.node, 122
        )
        self.assertEqual(legacy["gnb_sleep_syms"], 0)
        self.assertEqual(short["gnb_sleep_syms"], 10)
        self.assertLess(short["ue_energy_uj"], legacy["ue_energy_uj"])
        self.assertLess(short["annual_gnb_kwh"], legacy["annual_gnb_kwh"])
        self.assertGreater(short["link_margin_db"], 0)

    def test_resource_elements_and_power_limited_link(self):
        dmrs, uci, _ = basic.compute_available_res_and_coderate(self.profile)
        self.assertEqual((dmrs, uci), (84, 84))
        edge = basic.evaluate_pucch_link_and_energy(
            self.profile, self.numerology, self.node, 136
        )
        farther = basic.evaluate_pucch_link_and_energy(
            self.profile, self.numerology, self.node, 156
        )
        self.assertEqual(edge["p_tx_dbm"], self.node.ue_pcmax_dbm)
        self.assertEqual(edge["power_limited"], 1.0)
        self.assertAlmostEqual(edge["link_margin_db"] - farther["link_margin_db"], 20)


class CarrierPUCCHTests(unittest.TestCase):
    def setUp(self):
        self.carrier = tdd.build_carrier_profiles()[0]
        self.patterns = tdd.build_tdd_patterns()
        self.configs = tdd.build_pucch_configurations()
        self.sim = tdd.CarrierPUCCHSimulator(
            self.carrier, self.patterns["DDDSU_10_2_2"]
        )

    def test_resource_breakdown_and_compression_tradeoff(self):
        legacy, compressed, _, _, pf3, _ = self.configs
        self.assertEqual(pf3.compute_re_breakdown(), (192, 48, 144))
        old = self.sim.evaluate_link(legacy, 122)
        new = self.sim.evaluate_link(compressed, 122)
        self.assertLess(new["ue_energy_uj"], old["ue_energy_uj"])
        self.assertLess(new["gnb_kwh_yr"], old["gnb_kwh_yr"])
        self.assertGreater(new["sleep_syms"], old["sleep_syms"])
        self.assertTrue(new["closed"])
        self.assertFalse(new["fits_uppts"])

    def test_special_slot_requires_correct_location_and_special_slot(self):
        short = self.configs[2]
        self.assertTrue(self.sim.evaluate_link(short, 122)["fits_uppts"])
        misplaced = replace(short, start_symbol=0)
        self.assertFalse(self.sim.evaluate_link(misplaced, 122)["fits_uppts"])
        fdd = tdd.CarrierPUCCHSimulator(
            self.carrier, self.patterns["FDD_CONTINUOUS"]
        )
        self.assertFalse(fdd.evaluate_link(short, 122)["fits_uppts"])

    def test_invalid_resource_allocation_rejected(self):
        with self.assertRaises(ValueError):
            self.sim.evaluate_link(replace(self.configs[0], n_symbols=3), 122)


if __name__ == "__main__":
    unittest.main()
