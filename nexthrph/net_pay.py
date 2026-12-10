"""Keep net pay at zero or above. Statutory deductions are not reduced.

Yield order, which O16 may change: OTHER_DED, then CO_LOAN, then HDMF_LOAN,
then SSS_LOAN. Anything else on the deduction side yields before the company loan.
Employer contributions are ignored if they are passed in by mistake.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money
from nexthrph.readings import reading_ids

STATUTORY = frozenset({"WHT", "SSS_EE", "SSS_MPF_EE", "PHIC_EE", "HDMF_EE"})
EMPLOYER = frozenset({"SSS_ER", "SSS_EC", "SSS_MPF_ER", "PHIC_ER", "HDMF_ER"})
_YIELD = ("OTHER_DED", "CO_LOAN", "HDMF_LOAN", "SSS_LOAN")


@dataclass(frozen=True)
class CapResult:
	can_submit: bool
	net_pay: Decimal
	deductions: dict[str, Decimal]
	shortfall: dict[str, Decimal]
	needs_written_reason: bool
	readings: tuple[str, ...]
	message: str


def cap_negative_net_pay(
	earnings: object,
	deductions: dict[str, object],
) -> CapResult:
	gross = money(earnings)
	original = {key: centavo(money(value)) for key, value in deductions.items() if key not in EMPLOYER}
	kept = dict(original)
	yield_order = [key for key in original if key not in STATUTORY and key not in _YIELD]
	yield_order.extend(key for key in _YIELD if key in original)
	statutory_net = gross - sum((kept[key] for key in kept if key in STATUTORY), ZERO)
	if statutory_net < 0:
		return CapResult(
			can_submit=False,
			net_pay=centavo(statutory_net),
			deductions=original,
			shortfall={},
			needs_written_reason=False,
			readings=reading_ids("LOAN_YIELD_ORDER"),
			message=(
				"Statutory tax and contributions exceed earnings. They are not reduced. "
				"The slip cannot be submitted."
			),
		)

	shortfall: dict[str, Decimal] = {}
	for key in yield_order:
		overflow = sum(kept.values(), ZERO) - gross
		if overflow <= 0:
			break
		cut = min(kept[key], overflow)
		if cut <= 0:
			continue
		kept[key] = centavo(kept[key] - cut)
		shortfall[key] = centavo(cut)
	net = centavo(gross - sum(kept.values(), ZERO))
	if net < 0:
		return CapResult(
			can_submit=False,
			net_pay=net,
			deductions=kept,
			shortfall=shortfall,
			needs_written_reason=False,
			readings=reading_ids("LOAN_YIELD_ORDER"),
			message="Net pay is still negative after reducible deductions were removed.",
		)
	reason = net == 0
	message = "Net pay is not negative."
	if shortfall:
		detail = ", ".join(f"{key} shortfall {amount}" for key, amount in shortfall.items())
		message = f"Reducible deductions were cut so the slip can submit. Carry the shortfall: {detail}."
	if reason:
		message += " Net pay is zero. Record a written reason before submit."
	return CapResult(
		can_submit=True,
		net_pay=net,
		deductions=kept,
		shortfall=shortfall,
		needs_written_reason=reason,
		readings=reading_ids("LOAN_YIELD_ORDER"),
		message=message,
	)
