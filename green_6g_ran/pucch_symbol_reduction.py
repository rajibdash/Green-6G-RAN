#!/usr/bin/env python3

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
from math import log10
from typing import Iterator

SYMBOLS_PER_SLOT = 14
CYCLIC_SHIFTS = 12
MAX_PRBS = 16
PF0_SYMBOLS = 1
PF2_SYMBOLS = 2
# PF3 PRB counts have the form 2^a * 3^b * 5^c (TS 38.211 clause 6.3.2.6.3).
PF3_PRB_COUNTS = (1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16)
# maxCodeRate values of PUCCH-FormatConfig (TS 38.213 Table 9.2.5.2-1).
MAX_CODE_RATES = (0.08, 0.15, 0.25, 0.35, 0.45, 0.60, 0.80)
REPETITION_FACTORS = (1, 2, 4, 8)


def pf1_occ_count(n_symbols: int, hopping: bool) -> int:
    """Orthogonal cover codes of a PF1 resource (TS 38.211 Table 6.3.2.4.1-1).

    PF1 alternates DM-RS and UCI symbols, so ``floor(n/2)`` symbols carry UCI
    and that is the cover-code length without hopping.  With intra-slot
    hopping each hop is spread separately and the shorter first hop limits
    the number of UEs that stay orthogonal in both hops.

    Args:
        n_symbols: PF1 length in OFDM symbols, 4 to 14.
        hopping: Whether intra-slot frequency hopping is enabled.

    Returns:
        Number of cover codes usable by UEs sharing the resource.
    """
    uci_symbols = n_symbols // 2
    return uci_symbols // 2 if hopping else uci_symbols


def pf3_dmrs_symbols(n_symbols: int, hopping: bool, additional_dmrs: bool) -> int:
    """DM-RS symbols of a PF3 or PF4 resource (TS 38.211 Table 6.4.1.3.3.2-1).

    Args:
        n_symbols: Resource length in OFDM symbols, 4 to 14.
        hopping: Whether intra-slot frequency hopping is enabled; it matters
            only for 4-symbol resources.
        additional_dmrs: Whether ``additionalDMRS`` is configured; it matters
            only for resources of 10 symbols or more.

    Returns:
        1, 2 or 4 symbols that carry DM-RS instead of UCI.
    """
    if n_symbols == 4:
        return 2 if hopping else 1
    if n_symbols < 10:
        return 2
    return 4 if additional_dmrs else 2


def crc_bits(payload_bits: int) -> int:
    """CRC attached to UCI on PF2, PF3 and PF4 (TS 38.212 clause 6.3.1.2.1).

    Args:
        payload_bits: UCI payload size in bits.

    Returns:
        0 for up to 11 bits, 6 for 12 to 19 bits, 11 from 20 bits.
    """
    if payload_bits >= 20:
        return 11
    return 6 if payload_bits >= 12 else 0


def coded_bits_per_prb(
    fmt: int,
    n_symbols: int,
    hopping: bool = False,
    additional_dmrs: bool = False,
    modulation_order: int = 2,
    occ_length: int = 2,
) -> int:
    """Coded bits that one PRB of a PF2, PF3 or PF4 resource carries per UE.

    PF2 uses 8 of 12 subcarriers for UCI in every symbol and QPSK.  PF3 uses
    all 12 subcarriers of its non-DM-RS symbols.  PF4 spreads each UE over
    the PRB with a cover code of length 2 or 4, leaving ``12 / occ_length``
    modulation symbols per OFDM symbol.

    Args:
        fmt: PUCCH format, 2, 3 or 4.
        n_symbols: Resource length in OFDM symbols.
        hopping: Intra-slot hopping (affects PF3/PF4 DM-RS).
        additional_dmrs: Additional DM-RS (affects PF3/PF4 DM-RS).
        modulation_order: Bits per modulation symbol for PF3/PF4: 2 for QPSK,
            1 for pi/2-BPSK.
        occ_length: PF4 cover-code length, 2 or 4.

    Returns:
        Coded bits per PRB available to one UE.
    """
    if fmt == 2:
        return 8 * n_symbols * 2
    uci_symbols = n_symbols - pf3_dmrs_symbols(n_symbols, hopping, additional_dmrs)
    subcarriers = 12 // occ_length if fmt == 4 else 12
    return subcarriers * uci_symbols * modulation_order


