"""Energy-efficiency metrics shared by the models.

Author: Rajib Dash

Bits per joule and kWh per terabyte are two of the metric types listed in
Table 4 of Shaibu et al., "Toward green 6G RAN" (ICT Express, 2026).
"""

JOULES_PER_KWH = 3.6e6
BYTES_PER_TERABYTE = 1e12


def joules_to_kwh(joules: float) -> float:
    return joules / JOULES_PER_KWH


def bits_per_joule(bits: float, joules: float) -> float:
    if joules <= 0:
        raise ValueError("Energy must be positive.")
    return bits / joules


def kwh_per_terabyte(joules: float, data_bytes: float) -> float:
    if data_bytes <= 0:
        raise ValueError("Data volume must be positive.")
    return joules_to_kwh(joules) / (data_bytes / BYTES_PER_TERABYTE)


def saving(reference: float, value: float) -> float:
    """Fraction by which ``value`` is below ``reference``."""
    if reference <= 0:
        raise ValueError("Reference must be positive.")
    return 1.0 - value / reference
