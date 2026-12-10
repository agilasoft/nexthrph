# NextHR Philippines

Configuration package for **Frappe HR / HRMS** payroll in the Philippines. It loads master data and draft salary structures. It does not calculate statutory pesos, and it is not installed on a live site by this repository.

The design it follows is the Philippine HR and payroll configuration package and the council decisions dated 10 December 2026. Where the employer has not chosen, this app uses that package's stated default. Rates, ceilings, and brackets are records an implementer fills from the official table named on the record. This app does not ship those numbers.

## Install

On a bench that already has Frappe, ERPNext, and Frappe HR (`hrms`):

```bash
cd ~/frappe-bench
bench get-app https://github.com/agilasoft/nexthrph
bench --site your-site install-app nexthrph
bench --site your-site migrate
```

`migrate` imports fixtures from `nexthrph/fixtures` in filename order: custom fields, employment types, salary components, leave types, the ordinary shift, fixed-date holiday lists, notifications, an inactive payroll workflow, and the empty SSS and withholding registers.

Then set the company up and create the drafts that need a Company link:

1. Company country **Philippines**, default currency **PHP**.
2. Fill the employer TIN. Leave the agency numbers and the rate fields blank until the registration documents and the official PDFs are in hand.

```bash
bench --site your-site execute nexthrph.setup.install_for_company \
  --kwargs "{'company': 'Your Company'}"
```

That command saves three **draft** salary structures for that company (it does not submit them), a calendar-year Payroll Period for this year and the next, and matching Leave Periods. Structure names, Payroll Period names, and the later Income Tax Slab name include the company, so a second PHP company gets its own records. A name that already belongs to another company is an error, not a successful skip. Leave periods are inactive until you activate the calendar year you will allocate against. If a period overlaps one the company already has, that one is skipped and named in the return value.

Do not run `bench export-fixtures` for this app. The fixture list is not hooked to export, so a partial site cannot overwrite these files. Regenerate them from the generator if you change the catalog:

```bash
python3 -m nexthrph.build_fixtures
python3 -m unittest tests.test_package_invariants
```

The unit tests do not need a site. They fail if a peso grid, a tax bracket, or a premium formula is added.

## What was configured

**Custom fields.** Company holds employer numbers, circular references, `eemr_factor` (default 365), the exclusion-basket amount (blank), PhilHealth and Pag-IBIG policy fields (blank), and de minimis ceilings (blank). Branch holds wage-order fields (blank). Employee holds labor-standards class, pay basis, MWE flag (unchecked), 13th-month rank, probation and casual dates, separation ground, TIN and agency numbers, and previous-employer fields. Holiday has `holiday_class`. Holiday List has a proclamation reference and a "proclamation loaded" check that ships unchecked. Payroll Period has its own blank exclusion-basket field. Shift Type has an unpaid-meal note.

**Employment types.** Regular, Probationary, Project, Seasonal, Casual, Fixed-term.

**Leave types.** SIL (5 days, encashable, applicable after 365 days, not earned by the scheduler). Vacation Leave and Sick Leave exist with no day cap and are not earned; do not allocate either until the employer signs whether SIL stands alone or vacation leave of at least five days replaces it. Maternity counts calendar days, with a ceiling of 120 so the 105-day leave plus the 15-day solo-parent extension can be allocated; the officer allocates the days that apply, not 120 automatically. Maternity without pay is 30 calendar days. Paternity is 7 days. Solo parent leave is 7 days and does not count holidays as leave. VAWC leave is 10 days. Special leave for women is 60 calendar days. Leave Without Pay is marked leave without pay. Bereavement, marriage, birthday, and emergency leave exist with no allocation.

**Shift.** `PH Ordinary Day`, 08:00–17:00, unpaid meal 12:00–13:00. Auto attendance is off (attendance versus leave is still an employer choice). Allow Overtime is off, because Overtime Type cannot represent the DOLE matrix.

**Holiday lists.** `PH Fixed Regular 2026` and `PH Fixed Regular 2027` contain only the fixed-date regular holidays from the package's Article 94 list, including National Heroes Day as the last Monday of August. Movable regular holidays and special non-working days are not on the list. Weekly offs are not generated. Do not create a Holiday List Assignment until the year's proclamation is loaded and `list_complete` is checked. Special working days stay off the list.