def min_prbs(
    fmt: int,
    n_symbols: int,
    payload_bits: int,
    max_code_rate: float,
    hopping: bool = False,
    additional_dmrs: bool = False,
    modulation_order: int = 2,
    occ_length: int = 2,
) -> int:
    """Fewest PRBs with (UCI + CRC) <= PRBs x coded bits x maxCodeRate.

    This is the PRB determination of TS 38.213 clause 9.2.3.  PF2 may use 1
    to 16 PRBs, PF3 only the counts in ``PF3_PRB_COUNTS``, PF4 exactly 1.

    Args:
        fmt: PUCCH format, 2, 3 or 4.
        n_symbols: Resource length in OFDM symbols.
        payload_bits: UCI payload in bits, without CRC.
        max_code_rate: Configured ``maxCodeRate``.
        hopping: Intra-slot hopping.
        additional_dmrs: Additional DM-RS.
        modulation_order: 2 for QPSK, 1 for pi/2-BPSK (PF3/PF4).
        occ_length: PF4 cover-code length.

    Returns:
        Number of PRBs.

    Raises:
        ValueError: If the payload does not fit the format's largest allocation.
    """
    required = payload_bits + crc_bits(payload_bits)
    per_prb = max_code_rate * coded_bits_per_prb(
        fmt, n_symbols, hopping, additional_dmrs, modulation_order, occ_length
    )
    candidates = {2: range(1, MAX_PRBS + 1), 3: PF3_PRB_COUNTS, 4: (1,)}[fmt]
    for n_prbs in candidates:
        if required <= n_prbs * per_prb + 1e-9:
            return n_prbs
    raise ValueError(
        f"{payload_bits} UCI bits do not fit PF{fmt} with {n_symbols} symbols in "
        f"{max(candidates)} PRB(s) at code rate {max_code_rate}."
    )


def cdm_capacity(
    fmt: int, n_symbols: int, hopping: bool, uci_bits: int, occ_length: int = 2
) -> int:
    """Orthogonal UEs per PRB: an upper bound that ignores delay spread.

    PF0 gives each UE 2 (one bit) or 4 (two bits) of the 12 cyclic shifts
    (TS 38.213 clause 9.2.3).  PF1 combines 12 cyclic shifts with its cover
    codes.  PF4 multiplexes one UE per cover code.  PF2 and PF3 carry one UE.

    Args:
        fmt: PUCCH format, 0 to 4.
        n_symbols: Resource length in OFDM symbols (used by PF1).
        hopping: Intra-slot hopping (used by PF1).
        uci_bits: HARQ-ACK bits per UE, 1 or 2 (used by PF0).
        occ_length: PF4 cover-code length.

    Returns:
        Number of UEs that can share one PRB.
    """
    if fmt == 0:
        return CYCLIC_SHIFTS // (2 ** uci_bits)
    if fmt == 1:
        return CYCLIC_SHIFTS * pf1_occ_count(n_symbols, hopping)
    return occ_length if fmt == 4 else 1


def harq_ack_bits(pdsch_occasions: int, codewords: int = 1, spatial_bundling: bool = False) -> int:
    """HARQ-ACK payload for the PDSCH occasions acknowledged in one PUCCH.

    A codebook reports one bit per transport block of every occasion
    (TS 38.213 clauses 9.1.2 and 9.1.3).  With
    ``harq-ACK-SpatialBundlingPUCCH`` the two bits of a two-codeword PDSCH are
    combined into one.  One serving cell without code-block-group feedback is
    assumed.

    Args:
        pdsch_occasions: PDSCH occasions whose feedback maps to this PUCCH.
        codewords: Transport blocks per PDSCH, 1 or 2.
        spatial_bundling: Whether spatial bundling is configured.

    Returns:
        Number of HARQ-ACK bits.

    Raises:
        ValueError: If an argument is out of range.
    """
    if pdsch_occasions < 1 or codewords not in (1, 2):
        raise ValueError("Need at least one occasion and 1 or 2 codewords.")
    return pdsch_occasions * (1 if spatial_bundling else codewords)


