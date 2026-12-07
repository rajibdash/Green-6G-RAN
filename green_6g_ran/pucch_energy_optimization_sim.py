#!/usr/bin/env python3

"""
================================================================================
5G NR PUCCH Link-Budget & Energy-Efficiency Optimization Simulator
================================================================================

AUTHOR:        Rajib Dash
STANDARD REF:  3GPP TS 38.211 (Physical channels and modulation)
               3GPP TS 38.213 (Physical layer procedures for control)
               3GPP TS 38.101-1 (UE radio transmission and reception)
               3GPP TR 38.864 (Study on network energy savings for NR)

--------------------------------------------------------------------------------
1. OVERVIEW & ENGINEERING PURPOSE
--------------------------------------------------------------------------------
This followingscript models the physical-layer link budget, Resource Element (RE)
capacity, UE Power Amplifier (PA) energy consumption, and gNB Cell DTX/DRX
micro-sleep opportunity across 5G NR PUCCH Formats (PF0, PF1, PF2, PF3). The same
can be extended for 6G as well.

In legacy 5G NR deployments, PUCCH is configured conservatively for cell-edge
coverage using Long PUCCH (PF1 or PF3 spanning 14 OFDM symbols) with intra-slot
frequency hopping enabled. While this maximizes Energy-per-Bit (Eb) for deep
indoor/cell-edge UEs, it penalizes cell-center and mid-cell UEs (typically
70-85% of cell traffic) with severe energy waste:
  1. UE RF Power Amplifier (PA) stays active across 14 OFDM symbols (~500 us
     at 30 kHz SCS) instead of 1 to 4 symbols (~35.7 to 142.9 us).
  2. Intra-slot frequency hopping fragments the time-frequency grid, forcing
     gNB baseband and RF transceivers to stay awake across the entire UL slot
     and preventing deep symbol-level micro-sleep (Cell DTX/DRX).
  3. BWP also need to be considered as well.

--------------------------------------------------------------------------------
2. PHYSICAL LAYER & ENERGY MODELS IMPLEMENTED
--------------------------------------------------------------------------------
A. Uplink Link Budget (3GPP TS 38.213 Section 7.2.1):
   Calculates UE transmit power P_PUCCH(i) under Open-Loop Power Control:
     P_tx = min(P_CMAX, P0_nominal + 10*log10(2^mu * M_RB) + alpha * PL + Delta_TF + f(i))
   Evaluates received SNR at the gNB antenna port including:
     - Path Loss (Cell-Center 105 dB, Mid-Cell 122 dB, Cell-Edge 136 dB)
     - Thermal Noise floor: N0 = -174 dBm/Hz + 10*log10(BW_allocated) + NF_gNB
     - Coherent Combining / Spreading Gain across OFDM symbols & DMRS
     - gNB Rx Antenna Array / Beamforming + MRC Diversity Gain

B. PUCCH Format RE & Code-Rate Dimensioning (3GPP TS 38.211 Section 6.3.2):
   - PF0 (Short, 1-2 sym, 1 PRB): Sequence selection, 1-2 HARQ-ACK bits.
   - PF1 (Long, 4-14 sym, 1 PRB): BPSK/QPSK + OCC spreading, 1-2 bits, up to
     24 UEs multiplexed per PRB (12 cyclic shifts x 2 OCCs at 4 symbols).
   - PF2 (Short, 1-2 sym, 1-16 PRBs): QPSK, 33% DMRS overhead (4 REs/PRB/sym),
     trades frequency (PRBs) for time (symbols) to keep code rate low.
   - PF3 (Long, 4-14 sym, 1-16 PRBs): pi/2-BPSK or QPSK, dedicated DMRS symbols
     (1 or 2 DMRS symbols per slot depending on additionalDMRS and hopping).

C. UE & gNB Energy Consumption Model:
   - UE RF PA Nonlinear Efficiency Curve: Models realistic Doherty/ET PA
     power-added efficiency (PAE), which drops significantly at low output
     power (back-off regime) due to quiescent bias current (P_DC_idle).
     P_DC_UE = P_baseband + P_RF_quiescent + (P_tx_linear / PAE(P_tx))
     E_UE (uJ) = P_DC_UE * T_active_seconds
   - gNB Symbol-Level Micro-Sleep (Cell DTX/DRX):
     Calculates contiguous idle OFDM symbols unlocked when PUCCH is compressed
     to the end of the slot (e.g., Symbols 10-13 or Symbol 13) with frequency
     hopping disabled. Computes RF PA/transceiver power reduction (Watts -> kWh).

--------------------------------------------------------------------------------
3. HOW TO RUN
--------------------------------------------------------------------------------
Requires Python 3.12+ and only the standard library.
Run as a package module:
    python -m green_6g_ran.pucch_energy_optimization_sim
The formulas are illustrative approximations, not a standards-compliance
implementation or a validated prediction of measured performance.
================================================================================
"""

