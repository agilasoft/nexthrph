# NextHR Philippines

Configuration package for **Frappe HR / HRMS** payroll in the Philippines. It loads master data and draft salary structures, and it calculates the statutory extras the package named as custom code: the DOLE premium matrix, separation and retirement pay, 13th-month pay, an SSS row lookup, PhilHealth and Pag-IBIG premiums from the company fields, BIR annual brackets and the daily, weekly, semi-monthly, and monthly withholding tables, the tax-base adjustment, December annualization, the negative-net cap, and the filing files. It does not ship SSS, PhilHealth, Pag-IBIG, or BIR peso grids, and it is not installed on a live site by this repository.

The design it follows is the Philippine HR and payroll configuration package and the council decisions dated 10 December 2026. Where the employer has not chosen, this app uses that package's stated default. Rates, ceilings, and brackets are records an implementer fills from the official table named on the record. This app does not ship those numbers.

## Install

On a bench that already has Frappe, ERPNext, and Frappe HR (`hrms`):

```bash
cd ~/frappe-bench
bench get-app https://github.com/agilasoft/nexthrph
bench --site your-site install-app nexthrph
bench --site your-site migrate
```

`migrate` imports fixtures from `nexthrph/fixtures` in filename order: custom fields, employment types, salary components, leave types, the ordinary shift, fixed-date holiday lists, notifications, an inactive payroll workflow, the empty SSS schedule, the empty annual withholding register, and four empty frequency withholding registers.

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
python3 -m unittest tests.test_package_invariants tests.test_customizations tests.test_tables_and_choices
```

The unit tests do not need a site. They fail if a peso grid or a tax bracket is added to the fixtures, or if a salary component grows a formula.

## What was configured

**Custom fields.** Company holds employer numbers, circular references, `eemr_factor` (default 365), the exclusion-basket amount (blank), PhilHealth and Pag-IBIG policy fields (blank), de minimis ceilings (blank), and the employer choices O1–O24 with the package defaults. O6 (attendance or leave) and O9 (SIL or vacation leave) ship blank. The tax-agent name and sign-off date ship blank, and the acceptance check ships off. Branch holds wage-order fields (blank). Employee holds labor-standards class, pay basis, MWE flag (unchecked), 13th-month rank, probation and casual dates, separation ground, TIN and agency numbers, previous-employer taxable compensation, previous-employer gross compensation, and bank-advice fields. Holiday has `holiday_class`. Holiday List has a proclamation reference and a "proclamation loaded" check that ships unchecked. Payroll Period has its own blank exclusion-basket field. Shift Type has an unpaid-meal note. Salary Slip holds the adjusted tax base, the statutory amount subtracted from it, a deduction-shortfall note, and a zero-net note. Those four are filled when a slip is validated.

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
- `PH Frequency Withholding Table` — one empty register each for Daily, Weekly, Semi-monthly, and Monthly. Columns are compensation range, fixed tax, percent of the excess, and the excess-over amount. These rows are not copied onto the Income Tax Slab.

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
| SIL versus vacation leave | Both types exist. Neither is allocated until O9 is chosen. Accrual defaults to the anniversary grant of five days after 365 days. Proportionate accrual is the other setting. |
| Policy leave days | No leave policy and no balances. |
| 13th month | Rank-and-file only, single December release, not a monthly formula. COLA is not in the base. |
| Tax method | Slab plus a later true-up. No slab until the BIR table is transcribed. Go-live withholding also needs the tax agent's name, date, and acceptance check. That check records a sign-off. |
| PhilHealth on a partial month | Not prorated by payment days. The component does not depend on payment days. |
| SSS compensation | The overtime-inclusion check is off, so the MSC base is basic only. 13th-month pay stays out. |
| MWE | Nobody is flagged. The MWE structure exists for people HR later lists against the wage order. |
| Loan shortfall | Statutory tax and contributions stay. OTHER_DED, then the company loan, then Pag-IBIG loan, then SSS loan are cut until net pay is zero or above. A zero net pay needs a written reason. |
| Final-pay hold | No clearance hold is configured. |
| Bank file | A generic CSV with bank name, account number, account name, net pay, and a reference. `render_bank_layout` emits another bank's file only when that bank's layout is passed in. |
| ERPNext posting | Off. Components have no accounts. |
| Maternity differential | No deduction. Paid maternity leave continues basic. |
| Retirement | `retirement_pay` is the RA 7641 minimum: daily basic rate × 22.5 × credited years. COLA is outside the rate. No Gratuity Rule. |
| Service charges | Out of scope. No component. |
| Small-establishment exclusions | Holiday pay and night differential default to covered. |
| Statutory timing | Second bimonthly cutoff carries the full month. Not split 50/50. |

## Employer choices

O1–O24 are Company fields. Where the package states a default, that default is on the field. O6 and the SIL-versus-vacation-leave half of O9 have no default; `require_payroll_input` and `require_sil_vehicle` refuse to proceed while they are blank. Previous-employer pay is stored as the 2316 taxable line and as gross compensation. Annualization and 2316 item 22 use the taxable line until `prior_employer_amount_basis` is changed. Service incentive leave defaults to the anniversary grant. Set `sil_accrual` to Proportionate to accrue months in the year divided by 12, times five, and to add unused prior-year leave on separation.

`require_tax_agent_signoff` is the O12 control. Go-live withholding calls it and then calculates. A completed sign-off records that a name, a date, and an acceptance were entered. Lawfulness of the method is outside that check.

## Calculators

`nexthrph.gaps` is the same entry point as the modules below. The functions take plain values and return amounts. They do not need a site. On a site, Salary Slip validation stores the adjusted tax base and refuses a negative net. `get_total_exemption_amount` adds employee statutory shares already deducted in the calendar year. It does not estimate future months. Call `december_annualization` for the December or separation true-up and book the delta on WHT. Do not add that delta on top of a WHT line that is already Frappe's figure; `withholding_delta` is the difference.

| Need | Function |
| --- | --- |
| DOLE premium matrix, including a partial night window and the successive-holiday test | `nexthrph.premium.price_dole_premium_matrix` |
| Articles 298 and 299 | `nexthrph.separation.separation_pay` |
| RA 7641, 22.5 days | `nexthrph.separation.retirement_pay` |
| 13th month across slips, and the basket row | `nexthrph.thirteenth.thirteenth_month_pay` |
| SSS row lookup | `nexthrph.sss_lookup.lookup_sss_shares` |
| PhilHealth premium from the company fields | `nexthrph.contributions.philhealth_premium` |
| Pag-IBIG premium from the company fields | `nexthrph.contributions.pagibig_premium` |
| Tax base | `nexthrph.tax.adjust_tax_base` |
| Annual brackets, or one frequency table | `nexthrph.tax.compensation_tax` |
| December and separation annualization | `nexthrph.tax.december_annualization` |
| Go-live withholding after the tax-agent control | `nexthrph.tax.go_live_withholding` |
| De minimis ceiling and basket split | `nexthrph.de_minimis.classify_de_minimis` |
| Service incentive leave accrual | `nexthrph.sil.accrued_service_incentive_leave` |
| Negative net | `nexthrph.net_pay.cap_negative_net_pay` |
| 1601-C support, 2316 field list, alphalist columns, SSS list, PhilHealth list, Pag-IBIG list, DOLE 13th-month list, generic bank advice | `nexthrph.filings` |
| Positional alphalist DAT, after the annex widths are pasted | `nexthrph.filings.emit_alphalist_dat` |
| 2316 item values; coordinates when the layout has them | `nexthrph.filings.map_form_2316` |

Where the package states two lawful readings, `nexthrph.readings` records the one these functions follow.

## Still needs an official table pasted in

The calculators read these records and raise while they are blank. Nothing below is shipped as a peso grid.

- SSS contribution rows on `PH SSS Contribution Schedule`, from the schedule on sss.gov.ph.
- PhilHealth premium rate, income floor, and income ceiling on the Company, from the current advisory PDF.
- Pag-IBIG employee rate bands, employer rate, fund-salary threshold, and maximum fund salary, from the HDMF circular in force.
- Annual BIR brackets on `PH Withholding Table`.
- Daily, weekly, semi-monthly, and monthly BIR withholding rows on `PH Frequency Withholding Table`.
- The 13th-month and other-benefits exclusion basket, from bir.gov.ph.
- De minimis ceilings, and the revenue-regulation number beside them. A blank ceiling is not treated as zero. The desk still does not block a component saved above a ceiling; the split function is what payroll uses once the ceiling is transcribed.
- Alphalist DAT widths, formats, issuance reference, file-name confirmation, and schedule numbers. Revenue Memorandum Circular No. 61-2024 (13 May 2024) requires the annex of Alphalist module Version 7.3, and Revenue Memorandum Circular No. 25-2024 published an earlier structure. The annex changes with the module, so `nexthrph/layouts/alphalist_1604c.json` ships with width 0. `emit_alphalist_dat` writes a fixed-width file after that paste.
- 2316 print coordinates. Revenue Memorandum Circular No. 100-2019 circularizes BIR Form No. 2316 January 2018 (ENCS) and is the source of the item numbers in `nexthrph/layouts/bir_form_2316.json`. That circular does not publish coordinates, and a later ENCS moves the boxes, so page, x, and y are null until the employer fills them from the PDF they print.
- A bank's own column layout, passed to `render_bank_layout`. The generic CSV does not stand in for that file.

## Not in this pass

No company, branch, department, designation, or employee rows. No Holiday List Assignment. No income tax slab until the register has rows. No payroll accounts. No daily-paid structure. No submitted salary structure. No live-site deploy.
