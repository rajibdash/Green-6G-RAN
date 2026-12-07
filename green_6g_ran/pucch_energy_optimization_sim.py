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
   - UE RF PA Nonlinear Efficiency Curve: Approximates a Doherty/ET PA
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

if __package__ in (None, ""):  # executed as a file: make the package importable
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.pucch_symbol_reduction import pf3_dmrs_symbols


# ==============================================================================
# CONSTANTS & 3GPP NUMEROLOGY DEFINITIONS (3GPP TS 38.211 Table 4.2-1)
# ==============================================================================
THERMAL_NOISE_DBM_HZ = -174.0  # k*T at 290K in dBm/Hz
SUBCARRIERS_PER_PRB = 12       # 12 subcarriers per Resource Block
SYMBOLS_PER_SLOT = 14          # Normal Cyclic Prefix (NCP)


@dataclass
class NumerologyConfig:
    """5G NR Numerology parameters derived from subcarrier spacing index mu.

    The properties turn ``mu`` into the subcarrier spacing, the bandwidth of one
    PRB and the slot and symbol durations that the link-budget and energy
    calculations need. They assume 12 subcarriers per PRB and 14 OFDM symbols
    per slot (normal cyclic prefix). The value of ``mu`` is not range-checked.

    Attributes:
        mu: Subcarrier-spacing index (dimensionless integer): 0 -> 15 kHz,
            1 -> 30 kHz, 2 -> 60 kHz, 3 -> 120 kHz.
    """
    mu: int  # 0 -> 15 kHz, 1 -> 30 kHz, 2 -> 60 kHz, 3 -> 120 kHz

    @property
    def scs_khz(self) -> float:
        """Subcarrier spacing in kHz, computed as 15 * 2**mu."""
        return 15.0 * (2 ** self.mu)

    @property
    def prb_bw_hz(self) -> float:
        """Bandwidth of one PRB in Hz: 12 subcarriers times the subcarrier spacing."""
        return SUBCARRIERS_PER_PRB * self.scs_khz * 1e3

    @property
    def slot_duration_ms(self) -> float:
        """Slot duration in ms, computed as 1 / 2**mu (1 ms at mu=0, 0.5 ms at mu=1)."""
        return 1.0 / (2 ** self.mu)

    @property
    def symbol_duration_us(self) -> float:
        """Average OFDM symbol duration in us: the slot duration divided evenly by 14.

        Every symbol is given the same duration, cyclic prefix included; this is
        a simplification of this model.
        """
        return (self.slot_duration_ms * 1000.0) / SYMBOLS_PER_SLOT