from dataclasses import dataclass
import math
from typing import Dict, List, Tuple


# ==============================================================================
# CONSTANTS & 3GPP NUMEROLOGY DEFINITIONS (3GPP TS 38.211 Table 4.2-1)
# ==============================================================================
THERMAL_NOISE_DBM_HZ = -174.0  # k*T at 290K in dBm/Hz
SUBCARRIERS_PER_PRB = 12       # 12 subcarriers per Resource Block
SYMBOLS_PER_SLOT = 14          # Normal Cyclic Prefix (NCP)


@dataclass
class NumerologyConfig:
    """5G NR Numerology parameters derived from subcarrier spacing index mu."""
    mu: int  # 0 -> 15 kHz, 1 -> 30 kHz, 2 -> 60 kHz, 3 -> 120 kHz

    @property
    def scs_khz(self) -> float:
        return 15.0 * (2 ** self.mu)

    @property
    def prb_bw_hz(self) -> float:
        return SUBCARRIERS_PER_PRB * self.scs_khz * 1e3

    @property
    def slot_duration_ms(self) -> float:
        return 1.0 / (2 ** self.mu)

    @property
    def symbol_duration_us(self) -> float:
        return (self.slot_duration_ms * 1000.0) / SYMBOLS_PER_SLOT


@dataclass
class PUCCHProfile:
    """
    Configuration profile for a specific PUCCH Format & Resource allocation.
    Maps directly to 3GPP RRC IE `PUCCH-Resource` and `PUCCH-FormatConfig`.
    """
    name: str
    pucch_format: int             # 0, 1, 2, or 3
    nrof_prbs: int                # Number of allocated PRBs (1..16)
    nrof_symbols: int             # Number of OFDM symbols (1-2 for PF0/2, 4-14 for PF1/3)
    starting_symbol: int          # Starting symbol index in slot (0..13)
    intra_slot_hopping: bool      # True = frequency hopping enabled (2 hops)
    additional_dmrs: bool         # PF3/4 specific: True adds extra DMRS symbols
    uci_bits: int                 # Payload size (HARQ-ACK + SR + CSI bits)
    modulation: str               # "SEQ" (PF0), "BPSK", "QPSK"
    target_bler: float            # Target Block Error Rate (e.g., 0.01 for 1% BLER, 0.001 for 0.1%)
    mux_ues_per_prb: int = 1      # Number of UEs multiplexed via CDM (CS/OCC) in same PRB


@dataclass
class RadioNodeParams:
    """RF and Hardware parameters for UE and gNB."""
    # UE RF parameters
    ue_pcmax_dbm: float = 23.0          # Power Class 3 UE max transmit power (23 dBm)
    ue_p0_nominal_dbm: float = -96.0    # Open-loop target Rx power per PRB (dBm)
    ue_alpha: float = 1.0               # Fractional path-loss compensation (1.0 for PUCCH)
    ue_bb_power_mw: float = 120.0       # UE active baseband processing power (mW)
    ue_rf_quiescent_mw: float = 180.0   # UE RF transceiver + PA bias floor when active (mW)

    # gNB RF & Cell parameters
    gnb_rx_antennas: int = 64           # Massive MIMO 64T64R array
    gnb_array_gain_db: float = 15.0     # Effective beamforming + MRC combining gain (dB)
    gnb_noise_figure_db: float = 3.5    # gNB receiver noise figure (dB)
    gnb_active_rf_watts: float = 320.0  # gNB RF + PA + DFE power during active UL symbols (W)
    gnb_microsleep_watts: float = 65.0  # gNB power during symbol-level micro-sleep (Cell DTX/DRX) (W)
    bwp_prbs: int = 51                  # Carrier BWP width (e.g., 51 PRBs = 20 MHz @ 30 kHz SCS)
    ul_slots_per_sec: float = 400.0     # TDD 4:1 DDDSU @ 30 kHz SCS = 2000 slots/s -> 400 UL slots/s


