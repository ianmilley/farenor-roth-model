# Farenor Roth Conversion Model — Web Prototype v3

Changes in v3:
- Adds **Download full model audit CSV**
- Full audit contains every year for:
  - No conversion
  - $25k
  - $50k
  - $75k
  - $100k
  - $150k
  - $200k
- Export includes the same detailed calculation fields used by the Python engine:
  balances, withdrawals, MAGI, federal tax, ACA, RMDs, Social Security,
  brokerage basis/gains, conversions, expenses, and real/nominal ending wealth.

Run:
1. `python -m pip install -r requirements.txt`
2. `python app.py`
3. Open `http://127.0.0.1:5000`


## v4 modeling change

The default spending hierarchy has been changed deliberately:

- Before RMD age: Brokerage → Traditional IRA → Roth
- At/after RMD age: Traditional IRA (including required RMD) → Brokerage → Roth

Roth is therefore preserved as the last spending source.

This is a modeling-assumption change from the original Excel workbook, not a
replication change. Results from v4 are expected to differ from the previously
validated Excel scenarios.


## v5 display correction

- Restores the multi-line age-by-age **Real Wealth by Age** chart.
- Includes no conversion plus $25k, $50k, $75k, $100k, $150k and $200k.
- Keeps the v4 withdrawal hierarchy unchanged:
  Brokerage → Traditional IRA → Roth before RMD age,
  and Traditional IRA → Brokerage → Roth at/after RMD age.
- Keeps the full model audit CSV export.


## v6 chart interaction

- Hovering near any trajectory identifies the scenario.
- Hovered lines thicken for easier visual tracking.
- Clicking a line locks it in focus.
- The selected line becomes thicker while all other trajectories fade.
- Clicking the selected line again, or clicking empty chart/grid space, restores all scenarios.
- Legend entries support the same hover and click interactions.


## v7 state-tax integration

- State of residence is now a required dropdown input (50 states + District of Columbia).
- No state is selected by default.
- State income tax is included in annual cash requirements and therefore affects all wealth trajectories.
- Uses full 2026 MFJ state brackets and base standard deductions rather than the earlier Excel two-rate shortcut.
- Base bracket/deduction dollar amounts are indexed with the model's inflation assumption in future projection years.
- States that do not tax IRA/401(k) distributions exclude IRA withdrawals and Roth conversions from the state taxable base.
- Lifetime State Tax is included in the comparison table and CSV exports.
- Washington capital gains receives separate treatment.

Important current limitations:
- Social Security is excluded from the state taxable base in v7. Eight states tax some Social Security benefits under varying rules.
- Local income taxes are excluded.
- Partial state retirement exclusions/credits, personal exemptions, surtaxes, and special deductions are not fully modeled.
- State is assumed constant for the full projection.

Sources used for the 2026 state module:
- Tax Foundation, 2026 State Individual Income Tax Rates and Brackets
- AARP 2026 retirement-distribution and Social Security state-tax summaries
- Washington Department of Revenue for Washington capital-gains structure


## v8 model-integrity corrections

- Replaced first-pass tax estimation with an iterative annual cash-flow/tax solver.
- Federal tax, state tax, ACA cost, brokerage gains, IRA withdrawals, and Roth conversion capacity now reconcile to the final annual withdrawal amount.
- Cash surplus, including excess RMD cash, is reinvested into brokerage and added to cost basis.
- Scenarios that cannot fund annual cash needs are explicitly flagged with Unfunded Cash Need and First Unfunded Age.
- Account withdrawals are capped at available balances.
- Input validation prevents several impossible/unsupported combinations.

These are calculation-integrity corrections. v8 should not be expected to reproduce v7 results exactly.


## v9 — 2026 tax-law freshness

Corrections and additions:
- 2026 MFJ federal brackets/deduction/LTCG thresholds verified.
- ACA MAGI now includes nontaxable Social Security.
- 2026 Marketplace PTC uses 2025 HHS poverty guidelines; Alaska/Hawaii are separate.
- 2027 uses 2026 HHS guidelines; later FPL values are modeled with inflation.
- ACA benchmark premium is treated as a 2026-dollar input and inflated.
- Existing age-65 additional standard deduction is modeled.
- OBBBA enhanced senior deduction is modeled through scheduled 2028 expiration.
- 3.8% NIIT is modeled.
- RMD start age is now selectable as 73 or 75; ages 73 and 74 factors added.

Remaining material limitation: Medicare Part B/D premiums and IRMAA surcharges are not yet modeled.


## v10 — Medicare / IRMAA

- Adds 2026 CMS MFJ Part B and Part D IRMAA tiers.
- Uses the standard two-tax-year MAGI lookback.
- Assumes two Medicare beneficiaries from modeled age 65.
- Includes the standard Part B premium as a portfolio cash cost.
- Includes Part B IRMAA and Part D IRMAA as portfolio cash costs.
- Part D base-plan premiums are excluded because they vary by plan.
- 2026 thresholds and premiums are projected forward with the model inflation assumption.
- If the model begins too late to contain the required two-year lookback MAGI, unavailable pre-model MAGI is treated as below the first IRMAA tier.