def uci_payloads(harq_bits: int, csi_bits: int, simultaneous: bool) -> tuple[int, ...]:
    """PUCCH transmissions needed to deliver HARQ-ACK and a CSI report.

    With ``simultaneousHARQ-ACK-CSI`` (TS 38.213 clause 9.2.5.2) both are
    multiplexed in one PUCCH.  Without it a UE cannot send both in
    overlapping resources, so delivering both takes two transmissions.

    Args:
        harq_bits: HARQ-ACK payload in bits.
        csi_bits: CSI report payload in bits.
        simultaneous: Whether simultaneous HARQ-ACK and CSI is configured.

    Returns:
        Payload sizes in bits, one per PUCCH transmission.
    """
    return (harq_bits + csi_bits,) if simultaneous else (harq_bits, csi_bits)


def delivery_symbols(payloads: tuple[int, ...], short_formats: bool, long_symbols: int = 14) -> int:
    """OFDM symbols a UE transmits to deliver the given PUCCH payloads.

    Args:
        payloads: Payload size in bits of each PUCCH transmission.
        short_formats: Use PF0 (1 symbol) and PF2 (2 symbols) instead of long formats.
        long_symbols: Length of long-format resources in OFDM symbols.

    Returns:
        Total OFDM symbols over all transmissions.
    """
    if not short_formats:
        return long_symbols * len(payloads)
    return sum(PF0_SYMBOLS if bits <= 2 else PF2_SYMBOLS for bits in payloads)


def repetitions_needed(snr_shortfall_db: float, bundling_gain_db: float = 0.0) -> int:
    """Smallest PUCCH repetition factor that closes a link shortfall.

    Assumptions of this module: ``N`` repetitions add ``10 * log10(N)`` dB of
    received energy, and DM-RS bundling over the repetitions (TS 38.331
    ``DMRS-BundlingPUCCH-Config``) adds a channel-estimation gain that the
    caller supplies, because it depends on the link and is not a specified value.

    Args:
        snr_shortfall_db: SNR missing with a single transmission, in dB.
        bundling_gain_db: Gain attributed to DM-RS bundling, in dB.

    Returns:
        1, 2, 4 or 8 (the values of ``nrofSlots`` and
        ``pucch-RepetitionNrofSlots``, TS 38.213 clause 9.2.6).

    Raises:
        ValueError: If 8 repetitions do not close the shortfall.
    """
    remaining = snr_shortfall_db - bundling_gain_db
    for factor in REPETITION_FACTORS:
        if 10.0 * log10(factor) >= remaining - 1e-9:
            return factor
    raise ValueError(f"A shortfall of {remaining:.1f} dB needs more than 8 repetitions.")


