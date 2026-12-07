"""Tests for PUCCH symbol occupancy in the mirrored band-edge regions.

Author: Rajib Dash
"""

import unittest

from green_6g_ran import pucch_symbol_reduction as psr


class SpecificationRuleTests(unittest.TestCase):
    def test_pf1_cover_codes_and_pf3_dmrs_follow_ts_38_211_tables(self):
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
        # 24 UCI bits + 11 CRC bits = 35 bits at code rate 0.25.
        self.assertEqual(psr.min_prbs(3, 14, 24, 0.25, True, True), 1)
        self.assertEqual(psr.min_prbs(3, 4, 24, 0.25), 2)
        self.assertEqual(psr.min_prbs(3, 4, 24, 0.25, hopping=True), 3)
        self.assertEqual(psr.min_prbs(2, 2, 24, 0.25), 5)
        self.assertEqual(psr.min_prbs(2, 1, 24, 0.25), 9)
        # 11 bits carry no CRC; 121 bits need 7 PRBs, which PF3 cannot use.
        self.assertEqual(psr.min_prbs(2, 2, 11, 0.25), 2)
        self.assertEqual(psr.min_prbs(3, 4, 110, 0.25), 8)
        with self.assertRaises(ValueError):
            psr.min_prbs(2, 1, 100, 0.08)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.baseline = psr.Plan()
        self.regions = psr.EdgeRegions()

    def profile(self, name):
        return psr.apply(self.baseline, *psr.PROFILES[name], name=name)

    def test_baseline_fills_all_symbols_of_both_mirrored_regions(self):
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
        short = psr.evaluate(self.profile("Short formats"))
        self.assertEqual((short.occupied_symbols, short.ue_symbols), (3, 24 * 1 + 2 * 2))
        self.assertGreater(short.prbs_used, psr.evaluate(self.baseline).prbs_used)

        with_pusch = psr.evaluate(self.profile("Short formats + UCI on PUSCH"))
        self.assertEqual(
            (with_pusch.occupied_symbols, with_pusch.ues_on_pucch, with_pusch.ue_symbols),
            (2, 19, 18 * 1 + 1 * 2),
        )

    def test_hopping_off_frees_the_mirrored_region_but_no_symbols(self):
        result = psr.evaluate(psr.apply(self.baseline, "hopping_off"))
        self.assertEqual(
            (result.lower_symbols, result.upper_symbols, result.occupied_symbols),
            (14, 0, 14),
        )

    def test_invalid_resources_and_overfull_regions_are_rejected(self):
        for arguments in ((0, 0, 1, 0, 4), (1, 0, 1, 11, 4), (3, 0, 7, 0, 4), (0, 0, 1, 13, 1, 50)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                psr.PUCCHResource(*arguments)
        with self.assertRaises(ValueError):
            psr.build_layout(self.baseline, regions=psr.EdgeRegions(region_prbs=1))
        with self.assertRaises(ValueError):
            psr.apply(self.baseline, "sr_periodicity")

    def test_periodic_occasions(self):
        self.assertEqual(psr.region_symbols_per_second(1, 2000, 10), 200)
        self.assertEqual(psr.region_symbols_per_second(1, 2000, 10, active_fraction=0.25), 50)
        self.assertEqual(psr.region_symbols_per_second(4, 2000, 10, repetitions=2), 1600)
        with self.assertRaises(ValueError):
            psr.region_symbols_per_second(1, 2000, 0)


if __name__ == "__main__":
    unittest.main()
