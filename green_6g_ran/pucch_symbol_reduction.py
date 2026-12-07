"""OFDM-symbol occupancy of the mirrored band-edge PUCCH regions.

Author: Rajib Dash

PUCCH resources are normally placed in two PRB regions at opposite edges of
the uplink bandwidth part, mirrored about its centre.  This module lays PUCCH
resources out in those regions for one uplink slot and counts the OFDM symbols
they occupy, for a coverage-first baseline and for each mechanism that the NR
specifications provide to shorten or thin that occupancy.

Scope.  3GPP has not published a 6G PUCCH specification: 6G radio is a
Release 20 study and normative work is planned for Release 21.  Every
mechanism here is defined by NR specifications (TS 38.211, 38.212, 38.213,
38.214, 38.300, 38.331) and is a candidate for 6G, not a 6G requirement.

The model counts resource occupancy only.  It does not evaluate link budget,
BLER or whether base-station hardware can sleep in the freed symbols; the
illustrative link and energy models are in pucch_energy_optimization_sim.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterator

SYMBOLS_PER_SLOT = 14
CYCLIC_SHIFTS = 12
MAX_PRBS = 16
# PF3 PRB counts have the form 2^a * 3^b * 5^c (TS 38.211 clause 6.3.2.6.3).
PF3_PRB_COUNTS = (1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16)
# maxCodeRate values of PUCCH-FormatConfig (TS 38.213 Table 9.2.5.2-1).
MAX_CODE_RATES = (0.08, 0.15, 0.25, 0.35, 0.45, 0.60, 0.80)


def pf1_occ_count(n_symbols: int, hopping: bool) -> int:
    """Orthogonal cover codes of a PF1 resource (TS 38.211 Table 6.3.2.4.1-1).

    With intra-slot hopping the first hop has the shorter code and limits the
    number of UEs that stay orthogonal in both hops.
    """
    uci_symbols = n_symbols // 2
    return uci_symbols // 2 if hopping else uci_symbols


def pf3_dmrs_symbols(n_symbols: int, hopping: bool, additional_dmrs: bool) -> int:
    """DM-RS symbols of a PF3/PF4 resource (TS 38.211 Table 6.4.1.3.3.2-1)."""
    if n_symbols == 4:
        return 2 if hopping else 1
    if n_symbols < 10:
        return 2
    return 4 if additional_dmrs else 2


def crc_bits(payload_bits: int) -> int:
    """CRC attached to UCI on PF2/PF3/PF4 (TS 38.212 clause 6.3.1.2.1)."""
    if payload_bits >= 20:
        return 11
    return 6 if payload_bits >= 12 else 0


def coded_bits_per_prb(
    fmt: int, n_symbols: int, hopping: bool = False, additional_dmrs: bool = False
) -> int:
    """QPSK coded bits that one PRB of a PF2 or PF3 resource carries."""
    if fmt == 2:
        return 8 * n_symbols * 2  # 4 of the 12 subcarriers carry DM-RS
    return 12 * (n_symbols - pf3_dmrs_symbols(n_symbols, hopping, additional_dmrs)) * 2


def min_prbs(
    fmt: int,
    n_symbols: int,
    payload_bits: int,
    max_code_rate: float,
    hopping: bool = False,
    additional_dmrs: bool = False,
) -> int:
    """Fewest PRBs with (UCI + CRC) <= PRBs x coded bits x maxCodeRate.

    This is the PRB determination of TS 38.213 clause 9.2.3.
    """
    required = payload_bits + crc_bits(payload_bits)
    per_prb = coded_bits_per_prb(fmt, n_symbols, hopping, additional_dmrs) * max_code_rate
    for n_prbs in range(1, MAX_PRBS + 1) if fmt == 2 else PF3_PRB_COUNTS:
        if required <= n_prbs * per_prb + 1e-9:
            return n_prbs
    raise ValueError(
        f"{payload_bits} UCI bits do not fit PF{fmt} with {n_symbols} symbols in "
        f"{MAX_PRBS} PRBs at code rate {max_code_rate}."
    )


def cdm_capacity(fmt: int, n_symbols: int, hopping: bool, uci_bits: int) -> int:
    """Orthogonal UEs per PRB: an upper bound that ignores delay spread.

    PF0 gives each UE 2 (one bit) or 4 (two bits) of the 12 cyclic shifts
    (TS 38.213 clause 9.2.3); PF1 combines 12 cyclic shifts with its cover
    codes; PF2 and PF3 carry one UE.
    """
    if fmt == 0:
        return CYCLIC_SHIFTS // (2 ** uci_bits)
    if fmt == 1:
        return CYCLIC_SHIFTS * pf1_occ_count(n_symbols, hopping)
    return 1


@dataclass(frozen=True)
class PUCCHResource:
    """One PUCCH-Resource of TS 38.331: format, PRBs, symbols, optional hop."""

    fmt: int
    prb: int
    n_prbs: int
    start: int
    n_symbols: int
    second_hop_prb: int | None = None
    ues: int = 1

    def __post_init__(self) -> None:
        if self.fmt not in (0, 1, 2, 3):
            raise ValueError(f"Unsupported PUCCH format: {self.fmt}")
        long_format = self.fmt in (1, 3)
        symbols_ok = 4 <= self.n_symbols <= 14 if long_format else self.n_symbols in (1, 2)
        start_ok = (
            0 <= self.start <= (10 if long_format else 13)
            and self.start + self.n_symbols <= SYMBOLS_PER_SLOT
        )
        if self.fmt == 2:
            prbs_ok = 1 <= self.n_prbs <= MAX_PRBS
        elif self.fmt == 3:
            prbs_ok = self.n_prbs in PF3_PRB_COUNTS
        else:
            prbs_ok = self.n_prbs == 1
        hop_ok = self.second_hop_prb is None or self.n_symbols >= 2
        if not (symbols_ok and start_ok and prbs_ok and hop_ok and self.prb >= 0):
            raise ValueError(f"Invalid PF{self.fmt} resource: {self}")

    def cells(self) -> frozenset[tuple[int, int]]:
        """Occupied (PRB, symbol) pairs; the first hop has floor(N/2) symbols
        (TS 38.213 clause 9.2.1)."""
        hopping = self.second_hop_prb is not None
        first_hop = self.n_symbols // 2 if hopping else self.n_symbols
        occupied = set()
        for index in range(self.n_symbols):
            base = self.prb if index < first_hop else self.second_hop_prb
            occupied.update(
                (base + offset, self.start + index) for offset in range(self.n_prbs)
            )
        return frozenset(occupied)


@dataclass(frozen=True)
class EdgeRegions:
    """Two mirrored PUCCH regions at the edges of the uplink bandwidth part."""

    bwp_prbs: int = 51
    region_prbs: int = 6

    def __post_init__(self) -> None:
        if self.region_prbs < 1 or 2 * self.region_prbs > self.bwp_prbs:
            raise ValueError("Each region needs at least 1 PRB and both must fit the BWP.")

    def block(self, edge: str, offset: int, n_prbs: int) -> int:
        """Lowest PRB of a block ``offset`` PRBs in from the given band edge."""
        return offset if edge == "lower" else self.bwp_prbs - offset - n_prbs

    def mirror(self, prb: int) -> int:
        return self.bwp_prbs - 1 - prb


@dataclass(frozen=True)
class Demand:
    """UCI to carry in one uplink slot.

    ``*_with_pusch`` are UEs that also hold an uplink grant which the scheduler
    could place over their PUCCH symbols.
    """

    small_ues: int = 24
    small_bits: int = 2
    large_ues: int = 2
    large_bits: int = 24
    small_ues_with_pusch: int = 6
    large_ues_with_pusch: int = 1

    def __post_init__(self) -> None:
        if self.small_bits not in (1, 2) or self.large_bits < 3:
            raise ValueError("Small UCI is 1-2 bits; large UCI is more than 2 bits.")
        if not (
            0 <= self.small_ues_with_pusch <= self.small_ues
            and 0 <= self.large_ues_with_pusch <= self.large_ues
        ):
            raise ValueError("UE counts must be non-negative and consistent.")


@dataclass(frozen=True)
class Plan:
    """PUCCH configuration policy.  The defaults are the coverage-first baseline."""

    name: str = "Coverage-first baseline"
    small_format: int = 1
    small_symbols: int = 14
    large_format: int = 3
    large_symbols: int = 14
    hopping: bool = True
    additional_dmrs: bool = True
    # "time": fill a PRB across the slot before using another PRB.
    # "end": fill the last symbols across the region before earlier symbols.
    packing: str = "time"
    # Operator cap on code-multiplexed UEs per PRB; None uses cdm_capacity().
    cdm_limit: int | None = 6
    uci_on_pusch: bool = False
    max_code_rate: float = 0.25

    def __post_init__(self) -> None:
        if (
            self.small_format not in (0, 1)
            or self.large_format not in (2, 3)
            or self.packing not in ("time", "end")
            or self.max_code_rate not in MAX_CODE_RATES
            or (self.cdm_limit is not None and self.cdm_limit < 1)
        ):
            raise ValueError(f"Invalid plan: {self}")


def _placements(
    regions: EdgeRegions, n_prbs: int, n_symbols: int, hopping: bool, packing: str
) -> Iterator[tuple[int, int, int | None]]:
    """Candidate (start symbol, PRB, second-hop PRB) in order of preference."""
    starts = range(SYMBOLS_PER_SLOT - n_symbols + 1)
    offsets = range(regions.region_prbs - n_prbs + 1)
    edges = ("lower", "upper")
    if hopping:
        # Both hop orders share one PRB pair before the next pair is used.
        blocks = [(edge, offset) for offset in offsets for edge in edges]
    else:
        blocks = [(edge, offset) for edge in edges for offset in offsets]
    if packing == "end":
        order = [(start, block) for start in reversed(starts) for block in blocks]
    else:
        order = [(start, block) for block in blocks for start in starts]
    for start, (edge, offset) in order:
        prb = regions.block(edge, offset, n_prbs)
        mirrored = regions.block("upper" if edge == "lower" else "lower", offset, n_prbs)
        yield start, prb, mirrored if hopping else None


def build_layout(
    plan: Plan, demand: Demand = Demand(), regions: EdgeRegions = EdgeRegions()
) -> list[PUCCHResource]:
    """Place every PUCCH of the slot in the edge regions, first fit."""
    small_ues = demand.small_ues - plan.uci_on_pusch * demand.small_ues_with_pusch
    large_ues = demand.large_ues - plan.uci_on_pusch * demand.large_ues_with_pusch

    hop_large = plan.hopping and plan.large_symbols >= 2
    hop_small = plan.hopping and plan.small_symbols >= 2
    requests = []
    if large_ues:
        large_prbs = min_prbs(
            plan.large_format, plan.large_symbols, demand.large_bits,
            plan.max_code_rate, hop_large, plan.additional_dmrs,
        )
        requests += [(plan.large_format, large_prbs, plan.large_symbols, hop_large, 1)] * large_ues
    capacity = cdm_capacity(plan.small_format, plan.small_symbols, hop_small, demand.small_bits)
    if plan.cdm_limit is not None:
        capacity = min(capacity, plan.cdm_limit)
    while small_ues > 0:
        ues = min(capacity, small_ues)
        requests.append((plan.small_format, 1, plan.small_symbols, hop_small, ues))
        small_ues -= ues

    occupied: set[tuple[int, int]] = set()
    layout = []
    for fmt, n_prbs, n_symbols, hopping, ues in requests:
        for start, prb, second_hop in _placements(regions, n_prbs, n_symbols, hopping, plan.packing):
            resource = PUCCHResource(fmt, prb, n_prbs, start, n_symbols, second_hop, ues)
            cells = resource.cells()
            if occupied.isdisjoint(cells):
                occupied |= cells
                layout.append(resource)
                break
        else:
            raise ValueError(
                f"{plan.name}: the PUCCH regions ({regions.region_prbs} PRBs per edge) "
                f"cannot hold a PF{fmt} resource of {n_prbs} PRBs x {n_symbols} symbols."
            )
    return layout


@dataclass(frozen=True)
class Occupancy:
    plan: str
    resources: int
    ues_on_pucch: int
    lower_symbols: int
    upper_symbols: int
    occupied_symbols: int
    free_symbols: int
    longest_free_run: int
    prbs_used: int
    prb_symbols: int
    ue_symbols: int


def evaluate(
    plan: Plan, demand: Demand = Demand(), regions: EdgeRegions = EdgeRegions()
) -> Occupancy:
    """Count the OFDM symbols and PRBs that the plan occupies in the regions."""
    layout = build_layout(plan, demand, regions)
    cells = set().union(*(resource.cells() for resource in layout))
    lower = {symbol for prb, symbol in cells if prb < regions.region_prbs}
    upper = {symbol for prb, symbol in cells if prb >= regions.region_prbs}
    occupied = lower | upper
    longest = run = 0
    for symbol in range(SYMBOLS_PER_SLOT):
        run = 0 if symbol in occupied else run + 1
        longest = max(longest, run)
    return Occupancy(
        plan=plan.name,
        resources=len(layout),
        ues_on_pucch=sum(resource.ues for resource in layout),
        lower_symbols=len(lower),
        upper_symbols=len(upper),
        occupied_symbols=len(occupied),
        free_symbols=SYMBOLS_PER_SLOT - len(occupied),
        longest_free_run=longest,
        prbs_used=len({prb for prb, _ in cells}),
        prb_symbols=len(cells),
        ue_symbols=sum(resource.ues * resource.n_symbols for resource in layout),
    )


def region_symbols_per_second(
    occupied_symbols: int,
    slots_per_second: float,
    period_slots: int = 1,
    repetitions: int = 1,
    active_fraction: float = 1.0,
) -> float:
    """OFDM symbols per second in which a periodic PUCCH occupies the regions.

    Assumes the UEs of one configuration share the same periodic slots.
    """
    if period_slots < 1 or repetitions < 1 or not 0.0 <= active_fraction <= 1.0:
        raise ValueError("Invalid periodicity, repetition factor or active fraction.")
    return occupied_symbols * repetitions * slots_per_second / period_slots * active_fraction


@dataclass(frozen=True)
class Mechanism:
    """An NR-specified way to reduce PUCCH symbols in the edge regions.

    scope: "slot" changes the slot layout through ``changes``; "sizing" is
    always applied by min_prbs(); "occasions" is counted by
    region_symbols_per_second(); "not modelled" is listed for completeness.
    """

    key: str
    title: str
    reference: str
    effect: str
    scope: str
    changes: dict = field(default_factory=dict)


MECHANISMS = (
    Mechanism(
        "short_formats", "Short formats PF0/PF2",
        "TS 38.211 6.3.2.3, 6.3.2.5; TS 38.213 9.2.2; TS 38.331 PUCCH-format0/2",
        "1-2 symbols instead of 4-14; PF2 widens to 1-16 PRBs.", "slot",
        {"small_format": 0, "small_symbols": 1, "large_format": 2, "large_symbols": 2},
    ),
    Mechanism(
        "long_compression", "Shorter long formats PF1/PF3",
        "TS 38.331 PUCCH-format1/3 nrofSymbols (4..14); TS 38.211 6.3.2.4, 6.3.2.6",
        "nrofSymbols 4 instead of 14 for UEs that still need a long format.", "slot",
        {"small_symbols": 4, "large_symbols": 4},
    ),
    Mechanism(
        "end_alignment", "Common trailing start symbol",
        "TS 38.331 PUCCH-Resource startingSymbolIndex",
        "Resources share the last symbols of the slot and spread over PRBs.", "slot",
        {"packing": "end"},
    ),
    Mechanism(
        "cdm_stacking", "Cyclic-shift and cover-code multiplexing",
        "TS 38.211 6.3.2.3, Table 6.3.2.4.1-1; TS 38.213 9.2.3; TS 38.331 "
        "initialCyclicShift, timeDomainOCC",
        "More PF0/PF1 UEs share one PRB, leaving room in the trailing symbols.", "slot",
        {"cdm_limit": None},
    ),
    Mechanism(
        "hopping_off", "No intra-slot frequency hopping",
        "TS 38.331 intraSlotFrequencyHopping; TS 38.213 9.2.1; TS 38.211 "
        "Tables 6.3.2.4.1-1, 6.4.1.3.3.2-1",
        "A resource stays in one region; 4-symbol PF3 needs 1 DM-RS symbol, not 2, "
        "and PF1 keeps all its cover codes.", "slot",
        {"hopping": False},
    ),
    Mechanism(
        "no_additional_dmrs", "No additional DM-RS on PF3",
        "TS 38.331 PUCCH-FormatConfig additionalDMRS; TS 38.211 Table 6.4.1.3.3.2-1",
        "2 instead of 4 DM-RS symbols for 10-14 symbol resources.", "slot",
        {"additional_dmrs": False},
    ),
    Mechanism(
        "uci_on_pusch", "UCI multiplexed on PUSCH",
        "TS 38.213 9.3; TS 38.212 6.3.2",
        "A UE whose PUSCH overlaps its PUCCH sends the UCI on PUSCH and no PUCCH.", "slot",
        {"uci_on_pusch": True},
    ),
    Mechanism(
        "prb_expansion", "PRB expansion at the configured code rate",
        "TS 38.213 9.2.3, Table 9.2.5.2-1; TS 38.331 nrofPRBs, maxCodeRate",
        "PF2/PF3 use the fewest PRBs that keep the code rate, trading PRBs for symbols.",
        "sizing",
    ),
    Mechanism(
        "sr_periodicity", "Longer scheduling-request periodicity",
        "TS 38.213 9.2.4; TS 38.331 SchedulingRequestResourceConfig periodicityAndOffset",
        "Fewer slots contain SR resources.", "occasions",
    ),
    Mechanism(
        "csi_periodicity", "Longer periodic CSI period, or aperiodic CSI on PUSCH",
        "TS 38.214 5.2.1.4; TS 38.331 CSI-ReportConfig reportConfigType",
        "Fewer slots contain CSI on PUCCH.", "occasions",
    ),
    Mechanism(
        "repetition", "Repetition only where needed",
        "TS 38.213 9.2.6; TS 38.331 nrofSlots, pucch-RepetitionNrofSlots (Rel-17)",
        "A per-resource repetition factor avoids repeating every PUCCH of the cell.",
        "occasions",
    ),
    Mechanism(
        "cell_drx", "Cell DRX (Rel-18)",
        "TS 38.300 15.4.2.3",
        "UEs send no SR during the cell DRX non-active duration.", "occasions",
    ),
    Mechanism(
        "dmrs_bundling", "DM-RS bundling over repetitions (Rel-17)",
        "TS 38.331 DMRS-BundlingPUCCH-Config",
        "Joint channel estimation can lower the repetitions needed for coverage.",
        "not modelled",
    ),
    Mechanism(
        "harq_codebook", "HARQ-ACK codebooks and spatial bundling",
        "TS 38.213 9.1.2, 9.1.3; TS 38.331 harq-ACK-SpatialBundlingPUCCH",
        "Several PDSCH acknowledgements share one PUCCH; bundling shrinks the payload.",
        "not modelled",
    ),
    Mechanism(
        "simultaneous_harq_csi", "HARQ-ACK and CSI in one PUCCH",
        "TS 38.213 9.2.5.2; TS 38.331 simultaneousHARQ-ACK-CSI",
        "Overlapping HARQ-ACK and CSI are multiplexed in a single resource.",
        "not modelled",
    ),
)

PROFILES = {
    "Compressed long formats": (
        "long_compression", "end_alignment", "cdm_stacking", "hopping_off",
    ),
    "Short formats": ("short_formats", "end_alignment", "cdm_stacking", "hopping_off"),
    "Short formats + UCI on PUSCH": (
        "short_formats", "end_alignment", "cdm_stacking", "hopping_off", "uci_on_pusch",
    ),
}


def apply(plan: Plan, *keys: str, name: str | None = None) -> Plan:
    """Return ``plan`` with the named slot-layout mechanisms switched on."""
    by_key = {mechanism.key: mechanism for mechanism in MECHANISMS}
    changes: dict = {}
    for key in keys:
        if key not in by_key or by_key[key].scope != "slot":
            raise ValueError(f"{key!r} is not a slot-layout mechanism.")
        changes.update(by_key[key].changes)
    return replace(plan, name=name or " + ".join(keys), **changes)


def render_grid(layout: list[PUCCHResource], regions: EdgeRegions = EdgeRegions()) -> str:
    """Text map of both regions: one row per PRB, one column per symbol."""
    marks = {cell: str(resource.fmt) for resource in layout for cell in resource.cells()}
    lines = ["symbol  | " + " ".join(str(symbol % 10) for symbol in range(SYMBOLS_PER_SLOT))]
    upper = range(regions.bwp_prbs - 1, regions.bwp_prbs - regions.region_prbs - 1, -1)
    lower = range(regions.region_prbs - 1, -1, -1)
    for prbs in (upper, lower):
        lines += [
            f"PRB {prb:>3} | "
            + " ".join(marks.get((prb, symbol), ".") for symbol in range(SYMBOLS_PER_SLOT))
            for prb in prbs
        ]
        if prbs is upper:
            lines.append("    ... | (PRBs between the regions: PUSCH)")
    return "\n".join(lines)


def _row(result: Occupancy) -> str:
    return (
        f"{result.plan:<41} {result.resources:>4} {result.ues_on_pucch:>4} "
        f"{result.lower_symbols:>6} {result.upper_symbols:>6} {result.occupied_symbols:>9} "
        f"{result.free_symbols:>5} {result.longest_free_run:>4} {result.prbs_used:>5} "
        f"{result.prb_symbols:>8} {result.ue_symbols:>7}"
    )


def main() -> None:
    baseline = Plan()
    demand = Demand()
    regions = EdgeRegions()
    header = (
        f"{'Plan':<41} {'Res':>4} {'UEs':>4} {'Lower':>6} {'Upper':>6} {'Occupied':>9} "
        f"{'Free':>5} {'Run':>4} {'PRBs':>5} {'PRB-sym':>8} {'UE-sym':>7}"
    )
    print("PUCCH OFDM-SYMBOL OCCUPANCY IN THE MIRRORED BAND-EDGE REGIONS")
    print("Mechanisms are defined by NR specifications; 3GPP has not yet specified")
    print("a 6G PUCCH, so they are candidates rather than 6G requirements.")
    print("Occupancy only: no link budget, BLER or hardware sleep is evaluated.")
    print(
        f"\nScenario: {regions.bwp_prbs}-PRB BWP, {regions.region_prbs} PUCCH PRBs per edge; "
        f"{demand.small_ues} UEs with {demand.small_bits}-bit UCI and {demand.large_ues} UEs "
        f"with {demand.large_bits}-bit UCI;\n{demand.small_ues_with_pusch} and "
        f"{demand.large_ues_with_pusch} of them hold a PUSCH grant; maxCodeRate "
        f"{baseline.max_code_rate}."
    )
    print("Columns: resources, UEs on PUCCH, occupied symbols in the lower and upper")
    print("region and in either, free symbols, longest free run, PRBs used,")
    print("PRB-symbols used, sum of UE transmit symbols.")

    print("\n1. Each slot-layout mechanism applied alone to the baseline")
    print(header)
    print(_row(evaluate(baseline, demand, regions)))
    for mechanism in MECHANISMS:
        if mechanism.scope == "slot":
            plan = apply(baseline, mechanism.key, name=mechanism.title)
            print(_row(evaluate(plan, demand, regions)))

    print("\n2. Combined profiles")
    print(header)
    print(_row(evaluate(baseline, demand, regions)))
    for name, keys in PROFILES.items():
        print(_row(evaluate(apply(baseline, *keys, name=name), demand, regions)))

    print("\n3. Periodic PUCCH occasions (30 kHz subcarrier spacing, 2000 slots/s)")
    print(f"{'Configuration':<52} {'Region symbols/s':>17}")
    for label, arguments in (
        ("SR on 1-symbol PF0, period 10 slots", (1, 2000, 10)),
        ("SR on 1-symbol PF0, period 80 slots", (1, 2000, 80)),
        ("SR, period 10 slots, cell DRX active 25% of time", (1, 2000, 10, 1, 0.25)),
        ("Periodic CSI on 2-symbol PF2, period 20 slots", (2, 2000, 20)),
        ("Periodic CSI on 2-symbol PF2, period 160 slots", (2, 2000, 160)),
        ("4-symbol PF1, period 10 slots, 2 repetitions", (4, 2000, 10, 2)),
        ("4-symbol PF1, period 10 slots, no repetition", (4, 2000, 10, 1)),
    ):
        print(f"{label:<52} {region_symbols_per_second(*arguments):>17.1f}")

    print("\n4. Mechanism catalogue")
    for mechanism in MECHANISMS:
        print(f"- {mechanism.title} [{mechanism.scope}]")
        print(f"    {mechanism.effect}")
        print(f"    {mechanism.reference}")

    print("\n5. Region maps (digit = PUCCH format, . = free)")
    for name, plan in (
        (baseline.name, baseline),
        *((name, apply(baseline, *keys, name=name)) for name, keys in PROFILES.items()),
    ):
        print(f"\n{name}")
        print(render_grid(build_layout(plan, demand, regions), regions))


if __name__ == "__main__":
    main()