# ==============================================================================
# CORE PHYSICAL LAYER & ENERGY COMPUTATION ENGINE
# ==============================================================================

def compute_available_res_and_coderate(profile: PUCCHProfile) -> Tuple[int, int, float]:
    """
    Calculates exact DMRS REs, UCI Data REs, and Effective Channel Code Rate
    according to 3GPP TS 38.211 Section 6.3.2.

    Returns:
        (dmrs_res, uci_res, effective_code_rate)
    """
    total_res = profile.nrof_prbs * SUBCARRIERS_PER_PRB * profile.nrof_symbols
    bits_per_symbol = 1 if profile.modulation in ("SEQ", "BPSK") else 2

    if profile.pucch_format == 0:
        # PF0 uses cyclic-shifted Zadoff-Chu sequences (no separate DMRS REs)
        dmrs_res = 0
        uci_res = total_res
        code_rate = profile.uci_bits / max(1, uci_res)
        return dmrs_res, uci_res, code_rate

    elif profile.pucch_format == 1:
        # PF1 alternates DMRS (even symbol indices: 0, 2, 4...) and UCI (odd: 1, 3, 5...)
        dmrs_symbols = math.ceil(profile.nrof_symbols / 2.0)
        uci_symbols = math.floor(profile.nrof_symbols / 2.0)
        dmrs_res = profile.nrof_prbs * SUBCARRIERS_PER_PRB * dmrs_symbols
        uci_res = profile.nrof_prbs * SUBCARRIERS_PER_PRB * uci_symbols
        # Effective spreading rate (1-2 bits spread across all UCI REs)
        code_rate = profile.uci_bits / max(1, uci_res * bits_per_symbol)
        return dmrs_res, uci_res, code_rate

    elif profile.pucch_format == 2:
        # PF2 places DMRS on subcarriers k = 1, 4, 7, 10 (4 REs per PRB per symbol = 33.3%)
        dmrs_res = profile.nrof_prbs * 4 * profile.nrof_symbols
        uci_res = profile.nrof_prbs * 8 * profile.nrof_symbols
        # Accounts for CRC bits (6-bit CRC for >11 bits, 11-bit CRC for >19 bits)
        crc_bits = 11 if profile.uci_bits > 19 else (6 if profile.uci_bits > 11 else 0)
        total_coded_bits = uci_res * bits_per_symbol
        code_rate = (profile.uci_bits + crc_bits) / max(1, total_coded_bits)
        return dmrs_res, uci_res, code_rate

    elif profile.pucch_format == 3:
        # PF3 uses dedicated OFDM symbols for DMRS (3GPP TS 38.211 Table 6.4.1.3.3.2-1)
        n_sym = profile.nrof_symbols
        if not profile.intra_slot_hopping:
            if n_sym == 4:
                dmrs_symbols = 1  # Symbol index 1
            elif 5 <= n_sym <= 9:
                dmrs_symbols = 2 if profile.additional_dmrs else 1
            else:  # 10 <= n_sym <= 14
                dmrs_symbols = 4 if profile.additional_dmrs else 2
        else:
            # With intra-slot hopping, each hop requires at least 1 DMRS symbol
            if n_sym == 4:
                dmrs_symbols = 2  # Sym 0 (Hop 1) and Sym 2 (Hop 2)
            elif 5 <= n_sym <= 9:
                dmrs_symbols = 2
            else:  # 10 <= n_sym <= 14
                dmrs_symbols = 4 if profile.additional_dmrs else 2

        uci_symbols = n_sym - dmrs_symbols
        dmrs_res = profile.nrof_prbs * SUBCARRIERS_PER_PRB * dmrs_symbols
        uci_res = profile.nrof_prbs * SUBCARRIERS_PER_PRB * uci_symbols
        crc_bits = 11 if profile.uci_bits > 19 else (6 if profile.uci_bits > 11 else 0)
        total_coded_bits = uci_res * bits_per_symbol
        code_rate = (profile.uci_bits + crc_bits) / max(1, total_coded_bits)
        return dmrs_res, uci_res, code_rate

    raise ValueError(f"Unsupported PUCCH Format: {profile.pucch_format}")


