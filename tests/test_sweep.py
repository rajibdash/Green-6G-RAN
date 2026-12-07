"""Tests for path-loss sweep generation.

Author: Rajib Dash
"""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from green_6g_ran.autocsvexport import run_path_loss_sweep


class SweepTests(unittest.TestCase):
    def test_export_and_link_status(self):
        with TemporaryDirectory() as output:
            with redirect_stdout(StringIO()):
                result = run_path_loss_sweep(
                    pl_start_db=130, pl_end_db=150, pl_step_db=10,
                    output_dir=output, filename="sweep.csv",
                )
            exported = pd.read_csv(Path(output) / "sweep.csv")
            pd.testing.assert_frame_equal(result, exported)
            self.assertEqual(result["Path_Loss_dB"].tolist(), [130, 140, 150])
            self.assertEqual(result["Link_Status"].tolist(), ["PASS", "MARGINAL", "FAIL"])

    def test_step_is_not_changed_to_force_endpoint(self):
        with TemporaryDirectory() as output, redirect_stdout(StringIO()):
            result = run_path_loss_sweep(
                pl_start_db=95, pl_end_db=96, pl_step_db=0.4,
                output_dir=output, filename="sweep.csv",
            )
        self.assertEqual(result["Path_Loss_dB"].tolist(), [95, 95.4, 95.8])

    def test_invalid_sweeps_are_rejected(self):
        for parameters in (
            {"pl_step_db": 0},
            {"pl_start_db": 146, "pl_end_db": 145},
            {"bandwidth_hz": 0},
            {"pl_step_db": float("nan")},
        ):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                run_path_loss_sweep(**parameters)


if __name__ == "__main__":
    unittest.main()