**Salary components.** The catalog in the package: basic, COLA, de minimis items, premiums, 13th month, separation and retirement, employee deductions, employer contributions, and withholding. Component amounts are 0 and component formulas are empty. The structure rows pay basic: bimonthly structures use `base / 2`, and the monthly managerial structure uses `base`. `Taxable Fixed Allowance` is disabled until the allowance list is signed. Hazard pay is not created. Minimum-wage components are separate records (`BASIC_MWE`, and twins for COLA and the premiums) because current Frappe HR stores Is Tax Applicable on the component and the structure row copies it read-only.

**Salary structures (drafts, after `install_for_company`).**

| Structure | Frequency | Earnings | Deductions |
| --- | --- | --- | --- |
| PH Monthly-Paid Rank and File | Bimonthly | Basic Pay = `base / 2` | Withholding tax |
| PH Monthly-Paid MWE | Bimonthly | Basic Pay (MWE) = `base / 2` | Withholding tax |
| PH Managerial | Monthly | Basic Pay = `base` | Withholding tax |

`base` is the monthly amount on the Salary Structure Assignment. Frappe then multiplies a component that Depends on Payment Days by `payment_days / total_working_days` of that slip. On a 1st–15th or 16th–end slip those days are the cutoff, so a full cutoff has ratio 1. `base / 2` pays half the monthly assignment on a full cutoff. An absence still scales that half. The formula does not divide by payment days again.

Withholding does not treat that half as one of 24 periods. Monthly payroll counts calendar months. Bimonthly uses the same day-count as Fortnightly: payroll-period days divided by this slip's length. A calendar year is 365 or 366 days, and a cutoff is 13 to 16 days, so the multiplier is `365 / 15`, `365 / 16`, `365 / 13`, and so on. Future periods repeat this slip's full amount `round(remaining) - 1` times. A fully paid 13- to 16-day cutoff therefore does not annualize to a year of the monthly assignment. The tax agent's written acceptance, and the December true-up, still apply. No BIR brackets are stored. Installed names look like `PH Monthly-Paid Rank and File - Your Company`.

No daily-paid structure. No COLA, allowance, de minimis, premium, 13th-month, or statutory component on the structure. SSS, PhilHealth, and Pag-IBIG are Additional Salary on the **second** bimonthly cutoff only, for the full month, after the official figures exist. A monthly managerial payroll uses the same pattern until the PhilHealth and Pag-IBIG fields are transcribed; SSS is never a percent of basic.

**Other master data.** Notifications to HR Manager 30 days before `probation_end_date`, and on `regularization_review_date`. They do not change the employment type. Workflow `PH Payroll Entry Review` is **inactive**. When you activate it, HR User sends the entry for review and a different user with HR Manager submits (`allow_self_approval` is off on that transition). HR Manager cancels a submitted entry with `PH Cancel Payroll`, which moves it to `PH Cancelled` (docstatus 2). Frappe rejects a cancel that leaves the entry on `PH Submitted`, because that state still requires docstatus 1. Confirm the installed Payroll Entry accepts a workflow before activating it.

**Registers with no figures.**

- `PH SSS Contribution Schedule` — columns for compensation range, monthly salary credit, employee share, employer share, EC, and optional MPF. Source link: the SSS contribution table. No rows.
- Company PhilHealth and Pag-IBIG fields — rate, floor, ceiling, sharing, and fund-salary fields. Sharing defaults to equal. Every peso and percent field is blank.
- Company de minimis fields — one field per item named in the package. All blank.
- `PH Withholding Table` — from, to, and marginal percent, matching Frappe's tax slab. Standard tax exemption is 0 and read-only. No brackets.

After you transcribe the BIR table onto that register:

```bash
bench --site your-site execute nexthrph.setup.create_income_tax_slab_from_register \
  --kwargs "{'company': 'Your Company'}"
```

The command refuses to run when the register has no rows. It creates a **draft** Income Tax Slab in PHP with exemption amount 0 and no cess. The slab name includes the company and the table's effective date. It does not submit the slab. Assign that slab to every salary structure assignment once withholding is in use, including employees whose tax is zero.

## Defaults used where the employer has not chosen

These are the package defaults, not a signed go-live.

