#!/usr/bin/env python3

"""Tests for PUCCH symbol occupancy in the mirrored band-edge regions.

Author: Rajib Dash

Sizing expectations come from TS 38.211 Tables 6.3.2.4.1-1 and 6.4.1.3.3.2-1
and the PRB rule of TS 38.213 clause 9.2.3; layout expectations are derived
by hand for the default scenario (51-PRB BWP, 6 PUCCH PRBs per edge, 24 UEs
with 2-bit UCI, 2 UEs with 24-bit UCI, code rate 0.25).
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran import pucch_symbol_reduction as psr


class SpecificationRuleTests(unittest.TestCase):
    """Sizing rules taken from the NR specifications."""

    def test_pf1_cover_codes_and_pf3_dmrs_follow_ts_38_211_tables(self):
        """Cover-code and DM-RS symbol counts equal the two TS 38.211 tables.

        The lists are the table rows for resource lengths 4 to 14.
        """
        lengths = range(4, 15)
        self.assertEqual(
            [psr.pf1_occ_count(n, False) for n in lengths],
            [2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7],
        )
        self.assertEqual(
            [psr.pf1_occ_count(n, True) for n in lengths],
            [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3],
        )
        self.assertEqual(psr.pf3_dmrs_symbols(4, False, True), 1)
        self.assertEqual(psr.pf3_dmrs_symbols(4, True, False), 2)
        self.assertEqual({psr.pf3_dmrs_symbols(n, h, d) for n in range(5, 10)
                          for h in (False, True) for d in (False, True)}, {2})
        self.assertEqual(psr.pf3_dmrs_symbols(14, True, False), 2)
        self.assertEqual(psr.pf3_dmrs_symbols(10, False, True), 4)

    def test_prb_count_keeps_the_configured_code_rate(self):
        """The PRB count is the smallest that carries UCI plus CRC at the code rate.

        24 UCI bits take an 11-bit CRC, 35 bits in all.  At rate 0.25 a PRB
        carries 60 bits (14-symbol PF3 with 4 DM-RS symbols), 18 (4-symbol
        PF3), 12 (4-symbol PF3 with hopping), 8 (2-symbol PF2) or 4 (1-symbol
        PF2).  11 bits take no CRC.  121 bits would need 7 PRBs, which PF3
        cannot use, so 8 are taken.
        """
        self.assertEqual(psr.min_prbs(3, 14, 24, 0.25, True, True), 1)
        self.assertEqual(psr.min_prbs(3, 4, 24, 0.25), 2)
        self.assertEqual(psr.min_prbs(3, 4, 24, 0.25, hopping=True), 3)
        self.assertEqual(psr.min_prbs(2, 2, 24, 0.25), 5)
        self.assertEqual(psr.min_prbs(2, 1, 24, 0.25), 9)
        self.assertEqual(psr.min_prbs(2, 2, 11, 0.25), 2)
        self.assertEqual(psr.min_prbs(3, 4, 110, 0.25), 8)
        with self.assertRaises(ValueError):
            psr.min_prbs(2, 1, 100, 0.08)

    def test_pf4_spreading_and_pi2_bpsk_reduce_coded_bits(self):
        """PF4 divides a PRB between cover codes; pi/2-BPSK halves the bits per symbol.

        A 14-symbol PF4 with 4 DM-RS symbols carries 6 x 10 x 2 = 120 coded
        bits per UE at cover-code length 2 and 60 at length 4.  At rate 0.25
        that holds 11 bits but not 35.  pi/2-BPSK leaves a 4-symbol PF3 with
        9 bits per PRB, so 35 bits need 4 PRBs instead of 2.
        """
        self.assertEqual(psr.coded_bits_per_prb(4, 14, True, True, 2, 2), 120)
        self.assertEqual(psr.coded_bits_per_prb(4, 14, True, True, 2, 4), 60)
        self.assertEqual(psr.min_prbs(4, 14, 11, 0.25, True, True, occ_length=4), 1)
        with self.assertRaises(ValueError):
            psr.min_prbs(4, 14, 24, 0.25, True, True)
        self.assertEqual(psr.min_prbs(3, 4, 24, 0.25, modulation_order=1), 4)
        self.assertEqual(psr.cdm_capacity(4, 14, True, 0, occ_length=4), 4)

    def test_payload_mechanisms(self):
        """Bundling halves two-codeword feedback; joint HARQ-ACK and CSI needs one PUCCH."""
        self.assertEqual(psr.harq_ack_bits(4, 2), 8)
        self.assertEqual(psr.harq_ack_bits(4, 2, spatial_bundling=True), 4)
        self.assertEqual(psr.harq_ack_bits(2, 2, spatial_bundling=True), 2)
        with self.assertRaises(ValueError):
            psr.harq_ack_bits(0)
        self.assertEqual(psr.uci_payloads(2, 24, False), (2, 24))
        self.assertEqual(psr.uci_payloads(2, 24, True), (26,))
        self.assertEqual(psr.delivery_symbols((2, 24), False), 28)
        self.assertEqual(psr.delivery_symbols((26,), False), 14)
        self.assertEqual(psr.delivery_symbols((2, 24), True), 3)
        self.assertEqual(psr.delivery_symbols((26,), True), 2)

    def test_repetitions_close_a_link_shortfall(self):
        """The repetition factor is the smallest of 1, 2, 4, 8 whose gain covers the shortfall.

        Gains are 0, 3.01, 6.02 and 9.03 dB.  A 2 dB bundling gain turns an
        8 dB shortfall into 6 dB, which 4 repetitions cover.
        """
        self.assertEqual([psr.repetitions_needed(x) for x in (0.0, 3.0, 5.4, 8.0)], [1, 2, 4, 8])
        self.assertEqual(psr.repetitions_needed(8.0, bundling_gain_db=2.0), 4)
        with self.assertRaises(ValueError):
            psr.repetitions_needed(10.0)


class LayoutTests(unittest.TestCase):
    """Placement of PUCCH resources in the two edge regions and the resulting occupancy."""

    def setUp(self):
        """Start from the coverage-first baseline plan and the default regions."""
        self.baseline = psr.Plan()
        self.regions = psr.EdgeRegions()

    def profile(self, name):
        """Return the baseline with the mechanisms of a named profile applied."""
        return psr.apply(self.baseline, *psr.PROFILES[name], name=name)

    def test_baseline_fills_all_symbols_of_both_mirrored_regions(self):
        """The baseline occupies every symbol in both regions, mirror-symmetrically.

        Resources never overlap, and each of the 26 UEs transmits 14 symbols.
        """
        layout = psr.build_layout(self.baseline)
        cells = [cell for resource in layout for cell in resource.cells()]
        self.assertEqual(len(cells), len(set(cells)))
        lower = {(prb, s) for prb, s in cells if prb < self.regions.region_prbs}
        upper = {(self.regions.mirror(prb), s) for prb, s in set(cells) - lower}
        self.assertEqual(lower, upper)
        result = psr.evaluate(self.baseline)
        self.assertEqual(
            (result.lower_symbols, result.upper_symbols, result.free_symbols), (14, 14, 0)
        )
        self.assertEqual(result.ue_symbols, 26 * 14)

    def test_shorter_resources_free_symbols_only_when_aligned(self):
        """Shortening alone frees no symbol; with trailing alignment 10 symbols are free.

        Four-symbol resources packed along time still cover the slot between
        them.  Aligned at symbol 10 without hopping, they leave symbols 0-9
        and the whole upper region free.
        """
        compressed = psr.evaluate(psr.apply(self.baseline, "long_compression"))
        self.assertEqual(compressed.occupied_symbols, 14)
        self.assertLess(compressed.ue_symbols, 26 * 14)

        aligned_only = psr.evaluate(psr.apply(self.baseline, "end_alignment"))
        self.assertEqual(aligned_only.prb_symbols, psr.evaluate(self.baseline).prb_symbols)
        self.assertEqual(aligned_only.occupied_symbols, 14)

        plan = self.profile("Compressed long formats")
        self.assertEqual({r.start for r in psr.build_layout(plan)}, {10})
        result = psr.evaluate(plan)
        self.assertEqual(
            (result.occupied_symbols, result.free_symbols, result.longest_free_run),
            (4, 10, 10),
        )
        self.assertEqual(result.upper_symbols, 0)
        self.assertEqual(result.ues_on_pucch, 26)

    def test_short_formats_and_uci_on_pusch(self):
        """Short formats occupy 3 symbols and more PRBs; UCI on PUSCH leaves 2 symbols.

        UE transmit symbols are 24 x 1 + 2 x 2, and 18 x 1 + 1 x 2 once 7 UEs
        send their UCI on PUSCH.
        """
        short = psr.evaluate(self.profile("Short formats"))
        self.assertEqual((short.occupied_symbols, short.ue_symbols), (3, 24 * 1 + 2 * 2))
        self.assertGreater(short.prbs_used, psr.evaluate(self.baseline).prbs_used)

        with_pusch = psr.evaluate(self.profile("Short formats + UCI on PUSCH"))
        self.assertEqual(
            (with_pusch.occupied_symbols, with_pusch.ues_on_pucch, with_pusch.ue_symbols),
            (2, 19, 18 * 1 + 1 * 2),
        )

    def test_hopping_off_frees_the_mirrored_region_but_no_symbols(self):
        """Without hopping the upper region is empty while all 14 symbols stay occupied."""
        result = psr.evaluate(psr.apply(self.baseline, "hopping_off"))
        self.assertEqual(
            (result.lower_symbols, result.upper_symbols, result.occupied_symbols),
            (14, 0, 14),
        )

    def test_coverage_limited_ues_keep_long_formats(self):
        """Edge UEs keep long formats, so only the hybrid profile frees symbols.

        With 6 small-UCI and 1 large-UCI edge UEs on 14-symbol resources,
        short formats for the others free nothing.  Compressing the edge
        resources too leaves 4 occupied symbols; UE transmit symbols are
        18 x 1 + 1 x 2 + 6 x 4 + 1 x 4 = 48.
        """
        demand = psr.MIXED_COVERAGE_DEMAND
        short = psr.evaluate(self.profile("Short formats"), demand)
        hybrid = psr.evaluate(self.profile("Hybrid: short centre, compressed edge"), demand)
        self.assertEqual(short.occupied_symbols, 14)
        self.assertEqual((hybrid.occupied_symbols, hybrid.ue_symbols), (4, 48))
        self.assertEqual({r.fmt for r in psr.build_layout(self.profile("Short formats"), demand)},
                         {0, 1, 2, 3})

    def test_pf4_multiplexes_several_ues_in_one_prb(self):
        """PF4 puts 2 or 4 medium-payload UEs in one PRB where PF3 needs one PRB each.

        Four UEs with 11-bit UCI need 4 PF3 resources, 2 PF4 resources at
        cover-code length 2, or 1 at length 4, next to 4 PF1 resources.
        """
        demand = psr.Demand(large_ues=4, large_bits=11, large_ues_with_pusch=0)
        resources = [
            psr.evaluate(replace(self.baseline, **options), demand).resources
            for options in ({}, {"large_long_format": 4},
                            {"large_long_format": 4, "pf4_occ_length": 4})
        ]
        self.assertEqual(resources, [8, 6, 5])

    def test_invalid_resources_and_overfull_regions_are_rejected(self):
        """Out-of-range resources, a region that is too small and bad input raise ValueError."""
        for arguments in ((0, 0, 1, 0, 4), (1, 0, 1, 11, 4), (3, 0, 7, 0, 4),
                          (0, 0, 1, 13, 1, 50), (4, 0, 2, 0, 4)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                psr.PUCCHResource(*arguments)
        with self.assertRaises(ValueError):
            psr.build_layout(self.baseline, regions=psr.EdgeRegions(region_prbs=1))
        with self.assertRaises(ValueError):
            psr.apply(self.baseline, "sr_periodicity")
        with self.assertRaises(ValueError):
            psr.Demand(edge_small_ues=20, small_ues_with_pusch=6)
        with self.assertRaises(ValueError):
            psr.Plan(long_symbols=3)

    def test_periodic_occasions(self):
        """Region symbols per second scale with period, repetition and active share."""
        self.assertEqual(psr.region_symbols_per_second(1, 2000, 10), 200)
        self.assertEqual(psr.region_symbols_per_second(1, 2000, 10, active_fraction=0.25), 50)
        self.assertEqual(psr.region_symbols_per_second(4, 2000, 10, repetitions=2), 1600)
        with self.assertRaises(ValueError):
            psr.region_symbols_per_second(1, 2000, 0)

    def test_every_mechanism_is_quantified(self):
        """Each catalogue entry has a scope that this module computes."""
        scopes = {mechanism.scope for mechanism in psr.MECHANISMS}
        self.assertEqual(scopes, {"slot", "sizing", "occasions", "payload", "coverage"})
        self.assertEqual(len({mechanism.key for mechanism in psr.MECHANISMS}), len(psr.MECHANISMS))


if __name__ == "__main__":
    unittest.main()
