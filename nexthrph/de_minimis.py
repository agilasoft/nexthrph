"""De minimis ceilings and the exclusion basket. Blank is not a zero ceiling.

Within-ceiling de minimis stays outside the basket. The excess is an other
benefit and consumes the basket. Past the basket, the remainder is taxable.
No ceiling or basket amount is stored in this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nexthrph.money import centavo, money, require_non_negative


@dataclass(frozen=True)
class DeMinimisSplit:
	within_ceiling: Decimal
	excess: Decimal
	excess_inside_basket: Decimal
	taxable: Decimal


def split_de_minimis(*, amount: object, ceiling: object) -> tuple[Decimal, Decimal]:
	"""Return ``(within_ceiling, excess)``. A blank ceiling raises."""
	if ceiling is None or ceiling == "":
		raise ValueError(
			"Official table missing: the de minimis ceiling is blank. "
			"Blank is not a zero ceiling. Transcribe it from the revenue regulation in force."
		)
	paid = require_non_negative(money(amount), "de minimis amount")
	limit = require_non_negative(money(ceiling), "de minimis ceiling")
	within = min(paid, limit)
	return within, paid - within


def classify_de_minimis(
	*,
	amount: object,
	ceiling: object,
	basket: object,
	basket_used: object = 0,
) -> DeMinimisSplit:
	"""Apply the ceiling, then let only the excess consume the exclusion basket."""
	if basket is None or basket == "":
		raise ValueError(
			"Official table missing: the exclusion basket is blank. "
			"Copy the amount in force before splitting de minimis excess. Blank is not zero."
		)
	within, excess = split_de_minimis(amount=amount, ceiling=ceiling)
	room = require_non_negative(money(basket), "exclusion basket") - require_non_negative(
		money(basket_used), "basket used"
	)
	if room < 0:
		room = Decimal(0)
	inside = min(excess, room)
	taxable = excess - inside
	return DeMinimisSplit(
		within_ceiling=centavo(within),
		excess=centavo(excess),
		excess_inside_basket=centavo(inside),
		taxable=centavo(taxable),
	)


def overtime_meal_ceiling(*, percent_of_regional_minimum: object, daily_minimum_basic: object) -> Decimal:
	"""Peso ceiling for one day: the transcribed percent times the branch daily minimum."""
	if percent_of_regional_minimum is None or percent_of_regional_minimum == "":
		raise ValueError(
			"Official table missing: the de minimis overtime-meal percent is blank."
		)
	if daily_minimum_basic is None or daily_minimum_basic == "":
		raise ValueError(
			"Official table missing: Branch daily minimum basic is blank, so the "
			"overtime-meal peso ceiling cannot be computed."
		)
	percent = require_non_negative(
		money(percent_of_regional_minimum), "de minimis overtime meal percent"
	)
	daily = require_non_negative(money(daily_minimum_basic), "daily minimum basic")
	return centavo(percent / Decimal(100) * daily)


def monetized_leave_split(
	*,
	days: object,
	daily_rate: object,
	exempt_days: object,
) -> dict[str, Decimal]:
	"""Split monetized leave days at the transcribed day-count ceiling."""
	if exempt_days is None or exempt_days == "":
		raise ValueError(
			"Official table missing: the de minimis monetized-leave day count is blank."
		)
	if daily_rate is None or daily_rate == "":
		raise ValueError("Monetized leave needs the daily rate used for commutation.")
	within_days, excess_days = split_de_minimis(amount=days, ceiling=exempt_days)
	rate = require_non_negative(money(daily_rate), "daily rate")
	return {
		"exempt_days": within_days,
		"excess_days": excess_days,
		"exempt_amount": centavo(within_days * rate),
		"excess_amount": centavo(excess_days * rate),
	}
