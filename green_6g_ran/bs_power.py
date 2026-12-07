#!/usr/bin/env python3

"""Base-station power model with sleep states and scaling in four domains.

Author: Rajib Dash

Implements the evaluation model of 3GPP TR 38.864 (Release 18), clause 5.1:

* Power states (time domain): deep, light and micro sleep, active downlink
  and active uplink, with relative powers, total transition times and
  additional transition energies (Tables 5.1-2 to 5.1-5).
* Scaling of the active downlink power with the fraction of active
  transceiver units (spatial domain), the fraction of the bandwidth used
  (frequency domain) and the power spectral density (power domain).

The defaults are BS Category 1, reference configuration Set 1 (FR1 TDD,
100 MHz, 64 transceiver units).  Powers are relative to deep sleep = 1; the
report does not give watts.

``best_configuration`` adds one assumption that is not in the report: the
capacity available during a transmission is proportional to active
transceiver units times bandwidth.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Protocol

ANTENNA_STEPS = (1.0, 0.5, 0.25)
BANDWIDTH_STEPS = (1.0, 0.5, 0.25)


@dataclass(frozen=True)
class SleepState:
    """One sleep state of the base station.

    Attributes:
        name: Label used in reports.
        power: Relative power while in the state (deep sleep = 1).
        transition_ms: Total time to enter and leave the state, in ms.  The
            state can be used only for gaps longer than this.
        transition_energy: Additional energy of entering and leaving, in
            relative power x ms, on top of ``power`` over the whole gap.
    """

    name: str
    power: float
    transition_ms: float = 0.0
    transition_energy: float = 0.0


class SleepCapable(Protocol):
    """Any power model that lists its sleep states (base station or UE)."""

    sleep_states: tuple[SleepState, ...]


@dataclass(frozen=True)
class BSPowerModel:
    """Relative power of a base station in each state, with scaling rules.

    Attributes:
        active_dl: Power while transmitting with the reference configuration (P4).
        active_ul: Power while receiving with the reference configuration (P5).
        sleep_states: Available sleep states; the one with zero transition
            time is micro sleep (P3), which is also the static part of the
            active power.
        antenna_share: Share ``A`` of the dynamic downlink power that scales
            only with active transceiver units (baseline 0.4).  The rest is
            the power-amplifier part, which also scales with bandwidth and
            power spectral density.
        reduced_pa_efficiency: When true, use the report's two-value
            efficiency factor: 0.76 when bandwidth x PSD is below 0.5, else 1.
        extra_carrier_scale: Power of each additional contiguous intra-band
            carrier relative to the first (0.7).
    """

    active_dl: float = 280.0
    active_ul: float = 110.0
    sleep_states: tuple[SleepState, ...] = (
        SleepState("micro sleep", 55.0),
        SleepState("light sleep", 25.0, transition_ms=6.0, transition_energy=90.0),
        SleepState("deep sleep", 1.0, transition_ms=50.0, transition_energy=1000.0),
    )
    antenna_share: float = 0.4
    reduced_pa_efficiency: bool = False
    extra_carrier_scale: float = 0.7

    @property
    def micro_sleep_power(self) -> float:
        """Relative power of the sleep state with immediate transition (P3)."""
        return next(s.power for s in self.sleep_states if s.transition_ms == 0)

    @property
    def deep_sleep_power(self) -> float:
        """Lowest relative power of any sleep state."""
        return min(state.power for state in self.sleep_states)

    def dl_power(
        self, antennas: float = 1.0, bandwidth: float = 1.0, psd: float = 1.0
    ) -> float:
        """Active downlink power for a scaled configuration.

        ``P = P3 + s_a * (A * D + s_f * s_p / eta * (1 - A) * D)`` with
        ``D = P4 - P3``.

        Args:
            antennas: Fraction of transceiver units that are active, ``s_a``.
            bandwidth: Fraction of the system bandwidth in use, ``s_f``.
            psd: Power spectral density per transceiver unit relative to the
                reference configuration, ``s_p``.

        Returns:
            Relative power while transmitting; ``active_dl`` when all three are 1.

        Raises:
            ValueError: If a scaling factor is outside (0, 1].
        """
        if not all(0.0 < factor <= 1.0 for factor in (antennas, bandwidth, psd)):
            raise ValueError("Scaling factors must be in (0, 1].")
        dynamic = self.active_dl - self.micro_sleep_power
        load = bandwidth * psd
        efficiency = 0.76 if self.reduced_pa_efficiency and load < 0.5 else 1.0
        return self.micro_sleep_power + antennas * (
            self.antenna_share * dynamic
            + load / efficiency * (1.0 - self.antenna_share) * dynamic
        )

    def ul_power(self, antennas: float = 1.0) -> float:
        """Active uplink (receive) power: ``P3 + s_a * (P5 - P3)``.

        Args:
            antennas: Fraction of transceiver units that are active.

        Returns:
            Relative power while receiving.

        Raises:
            ValueError: If ``antennas`` is outside (0, 1].
        """
        if not 0.0 < antennas <= 1.0:
            raise ValueError("Scaling factors must be in (0, 1].")
        return self.micro_sleep_power + antennas * (self.active_ul - self.micro_sleep_power)

    def carriers_power(self, carrier_power: float, carriers: int) -> float:
        """Power of several contiguous intra-band carriers.

        Args:
            carrier_power: Relative power of one carrier.
            carriers: Number of active carriers, at least 1.

        Returns:
            ``carrier_power * (1 + 0.7 * (carriers - 1))``.

        Raises:
            ValueError: If ``carriers`` is below 1.
        """
        if carriers < 1:
            raise ValueError("At least one carrier must be active.")
        return carrier_power * (1.0 + self.extra_carrier_scale * (carriers - 1))


def gap_energy(
    model: SleepCapable, gap_ms: float, max_wake_ms: float | None = None
) -> tuple[str, float]:
    """Cheapest sleep state for an inactive gap, and the energy it uses.

    A state is allowed when the gap is longer than its total transition time
    and, if a latency bound is given, that transition time does not exceed the
    bound.  Micro sleep is always allowed.  The energy is the state's power
    over the whole gap plus its additional transition energy.

    Args:
        model: Power model providing the sleep states.
        gap_ms: Length of the gap without transmission or reception, in ms.
        max_wake_ms: Longest tolerable time to return to service, in ms.
            ``None`` means no bound.  The total transition time is compared
            with it, which is conservative because that time also covers
            entering the state.

    Returns:
        ``(state name, energy)`` with energy in relative power x ms.
    """
    options = [
        (state.power * gap_ms + state.transition_energy, state.name)
        for state in model.sleep_states
        if state.transition_ms == 0
        or (
            gap_ms > state.transition_ms
            and (max_wake_ms is None or state.transition_ms <= max_wake_ms)
        )
    ]
    energy, name = min(options)
    return name, energy


def best_configuration(
    model: BSPowerModel, required_capacity: float, psd: float = 1.0
) -> tuple[float, float, float]:
    """Lowest-power antenna and bandwidth setting that still meets a demand.

    This maps a service requirement to a hardware configuration, as the
    Ericsson white paper (pp. 13-14) asks of a requirement-management
    function.  Assumption of this module: capacity during a transmission is
    proportional to active transceiver units x bandwidth, so a setting is
    feasible when ``antennas * bandwidth >= required_capacity``.  The loss of
    array gain with fewer antennas is not modelled.

    Args:
        model: Power model.
        required_capacity: Capacity needed while transmitting, as a fraction
            of the full configuration's capacity, in (0, 1].
        psd: Power spectral density scaling to apply.

    Returns:
        ``(antennas, bandwidth, power)`` of the feasible setting with the
        lowest active downlink power, chosen from ``ANTENNA_STEPS`` and
        ``BANDWIDTH_STEPS``.

    Raises:
        ValueError: If ``required_capacity`` is outside (0, 1].
    """
    if not 0.0 < required_capacity <= 1.0:
        raise ValueError("Required capacity must be in (0, 1].")
    power, antennas, bandwidth = min(
        (model.dl_power(a, b, psd), a, b)
        for a, b in product(ANTENNA_STEPS, BANDWIDTH_STEPS)
        if a * b >= required_capacity - 1e-12
    )
    return antennas, bandwidth, power