| Topic | Default in this app |
| --- | --- |
| Cutoff | Structures for covered staff are Bimonthly. Write the calendar as 1st–15th paid on or before the 20th, and 16th–end paid on or before the 5th of the next month. Pay dates are not a DocType. |
| Managerial frequency | Monthly, and only for employees whose Article 82 tests are filled in. |
| Pay basis | Structure A uses factor 365 and pays unworked special days inside basic. No daily-paid structure. |
| Regions and branches | None created. Wage fields are blank. |
| Rest day and hours | One ordinary eight-hour shift. Excess over eight is overtime, priced by hand. Weekly offs are not on the holiday list until the establishment names them. |
| Tardiness | No deduction component. |
| Attendance versus leave | Not chosen. Auto attendance is off. |
| Allowances | Only basic and withholding are on the structures. The taxable-allowance component is disabled. |
| De minimis ceilings | Fields exist and are empty. |
| SIL versus vacation leave | Both types exist. Neither is allocated. |
| Policy leave days | No leave policy and no balances. |
| 13th month | Rank-and-file only, single December release, not a monthly formula. COLA is not in the base. |
| Tax method | Slab plus a later true-up. No slab until the BIR table is transcribed. |
| PhilHealth on a partial month | Not prorated by payment days. The component does not depend on payment days. |
| SSS compensation | The overtime-inclusion check is off. |
| MWE | Nobody is flagged. The MWE structure exists for people HR later lists against the wage order. |
| Loan shortfall | No automatic cap. |
| Final-pay hold | No clearance hold is configured. |
| Bank file | No custom file. |
| ERPNext posting | Off. Components have no accounts. |
| Maternity differential | No deduction. Paid maternity leave continues basic. |
| Retirement | `RET_PAY` is an amount the officer enters. No Gratuity Rule. |
| Service charges | Out of scope. No component. |
| Small-establishment exclusions | Holiday pay and night differential default to covered. |
| Statutory timing | Second bimonthly cutoff carries the full month. Not split 50/50. |

## Still an employer choice before go-live

The package's open items O1–O24 remain open. Blocking ones are cutoff and pay dates, who is monthly-paid, regions and branches, attendance versus leave, the allowance list, de minimis ceilings transcribed from the current revenue regulations, whether SIL or vacation leave is the vehicle, 13th-month choices before the first December, the tax agent's written acceptance of slab-plus-true-up, PhilHealth on a partial month, what enters SSS compensation, who is a minimum-wage earner, final-pay deductions, whether journals are required on day one, small-establishment exclusions, and the custom-code sequence for tax base and filing extracts.

## Still needs custom code

Standard Frappe does not calculate these. `nexthrph.gaps` raises `NotImplementedError` if called. Do not replace a stub with a guessed formula.

- DOLE premium-matrix pricing from attendance. Overtime Slip may capture hours later; this pass does not create an Overtime Type, because one multiplier cannot express the handbook rows.
- Night-differential minutes when a shift only partly overlaps 22:00–06:00.
- Unworked-holiday eligibility, including the successive Maundy Thursday and Good Friday rule.
- 13th-month pay as one-twelfth of basic earned on submitted slips.
- Separation pay under Articles 298 and 299, and the RA 7641 22.5-day retirement formula. Full and Final Statement only settles amounts already entered.
- SSS monthly-salary-credit lookup onto the slip. The schedule DocType is the register; it does not pick a row.
- PhilHealth and Pag-IBIG formulas, until the blank Company fields are transcribed and custom code puts those values into the salary-slip formula context. A component formula cannot read a Company custom field by itself.
- Reducing Frappe's tax base by employee SSS, PhilHealth, and Pag-IBIG. The "exempted from income tax" checkbox is left off. Do not treat it as the BIR computation until the tax agent accepts it.
- Centavo match to the BIR daily, weekly, semi-monthly, or monthly withholding table, and December or separation annualization.
- A block that stops a salary slip when net pay would be negative.
- BIR 1601-C support, 2316, the alphalist and 1604-C, the SSS collection list, PhilHealth RF-1 / SPA, and Pag-IBIG MCRF or its portal successor.
- Bank upload files.
- Proportionate SIL on separation, and the exclusion-basket utilization report.

## Not in this pass

No company, branch, department, designation, or employee rows. No Holiday List Assignment. No income tax slab until the register has rows. No payroll accounts. No daily-paid structure. No submitted salary structure. No live-site deploy.
