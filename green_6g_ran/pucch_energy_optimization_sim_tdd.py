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


# ==============================================================================
# 1. 5G NR CARRIER INFO, TDD FRAME & gNB ANTENNA CONFIGURATION DATA MODELS
# ==============================================================================

@dataclass
class CarrierProfile:
    """
    Defines the 5G NR RF carrier info, numerology (SCS), BWP size, and gNB receiver
    hardware architecture.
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
        return 15 * (2 ** self.mu)

    @property
    def prb_bw_hz(self) -> float:
        return 12.0 * self.scs_khz * 1000.0

    @property
    def slot_duration_ms(self) -> float:
        return 1.0 / (2 ** self.mu)

    @property
    def symbol_duration_ms(self) -> float:
        return self.slot_duration_ms / 14.0

    @property
    def thermal_noise_per_prb_dbm(self) -> float:
        """kTB + NF per PRB (12 subcarriers)."""
        return -174.0 + 10.0 * math.log10(self.prb_bw_hz) + self.gnb_noise_figure_db

    @property
    def gnb_rx_array_gain_db(self) -> float:
        """Coherent beamforming + diversity combining gain across gNB RX ports."""
        return 10.0 * math.log10(self.gnb_rx_ports) - self.gnb_array_corr_loss_db


@dataclass
class TDDFramePattern:
    """
    Defines the 3GPP TS 38.213 TDD DL-UL pattern periodicity and slot structure.
    Example patterns:
      - 'DDDSU' (2.5 ms period at 30 kHz SCS): 3 DL, 1 Special (10D:2G:2U), 1 UL
      - 'DDDDDDDSUU' (5.0 ms period at 30 kHz SCS): 7 DL, 1 Special (6D:4G:4U), 2 UL
      - 'FDD_UL' (1.0 ms period at 15 kHz SCS): Continuous UL availability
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
        return self.dl_slots_per_period + self.special_slots_per_period + self.ul_slots_per_period

    @property
    def periods_per_second(self) -> float:
        return 1000.0 / self.periodicity_ms

    @property
    def ul_slots_per_second(self) -> float:
        return self.ul_slots_per_period * self.periods_per_second

    @property
    def special_slots_per_second(self) -> float:
        return self.special_slots_per_period * self.periods_per_second

    @property
    def total_ul_capable_slots_per_sec(self) -> float:
        """Full UL slots + Special slots with UpPTS >= 1 symbol."""
        s_usable = self.special_slots_per_second if self.special_slot_ul_syms >= 1 else 0.0
        return self.ul_slots_per_second + s_usable


@dataclass
class PUCCHFormatConfig:
    """
    3GPP TS 38.211 / 38.213 resource allocation parameters for a PUCCH format.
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
        if self.start_symbol + self.n_symbols > 14:
            raise ValueError(f"{self.label}: start_symbol + n_symbols exceeds 14 OFDM symbols.")
        if self.fmt in (0, 2) and self.n_symbols not in (1, 2):
            raise ValueError(f"{self.label}: Short PUCCH (PF{self.fmt}) must be 1 or 2 symbols.")
        if self.fmt in (1, 3) and not (4 <= self.n_symbols <= 14):
            raise ValueError(f"{self.label}: Long PUCCH (PF{self.fmt}) must be 4 to 14 symbols.")
        if self.fmt in (0, 1) and self.n_prbs != 1:
            raise ValueError(f"{self.label}: PF{self.fmt} is strictly 1 PRB wide.")

    def compute_re_breakdown(self) -> Tuple[int, int, int]:
        """
        Computes exact Resource Element (RE) allocation per slot per UE:
        Returns: (total_res, dmrs_res, uci_res)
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
            # Dedicated DMRS symbols per 3GPP TS 38.211 Table 6.3.2.6.3-1
            if self.n_symbols == 4:
                n_dmrs_syms = 1
            elif self.n_symbols <= 9:
                n_dmrs_syms = 2
            else:
                n_dmrs_syms = 4 if self.additional_dmrs else 2
            n_uci_syms = self.n_symbols - n_dmrs_syms
            dmrs_res = self.n_prbs * n_dmrs_syms * 12
            uci_res = self.n_prbs * n_uci_syms * 12
            return total_res, dmrs_res, uci_res
        raise ValueError(f"Unsupported PUCCH format: {self.fmt}")


# ==============================================================================
# 2. PHYSICAL LAYER LINK BUDGET & ENERGY SIMULATION ENGINE
# ==============================================================================

class CarrierPUCCHSimulator:
    """
    Evaluates link-budget feasibility, UE PA energy consumption, and gNB
    micro-sleep savings for any combination of CarrierProfile, TDDFramePattern,
    and PUCCHFormatConfig.
    """

    def __init__(self, carrier: CarrierProfile, tdd: TDDFramePattern):
        self.carrier = carrier
        self.tdd = tdd

    def required_snr_db(self, cfg: PUCCHFormatConfig) -> float:
        """
        Models target post-combining SNR (dB) required for < 1% UCI BLER
        (or < 0.1% DTX-to-ACK false alarm for PF0/PF1) under TDL-C 300ns fading.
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
        3GPP TS 38.213 Sec. 7.2.1 power control BPRE boost (Delta_TF) for PF2/PF3.
        Automatically raises UE Tx power when symbol compression increases code rate.
        """
        if cfg.fmt in (0, 1):
            return 0.0
        _, _, uci_res = cfg.compute_re_breakdown()
        bpre = cfg.payload_bits / max(uci_res, 1)
        val = (2.0 ** (1.25 * bpre)) - 1.0
        return max(0.0, 10.0 * math.log10(max(val, 1.0)))

    def ue_pa_efficiency(self, tx_power_dbm: float) -> float:
        """
        Nonlinear 5G NR Handset Power Amplifier (PA) Power-Added Efficiency (PAE).
        Peak PAE = 40% at P_CMAX (23 dBm); drops in deep back-off regimes.
        """
        backoff_db = max(0.0, self.carrier.ue_pcmax_dbm - tx_power_dbm)
        pae = 0.40 * math.exp(-0.075 * backoff_db)
        return max(0.06, min(0.40, pae))

    def evaluate_link(self, cfg: PUCCHFormatConfig, path_loss_db: float) -> Dict:
        """
        Runs a complete physical-layer link budget and per-transmission energy
        calculation for a single UE at a given path loss.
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
    Three representative 5G NR commercial carrier & antenna deployments:
      1. Mid-Band C-Band TDD Macro (n78, 30 kHz SCS, 64T64R Massive MIMO)
      2. Mid-Band C-Band TDD Mid-Tier (n78, 30 kHz SCS, 8T8R)
      3. Low/Mid FDD Coverage Layer (n1, 15 kHz SCS, 4T4R)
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
    """Standard 3GPP commercial TDD and FDD frame configurations."""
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
    Contrasts Legacy Coverage-First PUCCH configurations against Energy-Optimized
    Spectrum-Compressed configurations across PF0, PF1, PF2, and PF3.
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

    print("\n")
    print(render_prb_grid_comparison())


if __name__ == "__main__":
    run_full_study()
