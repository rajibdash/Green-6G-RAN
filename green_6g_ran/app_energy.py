#!/usr/bin/env python3

"""Application-level energy and carbon attribution.

Author: Rajib Dash

Implements Steps III and IV of Section 3 of Dandekar et al., "Towards
Application Level Energy Monitoring for Green 6G Networks" (5G-MeMU '24):
a network function's dynamic energy is shared between applications in
proportion to their packets, summed over gNB and UPF, and converted to CO2
with an emissions factor.

The measurements of Steps I and II (Kepler energy, IOAM and cAdvisor packet
counts) are inputs.  This module does not collect them; ``read_measurements``
loads them from a CSV export so that real testbed data can be attributed:

    node,dynamic_energy_j,total_packets,application,application_packets
    gNB,6000,1000000,video,500000
    gNB,6000,1000000,sensor,100000
    UPF,9000,1500000,video,500000

A node can be any network function with an energy reading and packet counts,
including control-plane functions, which the paper leaves for future work.

Run ``python -m green_6g_ran.app_energy --input measurements.csv`` to
attribute a file, or without arguments for the worked example.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

if __package__ in (None, ""):  # executed as a file: make the package importable
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from green_6g_ran.metrics import bits_per_joule, joules_to_kwh, kwh_per_terabyte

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
    """Dynamic energy and packet counts of one network function.

    Attributes:
        name: Function name, for example "gNB" or "UPF".
        dynamic_energy_j: Dynamic (traffic-dependent) energy over the
            measurement time, in joules.  Idle energy is excluded, as in the paper.
        total_packets: All packets the function received in that time.
        app_packets: Packets per traced application; their sum may be below
            ``total_packets`` when some traffic is not traced.
    """

    name: str
    dynamic_energy_j: float
    total_packets: int
    app_packets: Mapping[str, int]

    def __post_init__(self) -> None:
        """Reject negative energy, an empty node, or more traced than total packets."""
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
    uplink at an OAI gNB).  Untraced packets keep weight 1, so the attributed
    energy never exceeds the node's dynamic energy.

    Args:
        node: Energy and packet counts of one network function.
        weights: Optional scaling factor per application name; missing names
            use 1.0.

    Returns:
        Energy in joules attributed to each traced application.

    Raises:
        ValueError: If a scaling factor is not positive.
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
    """Step III total: the sum of an application's share over all nodes.

    Args:
        nodes: Measurements of every function on the application's path, for
            example gNB and UPF.
        weights: Optional scaling factor per application name.

    Returns:
        Total energy in joules per application.
    """
    totals: dict[str, float] = {}
    for node in nodes:
        for app, joules in attribute_energy(node, weights).items():
            totals[app] = totals.get(app, 0.0) + joules
    return totals


def carbon_grams(energy_j: float, grams_per_kwh: float) -> float:
    """Step IV: convert joules to kWh and multiply by the emissions factor.

    Args:
        energy_j: Energy in joules.
        grams_per_kwh: CO2 emissions factor of the electricity supply, in g/kWh.

    Returns:
        CO2 in grams.

    Raises:
        ValueError: If an argument is negative.
    """
    if energy_j < 0 or grams_per_kwh < 0:
        raise ValueError("Energy and emissions factor must be non-negative.")
    return joules_to_kwh(energy_j) * grams_per_kwh


def telemetry_overhead(
    header_bytes: int = IOAM_HEADER_BYTES,
    packet_bytes: int = VIDEO_PACKET_BYTES,
    payload_bytes: int = VIDEO_PAYLOAD_BYTES,
) -> tuple[float, float]:
    """Telemetry header as a fraction of the packet and of the payload.

    Args:
        header_bytes: Bytes that the telemetry header adds to each packet.
        packet_bytes: Size of the whole packet in bytes.
        payload_bytes: Size of the application payload in bytes.

    Returns:
        ``(header / packet, header / payload)`` as fractions.

    Raises:
        ValueError: If the sizes are inconsistent.
    """
    if header_bytes < 0 or payload_bytes <= 0 or packet_bytes < payload_bytes:
        raise ValueError("Invalid packet sizes.")
    return header_bytes / packet_bytes, header_bytes / payload_bytes


def read_measurements(path: str) -> list[NodeMeasurement]:
    """Load Step I and II measurements from a CSV file.

    The file has one row per node and application with the columns ``node``,
    ``dynamic_energy_j``, ``total_packets``, ``application`` and
    ``application_packets``.  The energy and total of a node are repeated on
    each of its rows and must agree.

    Args:
        path: Path of the CSV file.

    Returns:
        One ``NodeMeasurement`` per node, in order of first appearance.

    Raises:
        ValueError: If a column is missing, a value is not numeric, or the
            rows of one node disagree.
    """
    nodes: dict[str, tuple[float, int, dict[str, int]]] = {}
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                name = row["node"]
                energy, total = float(row["dynamic_energy_j"]), int(row["total_packets"])
                application, packets = row["application"], int(row["application_packets"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid measurement row {row}: {error}") from error
            known = nodes.setdefault(name, (energy, total, {}))
            if known[:2] != (energy, total) or application in known[2]:
                raise ValueError(f"Inconsistent or repeated rows for node {name}.")
            known[2][application] = packets
    return [NodeMeasurement(name, *values) for name, values in nodes.items()]


def print_attribution(nodes: Sequence[NodeMeasurement], grams_per_kwh: float) -> None:
    """Print energy per node and application, totals and CO2.

    Args:
        nodes: Measurements to attribute.
        grams_per_kwh: Emissions factor for the CO2 column, in g/kWh.
    """
    per_node = {node.name: attribute_energy(node) for node in nodes}
    totals = application_energy(nodes)
    print(f"{'Application':<16}" + "".join(f"{name + ' J':>12}" for name in per_node)
          + f"{'Total J':>12}{'CO2 g':>10}")
    for app, total in totals.items():
        shares = "".join(f"{per_node[name].get(app, 0.0):>12.1f}" for name in per_node)
        print(f"{app:<16}{shares}{total:>12.1f}{carbon_grams(total, grams_per_kwh):>10.4f}")
    untraced = sum(node.dynamic_energy_j for node in nodes) - sum(totals.values())
    print(f"Dynamic energy not attributed to a traced application: {untraced:.1f} J")


def main(argv: Sequence[str] | None = None) -> None:
    """Attribute a measurement file, or print the worked example.

    Args:
        argv: Command-line arguments; ``None`` reads ``sys.argv``.  Options:
            ``--input FILE`` (CSV as described in ``read_measurements``) and
            ``--emissions-factor G_PER_KWH``.
    """
    parser = argparse.ArgumentParser(
        description="Attribute network-function energy and CO2 to applications."
    )
    parser.add_argument("--input", help="CSV file with node and application measurements")
    parser.add_argument("--emissions-factor", type=float, default=TESTBED_MIX_G_PER_KWH,
                        help="CO2 emissions factor in g/kWh (default: %(default)s)")
    options = parser.parse_args(argv)

    print("APPLICATION-LEVEL ENERGY AND CARBON ATTRIBUTION")
    print("Method: Dandekar et al., 5G-MeMU '24, Section 3 (Steps III-IV).")
    if options.input:
        print(f"\nMeasurements from {options.input}, {options.emissions_factor} g/kWh")
        print_attribution(read_measurements(options.input), options.emissions_factor)
        return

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
