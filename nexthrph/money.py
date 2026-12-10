"""Centavo amounts. Quantizing to 0.01 is currency presentation, not a statutory rounding rule."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: object) -> Decimal:
	if isinstance(value, bool) or value is None:
		raise ValueError("A peso amount is required.")
	if isinstance(value, Decimal):
		amount = value
	else:
		amount = Decimal(str(value))
	if amount.is_nan() or amount.is_infinite():
		raise ValueError("A peso amount must be finite.")
	return amount


def centavo(value: Decimal) -> Decimal:
	return value.quantize(CENT, rounding=ROUND_HALF_UP)


def require_non_negative(value: Decimal, label: str) -> Decimal:
	if value < 0:
		raise ValueError(f"{label} cannot be negative.")
	return value