def required_snr_db(profile: PUCCHProfile, code_rate: float) -> float:
    """
    Estimates required post-combining SNR (dB) per RE at the gNB receiver to meet
    the target BLER (1% or 0.1%), accounting for channel coding / spreading gain
    and channel estimation loss from DMRS density.
    """
    if profile.pucch_format == 0:
        # Sequence detection threshold (~ -3.5 dB for 1 sym, -6.5 dB for 2 sym)
        base_snr = -3.5 - 3.0 * math.log2(profile.nrof_symbols)
    elif profile.pucch_format == 1:
        # Coherent BPSK/QPSK with time-domain OCC spreading gain across UCI symbols
        uci_sym = math.floor(profile.nrof_symbols / 2.0)
        spreading_gain_db = 10.0 * math.log10(max(1, uci_sym * SUBCARRIERS_PER_PRB))
        base_snr = 2.0 - spreading_gain_db  # ~ -16.2 dB at 14 sym, -10.8 dB at 4 sym
    elif profile.pucch_format in (2, 3):
        # Polar code (3GPP TS 38.212) Es/N0 curve approximation vs effective code rate
        clamped_r = max(0.05, min(0.85, code_rate))
        shannon_limit_db = 10.0 * math.log10((2.0 ** (2.0 * clamped_r)) - 1.0)
        implementation_margin_db = 2.8  # Finite blocklength Polar + DMRS CE penalty
        base_snr = shannon_limit_db + implementation_margin_db
    else:
        base_snr = 0.0

    # Penalty if BLER target is stricter than 1% (e.g., 0.1% URLLC/high-reliability)
    bler_margin_db = 1.5 if profile.target_bler <= 0.001 else 0.0

    # Penalty if frequency hopping is disabled in frequency-selective fading
    # Mitigated when bandwidth >= 4 PRBs (wideband frequency diversity)
    if not profile.intra_slot_hopping and profile.nrof_prbs < 4:
        diversity_penalty_db = 1.8
    else:
        diversity_penalty_db = 0.0

    return base_snr + bler_margin_db + diversity_penalty_db


def ue_pa_efficiency(p_tx_dbm: float, p_max_dbm: float = 23.0) -> float:
    """
    Models realistic 5G NR UE RF Power Amplifier Power-Added Efficiency (PAE).
    At maximum power (23 dBm), Class 3 UE PAs achieve ~38-42% PAE.
    In power back-off (e.g., 0 to 10 dBm at cell center), PAE drops sharply
    (8% to 18%), meaning quiescent bias power dominates total UE energy draw!
    """
    backoff_db = max(0.0, p_max_dbm - p_tx_dbm)
    pae = 0.40 * math.exp(-0.075 * backoff_db)
    return max(0.04, min(0.45, pae))


