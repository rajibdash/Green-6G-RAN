#!/usr/bin/env python3

"""
================================================================================
5G NR PUCCH Energy Efficiency, Carrier-Parameterized Link Budget & PRB Grid Simulator
================================================================================

AUTHOR:        Rajib Dash
STANDARDS REF: 3GPP TS 38.211 (Physical channels and modulation)
               3GPP TS 38.212 (Multiplexing and channel coding - Polar/RM)
               3GPP TS 38.213 (Physical layer procedures for control - Power Control)
               3GPP TS 38.101-1 (UE radio transmission and reception)
               3GPP TS 38.104 (Base Station (BS) radio transmission and reception)
               3GPP TR 38.864 (Study on network energy savings for NR)

--------------------------------------------------------------------------------
1. OVERVIEW & ENGINEERING PURPOSE
--------------------------------------------------------------------------------
This script provides a complete, carrier-parameterized 5G NR Physical Uplink
Control Channel (PUCCH) link-budget and energy-efficiency simulator. Unlike fixed-
parameter models, it explicitly models how fundamental RAN deployment choices:
  1. Subcarrier Spacing (SCS / numerology mu in {0, 1, 2}):
       - Scales OFDM symbol duration: T_sym = (1 ms / 14) / 2^mu
       - Doubles thermal noise power per PRB for every +1 step in mu (+3.01 dB)
       - Dictates TDD slot duration and symbol-level micro-sleep window lengths
  2. TDD Frame Structure & DL/UL Slot Ratio (e.g., DDDSU, DDDDDDDSUU, FDD):
       - Determines uplink duty cycle, special-slot (S-slot) UpPTS symbol availability,
         and how many slots per radio frame (10 ms) can enter deep gNB micro-sleep
       - Models consolidation of HARQ-ACK/CSI feedback into the S-slot UpPTS
  3. gNB Receiver Antenna & Massive MIMO Array Configuration (e.g., 2T2R, 4T4R,
     8T8R, 32T32R, 64T64R):
       - Computes coherent beamforming + spatial diversity combining gain:
         G_rx = 10 * log10(N_rx_eff) - implementation_loss_dB
       - Allows higher gNB array gain (e.g., 64T64R Massive MIMO) to compensate
         for shorter PUCCH durations (compressing 14 symbols -> 1 to 4 symbols)
         at mid-cell and cell-edge path losses!
       - Models gNB baseband + RF transceiver sleep power scaling by TRX chain count.

--------------------------------------------------------------------------------
2. PHYSICAL LAYER & ENERGY EQUATIONS IMPLEMENTED
--------------------------------------------------------------------------------
  A. Numerology & Timing (3GPP TS 38.211 Sec. 4.2):
       SCS = 15 * 2^mu kHz
       T_slot = 1.0 / (2^mu) ms
       T_sym_avg = T_slot / 14.0 ms  (includes cyclic prefix overhead)

  B. Thermal Noise Floor per PRB:
       N_prb_dBm = -174 + 10 * log10(12 * SCS_Hz) + NF_gNB_dB

  C. Open-Loop Uplink Power Control (3GPP TS 38.213 Sec. 7.2.1):
       P_PUCCH = min(P_CMAX, P0_PUCCH + 10*log10(2^mu * M_RB) + alpha * PL + Delta_TF)
       Note: Delta_TF accounts for bits-per-RE spectral efficiency (BPRE) in PF2/PF3.

  D. gNB Receiver Array & Beamforming Gain:
       G_array_dB = 10 * log10(N_rx_ports) - L_corr_dB
       (where L_corr_dB accounts for channel estimation / spatial correlation loss)

  E. Post-Combining Effective SNR vs. Target SNR:
       SNR_achieved = P_PUCCH - PL + G_array_dB - N_prb_dBm - 10*log10(M_RB)
       Link Margin  = SNR_achieved - SNR_required(format, payload_bits, code_rate)

  F. UE Power Amplifier (PA) Nonlinear Energy Model:
       Real 5G NR handset PAs exhibit peak Power-Added Efficiency (PAE ~ 38-42%)
       only near P_CMAX (23 dBm). At backed-off transmit powers (e.g., 0 to 10 dBm),
       PAE drops steeply unless Envelope Tracking (ET) or Digital Pre-Distortion
       (DPD) is active. Compressing symbols reduces RF active duration T_tx,
       directly cutting UE battery energy: E_UE = (P_RF_W / PAE(P_tx) + P_BB_W) * T_tx.

  G. gNB Symbol-Level Micro-Sleep (Cell DTX/DRX - 3GPP Rel-18):
       When PUCCH is packed into the trailing symbols of a UL slot or S-slot UpPTS
       (e.g., Symbols 10-13 or Symbol 13), preceding idle symbols without PUSCH/SRS
       allow the gNB to gate PA/LNA/ADC bias currents (micro-sleep), saving energy
       proportional to active TRX count and idle symbol duration.
       e.g., SBPS and SBPR features are supported for Radio in DL transmission, but 
       gNB side Symbol level micro-sleep TX not supported.

Run with: python -m green_6g_ran.pucch_energy_optimization_sim_tdd
The formulas are illustrative approximations, not a standards-compliance
implementation or a validated prediction of measured performance.
================================================================================
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple
import math

if __package__ in (None, ""):  # executed as a file: make the package importable
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.pucch_symbol_reduction import pf3_dmrs_symbols


# ==============================================================================
# 1. 5G NR CARRIER INFO, TDD FRAME & gNB ANTENNA CONFIGURATION DATA MODELS
# ==============================================================================

@dataclass
class CarrierProfile:
    """
    Defines the 5G NR RF carrier info, numerology (SCS), BWP size, and gNB receiver
    hardware architecture.

    One instance describes a deployment that ``CarrierPUCCHSimulator``
    evaluates. The properties derive the timing, noise and array-gain values
    that the link budget needs; they assume 12 subcarriers per PRB and
    14 OFDM symbols per slot. No field is range-checked, and the values in the
    built-in profiles are assumptions of this model.

    Attributes:
        name: Label printed in the report.
        band: NR band label such as "n78". Printed only.
        center_freq_ghz: Carrier centre frequency in GHz. Printed only; path
            loss is an input of the model and is not derived from it.
        mu: Subcarrier-spacing index (dimensionless integer): 0 (15 kHz),
            1 (30 kHz), 2 (60 kHz).
        channel_bw_mhz: Carrier bandwidth in MHz. No calculation reads it.
        n_bwp_prbs: Active UL bandwidth-part size in PRBs. Printed only.
        gnb_rx_ports: Number of gNB receive branches (dimensionless). Sets the
            ideal array gain ``10 * log10(gnb_rx_ports)``.
        gnb_array_corr_loss_db: Loss in dB subtracted from the ideal array
            gain for spatial correlation and imperfect channel knowledge.
        gnb_noise_figure_db: gNB receiver noise figure in dB.
        gnb_active_rx_power_w: gNB RF and baseband receive power in W while
            the receiver is awake.
        gnb_microsleep_power_w: gNB power in W during symbol-level sleep.
        ue_pcmax_dbm: Maximum UE transmit power in dBm (default 23 dBm, power
            class 3).
    """
    name: str
    band: str
    center_freq_ghz: float
    mu: int                        # Numerology: 0 (15 kHz), 1 (30 kHz), 2 (60 kHz)
    channel_bw_mhz: float          # Carrier bandwidth (e.g., 20, 40, 100 MHz)
    n_bwp_prbs: int                # Active UL BWP PRB count (e.g., 51, 106, 273)
    gnb_rx_ports: int              # gNB logical/physical RX branches (2, 4, 8, 32, 64)
    gnb_array_corr_loss_db: float  # Spatial correlation / imperfect CSI loss (dB)
    gnb_noise_figure_db: float     # gNB receiver noise figure (typically 2.5 - 5.0 dB)
    gnb_active_rx_power_w: float   # gNB RF + Baseband RX active power per slot (W)
    gnb_microsleep_power_w: float  # gNB deep symbol-sleep power (W)
    ue_pcmax_dbm: float = 23.0     # UE Power Class 3 max output power (23 dBm)

    @property
    def scs_khz(self) -> int:
        """Subcarrier spacing in kHz, computed as 15 * 2**mu."""
        return 15 * (2 ** self.mu)

    @property
    def prb_bw_hz(self) -> float:
        """Bandwidth of one PRB in Hz: 12 subcarriers times the subcarrier spacing."""
        return 12.0 * self.scs_khz * 1000.0

    @property
    def slot_duration_ms(self) -> float:
        """Slot duration in ms, computed as 1 / 2**mu (1 ms at mu=0, 0.5 ms at mu=1)."""
        return 1.0 / (2 ** self.mu)

    @property
    def symbol_duration_ms(self) -> float:
        """Average OFDM symbol duration in ms: the slot duration divided evenly by 14.

        Every symbol is given the same duration, cyclic prefix included; this is
        a simplification of this model.
        """
        return self.slot_duration_ms / 14.0

    @property
    def thermal_noise_per_prb_dbm(self) -> float:
        """Noise power in one PRB in dBm: kTB + NF per PRB (12 subcarriers).

        Computed as -174 dBm/Hz + 10 * log10(PRB bandwidth in Hz) + the gNB
        noise figure in dB.
        """
        return -174.0 + 10.0 * math.log10(self.prb_bw_hz) + self.gnb_noise_figure_db

    @property
    def gnb_rx_array_gain_db(self) -> float:
        """Net gNB receive array gain in dB.

        Coherent beamforming + diversity combining gain across gNB RX ports,
        computed as 10 * log10(gnb_rx_ports) - gnb_array_corr_loss_db. Treating
        the gain as this ideal value minus a fixed loss is an assumption of
        this model.
        """
        return 10.0 * math.log10(self.gnb_rx_ports) - self.gnb_array_corr_loss_db


@dataclass
class TDDFramePattern:
    """
    Defines the 3GPP TS 38.213 TDD DL-UL pattern periodicity and slot structure.
    Example patterns:
      - 'DDDSU' (2.5 ms period at 30 kHz SCS): 3 DL, 1 Special (10D:2G:2U), 1 UL
      - 'DDDDDDDSUU' (5.0 ms period at 30 kHz SCS): 7 DL, 1 Special (6D:4G:4U), 2 UL
      - 'FDD_UL' (1.0 ms period at 15 kHz SCS): Continuous UL availability

    The model uses the pattern for two things: the number of UL-capable slots
    per second, which scales the annualised gNB energy, and the number of UL
    symbols at the end of the special slot (UpPTS), which decides whether a
    short PUCCH fits there. The built-in instances come from
    ``build_tdd_patterns`` (the FDD one is keyed "FDD_CONTINUOUS"). The class
    does not check that the special-slot symbol counts add up to 14 or that
    the slot counts fill the periodicity for a given numerology.

    Attributes:
        name: Label printed in the report.
        periodicity_ms: Duration of one pattern period in ms.
        dl_slots_per_period: Number of DL slots in one period (slots).
        special_slots_per_period: Number of special slots in one period
            (slots).
        ul_slots_per_period: Number of full UL slots in one period (slots).
        special_slot_dl_syms: DL symbols in the special slot (OFDM symbols).
            No calculation reads it.
        special_slot_gp_syms: Guard-period symbols in the special slot (OFDM
            symbols). No calculation reads it.
        special_slot_ul_syms: UL (UpPTS) symbols at the end of the special
            slot, available for Short PUCCH / SRS (OFDM symbols).
    """
    name: str
    periodicity_ms: float
    dl_slots_per_period: int
    special_slots_per_period: int
    ul_slots_per_period: int
    special_slot_dl_syms: int
    special_slot_gp_syms: int
    special_slot_ul_syms: int      # UpPTS symbols available for Short PUCCH / SRS

    @property
    def total_slots_per_period(self) -> int:
        """Number of slots in one pattern period (DL + special + UL slots)."""
        return self.dl_slots_per_period + self.special_slots_per_period + self.ul_slots_per_period

    @property
    def periods_per_second(self) -> float:
        """Pattern periods per second, computed as 1000 / periodicity_ms."""
        return 1000.0 / self.periodicity_ms

    @property
    def ul_slots_per_second(self) -> float:
        """Full UL slots per second (UL slots per period times periods per second)."""
        return self.ul_slots_per_period * self.periods_per_second

    @property
    def special_slots_per_second(self) -> float:
        """Special slots per second (slots per period times periods per second)."""
        return self.special_slots_per_period * self.periods_per_second

    @property
    def total_ul_capable_slots_per_sec(self) -> float:
        """Slots per second that can carry uplink.

        Full UL slots + Special slots with UpPTS >= 1 symbol. A special slot
        counts as one whole slot however few UL symbols it has; the result
        sets the uplink time fraction of the annualised gNB energy.
        """
        s_usable = self.special_slots_per_second if self.special_slot_ul_syms >= 1 else 0.0
        return self.ul_slots_per_second + s_usable


@dataclass
class PUCCHFormatConfig:
    """
    3GPP TS 38.211 / 38.213 resource allocation parameters for a PUCCH format.

    One instance is one PUCCH allocation together with its payload and
    open-loop power-control settings; ``CarrierPUCCHSimulator.evaluate_link``
    takes it as input. The dataclass does not check its fields on creation;
    call ``validate`` (``evaluate_link`` does) to apply the basic limits.

    Attributes:
        label: Name printed in the report and used in error messages.
        fmt: PUCCH format number: 0, 1, 2 or 3.
        n_prbs: Allocated PRBs in frequency (1 for PF0/PF1; 1..16 for PF2/PF3).
        n_symbols: Allocated OFDM symbols in time (1-2 for PF0/PF2; 4-14 for
            PF1/PF3).
        start_symbol: Index of the first allocated OFDM symbol in the slot
            (0..13).
        intra_slot_hopping: True for two frequency hops per slot, False for a
            contiguous allocation. In this model it lowers the required SNR by
            a fixed diversity allowance and is shown in the report; it does
            not change the RE counts or the gNB sleep estimate.
        additional_dmrs: True selects 4 instead of 2 DMRS symbols for PF3
            allocations of 10 symbols or more. Other cases ignore it.
        payload_bits: UCI payload in bits (1-2 for PF0/PF1; 3-64+ for PF2/PF3).
        p0_nominal_dbm: Open-loop target received power per PRB in dBm.
        alpha: Path-loss compensation factor (dimensionless; default 1.0
            compensates the whole path loss).
        multiplexed_ues_per_prb: Number of UEs code-multiplexed on the same
            PRB (default 1). No calculation in this module reads it.
    """
    label: str
    fmt: int                       # 0, 1, 2, or 3
    n_prbs: int                    # Allocated PRBs in frequency (1 for PF0/1; 1..16 for PF2/3)
    n_symbols: int                 # Allocated OFDM symbols in time (1-2 for PF0/2; 4-14 for PF1/3)
    start_symbol: int              # Starting symbol index (0..13)
    intra_slot_hopping: bool       # True = 2 frequency hops per slot; False = contiguous
    additional_dmrs: bool          # Used in PF3 (adds extra DMRS symbols for high Doppler)
    payload_bits: int              # UCI bits (1-2 for PF0/1; 3-64+ for PF2/3)
    p0_nominal_dbm: float          # Open-loop target received power per PRB (dBm)
    alpha: float = 1.0             # Path-loss compensation factor (typically 1.0 for PUCCH)
    multiplexed_ues_per_prb: int = 1  # CDM capacity (up to 12 for PF0, 24 for PF1)

    def validate(self) -> None:
        """Check the symbol and PRB allocation against the basic limits of the format.

        The rules are applied in this order and the first one broken raises:

        1. ``start_symbol + n_symbols`` must not exceed 14 OFDM symbols.
        2. PF0 and PF2 (short PUCCH) must use 1 or 2 symbols.
        3. PF1 and PF3 (long PUCCH) must use 4 to 14 symbols.
        4. PF0 and PF1 must be 1 PRB wide.

        It exists so that ``evaluate_link`` rejects allocations that do not fit
        in a slot before computing a link budget. The format number, the upper
        PRB limit, a negative ``start_symbol`` and the payload size are not
        checked here (an unsupported format is rejected by
        ``compute_re_breakdown``).

        Returns:
            None.

        Raises:
            ValueError: If one of the four rules is broken. The message starts
                with ``label``.
        """
        if self.start_symbol + self.n_symbols > 14:
            raise ValueError(f"{self.label}: start_symbol + n_symbols exceeds 14 OFDM symbols.")
        if self.fmt in (0, 2) and self.n_symbols not in (1, 2):
            raise ValueError(f"{self.label}: Short PUCCH (PF{self.fmt}) must be 1 or 2 symbols.")
        if self.fmt in (1, 3) and not (4 <= self.n_symbols <= 14):
            raise ValueError(f"{self.label}: Long PUCCH (PF{self.fmt}) must be 4 to 14 symbols.")
        if self.fmt in (0, 1) and self.n_prbs != 1:
            raise ValueError(f"{self.label}: PF{self.fmt} is strictly 1 PRB wide.")
        if self.fmt in (2, 3) and not 1 <= self.n_prbs <= 16:
            raise ValueError(f"{self.label}: PF{self.fmt} uses 1 to 16 PRBs.")
        if self.start_symbol < 0:
            raise ValueError(f"{self.label}: start_symbol must not be negative.")

    def compute_re_breakdown(self) -> Tuple[int, int, int]:
        """
        Computes the Resource Element (RE) allocation per slot per UE.

        The split between DMRS and UCI REs uses simplified per-format rules
        (12 subcarriers per PRB) and is an illustrative approximation. The UCI
        RE count feeds the required-SNR and Delta_TF estimates. ``validate`` is
        not called here. With ``n`` = ``n_symbols``:

        * PF0: sequence based, no DMRS; all REs count as UCI.
        * PF1: ``n // 2`` UCI symbols and ``n - n // 2`` DMRS symbols. The DMRS
          and UCI counts are for one PRB (12 REs per symbol) and are not
          multiplied by ``n_prbs``.
        * PF2: 4 DMRS REs and 8 UCI REs per PRB in every symbol.
        * PF3: whole symbols carry DMRS: 1 symbol for ``n == 4``, 2 symbols
          for any other ``n`` up to 9, otherwise 4 symbols with
          ``additional_dmrs`` or 2 without. ``intra_slot_hopping`` does not
          change the count.

        Returns:
            A tuple ``(total_res, dmrs_res, uci_res)``:

            * ``total_res``: ``n_prbs * n_symbols * 12`` allocated REs (REs).
            * ``dmrs_res``: REs carrying DMRS (REs).
            * ``uci_res``: REs carrying UCI (REs).

        Raises:
            ValueError: If ``fmt`` is not 0, 1, 2 or 3.
        """
        total_res = self.n_prbs * self.n_symbols * 12
        if self.fmt == 0:
            # Sequence-based selection (no DMRS)
            return total_res, 0, total_res
        elif self.fmt == 1:
            # Alternating DMRS and UCI symbols (floor(N/2) UCI, ceil(N/2) DMRS)
            n_uci_syms = self.n_symbols // 2
            n_dmrs_syms = self.n_symbols - n_uci_syms
            return total_res, n_dmrs_syms * 12, n_uci_syms * 12
        elif self.fmt == 2:
            # Comb-3 DMRS in every symbol (4 DMRS REs + 8 UCI REs per PRB-symbol)
            dmrs_res = self.n_prbs * self.n_symbols * 4
            uci_res = self.n_prbs * self.n_symbols * 8
            return total_res, dmrs_res, uci_res
        elif self.fmt == 3:
            # Dedicated DM-RS symbols per 3GPP TS 38.211 Table 6.4.1.3.3.2-1
            n_dmrs_syms = pf3_dmrs_symbols(
                self.n_symbols, self.intra_slot_hopping, self.additional_dmrs
            )
            n_uci_syms = self.n_symbols - n_dmrs_syms
            dmrs_res = self.n_prbs * n_dmrs_syms * 12
            uci_res = self.n_prbs * n_uci_syms * 12
            return total_res, dmrs_res, uci_res
        raise ValueError(f"Unsupported PUCCH format: {self.fmt}")


# ==============================================================================
# 2. PHYSICAL LAYER LINK BUDGET & ENERGY SIMULATION ENGINE
# ==============================================================================

def link_note(*results: Dict) -> str:
    """Note to print when a compared configuration does not close the link.

    Args:
        results: Dicts from ``CarrierPUCCHSimulator.evaluate_link``.

    Returns:
        `` [link fails in this model]`` if any result is not ``closed``,
        otherwise an empty string.
    """
    return "" if all(result["closed"] for result in results) else " [link fails in this model]"


class CarrierPUCCHSimulator:
    """
    Evaluates link-budget feasibility, UE PA energy consumption, and gNB
    micro-sleep savings for any combination of CarrierProfile, TDDFramePattern,
    and PUCCHFormatConfig.

    The carrier and frame pattern are fixed when the simulator is created; the
    PUCCH configuration and the path loss are passed to each call of
    ``evaluate_link``. All results are illustrative estimates built from the
    approximations documented on the methods.

    Attributes:
        carrier: Carrier, numerology and gNB receiver parameters.
        tdd: Frame pattern giving the UL-capable slots per second and the
            UpPTS length.
    """

    def __init__(self, carrier: CarrierProfile, tdd: TDDFramePattern):
        """Store the carrier and frame pattern used by every evaluation.

        Args:
            carrier: Carrier, numerology and gNB receiver parameters.
            tdd: TDD (or FDD) frame pattern of the carrier.
        """
        self.carrier = carrier
        self.tdd = tdd

    def required_snr_db(self, cfg: PUCCHFormatConfig) -> float:
        """
        Models target post-combining SNR (dB) required to detect a PUCCH configuration.

        The threshold stands for < 1% UCI BLER (or < 0.1% DTX-to-ACK false
        alarm for PF0/PF1) under TDL-C 300ns fading. The code does not simulate
        a channel or an error rate: the value comes from the closed-form rules
        and fixed constants below, which are assumptions of this model. It is
        the threshold that the achieved SNR is compared with to get the link
        margin.

        * PF0 and PF1: ``base - 10 * log10(max(uci_res, 12) / 12) - hopping``,
          with ``base`` = 2.2 dB (PF0) or 1.5 dB (PF1), a processing gain that
          grows with the number of UCI REs relative to 12, and ``hopping`` =
          1.2 dB when intra-slot hopping is on, otherwise 0.
        * PF2 and PF3: ``10 * log10(max(2 ** (1.35 * rate) - 1, 0.08)) + gap -
          hopping``, where ``rate`` = ``payload_bits / uci_res`` (bits per RE,
          no CRC bits added) capped at 1.8, ``gap`` = 2.8 dB for more than
          11 payload bits or 3.4 dB otherwise, and ``hopping`` = 1.0 dB when
          intra-slot hopping is on, otherwise 0.

        Args:
            cfg: PUCCH configuration. Uses ``fmt``, ``payload_bits`` (bits),
                ``intra_slot_hopping`` and the UCI RE count from
                ``compute_re_breakdown``.

        Returns:
            The required SNR in dB.

        Raises:
            ValueError: If ``cfg.fmt`` is not 0, 1, 2 or 3 (raised by
                ``compute_re_breakdown``).
        """
        _, _, uci_res = cfg.compute_re_breakdown()

        if cfg.fmt in (0, 1):
            # Coherent/Non-coherent sequence detection gain scales with UCI REs
            # Baseline: 12 REs (1 sym PF0) needs ~ +2.2 dB; 84 REs (14 sym PF1) needs ~ -7.0 dB
            base_snr = 2.2 if cfg.fmt == 0 else 1.5
            processing_gain = 10.0 * math.log10(max(uci_res, 12) / 12.0)
            hopping_diversity = 1.2 if cfg.intra_slot_hopping else 0.0
            return base_snr - processing_gain - hopping_diversity

        else:
            # PF2 / PF3 QPSK + Reed-Muller (<=11 bits) or Polar Coding (>11 bits)
            bpre = cfg.payload_bits / max(uci_res, 1)
            effective_rate = min(bpre, 1.8)
            shannon_snr = 10.0 * math.log10(max((2.0 ** (1.35 * effective_rate)) - 1.0, 0.08))
            polar_gap_db = 2.8 if cfg.payload_bits > 11 else 3.4
            hopping_diversity = 1.0 if cfg.intra_slot_hopping else 0.0
            return shannon_snr + polar_gap_db - hopping_diversity

    def delta_tf_db(self, cfg: PUCCHFormatConfig) -> float:
        """
        Computes the power control BPRE boost (Delta_TF) in dB for PF2/PF3.

        A simplified form of the 3GPP TS 38.213 Sec. 7.2.1 term, used as an
        approximation. PF0 and PF1 return 0 dB. For PF2 and PF3,
        ``BPRE = payload_bits / uci_res`` (bits per RE) and the result is
        ``10 * log10(2 ** (1.25 * BPRE) - 1)`` floored at 0 dB. The boost is
        therefore 0 dB until BPRE exceeds 0.8 bits per RE, which none of the
        configurations from ``build_pucch_configurations`` reaches. Above that
        point it raises UE Tx power when symbol compression increases code
        rate.

        Args:
            cfg: PUCCH configuration. Uses ``fmt``, ``payload_bits`` (bits) and
                the UCI RE count from ``compute_re_breakdown``.

        Returns:
            The transmit-power offset in dB (0 or more).

        Raises:
            ValueError: If ``cfg.fmt`` is not 0, 1, 2 or 3 (raised by
                ``compute_re_breakdown``).
        """
        if cfg.fmt in (0, 1):
            return 0.0
        _, _, uci_res = cfg.compute_re_breakdown()
        bpre = cfg.payload_bits / max(uci_res, 1)
        val = (2.0 ** (1.25 * bpre)) - 1.0
        return max(0.0, 10.0 * math.log10(max(val, 1.0)))

    def ue_pa_efficiency(self, tx_power_dbm: float) -> float:
        """
        Approximates the handset Power Amplifier (PA) Power-Added Efficiency (PAE).

        Nonlinear rule: ``PAE = 0.40 * exp(-0.075 * backoff_db)`` with
        ``backoff_db = max(0, carrier.ue_pcmax_dbm - tx_power_dbm)``, clamped
        to the range 0.06 to 0.40. Peak PAE = 40% at P_CMAX (23 dBm by
        default); it drops in deep back-off regimes, to about 7% at 23 dB
        back-off and to the 6% floor from roughly 25 dB back-off. It exists so
        that the UE energy model charges more DC power per transmitted mW at
        low output power. The exponential shape and its constants are
        assumptions of this model, not a fit to a measured amplifier.

        Args:
            tx_power_dbm: UE transmit (PA output) power in dBm.

        Returns:
            The PAE as a fraction (not a percentage), between 0.06 and 0.40.
        """
        backoff_db = max(0.0, self.carrier.ue_pcmax_dbm - tx_power_dbm)
        pae = 0.40 * math.exp(-0.075 * backoff_db)
        return max(0.06, min(0.40, pae))

    def evaluate_link(self, cfg: PUCCHFormatConfig, path_loss_db: float) -> Dict:
        """
        Runs the physical-layer link budget and per-transmission energy
        calculation for a single UE at a given path loss.

        Every figure is an illustrative estimate. The steps are:

        1. ``cfg.validate()`` and the RE breakdown.
        2. Open-loop transmit power = ``p0_nominal_dbm + 10 * log10(2 ** mu *
           n_prbs) + alpha * path_loss_db + Delta_TF``, clamped to the range
           -40 dBm to ``carrier.ue_pcmax_dbm``.
        3. Achieved SNR = transmit power - path loss + gNB array gain - (noise
           per PRB + ``10 * log10(n_prbs)``); link margin = achieved SNR -
           required SNR; the link is closed when the unrounded margin is 0 dB
           or more.
        4. UE energy = ``(RF power in W / PAE + 0.085 W) * transmit duration``,
           with transmit duration = ``n_symbols`` x symbol duration. The
           0.085 W baseband term is a fixed assumption.
        5. UpPTS fit: true when the pattern has a special slot, the allocation
           starts at or after symbol ``14 - special_slot_ul_syms`` and ends
           within the slot. It is reported only and changes no other output.
        6. gNB sleep model (an assumption of this model that looks only at
           this PUCCH allocation): idle symbols = ``14 - n_symbols``, whatever
           the start symbol or hopping setting; if there are 2 or more, 0.5
           symbol is deducted as ramp overhead. The average slot power is the
           mean of ``gnb_active_rx_power_w`` and ``gnb_microsleep_power_w``
           weighted by the sleep share of the 14 symbols.
        7. Annualised gNB UL energy = average slot power x UL time fraction x
           8760 h / 1000, with UL time fraction = UL-capable slots per second
           (special slots counted as whole slots) x slot duration. This
           assumes every UL-capable slot of the year carries the same
           allocation, so it is a rough scaling rather than a traffic model.

        Args:
            cfg: PUCCH configuration to evaluate.
            path_loss_db: Path loss between UE and gNB in dB.

        Returns:
            A dict with these keys (numeric values are rounded as noted):

            * ``label``: ``cfg.label`` (str).
            * ``fmt``: format name such as "PF1" (str).
            * ``prb_x_sym``: allocation as "<PRBs>x<OFDM symbols>" (str).
            * ``start_sym``: index of the first allocated OFDM symbol (int).
            * ``hopping``: "On" or "Off" (str).
            * ``total_res``: allocated REs (REs, int).
            * ``dmrs_pct``: share of allocated REs carrying DMRS (percent,
              1 decimal).
            * ``tx_dur_ms``: UE transmit duration (ms, 4 decimals).
            * ``p_tx_dbm``: UE transmit power after clamping (dBm, 1 decimal).
            * ``power_limited``: True if the unclamped open-loop power is
              above ``carrier.ue_pcmax_dbm`` (bool).
            * ``pae_pct``: PA power-added efficiency (percent, 1 decimal).
            * ``snr_ach_db``: achieved SNR at the gNB (dB, 1 decimal).
            * ``snr_req_db``: required SNR (dB, 1 decimal).
            * ``margin_db``: achieved minus required SNR (dB, 1 decimal).
            * ``closed``: True if the unrounded margin is 0 dB or more (bool).
            * ``ue_energy_uj``: UE energy for one PUCCH transmission (uJ,
              2 decimals).
            * ``fits_uppts``: True if the allocation lies in the UpPTS of a
              pattern that has a special slot (bool).
            * ``sleep_syms``: gNB sleep symbols per slot after ramp overhead
              (OFDM symbols, 1 decimal).
            * ``gnb_kwh_yr``: annualised gNB UL energy (kWh per year,
              1 decimal).

        Raises:
            ValueError: If ``cfg.validate()`` rejects the allocation, if
                ``cfg.fmt`` is not 0, 1, 2 or 3, or if ``cfg.n_prbs`` is zero
                or negative (the logarithm fails).
        """
        cfg.validate()
        total_res, dmrs_res, uci_res = cfg.compute_re_breakdown()

        # 1. Open-loop UE transmit power (TS 38.213)
        dtf = self.delta_tf_db(cfg)
        bw_factor_db = 10.0 * math.log10((2 ** self.carrier.mu) * cfg.n_prbs)
        p_tx_unclamped = cfg.p0_nominal_dbm + bw_factor_db + cfg.alpha * path_loss_db + dtf
        p_tx_dbm = min(self.carrier.ue_pcmax_dbm, max(-40.0, p_tx_unclamped))
        power_limited = p_tx_unclamped > self.carrier.ue_pcmax_dbm

        # 2. Received power and post-combining SNR at gNB
        rx_power_total_dbm = p_tx_dbm - path_loss_db + self.carrier.gnb_rx_array_gain_db
        noise_total_dbm = self.carrier.thermal_noise_per_prb_dbm + 10.0 * math.log10(cfg.n_prbs)
        snr_achieved_db = rx_power_total_dbm - noise_total_dbm
        snr_req_db = self.required_snr_db(cfg)
        link_margin_db = snr_achieved_db - snr_req_db
        link_closed = link_margin_db >= 0.0

        # 3. UE transmission duration & energy per PUCCH burst
        tx_duration_ms = cfg.n_symbols * self.carrier.symbol_duration_ms
        tx_duration_s = tx_duration_ms * 1e-3
        p_rf_watts = 10.0 ** ((p_tx_dbm - 30.0) / 10.0)
        pae = self.ue_pa_efficiency(p_tx_dbm)
        ue_baseband_w = 0.085  # 85 mW active UL baseband + synthesizer overhead
        ue_total_power_w = (p_rf_watts / pae) + ue_baseband_w
        ue_energy_uj = ue_total_power_w * tx_duration_s * 1e6

        # 4. gNB micro-sleep opportunity & annualized cell-level UL energy
        fits_in_special_uppts = (
            self.tdd.special_slots_per_period > 0
            and cfg.start_symbol >= 14 - self.tdd.special_slot_ul_syms
            and cfg.start_symbol + cfg.n_symbols <= 14
        )
        idle_symbols_per_slot = 14 - cfg.n_symbols
        ramp_overhead_syms = 0.5 if idle_symbols_per_slot >= 2 else 0.0
        effective_sleep_syms = max(0.0, idle_symbols_per_slot - ramp_overhead_syms)
        sleep_ratio = effective_sleep_syms / 14.0

        avg_gnb_slot_power_w = (
            (1.0 - sleep_ratio) * self.carrier.gnb_active_rx_power_w
            + sleep_ratio * self.carrier.gnb_microsleep_power_w
        )
        ul_time_fraction = (
            self.tdd.total_ul_capable_slots_per_sec * self.carrier.slot_duration_ms
        ) / 1000.0
        gnb_annual_ul_kwh = (avg_gnb_slot_power_w * ul_time_fraction * 8760.0) / 1000.0

        return {
            "label": cfg.label,
            "fmt": f"PF{cfg.fmt}",
            "prb_x_sym": f"{cfg.n_prbs}x{cfg.n_symbols}",
            "start_sym": cfg.start_symbol,
            "hopping": "On" if cfg.intra_slot_hopping else "Off",
            "total_res": total_res,
            "dmrs_pct": round(100.0 * dmrs_res / total_res, 1),
            "tx_dur_ms": round(tx_duration_ms, 4),
            "p_tx_dbm": round(p_tx_dbm, 1),
            "power_limited": power_limited,
            "pae_pct": round(pae * 100.0, 1),
            "snr_ach_db": round(snr_achieved_db, 1),
            "snr_req_db": round(snr_req_db, 1),
            "margin_db": round(link_margin_db, 1),
            "closed": link_closed,
            "ue_energy_uj": round(ue_energy_uj, 2),
            "fits_uppts": fits_in_special_uppts,
            "sleep_syms": round(effective_sleep_syms, 1),
            "gnb_kwh_yr": round(gnb_annual_ul_kwh, 1),
        }


# ==============================================================================
# 3. PRE-DEFINED DEPLOYMENT PROFILES (CARRIERS, TDD PATTERNS, PUCCH SETS)
# ==============================================================================

def build_carrier_profiles() -> List[CarrierProfile]:
    """
    Builds three example 5G NR carrier & antenna deployments for the study.

    The parameter values (array loss, noise figure, gNB active and sleep
    power) are assumptions of this model chosen for illustration, not
    measurements of a product. The order matters: ``run_full_study`` and the
    tests refer to the profiles by index.

      1. Mid-Band C-Band TDD Macro (n78, 30 kHz SCS, 64T64R Massive MIMO)
      2. Mid-Band C-Band TDD Mid-Tier (n78, 30 kHz SCS, 8T8R)
      3. Low/Mid FDD Coverage Layer (n1, 15 kHz SCS, 4T4R)

    Returns:
        A list of three ``CarrierProfile`` objects in the order above:

        * index 0: 100 MHz, 273 PRBs, 64 RX ports with 2.5 dB array loss,
          3.5 dB noise figure, 145 W active and 28 W sleep power.
        * index 1: 40 MHz, 106 PRBs, 8 RX ports with 1.5 dB array loss,
          3.5 dB noise figure, 52 W active and 14 W sleep power.
        * index 2: 20 MHz, 106 PRBs, 4 RX ports with 1.0 dB array loss,
          3.0 dB noise figure, 34 W active and 10 W sleep power.
    """
    return [
        CarrierProfile(
            name="C-Band 3.5GHz Massive MIMO",
            band="n78",
            center_freq_ghz=3.5,
            mu=1,                          # 30 kHz SCS (0.5 ms slot, 35.71 us symbol)
            channel_bw_mhz=100.0,
            n_bwp_prbs=273,
            gnb_rx_ports=64,               # 64T64R -> +18.06 dB theoretical array gain
            gnb_array_corr_loss_db=2.5,    # Net +15.6 dB coherent receiver gain
            gnb_noise_figure_db=3.5,
            gnb_active_rx_power_w=145.0,   # 64-TRX RF + L1 baseband active RX power
            gnb_microsleep_power_w=28.0,   # Deep symbol-level TRX bias gating
        ),
        CarrierProfile(
            name="C-Band 3.5GHz 8T8R Macro",
            band="n78",
            center_freq_ghz=3.5,
            mu=1,                          # 30 kHz SCS
            channel_bw_mhz=40.0,
            n_bwp_prbs=106,
            gnb_rx_ports=8,                # 8T8R -> +9.03 dB theoretical array gain
            gnb_array_corr_loss_db=1.5,    # Net +7.5 dB receiver gain
            gnb_noise_figure_db=3.5,
            gnb_active_rx_power_w=52.0,
            gnb_microsleep_power_w=14.0,
        ),
        CarrierProfile(
            name="Low/Mid FDD 2.1GHz 4T4R",
            band="n1",
            center_freq_ghz=2.1,
            mu=0,                          # 15 kHz SCS (1.0 ms slot, 71.43 us symbol)
            channel_bw_mhz=20.0,
            n_bwp_prbs=106,
            gnb_rx_ports=4,                # 4T4R -> +6.02 dB theoretical array gain
            gnb_array_corr_loss_db=1.0,    # Net +5.0 dB receiver gain
            gnb_noise_figure_db=3.0,
            gnb_active_rx_power_w=34.0,
            gnb_microsleep_power_w=10.0,
        ),
    ]


def build_tdd_patterns() -> Dict[str, TDDFramePattern]:
    """Builds the example TDD and FDD frame configurations used by the study.

    The patterns give the simulator the number of UL-capable slots per second
    and the UpPTS length of the special slot. They are example configurations
    selected for this model.

    Returns:
        A dict mapping a short key to a ``TDDFramePattern``:

        * ``"DDDSU_10_2_2"``: 2.5 ms period with 3 DL slots, 1 special slot and
          1 UL slot; the special slot has 10 DL, 2 guard and 2 UL symbols.
        * ``"DDDDDDDSUU_6_4_4"``: 5 ms period with 7 DL slots, 1 special slot
          and 2 UL slots; the special slot has 6 DL, 4 guard and 4 UL symbols.
        * ``"FDD_CONTINUOUS"``: 1 ms period with 1 UL slot and no DL or special
          slots, standing for a paired UL carrier that is always available.
    """
    return {
        "DDDSU_10_2_2": TDDFramePattern(
            name="DDDSU (2.5ms, S=10D:2G:2U)",
            periodicity_ms=2.5,
            dl_slots_per_period=3,
            special_slots_per_period=1,
            ul_slots_per_period=1,
            special_slot_dl_syms=10,
            special_slot_gp_syms=2,
            special_slot_ul_syms=2,        # UpPTS holds 1-2 symbol Short PUCCH (PF0/PF2)!
        ),
        "DDDDDDDSUU_6_4_4": TDDFramePattern(
            name="DDDDDDDSUU (5ms, S=6D:4G:4U)",
            periodicity_ms=5.0,
            dl_slots_per_period=7,
            special_slots_per_period=1,
            ul_slots_per_period=2,
            special_slot_dl_syms=6,
            special_slot_gp_syms=4,
            special_slot_ul_syms=4,        # UpPTS holds 4-symbol compressed PF1/PF3!
        ),
        "FDD_CONTINUOUS": TDDFramePattern(
            name="FDD Paired UL (1ms, 14 UL syms)",
            periodicity_ms=1.0,
            dl_slots_per_period=0,
            special_slots_per_period=0,
            ul_slots_per_period=1,
            special_slot_dl_syms=0,
            special_slot_gp_syms=0,
            special_slot_ul_syms=14,
        ),
    }


def build_pucch_configurations() -> List[PUCCHFormatConfig]:
    """
    Builds the six PUCCH configurations that the study compares.

    Contrasts Legacy Coverage-First PUCCH configurations against Energy-Optimized
    Spectrum-Compressed configurations across PF0, PF1, PF2, and PF3. Each
    configuration has its own ``p0_nominal_dbm``, so the comparison is not at
    equal target received power. All values are assumptions of this model. The
    order matters: ``run_full_study`` and the tests refer to the
    configurations by index.

    Returns:
        A list of six ``PUCCHFormatConfig`` objects:

        * index 0: PF1 legacy, 1 PRB x 14 symbols from symbol 0, hopping,
          2 bits, P0 = -106 dBm.
        * index 1: PF1 compressed, 1 PRB x 4 symbols from symbol 10, no
          hopping, 2 bits, P0 = -101 dBm.
        * index 2: PF0, 1 PRB x 1 symbol at symbol 13, 2 bits, P0 = -97 dBm.
        * index 3: PF3 legacy, 1 PRB x 14 symbols from symbol 0, hopping,
          additional DMRS, 24 bits, P0 = -104 dBm.
        * index 4: PF3 compressed, 4 PRBs x 4 symbols from symbol 10, no
          hopping, 24 bits, P0 = -102 dBm.
        * index 5: PF2, 8 PRBs x 1 symbol at symbol 13, 24 bits,
          P0 = -98 dBm.
    """
    return [
        # --- 1-2 Bit HARQ-ACK / SR Group (PF1 Legacy vs PF1 Compressed vs PF0) ---
        PUCCHFormatConfig(
            label="PF1 Legacy (14-sym Hop)",
            fmt=1, n_prbs=1, n_symbols=14, start_symbol=0,
            intra_slot_hopping=True, additional_dmrs=False,
            payload_bits=2, p0_nominal_dbm=-106.0, multiplexed_ues_per_prb=12
        ),
        PUCCHFormatConfig(
            label="PF1 Opt (4-sym End-Slot)",
            fmt=1, n_prbs=1, n_symbols=4, start_symbol=10,
            intra_slot_hopping=False, additional_dmrs=False,
            payload_bits=2, p0_nominal_dbm=-101.0, multiplexed_ues_per_prb=24
        ),
        PUCCHFormatConfig(
            label="PF0 Opt (1-sym UpPTS)",
            fmt=0, n_prbs=1, n_symbols=1, start_symbol=13,
            intra_slot_hopping=False, additional_dmrs=False,
            payload_bits=2, p0_nominal_dbm=-97.0, multiplexed_ues_per_prb=12
        ),

        # --- Multi-Bit CSI + HARQ-ACK Group (24 bits: PF3 Legacy vs PF3 Freq-Expanded vs PF2) ---
        PUCCHFormatConfig(
            label="PF3 Legacy (1PRB x 14sym)",
            fmt=3, n_prbs=1, n_symbols=14, start_symbol=0,
            intra_slot_hopping=True, additional_dmrs=True,
            payload_bits=24, p0_nominal_dbm=-104.0
        ),
        PUCCHFormatConfig(
            label="PF3 Opt (4PRB x 4sym)",
            fmt=3, n_prbs=4, n_symbols=4, start_symbol=10,
            intra_slot_hopping=False, additional_dmrs=False,
            payload_bits=24, p0_nominal_dbm=-102.0
        ),
        PUCCHFormatConfig(
            label="PF2 Opt (8PRB x 1sym)",
            fmt=2, n_prbs=8, n_symbols=1, start_symbol=13,
            intra_slot_hopping=False, additional_dmrs=False,
            payload_bits=24, p0_nominal_dbm=-98.0
        ),
    ]


# ==============================================================================
# 4. SPECTRUM PRB GRID VISUALIZER & REPORTING
# ==============================================================================

def render_prb_grid_comparison() -> str:
    """
    Renders an ASCII time-frequency resource grid (14 OFDM symbols x 12 PRBs)
    demonstrating how PF1 and PF3 are compressed from full-slot hopping into
    trailing symbols (Sym 10-13) to unlock gNB micro-sleep (Sym 0-9).

    The picture is hard-coded: it takes no input and is not generated from
    ``build_pucch_configurations`` or from any simulation result. Panel [A]
    draws PF1 on PRB 0 (symbols 0-6) and PRB 11 (symbols 7-13), and PF3 on
    PRB 1 (symbols 0-6) and PRB 10 (symbols 7-13). Panel [B] draws PF1 on
    PRB 0 and PF3 on PRBs 1-4 in symbols 10-13, PF2 on PRBs 5-10 and PF0 on
    PRB 11 in symbol 13. That symbols 0-9 are free for micro-sleep is an
    assumption of the illustration.

    Returns:
        A multi-line string: a banner with the legend, then for each panel a
        title, a symbol header and one row per PRB (PRB 00 first) with a
        status label, and a closing note.
    """
    lines = []
    lines.append("=" * 96)
    lines.append("SPECTRUM PRB GRID COMPARISON: LEGACY HOPPING VS. ENERGY-OPTIMIZED END-OF-SLOT PACKING")
    lines.append("Legend: [1]=PF1  [3]=PF3  [0]=PF0  [2]=PF2  [.] = Idle PRB (gNB Micro-Sleep Window)")
    lines.append("=" * 96)

    lines.append("\n[A] LEGACY CONFIGURATION (14 Symbols Active -> 0 Micro-Sleep Symbols):")
    header = "PRB \\ Sym | " + " ".join(f"S{s:02d}" for s in range(14)) + " | Status"
    lines.append(header)
    lines.append("-" * len(header))
    for prb in range(12):
        row = []
        for sym in range(14):
            if (prb == 0 and sym < 7) or (prb == 11 and sym >= 7):
                row.append(" 1 ")
            elif (prb == 1 and sym < 7) or (prb == 10 and sym >= 7):
                row.append(" 3 ")
            else:
                row.append(" . ")
        status = "Hopped PF1/PF3" if prb in (0, 1, 10, 11) else "Idle PRB"
        lines.append(f"PRB {prb:02d}    | " + " ".join(row) + f" | {status}")

    lines.append("\n[B] ENERGY-OPTIMIZED CONFIGURATION (Sym 0-9 gNB Micro-Sleep; Sym 10-13 Packed):")
    lines.append(header)
    lines.append("-" * len(header))
    for prb in range(12):
        row = []
        for sym in range(14):
            if prb == 0 and 10 <= sym <= 13:
                row.append(" 1 ")   # 4-symbol compressed PF1 (24 UEs CDM)
            elif 1 <= prb <= 4 and 10 <= sym <= 13:
                row.append(" 3 ")   # 4-PRB x 4-symbol compressed PF3
            elif 5 <= prb <= 10 and sym == 13:
                row.append(" 2 ")   # 6-PRB x 1-symbol PF2
            elif prb == 11 and sym == 13:
                row.append(" 0 ")   # 1-PRB x 1-symbol PF0
            else:
                row.append(" . ")
        if prb == 0:
            status = "PF1 Opt (4 sym, 24 UEs)"
        elif 1 <= prb <= 4:
            status = "PF3 Opt (4 PRB x 4 sym)"
        elif 5 <= prb <= 10:
            status = "PF2 Opt (6 PRB x 1 sym)"
        else:
            status = "PF0 Opt (1 PRB x 1 sym)"
        lines.append(f"PRB {prb:02d}    | " + " ".join(row) + f" | {status}")

    lines.append("\nIllustration: Symbols S00-S09 are assumed idle and available for micro-sleep.")
    return "\n".join(lines)


def run_full_study() -> None:
    """Run the built-in carrier and TDD scenarios and print the comparison report.

    Four scenarios are evaluated with the profiles from
    ``build_carrier_profiles``, ``build_tdd_patterns`` and
    ``build_pucch_configurations``: the 64-port carrier with the DDDSU pattern
    at 122 dB and at 136 dB path loss, the 8-port carrier with the DDDDDDDSUU
    pattern at 124 dB, and the 4-port FDD carrier at 128 dB. For each scenario
    it prints the carrier summary, one table row per PUCCH configuration
    (margin marked OK when the link closes, FAIL otherwise) and a savings line
    for PF1 (index 0 -> 1) and PF3 (index 3 -> 4). A saving is
    ``100 * (1 - optimized / legacy)`` in percent, so a positive value means
    the optimized configuration uses less energy. The ASCII grid from
    ``render_prb_grid_comparison`` is printed last.

    All printed numbers come from the illustrative approximations of this
    module. This function is what runs when the module is executed.

    Returns:
        None. The report is written to standard output.
    """
    carriers = build_carrier_profiles()
    tdd_map = build_tdd_patterns()
    configs = build_pucch_configurations()

    scenarios = [
        (carriers[0], tdd_map["DDDSU_10_2_2"], 122.0, "Mid-Cell Macro (PL = 122 dB)"),
        (carriers[0], tdd_map["DDDSU_10_2_2"], 136.0, "Cell-Edge Macro (PL = 136 dB)"),
        (carriers[1], tdd_map["DDDDDDDSUU_6_4_4"], 124.0, "8T8R Mid-Cell (PL = 124 dB)"),
        (carriers[2], tdd_map["FDD_CONTINUOUS"], 128.0, "FDD 4T4R Cell-Edge (PL = 128 dB)"),
    ]

    print("=" * 118)
    print("5G NR CARRIER-PARAMETERIZED PUCCH LINK BUDGET & ENERGY EFFICIENCY SIMULATION")
    print("Illustrative estimates only; not a validated or standards-compliant model.")
    print("=" * 118)

    for carrier, tdd, pl_db, scenario_title in scenarios:
        sim = CarrierPUCCHSimulator(carrier, tdd)
        print(f"\n>>> SCENARIO: {scenario_title}")
        print(
            f"    Carrier: {carrier.name} ({carrier.band}, {carrier.center_freq_ghz} GHz) | "
            f"SCS: {carrier.scs_khz} kHz (mu={carrier.mu}) | BWP: {carrier.n_bwp_prbs} PRBs"
        )
        print(
            f"    gNB Array: {carrier.gnb_rx_ports}RX (Net Gain: +{carrier.gnb_rx_array_gain_db:.1f} dB) | "
            f"Noise/PRB: {carrier.thermal_noise_per_prb_dbm:.1f} dBm | Frame: {tdd.name}"
        )
        print("-" * 118)
        cols = (
            f"{'Configuration':<25} | {'PRBxSym':<7} | {'DMRS%':>5} | {'Dur(ms)':>7} | "
            f"{'P_tx':>6} | {'PAE%':>5} | {'SNR/Req':>11} | {'Margin':>9} | "
            f"{'UE(uJ)':>7} | {'UpPTS':>5} | {'gNB kWh/yr':>10}"
        )
        print(cols)
        print("-" * 118)

        for cfg in configs:
            res = sim.evaluate_link(cfg, pl_db)
            status_flag = "OK" if res["closed"] else "FAIL"
            uppts_str = "YES" if res["fits_uppts"] else "NO"
            snr_pair = f"{res['snr_ach_db']:>4.1f}/{res['snr_req_db']:>4.1f}"
            margin_str = f"{res['margin_db']:>+5.1f} {status_flag}"

            print(
                f"{res['label']:<25} | {res['prb_x_sym']:<7} | {res['dmrs_pct']:>5.1f} | "
                f"{res['tx_dur_ms']:>7.4f} | {res['p_tx_dbm']:>6.1f} | {res['pae_pct']:>5.1f} | "
                f"{snr_pair:>11} | {margin_str:>9} | {res['ue_energy_uj']:>7.1f} | "
                f"{uppts_str:>5} | {res['gnb_kwh_yr']:>10.1f}"
            )

        r_pf1_leg = sim.evaluate_link(configs[0], pl_db)
        r_pf1_opt = sim.evaluate_link(configs[1], pl_db)
        r_pf3_leg = sim.evaluate_link(configs[3], pl_db)
        r_pf3_opt = sim.evaluate_link(configs[4], pl_db)

        pf1_ue_save = 100.0 * (1.0 - r_pf1_opt["ue_energy_uj"] / r_pf1_leg["ue_energy_uj"])
        pf1_gnb_save = 100.0 * (1.0 - r_pf1_opt["gnb_kwh_yr"] / r_pf1_leg["gnb_kwh_yr"])
        pf3_ue_save = 100.0 * (1.0 - r_pf3_opt["ue_energy_uj"] / r_pf3_leg["ue_energy_uj"])
        pf3_gnb_save = 100.0 * (1.0 - r_pf3_opt["gnb_kwh_yr"] / r_pf3_leg["gnb_kwh_yr"])

        print("-" * 118)
        print(
            f"    [SAVINGS SUMMARY] PF1 (14sym -> 4sym): UE Energy {pf1_ue_save:+.1f}% | "
            f"gNB UL Energy {pf1_gnb_save:+.1f}%  ||  "
            f"PF3 (1x14 -> 4x4): UE Energy {pf3_ue_save:+.1f}% | gNB UL Energy {pf3_gnb_save:+.1f}%"
        )
        for name, pair in (("PF1", (r_pf1_leg, r_pf1_opt)), ("PF3", (r_pf3_leg, r_pf3_opt))):
            if link_note(*pair):
                print(f"    {name} comparison:{link_note(*pair)}; its saving is not achievable.")

    print("\n")
    print(render_prb_grid_comparison())


if __name__ == "__main__":
    run_full_study()
