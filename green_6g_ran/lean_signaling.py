#!/usr/bin/env python3

"""Idle-mode signalling energy of a base station versus signalling periodicity.

Author: Rajib Dash

Models the comparison in Figure 4 of Frenger et al., "Energy Performance of 6G
Radio Access Networks" (Ericsson white paper, November 2024, pp. 7-8): a cell
with no traffic wakes once per period to send SSB and SIB1 and to listen for
random access, and sleeps in between.  The sleep states and their costs come
from 3GPP TR 38.864 clause 5.1 (see ``bs_power``), the power model the paper
cites.

The module also covers three related ideas from the sources:

* idle-mode signalling from only a share of the nodes or carriers (paper pp. 6, 11);
* on-demand SSB/SIB1, where the downlink burst is sent only when requested
  (survey by Shaibu et al., Section 3.1.2);
* a latency bound that limits how deep the cell may sleep, which is how a
  service requirement constrains hardware state (paper pp. 13-14).

The burst durations and the daily load shape are assumptions of this module;
the paper does not publish the composition behind its figure.  Results are
comparable in kind, not a reproduction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

if __package__ in (None, ""):  # executed as a file: make the package importable
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.bs_power import BSPowerModel, gap_energy
from green_6g_ran.metrics import saving, time_weighted_saving

# Assumed hourly resource utilisation over a day (00:00 to 23:00).  The shape
# is an assumption; its mean, 6.25%, is close to the 6% NR average that the
# paper reports (p. 4).
DIURNAL_UTILISATION = (0.01,) * 6 + (0.04,) * 3 + (0.08,) * 8 + (0.12,) * 5 + (0.04,) * 2


@dataclass(frozen=True)
class IdleBurst:
    """Activity of an idle cell in one signalling period.

    Attributes:
        dl_ms: Downlink transmission time per period (SSB plus SIB1), in ms.
        ul_ms: Uplink reception time per period (random-access occasion), in ms.
    """

    dl_ms: float = 2.0
    ul_ms: float = 1.0


@dataclass(frozen=True)
class IdleResult:
    """Outcome of ``idle_power`` for one period.

    Attributes:
        period_ms: Signalling period in ms.
        average_power: Mean relative power over the period (deep sleep = 1).
        sleep_state: Sleep state used in the gap of a period that carries the
            downlink burst.
    """

    period_ms: float
    average_power: float
    sleep_state: str


def _period_energy(
    period_ms: float,
    dl_ms: float,
    ul_ms: float,
    model: BSPowerModel,
    max_wake_ms: float | None,
) -> tuple[str, float]:
    """Energy of one period with the given active times and one sleep gap.

    Returns:
        ``(sleep state, energy in relative power x ms)``.

    Raises:
        ValueError: If the active time exceeds the period.
    """
    gap_ms = period_ms - dl_ms - ul_ms
    if gap_ms < 0 or dl_ms < 0 or ul_ms < 0:
        raise ValueError("The period must be at least as long as the burst.")
    state, sleep_energy = gap_energy(model, gap_ms, max_wake_ms)
    return state, dl_ms * model.active_dl + ul_ms * model.active_ul + sleep_energy


def idle_power(
    period_ms: float,
    model: BSPowerModel = BSPowerModel(),
    burst: IdleBurst = IdleBurst(),
    max_wake_ms: float | None = None,
    dl_probability: float = 1.0,
) -> IdleResult:
    """Average relative power of a cell that carries no traffic.

    Each period holds one burst and one contiguous gap, which is spent in the
    cheapest sleep state that ``gap_energy`` allows.

    Args:
        period_ms: Signalling period in ms (20 ms is the NR stand-alone default).
        model: Base-station power model.
        burst: Active time per period.
        max_wake_ms: Longest tolerable wake-up time in ms; restricts the sleep
            states.  ``None`` means no restriction.
        dl_probability: Probability that the downlink burst is sent in a
            period.  1.0 is periodic signalling.  Below 1.0 models on-demand
            SSB/SIB1: the cell always listens on the uplink and transmits only
            in the periods in which a UE asked for it.

    Returns:
        An ``IdleResult``.

    Raises:
        ValueError: If the burst does not fit the period or the probability is
            outside [0, 1].
    """
    if not 0.0 <= dl_probability <= 1.0:
        raise ValueError("The downlink probability must be between 0 and 1.")
    state, energy = _period_energy(period_ms, burst.dl_ms, burst.ul_ms, model, max_wake_ms)
    if dl_probability < 1.0:
        _, listening = _period_energy(period_ms, 0.0, burst.ul_ms, model, max_wake_ms)
        energy = dl_probability * energy + (1.0 - dl_probability) * listening
    return IdleResult(period_ms, energy / period_ms, state)


def network_idle_power(
    period_ms: float,
    signalling_fraction: float,
    model: BSPowerModel = BSPowerModel(),
    burst: IdleBurst = IdleBurst(),
) -> float:
    """Average idle power per node when only some nodes carry idle signalling.

    Args:
        period_ms: Signalling period of the nodes that do signal, in ms.
        signalling_fraction: Share of nodes or carriers that send idle-mode
            signals; the rest stay in deep sleep.
        model: Base-station power model.
        burst: Active time per period of a signalling node.

    Returns:
        Mean relative power per node.

    Raises:
        ValueError: If ``signalling_fraction`` is outside [0, 1].
    """
    if not 0.0 <= signalling_fraction <= 1.0:
        raise ValueError("The signalling fraction must be between 0 and 1.")
    signalling = idle_power(period_ms, model, burst).average_power
    return (
        signalling_fraction * signalling
        + (1.0 - signalling_fraction) * model.deep_sleep_power
    )


def power_at_load(
    utilisation: float,
    period_ms: float,
    model: BSPowerModel = BSPowerModel(),
    burst: IdleBurst = IdleBurst(),
    max_wake_ms: float | None = None,
    antennas: float = 1.0,
    bandwidth: float = 1.0,
    psd: float = 1.0,
) -> tuple[float, float]:
    """Average power of a cell at a traffic load, and the idle share of it.

    Simplification: the cell transmits for the utilised fraction of time and
    behaves as an idle cell for the rest, so traffic is assumed not to break
    up the idle gaps.

    Args:
        utilisation: Fraction of time spent transmitting data, in [0, 1].
        period_ms: Idle-mode signalling period in ms.
        model: Base-station power model.
        burst: Idle-mode active time per period.
        max_wake_ms: Latency bound on the sleep states, in ms.
        antennas: Fraction of active transceiver units while transmitting.
        bandwidth: Fraction of the bandwidth used while transmitting.
        psd: Power spectral density scaling while transmitting.

    Returns:
        ``(average relative power, fraction of it spent in the idle part)``.

    Raises:
        ValueError: If ``utilisation`` is outside [0, 1].
    """
    if not 0.0 <= utilisation <= 1.0:
        raise ValueError("Utilisation must be between 0 and 1.")
    idle = (1.0 - utilisation) * idle_power(period_ms, model, burst, max_wake_ms).average_power
    total = utilisation * model.dl_power(antennas, bandwidth, psd) + idle
    return total, idle / total


def daily_saving(
    period_ms: float,
    reference_period_ms: float = 20.0,
    profile: Sequence[float] = DIURNAL_UTILISATION,
    model: BSPowerModel = BSPowerModel(),
) -> float:
    """Energy saving over a day of varying load from a longer signalling period.

    Args:
        period_ms: Signalling period being evaluated, in ms.
        reference_period_ms: Baseline signalling period, in ms.
        profile: Utilisation in each equal-length interval of the day.
        model: Base-station power model.

    Returns:
        Time-weighted energy saving against the reference period, as a fraction.
    """
    reference = [power_at_load(u, reference_period_ms, model)[0] for u in profile]
    evaluated = [power_at_load(u, period_ms, model)[0] for u in profile]
    return time_weighted_saving(reference, evaluated)


def main() -> None:
    """Print the periodicity, node-share, latency, on-demand and load tables."""
    model = BSPowerModel()
    reference = idle_power(20.0).average_power
    print("IDLE-MODE SIGNALLING ENERGY VERSUS PERIODICITY")
    print("Power model: 3GPP TR 38.864 clause 5.1, Category 1 Set 1 (deep sleep = 1).")
    print("Burst per period (assumed): 2 ms downlink SSB/SIB1 + 1 ms PRACH reception.")
    print("Paper reference: 77% saving at 160 ms versus 20 ms; 1280 ms uses about")
    print("twice the deep-sleep energy (Ericsson white paper, pp. 7-8).")

    print(f"\n{'Period ms':>9} {'Avg power':>10} {'Sleep state':<12} {'Saving':>7} {'x deep':>7}")
    for period in (20, 40, 80, 160, 320, 640, 1280):
        result = idle_power(period)
        print(
            f"{period:>9} {result.average_power:>10.2f} {result.sleep_state:<12} "
            f"{100 * saving(reference, result.average_power):>6.1f}% "
            f"{result.average_power / model.deep_sleep_power:>7.2f}"
        )

    print("\nLean design in the node/carrier domain at a 160 ms period")
    print(f"{'Signalling share':>16} {'Avg power':>10} {'Saving vs NR 20 ms':>19}")
    for fraction in (1.0, 0.5, 0.25):
        power = network_idle_power(160.0, fraction)
        print(f"{100 * fraction:>15.0f}% {power:>10.2f} {100 * saving(reference, power):>18.1f}%")

    print("\nLatency bound on the sleep state (requirement to hardware state)")
    print(f"{'Max wake-up':>11} {'20 ms: power':>13} {'state':<12} {'160 ms: power':>14} {'state':<12} {'Saving':>7}")
    for bound in (None, 10.0, 1.0):
        nr, lean = idle_power(20.0, max_wake_ms=bound), idle_power(160.0, max_wake_ms=bound)
        label = "none" if bound is None else f"{bound:.0f} ms"
        print(
            f"{label:>11} {nr.average_power:>13.2f} {nr.sleep_state:<12} "
            f"{lean.average_power:>14.2f} {lean.sleep_state:<12} "
            f"{100 * saving(nr.average_power, lean.average_power):>6.1f}%"
        )

    print("\nOn-demand SSB/SIB1: downlink burst sent only in requested periods")
    print(f"{'Periods requested':>17} {'20 ms: power':>13} {'Saving':>7} {'160 ms: power':>14} {'Saving':>7}")
    for probability in (1.0, 0.5, 0.1, 0.0):
        nr = idle_power(20.0, dl_probability=probability).average_power
        lean = idle_power(160.0, dl_probability=probability).average_power
        print(
            f"{100 * probability:>16.0f}% {nr:>13.2f} {100 * saving(reference, nr):>6.1f}% "
            f"{lean:>14.2f} {100 * saving(reference, lean):>6.1f}%"
        )

    print("\nShare of average power spent on idle-mode signalling")
    print(f"{'Utilisation':>11} {'20 ms: power':>13} {'idle share':>11} {'160 ms: power':>14} {'idle share':>11}")
    for utilisation in (0.0, 0.06, 0.20, 0.50):
        nr_power, nr_share = power_at_load(utilisation, 20.0)
        lean_power, lean_share = power_at_load(utilisation, 160.0)
        print(
            f"{100 * utilisation:>10.0f}% {nr_power:>13.1f} {100 * nr_share:>10.1f}% "
            f"{lean_power:>14.1f} {100 * lean_share:>10.1f}%"
        )
    print("6% and 20% are the average NR and LTE resource utilisations the paper reports (p. 4).")

    mean = sum(DIURNAL_UTILISATION) / len(DIURNAL_UTILISATION)
    print(
        f"\nOver an assumed daily load profile (mean utilisation {100 * mean:.2f}%), a 160 ms "
        f"period saves {100 * daily_saving(160.0):.1f}% of the day's energy against 20 ms."
    )


if __name__ == "__main__":
    main()