def evaluate_pucch_link_and_energy(
    profile: PUCCHProfile,
    numerology: NumerologyConfig,
    node: RadioNodeParams,
    path_loss_db: float,
) -> Dict[str, float]:
    """
    Performs full end-to-end link budget and energy calculation for a given
    PUCCH configuration and radio path loss.
    """
    dmrs_res, uci_res, code_rate = compute_available_res_and_coderate(profile)
    req_snr = required_snr_db(profile, code_rate)

    # 1. Allocated Bandwidth & Thermal Noise Floor at gNB
    alloc_bw_hz = profile.nrof_prbs * numerology.prb_bw_hz
    noise_floor_dbm = (
        THERMAL_NOISE_DBM_HZ
        + 10.0 * math.log10(alloc_bw_hz)
        + node.gnb_noise_figure_db
    )

    # 2. UE Open-Loop Power Control (3GPP TS 38.213 Section 7.2.1)
    # Power scales linearly with number of PRBs (10*log10(M_RB)) to maintain constant PSD
    p_tx_unclamped_dbm = (
        node.ue_p0_nominal_dbm
        + 10.0 * math.log10(profile.nrof_prbs)
        + node.ue_alpha * path_loss_db
    )
    p_tx_dbm = min(node.ue_pcmax_dbm, max(-40.0, p_tx_unclamped_dbm))
    is_power_limited = p_tx_unclamped_dbm > node.ue_pcmax_dbm

    # 3. Received Signal Power & Post-Combining SNR at gNB
    rx_power_dbm = p_tx_dbm - path_loss_db + node.gnb_array_gain_db
    achieved_snr_db = rx_power_dbm - noise_floor_dbm
    link_margin_db = achieved_snr_db - req_snr

    # 4. UE Energy Consumption per PUCCH Transmission (micro-Joules, uJ)
    active_duration_us = profile.nrof_symbols * numerology.symbol_duration_us

    p_tx_mw = 10.0 ** (p_tx_dbm / 10.0)
    pae = ue_pa_efficiency(p_tx_dbm, node.ue_pcmax_dbm)
    pa_dc_power_mw = p_tx_mw / pae
    total_ue_dc_power_mw = node.ue_bb_power_mw + node.ue_rf_quiescent_mw + pa_dc_power_mw

    # Energy in micro-Joules (mW * us = nJ -> divide by 1000 for uJ)
    ue_energy_uj = (total_ue_dc_power_mw * active_duration_us) / 1000.0

    # 5. gNB Cell DTX/DRX Micro-Sleep Opportunity & Energy Savings
    if profile.intra_slot_hopping:
        gnb_awake_symbols = SYMBOLS_PER_SLOT - profile.starting_symbol
    else:
        gnb_awake_symbols = profile.nrof_symbols

    gnb_sleep_symbols = max(0, SYMBOLS_PER_SLOT - gnb_awake_symbols)

    # Average gNB RF power across the UL slot (Watts)
    avg_gnb_ul_slot_watts = (
        (gnb_awake_symbols * node.gnb_active_rf_watts)
        + (gnb_sleep_symbols * node.gnb_microsleep_watts)
    ) / SYMBOLS_PER_SLOT

    # Annual gNB UL energy consumption (kWh/year per cell)
    ul_time_fraction = node.ul_slots_per_sec * (numerology.slot_duration_ms / 1000.0)
    annual_gnb_ul_kwh = (avg_gnb_ul_slot_watts * ul_time_fraction * 8760.0) / 1000.0

    # Spectrum Grid Occupancy (REs consumed per UE)
    res_per_ue = (profile.nrof_prbs * SUBCARRIERS_PER_PRB * profile.nrof_symbols) / max(
        1, profile.mux_ues_per_prb
    )

    return {
        "dmrs_res": dmrs_res,
        "uci_res": uci_res,
        "code_rate": code_rate,
        "req_snr_db": req_snr,
        "p_tx_dbm": p_tx_dbm,
        "power_limited": float(is_power_limited),
        "achieved_snr_db": achieved_snr_db,
        "link_margin_db": link_margin_db,
        "active_us": active_duration_us,
        "pae_pct": pae * 100.0,
        "ue_dc_mw": total_ue_dc_power_mw,
        "ue_energy_uj": ue_energy_uj,
        "gnb_sleep_syms": gnb_sleep_symbols,
        "avg_gnb_watts": avg_gnb_ul_slot_watts,
        "annual_gnb_kwh": annual_gnb_ul_kwh,
        "res_per_ue": res_per_ue,
    }


# ==============================================================================
# SPECTRUM GRID ASCII VISUALIZER (14 OFDM SYMBOLS x PRB BANDS)
# ==============================================================================

