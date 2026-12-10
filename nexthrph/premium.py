"""DOLE premium matrix. Components pay the statutory extra, or the full overtime multiple when that hour is not in basic.

Night differential is 10 percent of the rate for the hour actually worked between 22:00 and 06:00.
A shift that only touches 22:00 does not earn it. Undertime on another day is not subtracted here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from nexthrph.money import ZERO, centavo, money, require_non_negative
from nexthrph.rates import daily_and_hourly
from nexthrph.readings import reading_ids

_DAY_MULTIPLE = {
	"ordinary": Decimal("1.00"),
	"rest_day": Decimal("1.30"),
	"special_non_working": Decimal("1.30"),
	"special_non_working_rest_day": Decimal("1.50"),
	"double_special_non_working": Decimal("1.50"),
	"double_special_non_working_rest_day": Decimal("1.95"),
	"regular_holiday": Decimal("2.00"),
	"regular_holiday_rest_day": Decimal("2.60"),
	"double_regular_holiday": Decimal("3.00"),
	"double_regular_holiday_rest_day": Decimal("3.90"),
}

_FIRST_EIGHT = {
	"ordinary": None,
	"rest_day": "PREM_RD",
	"special_non_working": "PREM_SND",
	"special_non_working_rest_day": "PREM_SND_RD",
	"double_special_non_working": "HOL_DBL",
	"double_special_non_working_rest_day": "HOL_DBL",
	"regular_holiday": "PREM_RH",
	"regular_holiday_rest_day": "PREM_RH",
	"double_regular_holiday": "HOL_DBL",
	"double_regular_holiday_rest_day": "HOL_DBL",
}

_HOLIDAY_KINDS = frozenset(
	kind for kind in _DAY_MULTIPLE if kind not in ("ordinary", "rest_day")
)
_REST_KINDS = frozenset(
	kind for kind in _DAY_MULTIPLE if "rest_day" in kind or kind == "rest_day"
)
_REGULAR_KINDS = frozenset(
	{
		"regular_holiday",
		"regular_holiday_rest_day",
		"double_regular_holiday",
		"double_regular_holiday_rest_day",
	}
)
_SKIP_WHEN_UNWORKED = frozenset(
	{
		"rest_day",
		"special_non_working",
		"special_non_working_rest_day",
		"double_special_non_working",
		"double_special_non_working_rest_day",
	}
)
_EXEMPT = frozenset({"Managerial", "Managerial staff", "Field personnel", "Other exempt"})


@dataclass(frozen=True)
class DayFact:
	kind: str
	worked: bool = False
	paid_leave: bool = False


@dataclass(frozen=True)
class NightSplit:
	worked_hours: Decimal
	night_ordinary_hours: Decimal
	night_overtime_hours: Decimal


@dataclass(frozen=True)
class PremiumResult:
	components: dict[str, Decimal]
	daily_rate: Decimal
	hourly_rate: Decimal
	day_multiple: Decimal
	overtime_multiple: Decimal
	policy_unworked_special: Decimal
	readings: tuple[str, ...]
	note: str

	def amount(self, abbreviation: str) -> Decimal:
		return self.components.get(abbreviation, ZERO)


def regular_holiday_unworked_eligible(days: list[DayFact]) -> bool:
	"""Preceding-workday rule, including successive regular holidays.

	``days`` ends on the regular holiday being tested, including one that falls
	on a rest day. The employee is entitled when the workday immediately before
	the holiday was worked or on paid leave. Unworked rest days and unworked
	special days are skipped. An unworked regular holiday in that walk, whether
	or not it is also a rest day, is a successive holiday: working it entitles
	the employee to the next one, and not working it keeps the walk going back
	to the day before the chain.
	"""
	if not days:
		raise ValueError("days must include the holiday")
	last = _canonical_kind(days[-1].kind)
	if last not in _REGULAR_KINDS:
		raise ValueError("the last day must be a regular holiday")
	prior = [
		DayFact(_canonical_kind(day.kind), worked=day.worked, paid_leave=day.paid_leave)
		for day in days[:-1]
	]
	return _preceding_entitles(prior)


def night_hours_from_intervals(
	worked: list[tuple[datetime, datetime]],
	meals: list[tuple[datetime, datetime]] | None = None,
	*,
	ordinary_hours: Decimal | int | str = 8,
) -> NightSplit:
	"""Count hours inside 22:00–06:00 after removing unpaid meals.

	The first ``ordinary_hours`` of net work are the ordinary day. Later net
	work is overtime. Times are local and naive. A shift that ends at 22:00
	has no night minute.
	"""
	ordinary_seconds = int(money(ordinary_hours) * Decimal(3600))
	if ordinary_seconds <= 0:
		raise ValueError("ordinary_hours must be positive")
	segments = _subtract(_merge(_clean(worked)), _clean(meals or []))
	ordinary_left = ordinary_seconds
	worked_seconds = 0
	night_ordinary = 0
	night_overtime = 0
	for start, end in segments:
		cursor = start
		while cursor < end:
			nxt = _next_boundary(cursor, end)
			seconds = int((nxt - cursor).total_seconds())
			is_night = _is_night(cursor)
			if ordinary_left > 0:
				take = min(seconds, ordinary_left)
				if is_night:
					night_ordinary += take
				ordinary_left -= take
				rest = seconds - take
				if rest and is_night:
					night_overtime += rest
			elif is_night:
				night_overtime += seconds
			worked_seconds += seconds
			cursor = nxt
	return NightSplit(
		worked_hours=_hours(worked_seconds),
		night_ordinary_hours=_hours(night_ordinary),
		night_overtime_hours=_hours(night_overtime),
	)


def price_dole_premium_matrix(
	*,
	pay_basis: str,
	day_kind: str,
	monthly_basic: object = None,
	daily_rate: object = None,
	eemr_factor: int = 365,
	hours_worked: object = 0,
	night_ordinary_hours: object = 0,
	night_overtime_hours: object = 0,
	worked_intervals: list[tuple[datetime, datetime]] | None = None,
	meal_intervals: list[tuple[datetime, datetime]] | None = None,
	ordinary_hours: object = 8,
	labor_standards_class: str = "Covered",
	holiday_pay_covered: bool = True,
	nd_covered: bool = True,
	is_mwe: bool = False,
	overtime_hours_in_basic: bool = False,
	attendance: list[DayFact] | None = None,
	preceding_workday_paid: bool | None = None,
	is_second_successive_regular: bool = False,
	worked_first_of_successive: bool = False,
	pay_unworked_special: bool = False,
) -> PremiumResult:
	"""Price one day onto the extra-only premium components.

	Worked regular holiday, monthly-paid: ``PREM_RH`` is one daily rate for the
	first eight hours (day total 200 percent), not another 200 percent on top
	of basic. Daily-paid uses the same extra and leaves basic for that worked
	day to the structure. ``HOL_UNW`` is the daily-paid unworked regular holiday.
	"""
	if labor_standards_class in _EXEMPT:
		return _empty(
			ZERO,
			ZERO,
			note=f"{labor_standards_class} is outside these premiums under the Article 82 tests.",
		)
	if labor_standards_class != "Covered":
		raise ValueError("labor_standards_class must be filled in before premiums are priced.")

	kind = _canonical_kind(day_kind)
	ordinary = money(ordinary_hours)
	if ordinary <= 0:
		raise ValueError("ordinary_hours must be positive")
	readings: list[str] = []
	if ordinary != Decimal(8):
		readings.append("COMPRESSED_WORKWEEK")

	if not holiday_pay_covered and kind in _HOLIDAY_KINDS:
		kind = "rest_day" if kind in _REST_KINDS else "ordinary"
		readings.append("HOLIDAY_EXCLUSION_KEEPS_REST_DAY")

	if worked_intervals is not None:
		split = night_hours_from_intervals(
			worked_intervals,
			meal_intervals,
			ordinary_hours=ordinary,
		)
		worked = split.worked_hours
		night_ordinary = split.night_ordinary_hours
		night_overtime = split.night_overtime_hours
	else:
		worked = require_non_negative(money(hours_worked), "hours_worked")
		night_ordinary = require_non_negative(money(night_ordinary_hours), "night_ordinary_hours")
		night_overtime = require_non_negative(money(night_overtime_hours), "night_overtime_hours")

	daily, hourly = _rates(pay_basis, monthly_basic, daily_rate, eemr_factor)
	_check_night(worked, ordinary, night_ordinary, night_overtime)

	if worked == 0:
		return _unworked(
			pay_basis=pay_basis,
			kind=kind,
			daily=daily,
			hourly=hourly,
			is_mwe=is_mwe,
			attendance=attendance,
			preceding_workday_paid=preceding_workday_paid,
			is_second_successive_regular=is_second_successive_regular,
			worked_first_of_successive=worked_first_of_successive,
			pay_unworked_special=pay_unworked_special,
			readings=readings,
		)

	day_multiple = _DAY_MULTIPLE[kind]
	ot_multiple = _overtime_multiple(kind, day_multiple)
	first_hours = min(worked, ordinary)
	ot_hours = worked - first_hours
	components: dict[str, Decimal] = {}

	extra_rate = day_multiple - Decimal(1)
	if extra_rate > 0 and first_hours > 0:
		premium = daily * extra_rate * (first_hours / ordinary)
		_put(components, _FIRST_EIGHT[kind], premium, is_mwe)
		if kind == "regular_holiday_rest_day":
			readings.append("RH_REST_ON_PREM_RH")
		if kind.startswith("double_"):
			readings.append("DOUBLE_HOLIDAY_ON_HOL_DBL")

	if ot_hours > 0:
		pay_rate = (ot_multiple - day_multiple) if overtime_hours_in_basic else ot_multiple
		_put(components, _ot_component(kind), hourly * pay_rate * ot_hours, is_mwe)
		readings.append("OT_HOURS_IN_BASIC")

	note = ""
	if nd_covered and (night_ordinary > 0 or night_overtime > 0):
		nd = hourly * Decimal("0.10") * (
			day_multiple * night_ordinary + ot_multiple * night_overtime
		)
		_put(components, "ND", nd, is_mwe)
	elif not nd_covered and (night_ordinary > 0 or night_overtime > 0):
		note = "Night differential is off for this establishment."

	return PremiumResult(
		components=_finish(components),
		daily_rate=centavo(daily),
		hourly_rate=centavo(hourly),
		day_multiple=day_multiple,
		overtime_multiple=ot_multiple,
		policy_unworked_special=ZERO,
		readings=reading_ids(*dict.fromkeys(readings)),
		note=note,
	)


def _unworked(
	*,
	pay_basis: str,
	kind: str,
	daily: Decimal,
	hourly: Decimal,
	is_mwe: bool,
	attendance: list[DayFact] | None,
	preceding_workday_paid: bool | None,
	is_second_successive_regular: bool,
	worked_first_of_successive: bool,
	pay_unworked_special: bool,
	readings: list[str],
) -> PremiumResult:
	day_multiple = _DAY_MULTIPLE[kind]
	components: dict[str, Decimal] = {}
	policy = ZERO
	note = ""
	if kind in _REGULAR_KINDS:
		eligible = _eligible(
			attendance,
			preceding_workday_paid,
			is_second_successive_regular,
			worked_first_of_successive,
			required=pay_basis == "Daily-paid" or kind.startswith("double_regular"),
		)
		if pay_basis == "Daily-paid":
			if eligible:
				_put(components, "HOL_UNW", daily, is_mwe)
				if kind.startswith("double_regular"):
					_put(components, "HOL_DBL", daily, is_mwe)
					readings.append("DOUBLE_HOLIDAY_ON_HOL_DBL")
			note = "Daily-paid basic must not also include this unworked holiday."
		else:
			readings.append("MONTHLY_BASIC_KEEPS_UNWORKED_HOLIDAY")
			if kind.startswith("double_regular") and eligible:
				_put(components, "HOL_DBL", daily, is_mwe)
				readings.append("DOUBLE_HOLIDAY_ON_HOL_DBL")
			note = "Monthly-paid basic already contains one daily rate for this day."
	elif pay_unworked_special and kind in _SKIP_WHEN_UNWORKED and "special" in kind:
		if pay_basis == "Daily-paid":
			policy = centavo(daily)
			readings.append("UNWORKED_SPECIAL_IS_UNPAID")
			note = "No statutory component. Book policy_unworked_special only if the employer pays unworked special days."
		else:
			note = "Monthly-paid basic already contains the unworked special day."
	elif kind in _SKIP_WHEN_UNWORKED and "special" in kind:
		readings.append("UNWORKED_SPECIAL_IS_UNPAID")

	return PremiumResult(
		components=_finish(components),
		daily_rate=centavo(daily),
		hourly_rate=centavo(hourly),
		day_multiple=day_multiple,
		overtime_multiple=_overtime_multiple(kind, day_multiple),
		policy_unworked_special=policy,
		readings=reading_ids(*dict.fromkeys(readings)),
		note=note,
	)


def _eligible(
	attendance: list[DayFact] | None,
	preceding_workday_paid: bool | None,
	is_second_successive_regular: bool,
	worked_first_of_successive: bool,
	*,
	required: bool,
) -> bool:
	if attendance is not None:
		return regular_holiday_unworked_eligible(attendance)
	if preceding_workday_paid is True:
		return True
	if preceding_workday_paid is False:
		return bool(is_second_successive_regular and worked_first_of_successive)
	if not required:
		return False
	raise ValueError(
		"An unworked regular holiday needs attendance or preceding_workday_paid. "
		"The calculator does not assume the employee was present."
	)


def _preceding_entitles(prior: list[DayFact]) -> bool:
	for day in reversed(prior):
		if day.kind in _REGULAR_KINDS:
			if day.worked:
				return True
			continue
		if day.kind in _SKIP_WHEN_UNWORKED and not day.worked:
			continue
		return bool(day.worked or day.paid_leave)
	return False


def _canonical_kind(day_kind: str) -> str:
	key = day_kind.strip().lower().replace("-", "_").replace(" ", "_")
	aliases = {
		"ordinary_day": "ordinary",
		"special_day": "special_non_working",
		"special_nonworking": "special_non_working",
		"special_non_working_day": "special_non_working",
		"snd": "special_non_working",
		"regular": "regular_holiday",
		"rh": "regular_holiday",
	}
	key = aliases.get(key, key)
	if key not in _DAY_MULTIPLE:
		raise ValueError(f"Unknown day kind: {day_kind}")
	return key


def _overtime_multiple(kind: str, day_multiple: Decimal) -> Decimal:
	if kind == "ordinary":
		return Decimal("1.25")
	return day_multiple * Decimal("1.30")


def _ot_component(kind: str) -> str:
	if kind == "ordinary":
		return "OT_ORD"
	if kind in _REGULAR_KINDS:
		return "OT_RH"
	return "OT_RD"


def _rates(pay_basis: str, monthly_basic: object, daily_rate: object, eemr_factor: int):
	return daily_and_hourly(
		pay_basis=pay_basis,
		monthly_basic=monthly_basic,
		daily_rate=daily_rate,
		eemr_factor=eemr_factor,
	)


def _put(components: dict[str, Decimal], abbreviation: str | None, amount: Decimal, is_mwe: bool) -> None:
	if abbreviation is None:
		return
	name = f"{abbreviation}_MWE" if is_mwe else abbreviation
	components[name] = components.get(name, Decimal(0)) + amount


def _finish(components: dict[str, Decimal]) -> dict[str, Decimal]:
	finished = {}
	for name, amount in components.items():
		rounded = centavo(amount)
		if rounded != 0:
			finished[name] = rounded
	return finished


def _empty(daily: Decimal, hourly: Decimal, note: str) -> PremiumResult:
	return PremiumResult(
		components={},
		daily_rate=centavo(daily),
		hourly_rate=centavo(hourly),
		day_multiple=Decimal("0"),
		overtime_multiple=Decimal("0"),
		policy_unworked_special=ZERO,
		readings=(),
		note=note,
	)


def _check_night(worked: Decimal, ordinary: Decimal, night_ordinary: Decimal, night_overtime: Decimal) -> None:
	if night_ordinary + night_overtime > worked:
		raise ValueError("Night hours cannot exceed hours worked.")
	if night_ordinary > min(worked, ordinary):
		raise ValueError("Ordinary night hours cannot exceed the first ordinary hours.")
	ot_hours = worked - ordinary if worked > ordinary else Decimal(0)
	if night_overtime > ot_hours:
		raise ValueError("Night overtime hours cannot exceed overtime hours.")


def _hours(seconds: int) -> Decimal:
	return Decimal(seconds) / Decimal(3600)


def _is_night(moment: datetime) -> bool:
	clock = moment.time()
	return clock >= time(22, 0) or clock < time(6, 0)


def _next_boundary(cursor: datetime, end: datetime) -> datetime:
	clock = cursor.time()
	if clock < time(6, 0):
		boundary = cursor.replace(hour=6, minute=0, second=0, microsecond=0)
	elif clock < time(22, 0):
		boundary = cursor.replace(hour=22, minute=0, second=0, microsecond=0)
	else:
		boundary = (cursor + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
	return min(boundary, end)


def _clean(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
	cleaned = []
	for start, end in intervals:
		if start.tzinfo is not None or end.tzinfo is not None:
			raise ValueError("Pass local times without a timezone.")
		if end <= start:
			raise ValueError("An interval must end after it starts.")
		cleaned.append((start, end))
	return cleaned


def _merge(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
	if not intervals:
		return []
	ordered = sorted(intervals)
	merged = [ordered[0]]
	for start, end in ordered[1:]:
		last_start, last_end = merged[-1]
		if start <= last_end:
			merged[-1] = (last_start, max(last_end, end))
		else:
			merged.append((start, end))
	return merged


def _subtract(
	worked: list[tuple[datetime, datetime]],
	meals: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
	segments = worked
	for meal_start, meal_end in meals:
		next_segments: list[tuple[datetime, datetime]] = []
		for start, end in segments:
			if meal_end <= start or meal_start >= end:
				next_segments.append((start, end))
				continue
			if meal_start > start:
				next_segments.append((start, meal_start))
			if meal_end < end:
				next_segments.append((meal_end, end))
		segments = next_segments
	return [(start, end) for start, end in segments if end > start]
