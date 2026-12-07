"""End-to-end tests for the simulation module entry points.

Author: Rajib Dash
"""

import subprocess
import sys
import unittest


class EntryPointTests(unittest.TestCase):
    def test_simulation_reports(self):
        modules = {
            "simulation": ("Always on:", "Q-learning:"),
            "pucch_energy_optimization_sim": ("PUCCH LINK-BUDGET", "KEY ENERGY SAVINGS"),
            "pucch_energy_optimization_sim_tdd": ("CARRIER-PARAMETERIZED", "SAVINGS SUMMARY"),
            "pucch_symbol_reduction": ("MIRRORED BAND-EDGE", "Combined profiles"),
            "lean_signaling": ("IDLE-MODE SIGNALLING", "deep sleep"),
            "energy_domains": ("FOUR-DOMAIN", "Layered what-if"),
            "app_energy": ("APPLICATION-LEVEL", "IOAM"),
        }
        for module, expected in modules.items():
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-m", f"green_6g_ran.{module}"],
                    check=True, capture_output=True, text=True,
                )
                for text in expected:
                    self.assertIn(text, result.stdout)


if __name__ == "__main__":
    unittest.main()