@dataclass(frozen=True)
class PUCCHResource:
    """One PUCCH-Resource of TS 38.331: format, PRBs, symbols, optional hop.

    Attributes:
        fmt: PUCCH format, 0 to 4.
        prb: ``startingPRB``, the lowest PRB of the first hop.
        n_prbs: Number of PRBs (1 for PF0, PF1 and PF4).
        start: ``startingSymbolIndex`` within the slot.
        n_symbols: ``nrofSymbols``.
        second_hop_prb: Lowest PRB of the second hop, or ``None`` without
            intra-slot hopping.
        ues: UEs code-multiplexed on the resource.
    """

    fmt: int
    prb: int
    n_prbs: int
    start: int
    n_symbols: int
    second_hop_prb: int | None = None
    ues: int = 1

    def __post_init__(self) -> None:
        """Check the format's symbol, start and PRB ranges.

        Raises:
            ValueError: If the resource is outside the ranges of TS 38.331.
        """
        if self.fmt not in (0, 1, 2, 3, 4):
            raise ValueError(f"Unsupported PUCCH format: {self.fmt}")
        long_format = self.fmt in (1, 3, 4)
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
        """Resource-grid cells the resource occupies.

        With hopping the first hop has ``floor(N/2)`` symbols
        (TS 38.213 clause 9.2.1) and the rest are in the second-hop PRBs.

        Returns:
            The set of ``(PRB, symbol)`` pairs.
        """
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
    """Two mirrored PUCCH regions at the edges of the uplink bandwidth part.

    Attributes:
        bwp_prbs: Width of the bandwidth part in PRBs.
        region_prbs: PRBs reserved for PUCCH at each edge.
    """

    bwp_prbs: int = 51
    region_prbs: int = 6

    def __post_init__(self) -> None:
        """Check that both regions exist and fit the bandwidth part."""
        if self.region_prbs < 1 or 2 * self.region_prbs > self.bwp_prbs:
            raise ValueError("Each region needs at least 1 PRB and both must fit the BWP.")

    def block(self, edge: str, offset: int, n_prbs: int) -> int:
        """Lowest PRB of a block placed a given distance in from a band edge.

        Args:
            edge: "lower" or "upper".
            offset: Distance of the block from that edge, in PRBs.
            n_prbs: Width of the block in PRBs.

        Returns:
            Index of the block's lowest PRB.
        """
        return offset if edge == "lower" else self.bwp_prbs - offset - n_prbs

    def mirror(self, prb: int) -> int:
        """PRB at the same distance from the opposite band edge.

        Args:
            prb: PRB index.

        Returns:
            ``bwp_prbs - 1 - prb``.
        """
        return self.bwp_prbs - 1 - prb


@dataclass(frozen=True)
class Demand:
    """UCI to carry in one uplink slot.

    Attributes:
        small_ues: UEs with a small UCI payload (HARQ-ACK or SR).
        small_bits: That payload in bits, 1 or 2.
        large_ues: UEs with a large UCI payload (CSI, multi-bit HARQ-ACK).
        large_bits: That payload in bits, more than 2.
        small_ues_with_pusch: Small-UCI UEs that also hold an uplink grant
            which the scheduler could place over their PUCCH symbols.
        large_ues_with_pusch: The same for large-UCI UEs.
        edge_small_ues: Small-UCI UEs with limited coverage, which keep a long
            format whatever the plan chooses for the others.
        edge_large_ues: The same for large-UCI UEs.
    """

    small_ues: int = 24
    small_bits: int = 2
    large_ues: int = 2
    large_bits: int = 24
    small_ues_with_pusch: int = 6
    large_ues_with_pusch: int = 1
    edge_small_ues: int = 0
    edge_large_ues: int = 0

    def __post_init__(self) -> None:
        """Check payload sizes and that the UE subsets fit their totals."""
        if self.small_bits not in (1, 2) or self.large_bits < 3:
            raise ValueError("Small UCI is 1-2 bits; large UCI is more than 2 bits.")
        counts = (self.small_ues_with_pusch, self.large_ues_with_pusch,
                  self.edge_small_ues, self.edge_large_ues)
        if (
            min(counts) < 0
            or self.small_ues_with_pusch + self.edge_small_ues > self.small_ues
            or self.large_ues_with_pusch + self.edge_large_ues > self.large_ues
        ):
            raise ValueError("UE counts must be non-negative and consistent.")


