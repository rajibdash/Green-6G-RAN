#!/usr/bin/env python3

"""
AUTHOR: Rajib Dash
PURPOSE: Generate a path-loss sweep and export its link budget to CSV.
"""
import os
from datetime import datetime
import numpy as np
import pandas as pd


def run_path_loss_sweep(
    tx_power_dbm: float = 14.0,
    tx_gain_dbi: float = 2.15,
    tx_cable_loss_db: float = 0.5,
    rx_gain_dbi: float = 2.15,
    rx_cable_loss_db: float = 0.5,
    bandwidth_hz: float = 125_000.0,
    noise_figure_db: float = 6.0,
    required_snr_db: float = -7.5,
    fade_margin_req_db: float = 10.0,
    pl_start_db: float = 95.0,
    pl_end_db: float = 145.0,
    pl_step_db: float = 0.5,
    output_dir: str = "exports",
    filename: str | None = None,
) -> pd.DataFrame:
    """
    Run a path-loss sweep and export the results to CSV.

    For each path-loss value a static link budget is computed (no fading or
    interference is simulated; the fade margin is a fixed input):

    * EIRP = ``tx_power_dbm + tx_gain_dbi - tx_cable_loss_db``.
    * Noise floor = ``-174 + 10 * log10(bandwidth_hz) + noise_figure_db``.
    * Receiver sensitivity = noise floor + ``required_snr_db``.
    * Received power = EIRP - path loss + ``rx_gain_dbi - rx_cable_loss_db``.
    * SNR = received power - noise floor.
    * Link margin = received power - sensitivity.
    * Net margin = link margin - ``fade_margin_req_db``.

    A row is "PASS" when the net margin is 0 dB or more, "MARGINAL" when the
    link margin is 0 dB or more but the net margin is negative, and "FAIL"
    otherwise. The classification uses the unrounded values.

    The sweep starts at ``pl_start_db`` and advances by ``pl_step_db`` while
    the value does not exceed ``pl_end_db``. The upper bound is included only
    when it falls on the requested step.

    Besides returning the table, the function creates ``output_dir`` if needed,
    writes the table there as CSV without the index (replacing a file of the
    same name) and prints three lines: the export path, the largest path loss
    with status "PASS" and the largest path loss whose rounded link margin is
    0 dB or more. The two printed path losses are ``nan`` when no row
    qualifies.

    Args:
        tx_power_dbm: Transmitter output power in dBm.
        tx_gain_dbi: Transmit antenna gain in dBi.
        tx_cable_loss_db: Transmit-side cable loss in dB.
        rx_gain_dbi: Receive antenna gain in dBi.
        rx_cable_loss_db: Receive-side cable loss in dB.
        bandwidth_hz: Receiver noise bandwidth in Hz. Must be finite and
            positive.
        noise_figure_db: Receiver noise figure in dB.
        required_snr_db: SNR in dB that the receiver needs to demodulate.
        fade_margin_req_db: Fade margin in dB that a "PASS" link must keep
            above sensitivity.
        pl_start_db: First path-loss value of the sweep in dB. Must be finite
            and not above ``pl_end_db``.
        pl_end_db: Upper bound of the sweep in dB. Must be finite.
        pl_step_db: Sweep step in dB. Must be finite and positive.
        output_dir: Directory for the CSV file, created if missing.
        filename: CSV file name. When None, the name is
            ``path_loss_sweep_<start>to<end>dB_<YYYYMMDD_HHMMSS>.csv`` with
            the bounds truncated to integers and the local time.

    Returns:
        A ``pandas.DataFrame`` with one row per path-loss value. Numeric
        columns are rounded to 2 decimals:

        * ``Path_Loss_dB``: path loss (dB).
        * ``EIRP_dBm``: effective isotropic radiated power, the same in every
          row (dBm).
        * ``Rx_Power_dBm``: received power (dBm).
        * ``Noise_Floor_dBm``: noise floor, the same in every row (dBm).
        * ``SNR_dB``: received power minus noise floor (dB).
        * ``Rx_Sensitivity_dBm``: receiver sensitivity, the same in every row
          (dBm).
        * ``Link_Margin_dB``: received power minus sensitivity (dB).
        * ``Net_Margin_After_Fade_dB``: link margin minus the fade margin
          (dB).
        * ``Link_Status``: "PASS", "MARGINAL" or "FAIL" (str).

    Raises:
        ValueError: If ``bandwidth_hz``, ``pl_start_db``, ``pl_end_db`` or
            ``pl_step_db`` is not finite, if ``bandwidth_hz`` or
            ``pl_step_db`` is not positive, or if ``pl_start_db`` is greater
            than ``pl_end_db``. No file is written in these cases.
    """
    values = (bandwidth_hz, pl_start_db, pl_end_db, pl_step_db)
    if not all(np.isfinite(value) for value in values):
        raise ValueError("Bandwidth and sweep bounds/step must be finite.")
    if bandwidth_hz <= 0 or pl_step_db <= 0 or pl_start_db > pl_end_db:
        raise ValueError("Bandwidth and step must be positive and start must not exceed end.")
    # 1. Core System Constants
    eirp_dbm = tx_power_dbm + tx_gain_dbi - tx_cable_loss_db
    thermal_noise_dbm = -174.0 + 10.0 * np.log10(bandwidth_hz)
    noise_floor_dbm = thermal_noise_dbm + noise_figure_db
    rx_sensitivity_dbm = noise_floor_dbm + required_snr_db

    # 2. Path-loss vector at the requested step, up to the upper bound.
    num_steps = int(np.floor((pl_end_db - pl_start_db) / pl_step_db + 1e-10)) + 1
    path_losses = pl_start_db + np.arange(num_steps) * pl_step_db

    # 3. Vectorized Link Budget Evaluation
    rx_power_dbm = eirp_dbm - path_losses + rx_gain_dbi - rx_cable_loss_db
    snr_db = rx_power_dbm - noise_floor_dbm
    link_margin_db = rx_power_dbm - rx_sensitivity_dbm
    net_fade_margin_db = link_margin_db - fade_margin_req_db

    # 4. Link Closure Classification
    conditions = [
        net_fade_margin_db >= 0.0,
        (net_fade_margin_db < 0.0) & (link_margin_db >= 0.0),
    ]
    choices = ["PASS", "MARGINAL"]
    link_status = np.select(conditions, choices, default="FAIL")

    # 5. Build Structured DataFrame
    df = pd.DataFrame(
        {
            "Path_Loss_dB": np.round(path_losses, 2),
            "EIRP_dBm": round(eirp_dbm, 2),
            "Rx_Power_dBm": np.round(rx_power_dbm, 2),
            "Noise_Floor_dBm": round(noise_floor_dbm, 2),
            "SNR_dB": np.round(snr_db, 2),
            "Rx_Sensitivity_dBm": round(rx_sensitivity_dbm, 2),
            "Link_Margin_dB": np.round(link_margin_db, 2),
            "Net_Margin_After_Fade_dB": np.round(net_fade_margin_db, 2),
            "Link_Status": link_status,
        }
    )

    # 6. Automated CSV Export
    os.makedirs(output_dir, exist_ok=True)
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"path_loss_sweep_{int(pl_start_db)}to{int(pl_end_db)}dB_{timestamp}.csv"

    export_path = os.path.join(output_dir, filename)
    df.to_csv(export_path, index=False)

    # 7. Summary Threshold Readout
    max_reliable_pl = df.loc[df["Link_Status"] == "PASS", "Path_Loss_dB"].max()
    max_raw_pl = df.loc[df["Link_Margin_dB"] >= 0.0, "Path_Loss_dB"].max()

    print(f"CSV exported successfully -> {export_path}")
    print(f"Max Reliable Path Loss (with {fade_margin_req_db} dB fade margin): {max_reliable_pl} dB")
    print(f"Absolute Sensitivity Cutoff (0 dB raw margin): {max_raw_pl} dB")

    return df


def main() -> None:
    """Run the path-loss sweep with all default parameters.

    This is the command-line entry point of the module. It writes a CSV with a
    timestamped name into the ``exports`` directory under the current working
    directory and prints the summary lines of ``run_path_loss_sweep``.

    Returns:
        None.
    """
    run_path_loss_sweep()


if __name__ == "__main__":
    main()
