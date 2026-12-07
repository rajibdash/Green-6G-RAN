#!/usr/bin/env python3

"""UE power with connected-mode DRX, a wake-up signal and BWP adaptation.

Author: Rajib Dash

The survey by Shaibu et al. (ICT Express 12, 2026, Sections 3.1 and 3.2.1)
names DRX, the wake-up signal and bandwidth-part (BWP) operation as the main
UE-side energy-saving mechanisms.  This module simulates them with the UE
power model of 3GPP TR 38.840 (Release 16):

* clause 8.1.1, FR1: relative power of deep, light and micro sleep, of a slot
  that only monitors PDCCH, of a slot with PDCCH and PDSCH, and of an uplink
  slot, with the transition time and energy of each sleep state;
* clause 8.1.3: scaling of the PDCCH-only power with the BWP bandwidth.

Simplifications of this module: one slot lasts 1 ms; at most one packet is
received per slot; the wake-up signal is checked in the first slot of a DRX
cycle and costs one PDCCH-only slot; a narrow monitoring BWP widens for data
without a switching delay; HARQ and retransmission timers are not modelled.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass

if __package__ in (None, ""):  # executed as a file: make the package importable
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.bs_power import SleepState, gap_energy
from green_6g_ran.metrics import joules_per_bit, saving

BWP_BANDWIDTHS_MHZ = (10, 20, 40, 80, 100)


@dataclass(frozen=True)
class UEPowerModel:
    """Relative UE power per state, TR 38.840 clause 8.1.1, FR1 (deep sleep = 1).

    Attributes:
        pdcch_only: Slot that monitors PDCCH and receives nothing else.
        pdcch_pdsch: Slot with PDCCH and PDSCH reception.
        uplink_0dbm: Uplink slot (long PUCCH or PUSCH) at 0 dBm.
        uplink_23dbm: Uplink slot at 23 dBm.
        sleep_states: Micro, light and deep sleep with transition costs.
    """

    pdcch_only: float = 100.0
    pdcch_pdsch: float = 300.0
    uplink_0dbm: float = 250.0
    uplink_23dbm: float = 700.0
    sleep_states: tuple[SleepState, ...] = (
        SleepState("micro sleep", 45.0),
        SleepState("light sleep", 20.0, transition_ms=6.0, transition_energy=100.0),
        SleepState("deep sleep", 1.0, transition_ms=20.0, transition_energy=450.0),
    )


@dataclass(frozen=True)
class DRXConfig:
    """Connected-mode DRX configuration.

    Attributes:
        cycle_ms: DRX cycle length in ms.
        on_duration_ms: Time the UE monitors PDCCH at the start of each cycle.
        inactivity_ms: Time the UE stays awake after a reception.
        wake_up_signal: When true, the UE first checks a wake-up signal and
            skips the on-duration if no data is waiting.
        monitoring_bwp_mhz: Bandwidth of the BWP used while only monitoring
            PDCCH; one of ``BWP_BANDWIDTHS_MHZ``.
    """

    cycle_ms: int = 160
    on_duration_ms: int = 8
    inactivity_ms: int = 20
    wake_up_signal: bool = False
    monitoring_bwp_mhz: int = 100

    def __post_init__(self) -> None:
        """Reject configurations whose timers do not fit a cycle."""
        if not 1 <= self.on_duration_ms <= self.cycle_ms or self.inactivity_ms < 0:
            raise ValueError("The on-duration must fit the cycle; timers must be >= 0.")


# A UE that monitors PDCCH in every slot: the reference without DRX.
CONTINUOUS = DRXConfig(cycle_ms=1, on_duration_ms=1, inactivity_ms=0)


@dataclass(frozen=True)
class UEResult:
    """Outcome of ``simulate``.

    Attributes:
        average_power: Mean relative power over the run (deep sleep = 1).
        packets: Packets received.
        mean_delay_ms: Mean wait of a packet between arrival and reception.
        max_delay_ms: Longest such wait.
        awake_fraction: Share of slots in which the receiver was on.
    """

    average_power: float
    packets: int
    mean_delay_ms: float
    max_delay_ms: int
    awake_fraction: float


def bwp_scaling(bandwidth_mhz: int) -> float:
    """Scaling of the PDCCH-only power with the BWP bandwidth.

    TR 38.840 clause 8.1.3: ``0.4 + 0.6 * (X - 20) / 80`` relative to 100 MHz,
    defined for 10, 20, 40, 80 and 100 MHz in FR1.

    Args:
        bandwidth_mhz: BWP bandwidth in MHz.

    Returns:
        The power scaling factor (1.0 at 100 MHz, 0.4 at 20 MHz).

    Raises:
        ValueError: If the bandwidth is not one the report defines.
    """
    if bandwidth_mhz not in BWP_BANDWIDTHS_MHZ:
        raise ValueError(f"BWP bandwidth must be one of {BWP_BANDWIDTHS_MHZ} MHz.")
    return 0.4 + 0.6 * (bandwidth_mhz - 20) / 80


def simulate(
    config: DRXConfig = DRXConfig(),
    arrival_probability: float = 0.01,
    slots: int = 200_000,
    seed: int = 1,
    model: UEPowerModel = UEPowerModel(),
) -> UEResult:
    """Simulate downlink reception under DRX and account for power and delay.

    In each 1 ms slot a packet arrives with ``arrival_probability``.  The UE
    is awake during the on-duration of every cycle and for the inactivity
    time after each reception.  Awake slots cost PDCCH-only power (scaled by
    the monitoring BWP) or PDCCH+PDSCH power when a packet is received.
    Every sleep interval is spent in the cheapest sleep state that fits it.
    Packets that arrive while the UE sleeps wait for the next on-duration.

    Args:
        config: DRX, wake-up signal and BWP settings.
        arrival_probability: Probability of a packet arrival per slot, in [0, 1].
        slots: Number of 1 ms slots to simulate.
        seed: Seed of the arrival process; equal seeds give equal traffic.
        model: UE power model.

    Returns:
        A ``UEResult``.

    Raises:
        ValueError: If the probability is outside [0, 1] or ``slots`` is not positive.
    """
    if not 0.0 <= arrival_probability <= 1.0 or slots < 1:
        raise ValueError("Probability must be in [0, 1] and slots positive.")
    rng = random.Random(seed)
    monitoring = model.pdcch_only * bwp_scaling(config.monitoring_bwp_mhz)
    buffer: deque[int] = deque()
    delays: list[int] = []
    energy = 0.0
    awake_until = awake_slots = gap = 0
    for slot in range(slots):
        if rng.random() < arrival_probability:
            buffer.append(slot)
        cycle_start = slot % config.cycle_ms == 0
        if cycle_start and (buffer or not config.wake_up_signal):
            awake_until = max(awake_until, slot + config.on_duration_ms)
        if slot < awake_until or cycle_start:
            if gap:
                energy += gap_energy(model, gap)[1]
                gap = 0
            awake_slots += 1
            if buffer and slot < awake_until:
                delays.append(slot - buffer.popleft())
                energy += model.pdcch_pdsch
                awake_until = max(awake_until, slot + 1 + config.inactivity_ms)
            else:
                energy += monitoring
        else:
            gap += 1
    if gap:
        energy += gap_energy(model, gap)[1]
    return UEResult(
        average_power=energy / slots,
        packets=len(delays),
        mean_delay_ms=sum(delays) / len(delays) if delays else 0.0,
        max_delay_ms=max(delays, default=0),
        awake_fraction=awake_slots / slots,
    )


def uplink_energy(
    symbols: int, full_power: bool, scs_khz: int = 30, model: UEPowerModel = UEPowerModel()
) -> float:
    """Relative energy of one uplink control transmission of a UE.

    Assumption of this module: the slot-level uplink power of TR 38.840
    applies for the duration of the transmitted symbols only.

    Args:
        symbols: OFDM symbols transmitted (1 to 14).
        full_power: True for 23 dBm, False for 0 dBm.
        scs_khz: Subcarrier spacing in kHz; a slot of 14 symbols lasts
            ``15 / scs_khz`` ms.
        model: UE power model.

    Returns:
        Energy in relative power x ms.

    Raises:
        ValueError: If ``symbols`` is outside 1..14.
    """
    if not 1 <= symbols <= 14:
        raise ValueError("A slot holds 1 to 14 symbols.")
    power = model.uplink_23dbm if full_power else model.uplink_0dbm
    return power * symbols * (15.0 / scs_khz) / 14.0


def main() -> None:
    """Print the DRX comparison and the uplink control energy table."""
    print("UE POWER WITH DRX, WAKE-UP SIGNAL AND BWP ADAPTATION")
    print("Power model: 3GPP TR 38.840 clauses 8.1.1 and 8.1.3, FR1 (deep sleep = 1).")
    print("Downlink only, 1 ms slots, one packet per slot at most.")
    cases = (
        ("Continuous PDCCH monitoring", CONTINUOUS),
        ("DRX 160 ms cycle, 8 ms on, 20 ms inactivity", DRXConfig()),
        ("DRX with wake-up signal", DRXConfig(wake_up_signal=True)),
        ("DRX, wake-up signal, 20 MHz monitoring BWP",
         DRXConfig(wake_up_signal=True, monitoring_bwp_mhz=20)),
    )
    for probability in (0.001, 0.01, 0.05):
        results = [(label, simulate(config, probability)) for label, config in cases]
        continuous, drx = results[0][1].average_power, results[1][1].average_power
        print(f"\nPacket arrival probability {probability} per ms")
        print(
            f"{'Configuration':<44} {'Avg power':>9} {'vs cont.':>9} {'vs DRX':>7} "
            f"{'Awake':>6} {'Mean delay':>11} {'Max delay':>10}"
        )
        for label, result in results:
            print(
                f"{label:<44} {result.average_power:>9.1f} "
                f"{100 * saving(continuous, result.average_power):>8.1f}% "
                f"{100 * saving(drx, result.average_power):>6.1f}% "
                f"{100 * result.awake_fraction:>5.1f}% {result.mean_delay_ms:>8.1f} ms "
                f"{result.max_delay_ms:>7} ms"
            )

    print("\nUplink control transmission of one UE at 30 kHz subcarrier spacing")
    print(f"{'Symbols':>7} {'0 dBm energy':>13} {'23 dBm energy':>14} {'23 dBm energy per bit (2 bits)':>31}")
    for symbols in (14, 4, 2, 1):
        high = uplink_energy(symbols, True)
        print(
            f"{symbols:>7} {uplink_energy(symbols, False):>13.1f} {high:>14.1f} "
            f"{joules_per_bit(high, 2):>31.1f}"
        )
    print("Energy in relative power x ms; applying the slot-level uplink power per symbol is an assumption.")


if __name__ == "__main__":
    main()