@dataclass(frozen=True)
class Plan:
    """PUCCH configuration policy.  The defaults are the coverage-first baseline.

    Attributes:
        name: Label used in reports.
        short_formats: UEs with adequate coverage use PF0 (1 symbol) and PF2
            (2 symbols).  Coverage-limited UEs keep long formats.
        long_symbols: ``nrofSymbols`` of every long-format resource, 4 to 14.
        large_long_format: Long format for large UCI: 3, or 4 for block-spread
            multiplexing of several UEs in one PRB.
        pf4_occ_length: PF4 cover-code length, 2 or 4.
        pi2_bpsk: Use pi/2-BPSK instead of QPSK on PF3/PF4.  It halves the
            coded bits per PRB; its benefit, a lower peak-to-average power
            ratio, is not modelled.
        hopping: Intra-slot frequency hopping to the mirrored PRBs.
        additional_dmrs: Additional DM-RS on PF3/PF4.
        packing: "time" fills a PRB across the slot before using another PRB;
            "end" fills the last symbols across the region before earlier ones.
        cdm_limit: Operator cap on code-multiplexed UEs per PRB; ``None`` uses
            the orthogonality limit of ``cdm_capacity``.
        uci_on_pusch: The scheduler places PUSCH over the PUCCH symbols of UEs
            that hold a grant, so their UCI goes on PUSCH.
        max_code_rate: ``maxCodeRate`` for PF2, PF3 and PF4.
    """

    name: str = "Coverage-first baseline"
    short_formats: bool = False
    long_symbols: int = 14
    large_long_format: int = 3
    pf4_occ_length: int = 2
    pi2_bpsk: bool = False
    hopping: bool = True
    additional_dmrs: bool = True
    packing: str = "time"
    cdm_limit: int | None = 6
    uci_on_pusch: bool = False
    max_code_rate: float = 0.25

    def __post_init__(self) -> None:
        """Reject values outside the configurable ranges."""
        if (
            not 4 <= self.long_symbols <= 14
            or self.large_long_format not in (3, 4)
            or self.pf4_occ_length not in (2, 4)
            or self.packing not in ("time", "end")
            or self.max_code_rate not in MAX_CODE_RATES
            or (self.cdm_limit is not None and self.cdm_limit < 1)
        ):
            raise ValueError(f"Invalid plan: {self}")


def _placements(
    regions: EdgeRegions, n_prbs: int, n_symbols: int, hopping: bool, packing: str
) -> Iterator[tuple[int, int, int | None]]:
    """Candidate positions for a resource, in order of preference.

    Args:
        regions: The two edge regions.
        n_prbs: Width of the resource in PRBs.
        n_symbols: Length of the resource in OFDM symbols.
        hopping: Whether the resource hops to the mirrored block.
        packing: "time" or "end", see ``Plan``.

    Yields:
        ``(start symbol, PRB, second-hop PRB or None)``.
    """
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


def _requests(plan: Plan, demand: Demand) -> list[tuple[int, int, int, bool, int]]:
    """Resources the plan needs for the demand, largest first.

    Returns:
        ``(format, PRBs, symbols, hopping, UEs)`` per resource.
    """
    on_pusch = plan.uci_on_pusch
    centre_small = demand.small_ues - demand.edge_small_ues - on_pusch * demand.small_ues_with_pusch
    centre_large = demand.large_ues - demand.edge_large_ues - on_pusch * demand.large_ues_with_pusch
    long_hop = plan.hopping
    modulation = 1 if plan.pi2_bpsk else 2

    def large(ues: int, short: bool) -> list[tuple[int, int, int, bool, int]]:
        if not ues:
            return []
        if short:
            hop = plan.hopping and PF2_SYMBOLS >= 2
            prbs = min_prbs(2, PF2_SYMBOLS, demand.large_bits, plan.max_code_rate)
            return [(2, prbs, PF2_SYMBOLS, hop, 1)] * ues
        fmt = plan.large_long_format
        prbs = min_prbs(
            fmt, plan.long_symbols, demand.large_bits, plan.max_code_rate, long_hop,
            plan.additional_dmrs, modulation, plan.pf4_occ_length,
        )
        return grouped(fmt, prbs, plan.long_symbols, long_hop, ues,
                       cdm_capacity(fmt, plan.long_symbols, long_hop, 0, plan.pf4_occ_length))

    def small(ues: int, short: bool) -> list[tuple[int, int, int, bool, int]]:
        fmt, symbols = (0, PF0_SYMBOLS) if short else (1, plan.long_symbols)
        hop = plan.hopping and symbols >= 2
        capacity = cdm_capacity(fmt, symbols, hop, demand.small_bits)
        if plan.cdm_limit is not None:
            capacity = min(capacity, plan.cdm_limit)
        return grouped(fmt, 1, symbols, hop, ues, capacity)

    def grouped(fmt, prbs, symbols, hop, ues, capacity):
        resources = []
        while ues > 0:
            resources.append((fmt, prbs, symbols, hop, min(capacity, ues)))
            ues -= capacity
        return resources

    return (
        large(demand.edge_large_ues, False) + large(centre_large, plan.short_formats)
        + small(demand.edge_small_ues, False) + small(centre_small, plan.short_formats)
    )


