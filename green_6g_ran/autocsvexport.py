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

    The upper bound is included only when it falls on the requested step.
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
    run_path_loss_sweep()


if __name__ == "__main__":
    main()
