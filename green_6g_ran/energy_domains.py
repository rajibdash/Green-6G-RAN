"""Four-domain energy-saving taxonomy and layered what-if combination.

Author: Rajib Dash

Data: Table 5 (indicative saving ranges), Table 6 (3GPP maturity), Table 9 (PA
efficiency) and Section 8.2 (site power budgets) of Shaibu et al., "Toward
green 6G RAN: A survey of energy-efficient mechanisms and 3GPP standardization
efforts" (ICT Express 12, 2026).

The combination rule is an assumption of this module, not of the survey:
within a domain only the largest saving counts, because mechanisms of one
domain act on the same idle resources, and domains multiply the energy that
remains.  The survey gives indicative ranges whose baselines differ between
mechanisms, so the combined figures are what-if bounds, not predictions.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import prod

from .metrics import saving

# The survey's suggested deployment order (Section 3.5).
DOMAINS = ("time", "frequency", "spatial", "power")
TARGET_SAVING = 0.50


@dataclass(frozen=True)
class DomainMechanism:
    domain: str
    name: str
    low: float
    high: float
    complexity: str
    trade_off: str
    status: str = "not classified in Table 6"


MECHANISMS = (
    DomainMechanism("time", "DRX/DTX", 0.15, 0.25, "Low",
                    "Wake-up latency vs. sleep depth"),
    DomainMechanism("time", "SSB/SIB1 on-demand", 0.10, 0.20, "Low-Medium",
                    "Access latency vs. broadcast reduction", "Rel-19 standardized"),
    DomainMechanism("time", "WUS/LP-WUR", 0.20, 0.30, "Medium",
                    "UE hardware cost vs. PDCCH overhead", "Rel-19 standardized"),
    DomainMechanism("frequency", "BWP switching", 0.10, 0.20, "Low",
                    "Switching latency vs. baseband saving", "Rel-19 enhancement"),
    DomainMechanism("frequency", "Carrier activation/deactivation", 0.15, 0.25, "Medium",
                    "Reactivation delay vs. RF chain saving"),
    DomainMechanism("frequency", "Partial CSI feedback", 0.05, 0.15, "Low",
                    "Beamforming loss vs. uplink overhead"),
    DomainMechanism("spatial", "Dynamic spatial adaptation", 0.20, 0.30, "Medium",
                    "Diversity loss vs. RF chain saving", "Rel-20 coordination under study"),
    DomainMechanism("spatial", "Beam adaptation", 0.15, 0.25, "High",
                    "Misalignment risk vs. beam overhead"),
    DomainMechanism("spatial", "Cell-free massive MIMO", 0.20, 0.35, "High",
                    "Fronthaul cost vs. transmit power"),
    DomainMechanism("power", "PA efficiency (Doherty/ET)", 0.20, 0.30, "High",
                    "Hardware cost vs. back-off efficiency"),
    DomainMechanism("power", "Dynamic power control", 0.15, 0.25, "Medium",
                    "Interference vs. PA operating point"),
    DomainMechanism("power", "Intelligent power sharing", 0.10, 0.20, "High",
                    "Coordination overhead vs. system gain"),
)

# Table 9: PA efficiency ranges of 5G (GaAs) and 6G (GaN/SiC/ET) hardware.
PA_EFFICIENCY_5G = (0.40, 0.50)
PA_EFFICIENCY_6G = (0.65, 0.80)
# Section 8.2: operator site power budget versus current macro sites, in kW.
SITE_BUDGET_KW = (5.0, 7.0)
CURRENT_SITE_KW = 10.0


def domain_saving(domain: str, bound: str = "low") -> float:
    """Largest saving of one mechanism in a domain at the chosen bound."""
    if bound not in ("low", "high"):
        raise ValueError("bound must be 'low' or 'high'.")
    values = [getattr(m, bound) for m in MECHANISMS if m.domain == domain]
    if not values:
        raise ValueError(f"Unknown domain: {domain}")
    return max(values)


def combined_saving(domains: tuple[str, ...] = DOMAINS, bound: str = "low") -> float:
    """Saving when each listed domain removes its share of the remaining energy."""
    return 1.0 - prod(1.0 - domain_saving(domain, bound) for domain in set(domains))


def layered_roadmap(bound: str = "low") -> list[tuple[str, float]]:
    """Cumulative saving as domains are added in the survey's deployment order."""
    return [
        (domain, combined_saving(DOMAINS[: index + 1], bound))
        for index, domain in enumerate(DOMAINS)
    ]


def pa_supply_saving(old_efficiency: float, new_efficiency: float) -> float:
    """Reduction in PA supply power for the same RF output power."""
    if not 0.0 < old_efficiency <= 1.0 or not 0.0 < new_efficiency <= 1.0:
        raise ValueError("Efficiencies must be in (0, 1].")
    return saving(1.0 / old_efficiency, 1.0 / new_efficiency)


def main() -> None:
    print("FOUR-DOMAIN ENERGY-SAVING TAXONOMY")
    print("Data: Shaibu et al., ICT Express 12 (2026), Tables 5, 6 and 9.")
    print(f"\n{'Domain':<10} {'Mechanism':<32} {'Saving':>9} {'Complexity':<11} 3GPP status")
    for m in MECHANISMS:
        span = f"{100 * m.low:.0f}-{100 * m.high:.0f}%"
        print(f"{m.domain:<10} {m.name:<32} {span:>9} {m.complexity:<11} {m.status}")

    print("\nLayered what-if (one mechanism per domain, multiplicative across domains)")
    print(f"{'Domains deployed':<34} {'Low bound':>10} {'High bound':>11}")
    low, high = layered_roadmap("low"), layered_roadmap("high")
    for index, (_, low_value) in enumerate(low):
        label = " + ".join(DOMAINS[: index + 1])
        cells = [
            f"{100 * value:.1f}%" + ("*" if value >= TARGET_SAVING else " ")
            for value in (low_value, high[index][1])
        ]
        print(f"{label:<34} {cells[0]:>10} {cells[1]:>11}")
    print(f"* reaches the {100 * TARGET_SAVING:.0f}% reduction the survey cites as the 6G target.")

    print("\nPA supply power for equal RF output (Table 9 efficiencies)")
    for old, new in zip(PA_EFFICIENCY_5G, PA_EFFICIENCY_6G):
        print(
            f"{100 * old:.0f}% -> {100 * new:.0f}% efficiency: "
            f"{100 * pa_supply_saving(old, new):.1f}% less PA supply power"
        )

    print("\nSite power budget (Section 8.2)")
    for budget in sorted(SITE_BUDGET_KW, reverse=True):
        print(
            f"{CURRENT_SITE_KW:.0f} kW -> {budget:.0f} kW requires a "
            f"{100 * saving(CURRENT_SITE_KW, budget):.0f}% site reduction"
        )


if __name__ == "__main__":
    main()