def build_layout(
    plan: Plan, demand: Demand = Demand(), regions: EdgeRegions = EdgeRegions()
) -> list[PUCCHResource]:
    """Place every PUCCH of the slot in the edge regions, first fit.

    Large-UCI resources are placed before small ones, coverage-limited UEs
    before the others.  Each resource takes the first candidate of
    ``_placements`` that does not overlap an earlier resource.

    Args:
        plan: Configuration policy.
        demand: UCI to carry in the slot.
        regions: The two edge regions.

    Returns:
        The placed resources, in placement order.

    Raises:
        ValueError: If a payload does not fit its format or the regions are full.
    """
    occupied: set[tuple[int, int]] = set()
    layout = []
    for fmt, n_prbs, n_symbols, hopping, ues in _requests(plan, demand):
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
    """What a plan occupies in the edge regions during one slot.

    Attributes:
        plan: Name of the plan.
        resources: Number of PUCCH resources placed.
        ues_on_pucch: UEs that transmit a PUCCH.
        lower_symbols: OFDM symbols with PUCCH in the lower region.
        upper_symbols: OFDM symbols with PUCCH in the upper region.
        occupied_symbols: OFDM symbols with PUCCH in either region.
        free_symbols: ``14 - occupied_symbols``.
        longest_free_run: Longest run of consecutive free symbols.
        prbs_used: Distinct PRBs that carry PUCCH.
        prb_symbols: Resource-grid cells (PRB x symbol) that carry PUCCH.
        ue_symbols: Sum over UEs of the OFDM symbols each transmits.
    """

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
    """Count the OFDM symbols and PRBs that a plan occupies in the regions.

    Args:
        plan: Configuration policy.
        demand: UCI to carry in the slot.
        regions: The two edge regions.

    Returns:
        An ``Occupancy``.

    Raises:
        ValueError: As for ``build_layout``.
    """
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

    Args:
        occupied_symbols: Symbols the configuration occupies in a slot it uses.
        slots_per_second: Slots per second of the numerology (2000 at 30 kHz).
        period_slots: Periodicity of the configuration in slots.
        repetitions: PUCCH repetition factor (slots per transmission).
        active_fraction: Share of occasions that are used, for example the
            share of time a cell is in the cell DRX active duration.

    Returns:
        Occupied OFDM symbols per second.

    Raises:
        ValueError: If an argument is out of range.
    """
    if period_slots < 1 or repetitions < 1 or not 0.0 <= active_fraction <= 1.0:
        raise ValueError("Invalid periodicity, repetition factor or active fraction.")
    return occupied_symbols * repetitions * slots_per_second / period_slots * active_fraction


@dataclass(frozen=True)
class Mechanism:
    """An NR-specified way to reduce PUCCH symbols in the edge regions.

    Attributes:
        key: Identifier used with ``apply``.
        title: Short name for reports.
        reference: NR specification clauses and RRC fields that define it.
        effect: What it changes in the edge regions.
        scope: How this module quantifies it.  "slot": a ``Plan`` switch
            applied through ``changes``.  "sizing": always applied by
            ``min_prbs``.  "occasions": ``region_symbols_per_second``.
            "payload": ``harq_ack_bits``, ``uci_payloads`` and
            ``delivery_symbols``.  "coverage": ``repetitions_needed``.
        changes: ``Plan`` fields set by a "slot" mechanism.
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
        {"short_formats": True},
    ),
    Mechanism(
        "long_compression", "Shorter long formats PF1/PF3/PF4",
        "TS 38.331 PUCCH-format1/3/4 nrofSymbols (4..14); TS 38.211 6.3.2.4, 6.3.2.6",
        "nrofSymbols 4 instead of 14 for UEs that still need a long format.", "slot",
        {"long_symbols": 4},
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
        "no_additional_dmrs", "No additional DM-RS on PF3/PF4",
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
        "harq_codebook", "HARQ-ACK codebooks and spatial bundling",
        "TS 38.213 9.1.2, 9.1.3; TS 38.331 harq-ACK-SpatialBundlingPUCCH",
        "Several PDSCH acknowledgements share one PUCCH; bundling halves a "
        "two-codeword payload and can bring it within a short 1-2 bit format.",
        "payload",
    ),
    Mechanism(
        "simultaneous_harq_csi", "HARQ-ACK and CSI in one PUCCH",
        "TS 38.213 9.2.5.2; TS 38.331 simultaneousHARQ-ACK-CSI",
        "HARQ-ACK and a CSI report are delivered in one transmission instead of two.",
        "payload",
    ),
    Mechanism(
        "dmrs_bundling", "DM-RS bundling over repetitions (Rel-17)",
        "TS 38.331 DMRS-BundlingPUCCH-Config; TS 38.213 9.2.6",
        "Joint channel estimation can lower the repetitions needed for coverage.",
        "coverage",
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
    "Hybrid: short centre, compressed edge": (
        "short_formats", "long_compression", "end_alignment", "cdm_stacking", "hopping_off",
    ),
}

