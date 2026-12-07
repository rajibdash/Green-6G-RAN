#!/usr/bin/env python3

"""Energy-efficiency metrics shared by the models.

Author: Rajib Dash

The metric types follow Table 4 of Shaibu et al., "Toward green 6G RAN"
(ICT Express 12, 2026): bits per joule, energy per bit, kWh per terabyte, area
energy efficiency, and a time-weighted energy saving.
"""

from __future__ import annotations

from typing import Sequence

JOULES_PER_KWH = 3.6e6
BYTES_PER_TERABYTE = 1e12


def joules_to_kwh(joules: float) -> float:
    """Convert energy from joules to kilowatt-hours.

    Args:
        joules: Energy in joules.

    Returns:
        The same energy in kWh (1 kWh = 3.6e6 J).
    """
    return joules / JOULES_PER_KWH


def bits_per_joule(bits: float, joules: float) -> float:
    """Energy efficiency: delivered bits per joule consumed.

    Args:
        bits: Successfully delivered data in bits.
        joules: Energy consumed over the same interval, in joules.

    Returns:
        Bits per joule.

    Raises:
        ValueError: If ``joules`` is not positive.
    """
    if joules <= 0:
        raise ValueError("Energy must be positive.")
    return bits / joules


def joules_per_bit(joules: float, bits: float) -> float:
    """Energy per delivered bit, the device-side metric of Table 4.

    Args:
        joules: Energy consumed, in joules.
        bits: Successfully delivered data in bits.

    Returns:
        Joules per bit.

    Raises:
        ValueError: If ``bits`` is not positive.
    """
    if bits <= 0:
        raise ValueError("Delivered bits must be positive.")
    return joules / bits


def kwh_per_terabyte(joules: float, data_bytes: float) -> float:
    """Operator metric: energy per delivered data volume.

    Args:
        joules: Energy consumed, in joules.
        data_bytes: Delivered data volume in bytes (1 TB = 1e12 bytes).

    Returns:
        Kilowatt-hours per terabyte.

    Raises:
        ValueError: If ``data_bytes`` is not positive.
    """
    if data_bytes <= 0:
        raise ValueError("Data volume must be positive.")
    return joules_to_kwh(joules) / (data_bytes / BYTES_PER_TERABYTE)


def area_energy_efficiency(bits: float, joules: float, area_km2: float) -> float:
    """Area energy efficiency: bits per joule per square kilometre.

    Args:
        bits: Data delivered in the area, in bits.
        joules: Energy consumed by the network in the area, in joules.
        area_km2: Served area in square kilometres.

    Returns:
        Bits per joule per km^2.

    Raises:
        ValueError: If the energy or the area is not positive.
    """
    if area_km2 <= 0:
        raise ValueError("Area must be positive.")
    return bits_per_joule(bits, joules) / area_km2


def saving(reference: float, value: float) -> float:
    """Fraction by which ``value`` is below ``reference``.

    Args:
        reference: Baseline quantity (energy or power), positive.
        value: Quantity being compared, in the same unit.

    Returns:
        ``1 - value / reference``; 0.25 means 25% lower, negative means higher.

    Raises:
        ValueError: If ``reference`` is not positive.
    """
    if reference <= 0:
        raise ValueError("Reference must be positive.")
    return 1.0 - value / reference


def time_weighted_saving(
    reference_powers: Sequence[float],
    powers: Sequence[float],
    durations: Sequence[float] | None = None,
) -> float:
    """Energy saving over a period made of intervals with different power.

    This is the saving in energy, not the mean of per-interval savings, so
    intervals with high power or long duration weigh more.

    Args:
        reference_powers: Baseline average power in each interval.
        powers: Average power in each interval for the case being evaluated.
        durations: Length of each interval in any common unit; equal lengths
            when omitted.

    Returns:
        ``1 - sum(duration * power) / sum(duration * reference_power)``.

    Raises:
        ValueError: If the sequences are empty or differ in length.
    """
    durations = durations if durations is not None else [1.0] * len(powers)
    if not powers or not len(reference_powers) == len(powers) == len(durations):
        raise ValueError("Sequences must be non-empty and of equal length.")
    reference = sum(d * p for d, p in zip(durations, reference_powers))
    return saving(reference, sum(d * p for d, p in zip(durations, powers)))
