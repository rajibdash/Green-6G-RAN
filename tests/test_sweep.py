#!/usr/bin/env python3

"""Tests for path-loss sweep generation.

Author: Rajib Dash
"""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.autocsvexport import run_path_loss_sweep


class SweepTests(unittest.TestCase):
    """Behaviour of ``run_path_loss_sweep``: export, link status, steps and input checks.

    There is no ``setUp``. Tests that export write to their own temporary
    directory and discard the printed summary.
    """

    def test_export_and_link_status(self):
        """The returned table equals the exported CSV; rows are PASS, MARGINAL and FAIL.

        With the default parameters the link margin is 141.83 dB minus the
        path loss (received power 17.30 dBm minus path loss, sensitivity
        -124.53 dBm). That gives 11.83, 1.83 and -8.17 dB at 130, 140 and
        150 dB, compared with the 10 dB fade margin and with 0 dB.
        """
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
        """The requested step is kept; the sweep stops at the last point not above the end.

        From 95 dB to 96 dB in 0.4 dB steps the points are 95.0, 95.4 and
        95.8; 96.0 is not on the step grid, so it is left out.
        """
        with TemporaryDirectory() as output, redirect_stdout(StringIO()):
            result = run_path_loss_sweep(
                pl_start_db=95, pl_end_db=96, pl_step_db=0.4,
                output_dir=output, filename="sweep.csv",
            )
        self.assertEqual(result["Path_Loss_dB"].tolist(), [95, 95.4, 95.8])

    def test_invalid_sweeps_are_rejected(self):
        """Zero or NaN step, start above end, and zero bandwidth each raise ValueError.

        Each case overrides only the listed parameters; the error is raised
        before any file is written.
        """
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