# A cell in which a quarter of the small-UCI UEs and one large-UCI UE have
# limited coverage and keep long formats.
MIXED_COVERAGE_DEMAND = Demand(edge_small_ues=6, edge_large_ues=1)


def apply(plan: Plan, *keys: str, name: str | None = None) -> Plan:
    """Return a copy of ``plan`` with the named slot-layout mechanisms switched on.

    Args:
        plan: Plan to start from.
        keys: ``Mechanism.key`` values whose scope is "slot".
        name: Name of the new plan; the keys joined by " + " when omitted.

    Returns:
        The modified plan.

    Raises:
        ValueError: If a key is unknown or is not a slot-layout mechanism.
    """
    by_key = {mechanism.key: mechanism for mechanism in MECHANISMS}
    changes: dict = {}
    for key in keys:
        if key not in by_key or by_key[key].scope != "slot":
            raise ValueError(f"{key!r} is not a slot-layout mechanism.")
        changes.update(by_key[key].changes)
    return replace(plan, name=name or " + ".join(keys), **changes)


def render_grid(layout: list[PUCCHResource], regions: EdgeRegions = EdgeRegions()) -> str:
    """Draw both regions as text: one row per PRB, one column per symbol.

    Args:
        layout: Resources from ``build_layout``.
        regions: The two edge regions.

    Returns:
        A multi-line string in which a digit is the PUCCH format occupying a
        cell and a dot is a free cell.  The upper region is drawn first.
    """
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


HEADER = (
    f"{'Plan':<41} {'Res':>4} {'UEs':>4} {'Lower':>6} {'Upper':>6} {'Occupied':>9} "
    f"{'Free':>5} {'Run':>4} {'PRBs':>5} {'PRB-sym':>8} {'UE-sym':>7}"
)


def _row(plan: Plan, demand: Demand, regions: EdgeRegions) -> str:
    """Format one report row for a plan, or the reason it is infeasible."""
    try:
        result = evaluate(plan, demand, regions)
    except ValueError as error:
        return f"{plan.name:<41} not feasible: {str(error).split(': ', 1)[-1]}"
    return (
        f"{result.plan:<41} {result.resources:>4} {result.ues_on_pucch:>4} "
        f"{result.lower_symbols:>6} {result.upper_symbols:>6} {result.occupied_symbols:>9} "
        f"{result.free_symbols:>5} {result.longest_free_run:>4} {result.prbs_used:>5} "
        f"{result.prb_symbols:>8} {result.ue_symbols:>7}"
    )