@dataclass
class PUCCHProfile:
    """
    Configuration profile for a specific PUCCH Format & Resource allocation.

    The resource fields are named after the 3GPP RRC IEs `PUCCH-Resource` and
    `PUCCH-FormatConfig`. The profile also carries inputs that only this model
    needs (payload size, modulation, BLER target, multiplexing order). It is
    the single description of a PUCCH transmission that every calculation in
    this module takes as input. No field is range-checked: the ranges below
    are the intended values, and out-of-range values are used as given.

    Attributes:
        name: Label shown in the printed report and in the grid titles.
        pucch_format: PUCCH format number. The model supports 0, 1, 2 and 3.
        nrof_prbs: Number of allocated PRBs (intended range 1..16).
        nrof_symbols: Number of allocated OFDM symbols (1-2 for PF0/PF2,
            4-14 for PF1/PF3).
        starting_symbol: Index of the first allocated OFDM symbol in the slot
            (0..13).
        intra_slot_hopping: True when intra-slot frequency hopping (two hops)
            is enabled. In this model it changes the PF3 DMRS symbol count,
            removes the no-hopping SNR penalty, and keeps the gNB awake from
            ``starting_symbol`` to the end of the slot.
        additional_dmrs: True selects the larger DMRS symbol count. Only the
            PF3 rules read it (PF4 is not supported by this module).
        uci_bits: UCI payload in bits (HARQ-ACK + SR + CSI), before any CRC.
        modulation: "SEQ" (PF0), "BPSK" or "QPSK". "SEQ" and "BPSK" are counted
            as 1 bit per RE; any other string is counted as 2 bits per RE.
        target_bler: Target block error rate as a fraction (0.01 = 1%,
            0.001 = 0.1%). Used only as a threshold: a value of 0.001 or lower
            adds a fixed margin to the required SNR.
        mux_ues_per_prb: Number of UEs code-multiplexed (cyclic shift / OCC) on
            the same PRB. Used only to compute the REs consumed per UE.
            Defaults to 1.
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
    """RF and Hardware parameters for UE and gNB.

    Groups the power-control, power-consumption, receiver and duty-cycle
    constants used by ``evaluate_pucch_link_and_energy``. Every default is an
    assumption of this model chosen for illustration; none is taken from a
    measurement of a particular device or base station.

    Attributes:
        ue_pcmax_dbm: Maximum UE transmit power in dBm (default 23 dBm, power
            class 3). The open-loop transmit power is capped at this value.
        ue_p0_nominal_dbm: Open-loop target received power per PRB in dBm.
        ue_alpha: Fractional path-loss compensation factor (dimensionless;
            1.0 compensates the whole path loss).
        ue_bb_power_mw: UE baseband processing power while transmitting, in mW.
        ue_rf_quiescent_mw: UE RF transceiver and PA bias power while
            transmitting, in mW. It is added whatever the output power is.
        gnb_rx_antennas: Number of gNB receive antennas. It is only printed in
            the report header; the receive gain comes from
            ``gnb_array_gain_db`` and is not derived from this count.
        gnb_array_gain_db: Combined gNB beamforming and combining gain in dB,
            added to the received signal power.
        gnb_noise_figure_db: gNB receiver noise figure in dB.
        gnb_active_rf_watts: gNB RF, PA and front-end power in W during symbols
            in which the gNB is awake.
        gnb_microsleep_watts: gNB power in W during symbols spent in
            symbol-level micro-sleep.
        bwp_prbs: Bandwidth-part width in PRBs. No calculation in this module
            reads it.
        ul_slots_per_sec: Number of UL slots per second. Multiplied by the slot
            duration it gives the fraction of time spent in UL slots, which
            scales the annualised gNB energy. The default 400 corresponds to
            one UL slot in five at 2000 slots per second.
    """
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

def validate_profile(profile: PUCCHProfile) -> None:
    """Reject a PUCCH resource outside the ranges the formats allow.

    PF0 and PF2 last 1 or 2 symbols, PF1 and PF3 last 4 to 14; PF0 and PF1
    use 1 PRB, PF2 and PF3 use 1 to 16; the resource must end within the slot.

    Args:
        profile: PUCCH configuration to check.

    Raises:
        ValueError: If the format, length, PRB count or position is invalid.
    """
    fmt, symbols, prbs = profile.pucch_format, profile.nrof_symbols, profile.nrof_prbs
    if fmt not in (0, 1, 2, 3):
        raise ValueError(f"Unsupported PUCCH Format: {fmt}")
    symbols_ok = 4 <= symbols <= 14 if fmt in (1, 3) else symbols in (1, 2)
    prbs_ok = prbs == 1 if fmt in (0, 1) else 1 <= prbs <= 16
    position_ok = profile.starting_symbol >= 0 and profile.starting_symbol + symbols <= SYMBOLS_PER_SLOT
    if not (symbols_ok and prbs_ok and position_ok):
        raise ValueError(f"Invalid PF{fmt} resource: {profile.name}")


def link_note(*results: Dict[str, float]) -> str:
    """Note to print when a compared configuration does not close the link.

    Args:
        results: Dicts from ``evaluate_pucch_link_and_energy``.

    Returns:
        `` [link fails in this model]`` if any result has a negative link
        margin, otherwise an empty string.
    """
    failed = any(result["link_margin_db"] < 0 for result in results)
    return " [link fails in this model]" if failed else ""


def compute_available_res_and_coderate(profile: PUCCHProfile) -> Tuple[int, int, float]:
    """
    Calculates DMRS REs, UCI Data REs, and Effective Channel Code Rate of a profile.

    The counts use simplified per-format rules modelled on the PUCCH structure
    of 3GPP TS 38.211 Section 6.3.2. They are an illustrative approximation;
    the profile is not range-checked. The results feed the required-SNR
    estimate and the report. With 12 subcarriers per PRB and ``n`` =
    ``nrof_symbols``:

    * PF0: no DMRS REs; all ``nrof_prbs * 12 * n`` REs carry the sequence.
      Code rate = ``uci_bits / uci_res`` (modulation is not applied).
    * PF1: symbols alternate between DMRS and UCI, giving ``ceil(n / 2)`` DMRS
      symbols and ``floor(n / 2)`` UCI symbols. Code rate =
      ``uci_bits / (uci_res * bits_per_re)``, i.e. the spreading ratio.
    * PF2: 4 DMRS REs and 8 UCI REs per PRB in every symbol. Code rate =
      ``(uci_bits + crc_bits) / (uci_res * bits_per_re)``.
    * PF3: whole symbols carry DMRS and the rest carry UCI. DMRS symbols:
      without hopping, 1 for ``n == 4``, 2 (``additional_dmrs``) or 1 for
      ``5 <= n <= 9``, otherwise 4 (``additional_dmrs``) or 2; with hopping,
      2 for ``4 <= n <= 9``, otherwise 4 (``additional_dmrs``) or 2. Code rate
      as for PF2. Lengths below 4 symbols are not rejected; they fall into the
      "otherwise" rule and can give zero or negative UCI REs.

    ``bits_per_re`` is 1 for modulation "SEQ" or "BPSK" and 2 for anything
    else. ``crc_bits`` is 0 for up to 11 UCI bits, 6 for 12 to 19 bits and 11
    for 20 bits or more. Each denominator is floored at 1.

    Args:
        profile: PUCCH configuration to dimension. Uses ``pucch_format``,
            ``nrof_prbs`` (PRBs), ``nrof_symbols`` (OFDM symbols),
            ``modulation``, ``uci_bits`` (bits) and, for PF3,
            ``intra_slot_hopping`` and ``additional_dmrs``.

    Returns:
        A tuple ``(dmrs_res, uci_res, effective_code_rate)``:

        * ``dmrs_res``: number of REs carrying DMRS (REs).
        * ``uci_res``: number of REs carrying UCI (REs).
        * ``effective_code_rate``: payload bits (plus CRC bits for PF2/PF3) per
          transmitted bit (dimensionless).

    Raises:
        ValueError: If ``profile.pucch_format`` is not 0, 1, 2 or 3.
    """
    validate_profile(profile)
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
        dmrs_symbols = pf3_dmrs_symbols(
            n_sym, profile.intra_slot_hopping, profile.additional_dmrs
        )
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
    the target BLER (1% or 0.1%).

    The value is the threshold that the achieved SNR is compared with to get
    the link margin. It is an approximation built from closed-form rules and
    fixed margins assumed by this model, not a result of link-level simulation
    or measurement. It accounts for channel coding / spreading gain; channel
    estimation loss is covered only by a fixed margin for PF2/PF3, so the DMRS
    density of the profile does not change the result.

    Base threshold by format:

    * PF0: ``-3.5 - 3 * log2(nrof_symbols)`` dB (-3.5 dB for 1 symbol,
      -6.5 dB for 2 symbols).
    * PF1: ``2.0 - 10 * log10(max(1, floor(nrof_symbols / 2) * 12))`` dB, a
      2 dB threshold lowered by the spreading gain over the UCI REs of one PRB
      (about -17.2 dB for 14 symbols and -11.8 dB for 4 symbols).
    * PF2 and PF3: ``10 * log10(2 ** (2 * r) - 1) + 2.8`` dB, where ``r`` is
      ``code_rate`` clamped to the range 0.05 to 0.85 and 2.8 dB is a fixed
      margin for finite block length coding and channel estimation.
    * Any other format: 0 dB.

    Two fixed penalties are then added: 1.5 dB when ``target_bler`` is 0.001
    or lower, and 1.8 dB when intra-slot hopping is disabled and fewer than
    4 PRBs are allocated (an assumed loss of frequency diversity).

    Args:
        profile: PUCCH configuration. Uses ``pucch_format``, ``nrof_symbols``
            (OFDM symbols), ``nrof_prbs`` (PRBs), ``target_bler`` (fraction)
            and ``intra_slot_hopping``.
        code_rate: Effective code rate (dimensionless), as returned by
            ``compute_available_res_and_coderate``. Used only for PF2 and PF3.

    Returns:
        The required SNR per RE in dB.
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
    Approximates 5G NR UE RF Power Amplifier Power-Added Efficiency (PAE).

    The rule is ``PAE = 0.40 * exp(-0.075 * backoff_db)`` with
    ``backoff_db = max(0, p_max_dbm - p_tx_dbm)``, clamped to the range 0.04 to
    0.45. At maximum power (no back-off) the curve gives 40%; the 0.45 ceiling
    is never reached. In power back-off PAE drops sharply: about 15% at 13 dB
    back-off (10 dBm with the default maximum), about 7% at 23 dB back-off
    (0 dBm), and the 4% floor from roughly 31 dB back-off. It exists so that
    the UE energy model reflects that a PA draws more DC power per transmitted
    mW when backed off, which leaves the fixed baseband and quiescent power as
    the larger part of the UE draw at low output power. The exponential shape
    and its constants are assumptions of this model, not a fit to a measured
    amplifier.

    Args:
        p_tx_dbm: UE transmit (PA output) power in dBm.
        p_max_dbm: UE maximum output power in dBm at which the peak efficiency
            applies. Defaults to 23 dBm.

    Returns:
        The PAE as a fraction (not a percentage), between 0.04 and 0.40.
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
    Performs the end-to-end link budget and energy calculation for a given
    PUCCH configuration and radio path loss.

    This is the main entry point of the module: it combines the helper
    functions into one result per (profile, path loss) pair. Every figure is an
    illustrative estimate. The steps are:

    1. RE counts, code rate and required SNR from
       ``compute_available_res_and_coderate`` and ``required_snr_db``.
    2. Noise floor = ``-174 + 10 * log10(nrof_prbs * PRB bandwidth in Hz) +
       gnb_noise_figure_db`` dBm.
    3. Open-loop transmit power = ``ue_p0_nominal_dbm + 10 * log10(nrof_prbs)
       + ue_alpha * path_loss_db``, clamped to the range -40 dBm to
       ``ue_pcmax_dbm``. No numerology (2**mu), Delta_TF or closed-loop term
       is applied.
    4. Achieved SNR = transmit power - path loss + ``gnb_array_gain_db`` -
       noise floor; link margin = achieved SNR - required SNR.
    5. UE energy = DC power x active time, where DC power =
       ``ue_bb_power_mw + ue_rf_quiescent_mw + transmit power in mW / PAE``
       (PAE from ``ue_pa_efficiency``) and active time = ``nrof_symbols`` x
       symbol duration.
    6. gNB sleep model (an assumption of this model that looks only at this
       PUCCH allocation): with intra-slot hopping the gNB is taken to be awake
       from ``starting_symbol`` to the end of the slot (``14 -
       starting_symbol`` symbols); without hopping it is awake for
       ``nrof_symbols`` symbols, wherever they are placed. The other symbols
       of the 14 count as micro-sleep. The average slot power is the
       symbol-weighted mean of ``gnb_active_rf_watts`` and
       ``gnb_microsleep_watts``.
    7. Annualised gNB UL energy = average slot power x UL time fraction x
       8760 h / 1000, with UL time fraction = ``ul_slots_per_sec`` x slot
       duration. This assumes every UL slot of the year carries the same
       allocation, so it is a rough scaling rather than a traffic model.
    8. REs per UE = allocated REs / ``max(1, mux_ues_per_prb)``.

    Args:
        profile: PUCCH configuration to evaluate.
        numerology: Numerology giving the PRB bandwidth (Hz), slot duration
            (ms) and symbol duration (us).
        node: UE and gNB radio and power parameters.
        path_loss_db: Path loss between UE and gNB in dB.

    Returns:
        A dict with these keys:

        * ``dmrs_res``: REs carrying DMRS (REs, int).
        * ``uci_res``: REs carrying UCI (REs, int).
        * ``code_rate``: effective code rate (dimensionless).
        * ``req_snr_db``: required SNR per RE (dB).
        * ``p_tx_dbm``: UE transmit power after clamping (dBm).
        * ``power_limited``: 1.0 if the unclamped open-loop power is above
          ``ue_pcmax_dbm``, otherwise 0.0.
        * ``achieved_snr_db``: SNR at the gNB after array gain (dB).
        * ``link_margin_db``: achieved minus required SNR (dB); the link is
          treated as closed when it is 0 or more.
        * ``active_us``: UE transmit duration (us).
        * ``pae_pct``: PA power-added efficiency (percent).
        * ``ue_dc_mw``: total UE DC power while transmitting (mW).
        * ``ue_energy_uj``: UE energy for one PUCCH transmission (uJ).
        * ``gnb_sleep_syms``: micro-sleep symbols per UL slot (OFDM symbols,
          int).
        * ``avg_gnb_watts``: average gNB power over the UL slot (W).
        * ``annual_gnb_kwh``: annualised gNB UL energy (kWh per year).
        * ``res_per_ue``: allocated REs divided by the multiplexed UEs (REs
          per UE).

    Raises:
        ValueError: If ``profile.pucch_format`` is not 0, 1, 2 or 3, or if
            ``profile.nrof_prbs`` is zero or negative (the logarithm fails).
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

    Each profile is drawn on its own grid of ``total_prbs`` rows by 14 symbol
    columns so that the occupied symbols and the symbols left free for gNB
    sleep can be seen side by side. Cells show ``H1``/``H2`` for the two hops
    of a hopped profile, ``LG`` (legacy) or ``OP`` (optimized) for a profile
    without hopping, ``zz`` for a symbol with no allocation on any PRB of the
    grid, and ``..`` otherwise. The ``zz`` marking is a drawing rule of this
    function and is separate from the sleep-symbol count returned by
    ``evaluate_pucch_link_and_energy``.

    Args:
        legacy_prof: Profile drawn in panel [A].
        opt_prof: Profile drawn in panel [B].
        total_prbs: Number of PRB rows in each grid (PRBs). It must be at least
            13, because PRB row 12 is always printed, and at least the
            ``nrof_prbs`` of each profile. The title line always reads
            "24 PRB SUBSET", whatever value is passed.

    Returns:
        A multi-line string: a banner with the legend, then for each panel a
        title, a symbol header and a subset of PRB rows, highest index first.
        Panel [A] prints rows ``total_prbs - 1``, ``total_prbs - 2``, 12, 3, 2,
        1 and 0; panel [B] prints rows ``total_prbs - 1``, 12, 3, 2, 1 and 0.
        Lines starting with "..." stand for the rows that are left out.

    Raises:
        IndexError: If an allocation extends past symbol 13 or past
            ``total_prbs``, or if ``total_prbs`` is below 13.
    """
    lines = []
    lines.append("=" * 88)
    lines.append("SPECTRUM GRID COMPARISON (14 OFDM SYMBOLS x 24 PRB SUBSET)")
    lines.append("Legend: [H1] = PUCCH Hop 1 | [H2] = PUCCH Hop 2 | [OP] = Optimized PUCCH | [zz] = gNB Sleep")
    lines.append("=" * 88)

    def build_grid(prof: PUCCHProfile, tag: str) -> List[List[str]]:
        """Build the ``total_prbs`` x 14 grid of four-character cells for one profile.

        With hopping, the first ``nrof_symbols // 2`` symbols of the allocation
        are marked " H1 " on the lowest ``nrof_prbs`` PRBs and the remaining
        symbols are marked " H2 " on the highest ``nrof_prbs`` PRBs. Without
        hopping, ``nrof_symbols`` symbols from ``starting_symbol`` are marked
        with ``tag`` on the lowest ``nrof_prbs`` PRBs. Every symbol column that
        is still empty on all PRBs is then marked " zz " (gNB sleep).

        Args:
            prof: Profile to draw.
            tag: Two-character label for the cells of a profile without
                hopping.

        Returns:
            A list of ``total_prbs`` rows indexed by PRB, each a list of 14
            cell strings indexed by OFDM symbol.

        Raises:
            IndexError: If the allocation extends past symbol 13 or past
                ``total_prbs``.
        """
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
    """Run the built-in PUCCH scenarios and print the link-budget and energy report.

    Uses 30 kHz subcarrier spacing (mu=1) and the default ``RadioNodeParams``.
    Six hard-coded profiles are evaluated in two groups: a 2-bit payload (PF1
    over 14 hopped symbols, PF1 over 4 symbols, PF0 over 1 symbol) and a 24-bit
    payload (PF3 on 1 PRB x 14 hopped symbols, PF3 on 4 PRBs x 4 symbols, PF2
    on 8 PRBs x 1 symbol). Each is evaluated at path losses of 105, 122 and
    136 dB and printed as one table row, marked PASS when the link margin is
    0 dB or more and FAIL otherwise. A summary then prints the percentage
    reduction in UE energy and in annualised gNB UL energy at 122 dB for four
    legacy-to-optimized pairs, followed by the ASCII grid for the PF3 pair.

    All printed numbers come from the illustrative approximations of this
    module. This function is what runs when the module is executed.

    Returns:
        None. The report is written to standard output.
    """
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
        """Return the percentage reduction from ``old_val`` to ``new_val``.

        Computed as ``(old_val - new_val) / old_val * 100``; the result is
        positive when the new value is smaller.

        Args:
            old_val: Baseline value (any unit; must not be zero).
            new_val: New value in the same unit.

        Returns:
            The reduction in percent.
        """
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

    for number, pair in (
        ("1", (r_pf1_leg, r_pf1_opt)), ("2", (r_pf1_leg, r_pf0_opt)),
        ("3", (r_pf3_leg, r_pf3_opt)), ("4", (r_pf3_leg, r_pf2_opt)),
    ):
        if link_note(*pair):
            print(f"   Comparison {number}:{link_note(*pair)}; its saving is not achievable.")

    print("\n" + render_spectrum_grid_comparison(pf3_legacy, pf3_opt_freq, total_prbs=24))


if __name__ == "__main__":
    run_full_analysis()
