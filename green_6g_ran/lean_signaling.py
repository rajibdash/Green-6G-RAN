"""Idle-mode signalling energy of a base station versus signalling periodicity.

Author: Rajib Dash

Models the comparison in Figure 4 of Frenger et al., "Energy Performance of 6G
Radio Access Networks" (Ericsson white paper, November 2024): a cell with no
traffic wakes once per period to send SSB and SIB1 and to listen for random
access, and sleeps in between.  Sleep states, relative powers and transition
costs are the Category 1, Set 1 values of 3GPP TR 38.864 clause 5.1, the power
model the paper cites for deep sleep.

The burst durations are assumptions of this module; the paper does not publish
the composition behind its figure.  Results are therefore comparable in kind,
not a reproduction.
"""

from __future__ import annotations

from dataclasses import dataclass

from .metrics import saving


@dataclass(frozen=True)
class SleepState:
    name: str
    power: float
    transition_ms: float = 0.0
    transition_energy: float = 0.0


@dataclass(frozen=True)
class BSPowerModel:
    """Relative powers (deep sleep = 1) of TR 38.864 Category 1, Set 1."""

    active_dl: float = 280.0
    active_ul: float = 110.0
    sleep_states: tuple[SleepState, ...] = (
        SleepState("micro sleep", 55.0),
        SleepState("light sleep", 25.0, transition_ms=6.0, transition_energy=90.0),
        SleepState("deep sleep", 1.0, transition_ms=50.0, transition_energy=1000.0),
    )

    @property
    def deep_sleep_power(self) -> float:
        return min(state.power for state in self.sleep_states)


@dataclass(frozen=True)
class IdleBurst:
    """Activity per period: SSB plus SIB1 transmission, then PRACH reception."""

    dl_ms: float = 2.0
    ul_ms: float = 1.0


@dataclass(frozen=True)
class IdleResult:
    period_ms: float
    average_power: float
    sleep_state: str


def gap_energy(model: BSPowerModel, gap_ms: float) -> tuple[str, float]:
    """Cheapest sleep state for an inactive gap and the energy it uses.

    A state is usable only when the gap exceeds its total transition time; the
    transition energy is added to the sleep power over the gap.
    """
    options = [
        (state.power * gap_ms + state.transition_energy, state.name)
        for state in model.sleep_states
        if gap_ms > state.transition_ms or state.transition_ms == 0
    ]
    energy, name = min(options)
    return name, energy


def idle_power(
    period_ms: float,
    model: BSPowerModel = BSPowerModel(),
    burst: IdleBurst = IdleBurst(),
) -> IdleResult:
    """Average relative power of an idle cell with one burst per period."""
    gap_ms = period_ms - burst.dl_ms - burst.ul_ms
    if gap_ms < 0 or burst.dl_ms < 0 or burst.ul_ms < 0:
        raise ValueError("The period must be at least as long as the burst.")
    state, sleep_energy = gap_energy(model, gap_ms)
    active_energy = burst.dl_ms * model.active_dl + burst.ul_ms * model.active_ul
    return IdleResult(period_ms, (active_energy + sleep_energy) / period_ms, state)


def network_idle_power(
    period_ms: float,
    signalling_fraction: float,
    model: BSPowerModel = BSPowerModel(),
    burst: IdleBurst = IdleBurst(),
) -> float:
    """Average idle power per node or carrier when only a fraction of them
    carries idle-mode signalling and the rest stay in deep sleep."""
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
) -> tuple[float, float]:
    """Average power and the idle-signalling share of it at a traffic load.

    Simplification: the cell transmits at full downlink power for the utilised
    fraction of time and behaves as an idle cell for the rest.
    """
    if not 0.0 <= utilisation <= 1.0:
        raise ValueError("Utilisation must be between 0 and 1.")
    idle = (1.0 - utilisation) * idle_power(period_ms, model, burst).average_power
    total = utilisation * model.active_dl + idle
    return total, idle / total


def main() -> None:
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


if __name__ == "__main__":
    main()