def main() -> None:
    """Print the occupancy report: mechanisms, profiles, options and maps."""
    baseline = Plan()
    demand = Demand()
    regions = EdgeRegions()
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
    print(HEADER)
    print(_row(baseline, demand, regions))
    for mechanism in MECHANISMS:
        if mechanism.scope == "slot":
            print(_row(apply(baseline, mechanism.key, name=mechanism.title), demand, regions))

    print("\n2. Combined profiles")
    print(HEADER)
    print(_row(baseline, demand, regions))
    for name, keys in PROFILES.items():
        print(_row(apply(baseline, *keys, name=name), demand, regions))

    mixed = MIXED_COVERAGE_DEMAND
    print(
        f"\n3. Mixed coverage: {mixed.edge_small_ues} small-UCI and {mixed.edge_large_ues} "
        "large-UCI UEs are coverage-limited and keep long formats"
    )
    print(HEADER)
    print(_row(baseline, mixed, regions))
    for name, keys in PROFILES.items():
        print(_row(apply(baseline, *keys, name=name), mixed, regions))

    medium = Demand(large_ues=4, large_bits=11, large_ues_with_pusch=0)
    print("\n4. Format options (they change PRBs, not symbols)")
    print("PF4 for 4 UEs with 11-bit UCI:")
    print(HEADER)
    print(_row(replace(baseline, name="PF3, one UE per PRB"), medium, regions))
    for occ in (2, 4):
        plan = replace(baseline, name=f"PF4, cover-code length {occ}",
                       large_long_format=4, pf4_occ_length=occ)
        print(_row(plan, medium, regions))
    print("pi/2-BPSK on the compressed long profile (24-bit UCI):")
    compressed = apply(baseline, *PROFILES["Compressed long formats"], name="QPSK")
    print(HEADER)
    print(_row(compressed, demand, regions))
    print(_row(replace(compressed, name="pi/2-BPSK", pi2_bpsk=True), demand, regions))

    print("\n5. Payload mechanisms: symbols one UE transmits")
    print(f"{'Case':<58} {'Bits':>9} {'14-sym long':>12} {'Short':>6}")
    for label, occasions, codewords, bundling in (
        ("HARQ-ACK, 1 PDSCH x 2 codewords", 1, 2, False),
        ("HARQ-ACK, 4 PDSCH x 2 codewords", 4, 2, False),
        ("HARQ-ACK, 4 PDSCH x 2 codewords, spatial bundling", 4, 2, True),
        ("HARQ-ACK, 2 PDSCH x 2 codewords", 2, 2, False),
        ("HARQ-ACK, 2 PDSCH x 2 codewords, spatial bundling", 2, 2, True),
    ):
        bits = (harq_ack_bits(occasions, codewords, bundling),)
        print(f"{label:<58} {bits[0]:>9} {delivery_symbols(bits, False):>12} "
              f"{delivery_symbols(bits, True):>6}")
    for label, simultaneous in (
        ("HARQ-ACK (2 bits) and CSI (24 bits), separate PUCCHs", False),
        ("HARQ-ACK (2 bits) and CSI (24 bits), one PUCCH", True),
    ):
        payloads = uci_payloads(2, 24, simultaneous)
        print(f"{label:<58} {'+'.join(map(str, payloads)):>9} "
              f"{delivery_symbols(payloads, False):>12} {delivery_symbols(payloads, True):>6}")

    print("\n6. Coverage: repetitions for a 4-symbol resource (bundling gain is an input)")
    print(f"{'SNR shortfall':>13} {'No bundling':>12} {'1 dB bundling gain':>19} {'2 dB bundling gain':>19}")
    for shortfall in (0.0, 3.0, 5.4, 8.0):
        print(f"{shortfall:>10.1f} dB {repetitions_needed(shortfall):>12} "
              f"{repetitions_needed(shortfall, 1.0):>19} {repetitions_needed(shortfall, 2.0):>19}")
    print("5.4 dB is the energy lost by shortening a resource from 14 to 4 symbols.")

    print("\n7. Periodic PUCCH occasions (30 kHz subcarrier spacing, 2000 slots/s)")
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

    print("\n8. Mechanism catalogue")
    for mechanism in MECHANISMS:
        print(f"- {mechanism.title} [{mechanism.scope}]")
        print(f"    {mechanism.effect}")
        print(f"    {mechanism.reference}")

    print("\n9. Region maps (digit = PUCCH format, . = free)")
    for name, plan in (
        (baseline.name, baseline),
        *((name, apply(baseline, *keys, name=name)) for name, keys in PROFILES.items()),
    ):
        print(f"\n{name}")
        print(render_grid(build_layout(plan, demand, regions), regions))


if __name__ == "__main__":
    main()
