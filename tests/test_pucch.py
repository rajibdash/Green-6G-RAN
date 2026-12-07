#!/usr/bin/env python3

"""Tests for the illustrative PUCCH energy and link models.

Author: Rajib Dash
"""

from dataclasses import replace
import unittest

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran import pucch_energy_optimization_sim as basic
from green_6g_ran import pucch_energy_optimization_sim_tdd as tdd


class BasicPUCCHTests(unittest.TestCase):
    """Behaviour of the fixed-parameter PUCCH model (pucch_energy_optimization_sim).

    Covers RE counting, the transmit-power cap, and the effect of shortening
    PUCCH on UE energy and gNB sleep. ``setUp`` prepares a legacy PF1 profile
    (1 PRB, 14 symbols from symbol 0, hopping on, 2 UCI bits, QPSK, 1% BLER
    target), the 30 kHz numerology (mu=1) and the default radio parameters.
    """

    def setUp(self):
        """Build the legacy PF1 profile, mu=1 numerology and default radio parameters."""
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
        """Shortening PF1 to 4 symbols without hopping cuts UE and gNB energy; link closes.

        The legacy profile hops from symbol 0, so the gNB is counted awake for
        14 - 0 = 14 symbols (0 asleep); the compressed profile has no hopping
        and is counted awake only for its 4 symbols (10 asleep). At 122 dB
        both profiles hit the 23 dBm cap (-96 + 122 = 26 dBm), so the UE
        energy falls with the shorter transmit time.
        """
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
        """PF1 over 14 symbols has 84 DMRS and 84 UCI REs; a capped link loses 1 dB per dB.

        14 symbols split into 7 DMRS and 7 UCI symbols of 12 REs each. At
        136 dB the open-loop power (-96 + 136 = 40 dBm) is above the 23 dBm
        cap, so the transmit power stays at 23 dBm and 20 dB more path loss
        (156 dB) lowers the margin by 20 dB.
        """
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
    """Behaviour of the carrier and TDD PUCCH model (pucch_energy_optimization_sim_tdd).

    Covers the RE breakdown, the energy trade-off of a compressed PUCCH, the
    UpPTS fit flag and the rejection of an invalid allocation. ``setUp``
    prepares the first built-in carrier (n78, mu=1, 64 RX ports), all frame
    patterns, the six PUCCH configurations and a simulator on the DDDSU
    pattern, whose special slot has 2 UL symbols.
    """

    def setUp(self):
        """Build the first carrier, frame patterns, PUCCH configs and a DDDSU simulator."""
        self.carrier = tdd.build_carrier_profiles()[0]
        self.patterns = tdd.build_tdd_patterns()
        self.configs = tdd.build_pucch_configurations()
        self.sim = tdd.CarrierPUCCHSimulator(
            self.carrier, self.patterns["DDDSU_10_2_2"]
        )

    def test_resource_breakdown_and_compression_tradeoff(self):
        """PF3 4x4 has 192/48/144 REs; 4-symbol PF1 saves energy but does not fit UpPTS.

        4 PRBs x 4 symbols x 12 subcarriers = 192 REs, of which one DMRS
        symbol takes 4 x 12 = 48. The compressed PF1 leaves 14 - 4 = 10 idle
        symbols (9.5 after ramp overhead) against 0 for the 14-symbol legacy
        PF1. It starts at symbol 10, before the 2-symbol UpPTS (symbols 12 and
        13), so ``fits_uppts`` is False.
        """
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
        """fits_uppts needs an allocation inside the UpPTS and a pattern with a special slot.

        The 1-symbol PF0 at symbol 13 lies in the 2-symbol UpPTS (symbols 12
        and 13) of the DDDSU pattern. Moved to symbol 0 it does not, and the
        FDD pattern has no special slot.
        """
        short = self.configs[2]
        self.assertTrue(self.sim.evaluate_link(short, 122)["fits_uppts"])
        misplaced = replace(short, start_symbol=0)
        self.assertFalse(self.sim.evaluate_link(misplaced, 122)["fits_uppts"])
        fdd = tdd.CarrierPUCCHSimulator(
            self.carrier, self.patterns["FDD_CONTINUOUS"]
        )
        self.assertFalse(fdd.evaluate_link(short, 122)["fits_uppts"])

    def test_invalid_resource_allocation_rejected(self):
        """evaluate_link raises ValueError for a PF1 allocation of 3 symbols.

        PF1 is a long format, which ``validate`` limits to 4 to 14 symbols.
        """
        with self.assertRaises(ValueError):
            self.sim.evaluate_link(replace(self.configs[0], n_symbols=3), 122)



class LinkModelConsistencyTests(unittest.TestCase):
    """Input validation, the shared DM-RS rule and link-failure notes of both link models."""

    def setUp(self):
        """A 14-symbol, one-PRB PF3 profile and configuration to vary."""
        self.profile = basic.PUCCHProfile(
            name="PF3", pucch_format=3, nrof_prbs=1, nrof_symbols=14, starting_symbol=0,
            intra_slot_hopping=False, additional_dmrs=False, uci_bits=24,
            modulation="QPSK", target_bler=0.01,
        )
        self.config = tdd.PUCCHFormatConfig(
            label="PF3", fmt=3, n_prbs=1, n_symbols=7, start_symbol=0,
            intra_slot_hopping=False, additional_dmrs=False,
            payload_bits=24, p0_nominal_dbm=-100.0,
        )

    def test_invalid_resources_are_rejected_by_both_models(self):
        """A resource outside its format's symbol, PRB or slot range raises ValueError."""
        for changes in ({"nrof_symbols": 2}, {"nrof_prbs": 17}, {"pucch_format": 0},
                        {"starting_symbol": 12, "nrof_symbols": 4}, {"starting_symbol": -1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                basic.compute_available_res_and_coderate(replace(self.profile, **changes))
        for changes in ({"n_prbs": 17}, {"start_symbol": -1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.config, **changes).validate()

    def test_both_models_use_the_ts_38_211_dmrs_table(self):
        """PF3 has 2 DM-RS symbols at 7 symbols and at 4 symbols with hopping, in both models.

        One PRB has 12 resource elements per symbol, so 2 DM-RS symbols are
        24 elements; UCI takes the other 5 symbols (60) or 2 symbols (24).
        """
        seven = replace(self.profile, nrof_symbols=7)
        hopped = replace(self.profile, nrof_symbols=4, intra_slot_hopping=True)
        self.assertEqual(basic.compute_available_res_and_coderate(seven)[:2], (24, 60))
        self.assertEqual(basic.compute_available_res_and_coderate(hopped)[:2], (24, 24))
        self.assertEqual(self.config.compute_re_breakdown(), (84, 24, 60))
        hopped_config = replace(self.config, n_symbols=4, intra_slot_hopping=True)
        self.assertEqual(hopped_config.compute_re_breakdown(), (48, 24, 24))

    def test_link_failure_is_noted(self):
        """A comparison is annotated when either configuration does not close the link."""
        self.assertEqual(basic.link_note({"link_margin_db": 1.0}, {"link_margin_db": 0.0}), "")
        self.assertIn("link fails", basic.link_note({"link_margin_db": 1.0}, {"link_margin_db": -0.1}))
        self.assertEqual(tdd.link_note({"closed": True}, {"closed": True}), "")
        self.assertIn("link fails", tdd.link_note({"closed": True}, {"closed": False}))


if __name__ == "__main__":
    unittest.main()