def render_spectrum_grid_comparison(
    legacy_prof: PUCCHProfile,
    opt_prof: PUCCHProfile,
    total_prbs: int = 24,
) -> str:
    """
    Generates an ASCII time-frequency resource grid (14 OFDM Symbols x PRBs)
    comparing Legacy Hopped Long PUCCH vs. Energy-Optimized Short/Compressed PUCCH.
    """
    lines = []
    lines.append("=" * 88)
    lines.append("SPECTRUM GRID COMPARISON (14 OFDM SYMBOLS x 24 PRB SUBSET)")
    lines.append("Legend: [H1] = PUCCH Hop 1 | [H2] = PUCCH Hop 2 | [OP] = Optimized PUCCH | [zz] = gNB Sleep")
    lines.append("=" * 88)

    def build_grid(prof: PUCCHProfile, tag: str) -> List[List[str]]:
        grid = [[" .. " for _ in range(SYMBOLS_PER_SLOT)] for _ in range(total_prbs)]
        if prof.intra_slot_hopping:
            hop1_syms = prof.nrof_symbols // 2
            hop2_syms = prof.nrof_symbols - hop1_syms
            for p in range(prof.nrof_prbs):
                for s in range(prof.starting_symbol, prof.starting_symbol + hop1_syms):
                    grid[p][s] = " H1 "
            for p in range(total_prbs - prof.nrof_prbs, total_prbs):
                for s in range(prof.starting_symbol + hop1_syms, prof.starting_symbol + hop1_syms + hop2_syms):
                    grid[p][s] = " H2 "
        else:
            for p in range(prof.nrof_prbs):
                for s in range(prof.starting_symbol, prof.starting_symbol + prof.nrof_symbols):
                    grid[p][s] = f" {tag} "

        for s in range(SYMBOLS_PER_SLOT):
            if all(grid[p][s] == " .. " for p in range(total_prbs)):
                for p in range(total_prbs):
                    grid[p][s] = " zz "
        return grid

    g_leg = build_grid(legacy_prof, "LG")
    g_opt = build_grid(opt_prof, "OP")

    header = "PRB | " + "".join([f"S{s:02d} " for s in range(SYMBOLS_PER_SLOT)])
    lines.append(f"\n[A] LEGACY: {legacy_prof.name} ({legacy_prof.nrof_prbs} PRB x {legacy_prof.nrof_symbols} Sym, Hopping={legacy_prof.intra_slot_hopping})")
    lines.append(header)
    lines.append("-" * len(header))
    for p in [total_prbs - 1, total_prbs - 2, 12, 3, 2, 1, 0]:
        row_str = f"{p:02d}  | " + "".join(g_leg[p])
        lines.append(row_str)
        if p in (total_prbs - 2, 12):
            lines.append("... |  ... (middle PRBs follow same pattern) ...")

    lines.append(f"\n[B] OPTIMIZED: {opt_prof.name} ({opt_prof.nrof_prbs} PRB x {opt_prof.nrof_symbols} Sym, Hopping={opt_prof.intra_slot_hopping})")
    lines.append(header)
    lines.append("-" * len(header))
    for p in [total_prbs - 1, 12, 3, 2, 1, 0]:
        row_str = f"{p:02d}  | " + "".join(g_opt[p])
        lines.append(row_str)
        if p in (total_prbs - 1, 12):
            lines.append("... |  ... (middle PRBs follow same pattern) ...")

    return "\n".join(lines)


# ==============================================================================
# MAIN SIMULATION SCENARIOS & REPORTING
# ==============================================================================

