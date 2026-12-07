"""Application-level energy and carbon attribution.

Author: Rajib Dash

Implements Steps III and IV of Section 3 of Dandekar et al., "Towards
Application Level Energy Monitoring for Green 6G Networks" (5G-MeMU '24):
a network function's dynamic energy is shared between applications in
proportion to their packets, summed over gNB and UPF, and converted to CO2
with an emissions factor.  The measurements of Steps I and II (Kepler energy,
IOAM and cAdvisor packet counts) are inputs; this module does not collect them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .metrics import bits_per_joule, joules_to_kwh, kwh_per_terabyte

# Section 3 of the paper: testbed supply mix and wind-only emissions factors.
TESTBED_MIX_G_PER_KWH = 258.6
WIND_G_PER_KWH = 11.0
# Section 5.2 and Table 2 of the paper.
IOAM_HEADER_BYTES = 152
VIDEO_PACKET_BYTES = 1284
VIDEO_PAYLOAD_BYTES = 1084

# Section 5.1 and Table 1: energy (J), data volume (bytes), reported CO2 (g).
PAPER_RESULTS = {
    "App1 (10 Mbps)": (12689.0, 4.3e9, 0.90),
    "App2 (25 Mbps)": (30597.0, 10.5e9, 2.17),
}


@dataclass(frozen=True)
class NodeMeasurement:
    """Dynamic energy and packet counts of one network function."""

    name: str
    dynamic_energy_j: float
    total_packets: int
    app_packets: Mapping[str, int]

    def __post_init__(self) -> None:
        if self.dynamic_energy_j < 0 or self.total_packets <= 0:
            raise ValueError(f"{self.name}: energy must be >= 0 and packets > 0.")
        counts = list(self.app_packets.values())
        if any(count < 0 for count in counts) or sum(counts) > self.total_packets:
            raise ValueError(f"{self.name}: application packets exceed the node total.")


def attribute_energy(
    node: NodeMeasurement, weights: Mapping[str, float] | None = None
) -> dict[str, float]:
    """Step III: E(app) = Pkt(app) / Pkt(total) x E(total) for one node.

    ``weights`` is the per-stream energy scaling factor that Section 5.3 of the
    paper proposes for traffic whose packets cost more to process (for example
    uplink at an OAI gNB).  Untraced packets keep weight 1.
    """
    weights = weights or {}
    if any(weight <= 0 for weight in weights.values()):
        raise ValueError("Scaling factors must be positive.")
    weighted = {
        app: count * weights.get(app, 1.0) for app, count in node.app_packets.items()
    }
    untraced = node.total_packets - sum(node.app_packets.values())
    denominator = sum(weighted.values()) + untraced
    return {
        app: node.dynamic_energy_j * share / denominator
        for app, share in weighted.items()
    }


def application_energy(
    nodes: Iterable[NodeMeasurement], weights: Mapping[str, float] | None = None
) -> dict[str, float]:
    """Step III total: the sum of an application's share over all nodes."""
    totals: dict[str, float] = {}
    for node in nodes:
        for app, joules in attribute_energy(node, weights).items():
            totals[app] = totals.get(app, 0.0) + joules
    return totals


def carbon_grams(energy_j: float, grams_per_kwh: float) -> float:
    """Step IV: convert joules to kWh and multiply by the emissions factor."""
    if energy_j < 0 or grams_per_kwh < 0:
        raise ValueError("Energy and emissions factor must be non-negative.")
    return joules_to_kwh(energy_j) * grams_per_kwh


def telemetry_overhead(
    header_bytes: int = IOAM_HEADER_BYTES,
    packet_bytes: int = VIDEO_PACKET_BYTES,
    payload_bytes: int = VIDEO_PAYLOAD_BYTES,
) -> tuple[float, float]:
    """Telemetry header as a fraction of the packet and of the payload."""
    if header_bytes < 0 or payload_bytes <= 0 or packet_bytes < payload_bytes:
        raise ValueError("Invalid packet sizes.")
    return header_bytes / packet_bytes, header_bytes / payload_bytes


def main() -> None:
    print("APPLICATION-LEVEL ENERGY AND CARBON ATTRIBUTION")
    print("Method: Dandekar et al., 5G-MeMU '24, Section 3 (Steps III-IV).")

    print("\n1. Step IV applied to the energy totals published in the paper")
    print(
        f"{'Application':<16} {'Energy J':>9} {'Mbit/J':>7} {'kWh/TB':>7} "
        f"{'CO2 mix g':>10} {'Paper g':>8} {'Diff %':>7} {'CO2 wind g':>11}"
    )
    for app, (joules, data_bytes, reported) in PAPER_RESULTS.items():
        mix = carbon_grams(joules, TESTBED_MIX_G_PER_KWH)
        wind = carbon_grams(joules, WIND_G_PER_KWH)
        print(
            f"{app:<16} {joules:>9.0f} {bits_per_joule(8 * data_bytes, joules) / 1e6:>7.2f} "
            f"{kwh_per_terabyte(joules, data_bytes):>7.3f} {mix:>10.3f} "
            f"{reported:>8.2f} {100 * (mix / reported - 1):>+7.1f} {wind:>11.4f}"
        )
    print(
        f"Emissions-factor ratio mix/wind: "
        f"{TESTBED_MIX_G_PER_KWH / WIND_G_PER_KWH:.1f} (the paper states a factor of 22)."
    )

    print("\n2. Step III on synthetic measurements (not from the paper)")
    nodes = [
        NodeMeasurement("gNB", 6000.0, 1_000_000, {"video": 500_000, "sensor": 100_000}),
        NodeMeasurement("UPF", 9000.0, 1_500_000, {"video": 500_000, "sensor": 100_000}),
    ]
    plain = application_energy(nodes)
    scaled = application_energy(nodes, {"video": 2.0})
    print(f"{'Application':<12} {'Equal packets J':>16} {'Video weight 2 J':>17}")
    for app in plain:
        print(f"{app:<12} {plain[app]:>16.1f} {scaled[app]:>17.1f}")

    per_packet, per_payload = telemetry_overhead()
    print("\n3. IOAM hop-by-hop header overhead (paper Table 2 inputs)")
    print(
        f"{IOAM_HEADER_BYTES} bytes: {100 * per_packet:.2f}% of a "
        f"{VIDEO_PACKET_BYTES}-byte packet, {100 * per_payload:.2f}% of a "
        f"{VIDEO_PAYLOAD_BYTES}-byte payload."
    )


if __name__ == "__main__":
    main()
