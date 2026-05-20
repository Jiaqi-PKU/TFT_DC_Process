from __future__ import annotations


def length_to_m(value: float, unit: str) -> float:
    if unit == "um":
        return value * 1e-6
    if unit == "m":
        return value
    raise ValueError(f"Unsupported length unit: {unit}")


def ci_to_f_per_m2(value: float, unit: str) -> float:
    if unit == "nF/cm^2":
        return value * 1e-5
    if unit == "F/m^2":
        return value
    raise ValueError(f"Unsupported Ci unit: {unit}")


def format_float(value: float | None, precision: int = 4) -> str:
    if value is None:
        return ""
    return f"{value:.{precision}g}"