def run_full_analysis():
    numerology = NumerologyConfig(mu=1)  # 30 kHz SCS (Standard 5G NR TDD Mid-Band n78)
    node = RadioNodeParams()

    print("=" * 96)
    print("5G NR PUCCH LINK-BUDGET & ENERGY-EFFICIENCY OPTIMIZATION REPORT")
    print("Illustrative estimates only; not a validated or standards-compliant model.")
    print(f"Numerology: mu={numerology.mu} ({numerology.scs_khz:.0f} kHz SCS) | "
          f"Symbol Duration: {numerology.symbol_duration_us:.2f} us | "
          f"gNB Rx: {node.gnb_rx_antennas}T{node.gnb_rx_antennas}R")
    print("=" * 96)

    # SCENARIO 1: Small UCI Payload (1-2 bits HARQ-ACK / SR) -> PF1 vs PF0
    pf1_legacy = PUCCHProfile(
        name="PF1 Legacy (14-Sym Hopped)",
        pucch_format=1, nrof_prbs=1, nrof_symbols=14, starting_symbol=0,
        intra_slot_hopping=True, additional_dmrs=False, uci_bits=2,
        modulation="QPSK", target_bler=0.01, mux_ues_per_prb=6
    )
    pf1_opt_4sym = PUCCHProfile(
        name="PF1 Compressed (4-Sym No-Hop)",
        pucch_format=1, nrof_prbs=1, nrof_symbols=4, starting_symbol=10,
        intra_slot_hopping=False, additional_dmrs=False, uci_bits=2,
        modulation="QPSK", target_bler=0.01, mux_ues_per_prb=24
    )
    pf0_opt_1sym = PUCCHProfile(
        name="PF0 Ultra-Short (1-Sym No-Hop)",
        pucch_format=0, nrof_prbs=1, nrof_symbols=1, starting_symbol=13,
        intra_slot_hopping=False, additional_dmrs=False, uci_bits=2,
        modulation="SEQ", target_bler=0.01, mux_ues_per_prb=12
    )

    # SCENARIO 2: Medium/Large UCI Payload (24 bits HARQ+CSI) -> PF3 vs PF2
    pf3_legacy = PUCCHProfile(
        name="PF3 Legacy (1 PRB x 14 Sym Hop)",
        pucch_format=3, nrof_prbs=1, nrof_symbols=14, starting_symbol=0,
        intra_slot_hopping=True, additional_dmrs=True, uci_bits=24,
        modulation="QPSK", target_bler=0.01, mux_ues_per_prb=1
    )
    pf3_opt_freq = PUCCHProfile(
        name="PF3 Freq-Expanded (4 PRB x 4 Sym)",
        pucch_format=3, nrof_prbs=4, nrof_symbols=4, starting_symbol=10,
        intra_slot_hopping=False, additional_dmrs=False, uci_bits=24,
        modulation="QPSK", target_bler=0.01, mux_ues_per_prb=1
    )
    pf2_opt_1sym = PUCCHProfile(
        name="PF2 Short Wideband (8 PRB x 1 Sym)",
        pucch_format=2, nrof_prbs=8, nrof_symbols=1, starting_symbol=13,
        intra_slot_hopping=False, additional_dmrs=False, uci_bits=24,
        modulation="QPSK", target_bler=0.01, mux_ues_per_prb=1
    )

    test_profiles = [
        ("SMALL UCI (2-bit HARQ-ACK)", [pf1_legacy, pf1_opt_4sym, pf0_opt_1sym]),
        ("LARGE UCI (24-bit HARQ+CSI)", [pf3_legacy, pf3_opt_freq, pf2_opt_1sym]),
    ]

    path_losses = [
        ("Cell-Center (PL=105 dB)", 105.0),
        ("Mid-Cell    (PL=122 dB)", 122.0),
        ("Cell-Edge   (PL=136 dB)", 136.0),
    ]

    for scenario_title, profiles in test_profiles:
        print(f"\n>>> {scenario_title}")
        print("-" * 96)
        header = (
            f"{'Profile Name':<33} | {'Zone':<11} | {'P_tx':>6} | {'SNR/Req':>11} | "
            f"{'Margin':>7} | {'UE Energy':>10} | {'gNB Sleep':>9} | {'gNB UL kWh/yr':>13}"
        )
        print(header)
        print("-" * 96)

        for prof in profiles:
            for zone_label, pl_db in path_losses:
                res = evaluate_pucch_link_and_energy(prof, numerology, node, pl_db)
                status = "PASS" if res["link_margin_db"] >= 0 else "FAIL"
                snr_pair = f"{res['achieved_snr_db']:+5.1f}/{res['req_snr_db']:+4.1f}"
                margin_str = f"{res['link_margin_db']:+5.1f}dB"
                ue_e_str = f"{res['ue_energy_uj']:7.2f} uJ"
                sleep_str = f"{res['gnb_sleep_syms']:2.0f}/14 sym"
                kwh_str = f"{res['annual_gnb_kwh']:6.1f} ({status})"

                print(
                    f"{prof.name:<33} | {zone_label[:11]:<11} | {res['p_tx_dbm']:5.1f}dBm | "
                    f"{snr_pair:>11} | {margin_str:>7} | {ue_e_str:>10} | {sleep_str:>9} | {kwh_str:>13}"
                )
            print("-" * 96)

    print("\n" + "=" * 96)
    print("KEY ENERGY SAVINGS SUMMARY AT MID-CELL (PL = 122 dB)")
    print("=" * 96)

    r_pf1_leg = evaluate_pucch_link_and_energy(pf1_legacy, numerology, node, 122.0)
    r_pf1_opt = evaluate_pucch_link_and_energy(pf1_opt_4sym, numerology, node, 122.0)
    r_pf0_opt = evaluate_pucch_link_and_energy(pf0_opt_1sym, numerology, node, 122.0)

    r_pf3_leg = evaluate_pucch_link_and_energy(pf3_legacy, numerology, node, 122.0)
    r_pf3_opt = evaluate_pucch_link_and_energy(pf3_opt_freq, numerology, node, 122.0)
    r_pf2_opt = evaluate_pucch_link_and_energy(pf2_opt_1sym, numerology, node, 122.0)

    def pct_reduction(old_val: float, new_val: float) -> float:
        return ((old_val - new_val) / old_val) * 100.0

    print("1. Small UCI (PF1 Legacy -> PF1 4-Sym Compressed):")
    print(f"   - UE Energy per UCI:   {r_pf1_leg['ue_energy_uj']:.2f} uJ -> {r_pf1_opt['ue_energy_uj']:.2f} uJ "
          f"(-{pct_reduction(r_pf1_leg['ue_energy_uj'], r_pf1_opt['ue_energy_uj']):.1f}% UE energy)")
    print(f"   - gNB Sleep Window:    {r_pf1_leg['gnb_sleep_syms']:.0f} -> {r_pf1_opt['gnb_sleep_syms']:.0f} idle symbols/slot "
          f"(-{pct_reduction(r_pf1_leg['annual_gnb_kwh'], r_pf1_opt['annual_gnb_kwh']):.1f}% gNB UL energy)")

    print("2. Small UCI (PF1 Legacy -> PF0 1-Sym Ultra-Short):")
    print(f"   - UE Energy per UCI:   {r_pf1_leg['ue_energy_uj']:.2f} uJ -> {r_pf0_opt['ue_energy_uj']:.2f} uJ "
          f"(-{pct_reduction(r_pf1_leg['ue_energy_uj'], r_pf0_opt['ue_energy_uj']):.1f}% UE energy)")
    print(f"   - gNB Sleep Window:    {r_pf1_leg['gnb_sleep_syms']:.0f} -> {r_pf0_opt['gnb_sleep_syms']:.0f} idle symbols/slot "
          f"(-{pct_reduction(r_pf1_leg['annual_gnb_kwh'], r_pf0_opt['annual_gnb_kwh']):.1f}% gNB UL energy)")

    print("3. Large UCI (PF3 Legacy 1x14 -> PF3 Freq-Expanded 4x4):")
    print(f"   - UE Energy per UCI:   {r_pf3_leg['ue_energy_uj']:.2f} uJ -> {r_pf3_opt['ue_energy_uj']:.2f} uJ "
          f"(-{pct_reduction(r_pf3_leg['ue_energy_uj'], r_pf3_opt['ue_energy_uj']):.1f}% UE energy)")
    print(f"   - gNB Sleep Window:    {r_pf3_leg['gnb_sleep_syms']:.0f} -> {r_pf3_opt['gnb_sleep_syms']:.0f} idle symbols/slot "
          f"(-{pct_reduction(r_pf3_leg['annual_gnb_kwh'], r_pf3_opt['annual_gnb_kwh']):.1f}% gNB UL energy)")

    print("4. Large UCI (PF3 Legacy 1x14 -> PF2 Wideband 8x1):")
    print(f"   - UE Energy per UCI:   {r_pf3_leg['ue_energy_uj']:.2f} uJ -> {r_pf2_opt['ue_energy_uj']:.2f} uJ "
          f"(-{pct_reduction(r_pf3_leg['ue_energy_uj'], r_pf2_opt['ue_energy_uj']):.1f}% UE energy)")
    print(f"   - gNB Sleep Window:    {r_pf3_leg['gnb_sleep_syms']:.0f} -> {r_pf2_opt['gnb_sleep_syms']:.0f} idle symbols/slot "
          f"(-{pct_reduction(r_pf3_leg['annual_gnb_kwh'], r_pf2_opt['annual_gnb_kwh']):.1f}% gNB UL energy)")

    print("\n" + render_spectrum_grid_comparison(pf3_legacy, pf3_opt_freq, total_prbs=24))


if __name__ == "__main__":
    run_full_analysis()
