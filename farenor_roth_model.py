"""
Farenor Roth Conversion Model - Python replication of the Excel model.

Reference workbook:
    Farenor_Roth_Model master.xlsx
Reference validation scenario:
    RC_25k_M65 ($25,000 annual Roth conversions from age 50 through 64)

Purpose:
    Recreate the economic logic of the Excel workbook in Python before
    introducing any enhancements or optimization.

Important:
    - This is a replication model, not a redesign.
    - SEPP / IRC 72(t) account mechanics are outside scope. Early IRA
      withdrawals are assumed implementable where required.
    - The baseline state-tax implementation below is Florida (0% state tax),
      matching the validated reference scenario.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence
from pathlib import Path
import json


RMD_FACTORS = {
    73: 26.5, 74: 25.5, 75: 24.6, 76: 23.7, 77: 22.9, 78: 22.0, 79: 21.1, 80: 20.2,
    81: 19.4, 82: 18.5, 83: 17.7, 84: 16.8, 85: 16.0, 86: 15.2,
    87: 14.4, 88: 13.7, 89: 12.9, 90: 12.2, 91: 11.5, 92: 10.8,
    93: 10.1, 94: 9.5, 95: 8.9, 96: 8.4, 97: 7.8, 98: 7.3,
    99: 6.8, 100: 6.4,
}


@dataclass
class ModelInputs:
    starting_age: int = 50
    ending_age: int = 100
    state_of_residence: str = ""

    ira_balance: float = 1_500_000.0
    roth_balance: float = 350_000.0
    brokerage_balance: float = 750_000.0

    income: float = 0.0
    social_security_monthly: float = 3_500.0
    social_security_start_age: int = 67

    investment_return: float = 0.08
    annual_expenses: float = 120_000.0
    inflation_rate: float = 0.03

    pension_monthly: float = 0.0
    pension_start_age: int = 0

    brokerage_cost_basis: float = 375_000.0
    brokerage_dividend_yield: float = 0.0

    aca_benchmark_premium: float = 24_000.0
    aca_household_size: int = 2
    rmd_start_age: int = 75

    pre_rmd_withdrawal_order: Sequence[str] = ("Brokerage", "IRA", "Roth")
    post_rmd_withdrawal_order: Sequence[str] = ("IRA", "Brokerage", "Roth")

    real_spending_factor_70_79: float = 0.90
    real_spending_factor_80_89: float = 0.80
    real_spending_factor_90_plus: float = 0.70

    roth_conversion_start_age: int = 50
    roth_conversion_end_age: int = 64
    annual_roth_conversion: float = 25_000.0



_STATE_CONFIG_PATH = Path(__file__).resolve().with_name("state_tax_config_2026.json")
with _STATE_CONFIG_PATH.open("r", encoding="utf-8") as _f:
    STATE_TAX_CONFIG = json.load(_f)


def progressive_state_tax(taxable_income: float, brackets) -> float:
    """Tax taxable income using a list of [bracket_start, marginal_rate]."""
    taxable = max(0.0, taxable_income)
    if taxable <= 0:
        return 0.0

    ordered = sorted(brackets, key=lambda x: x[0])
    tax = 0.0

    for i, (start, rate) in enumerate(ordered):
        if taxable <= start:
            break
        next_start = ordered[i + 1][0] if i + 1 < len(ordered) else None
        upper = taxable if next_start is None else min(taxable, next_start)
        amount = max(0.0, upper - start)
        tax += amount * rate
        if next_start is None or taxable <= next_start:
            break

    return tax


def estimated_state_income_tax(
    state: str,
    inflation_factor: float,
    age: int,
    other_income: float,
    pension: float,
    ira_withdrawal: float,
    roth_conversion: float,
    brokerage_dividends: float,
    realized_ltcg: float,
    social_security: float,
) -> float:
    """
    Estimate state income tax for the research model.

    2026 MFJ brackets and standard deductions are used as the base tax structure
    and are indexed by the model's inflation assumption in future years.

    For the 13 states that do not tax IRA/401(k) distributions in 2026, IRA
    withdrawals and Roth conversions are excluded from the state taxable base.

    Social Security is excluded from the state taxable base in this version.
    Eight states tax some Social Security benefits under state-specific rules;
    those rules are intentionally not approximated here and are disclosed in
    the interface/model limitations.

    Local income taxes, state-specific retirement credits/exclusions (other
    than the full IRA-distribution exemptions above), personal exemptions,
    surtaxes, and special deductions are outside this version's scope.
    """
    if not state:
        return 0.0

    cfg = STATE_TAX_CONFIG.get(state)
    if cfg is None:
        raise ValueError(f"Unsupported state: {state}")

    structure = cfg.get("structure", "")
    if structure == "No individual income tax":
        return 0.0

    # Washington is treated as capital-gains-only for this model version.
    # The general Washington income tax enacted in 2026 applies only at very
    # high income levels and is outside this first production state module.
    if state == "Washington":
        # 2025 published deduction was $278,000 and is inflation-indexed.
        # Use it as the 2026-base modeling threshold, inflated with the model.
        deduction = 278_000 * inflation_factor
        taxable_gain = max(0.0, realized_ltcg - deduction)
        first_tier = min(taxable_gain, 1_000_000 * inflation_factor)
        second_tier = max(0.0, taxable_gain - 1_000_000 * inflation_factor)
        return first_tier * 0.07 + second_tier * 0.099

    retirement_exempt = bool(cfg.get("ira_retirement_income_exempt", False))

    taxable_base = (
        other_income
        + pension
        + brokerage_dividends
        + realized_ltcg
    )

    if not retirement_exempt:
        taxable_base += ira_withdrawal + roth_conversion

    deduction = float(cfg.get("deduction", 0) or 0) * inflation_factor
    taxable_income = max(0.0, taxable_base - deduction)

    brackets = [
        [float(start) * inflation_factor, float(rate)]
        for start, rate in cfg.get("brackets", [])
    ]

    return progressive_state_tax(taxable_income, brackets)


def allocate_withdrawals(
    total_required: float,
    rmd: float,
    balances: Dict[str, float],
    order: Sequence[str],
) -> Dict[str, float]:
    """Allocate cash withdrawals without allowing any account below zero."""
    required = max(0.0, float(total_required))
    ira_balance = max(0.0, float(balances["IRA"]))
    actual_rmd = min(max(0.0, float(rmd)), ira_balance, required)

    withdrawals = {"Brokerage": 0.0, "Roth": 0.0, "IRA": actual_rmd}
    available = {
        "Brokerage": max(0.0, balances["Brokerage"]),
        "Roth": max(0.0, balances["Roth"]),
        "IRA": max(0.0, ira_balance - actual_rmd),
    }

    remaining = max(0.0, required - actual_rmd)
    for account in order:
        take = min(available[account], remaining)
        withdrawals[account] += take
        remaining -= take
        if remaining <= 1e-10:
            break

    return withdrawals


def taxable_social_security(ss_income: float, other_income: float) -> float:
    """Replicate the workbook's MFJ Social Security taxation formula."""
    provisional_income = other_income + 0.5 * ss_income

    if provisional_income <= 32_000:
        return 0.0

    if provisional_income <= 44_000:
        return min(
            0.5 * ss_income,
            0.5 * (provisional_income - 32_000),
        )

    return min(
        0.85 * ss_income,
        0.85 * (provisional_income - 44_000)
        + min(6_000, 0.5 * ss_income),
    )


def ordinary_federal_tax(ordinary_taxable_income: float, inflation_factor: float) -> float:
    """Replicate the workbook's inflation-indexed MFJ ordinary tax brackets."""
    bracket_tops = [
        24_800, 100_800, 211_400, 403_550, 512_450, 768_700
    ]
    rates = [0.10, 0.12, 0.22, 0.24, 0.32, 0.35, 0.37]

    tops = [x * inflation_factor for x in bracket_tops]
    taxable = max(0.0, ordinary_taxable_income)

    tax = 0.0
    lower = 0.0

    for top, rate in zip(tops, rates):
        amount = min(taxable, top) - lower
        if amount > 0:
            tax += amount * rate

        if taxable <= top:
            return tax

        lower = top

    return tax + (taxable - lower) * rates[-1]


def total_federal_tax(
    total_taxable_income: float,
    preferential_income: float,
    inflation_factor: float,
) -> float:
    """
    Replicate Excel's ordinary-income tax plus stacked LTCG/dividend taxation.
    """
    ordinary_taxable = max(0.0, total_taxable_income - preferential_income)
    tax = ordinary_federal_tax(ordinary_taxable, inflation_factor)

    preferential_taxable = min(
        max(0.0, preferential_income),
        max(0.0, total_taxable_income),
    )

    zero_rate_top = 98_900 * inflation_factor
    fifteen_rate_top = 613_700 * inflation_factor

    zero_rate_amount = max(
        0.0,
        min(preferential_taxable, zero_rate_top - ordinary_taxable),
    )

    remaining = max(0.0, preferential_taxable - zero_rate_amount)

    fifteen_rate_room = max(
        0.0,
        fifteen_rate_top - max(zero_rate_top, ordinary_taxable),
    )
    fifteen_rate_amount = min(remaining, fifteen_rate_room)

    twenty_rate_amount = max(
        0.0,
        remaining - fifteen_rate_amount,
    )

    return (
        tax
        + 0.15 * fifteen_rate_amount
        + 0.20 * twenty_rate_amount
    )


def aca_applicable_percentage(magi_as_pct_fpl: float, age: int) -> Optional[float]:
    """Replicate the workbook's ACA applicable-percentage schedule."""
    if age >= 65:
        return None

    x = magi_as_pct_fpl

    if x < 1:
        return 1.0
    if x < 1.33:
        return 0.021
    if x < 1.5:
        return 0.0314 + (x - 1.33) / (1.5 - 1.33) * (0.0419 - 0.0314)
    if x < 2:
        return 0.0419 + (x - 1.5) / (2 - 1.5) * (0.0660 - 0.0419)
    if x < 2.5:
        return 0.0660 + (x - 2.0) / (2.5 - 2.0) * (0.0844 - 0.0660)
    if x < 3:
        return 0.0844 + (x - 2.5) / (3.0 - 2.5) * (0.0996 - 0.0844)
    if x <= 4:
        return 0.0996

    return 1.0



MODEL_BASE_YEAR = 2026

ACA_FPL_2025 = {
    "contiguous": (15_650.0, 5_500.0),
    "Alaska": (19_550.0, 6_880.0),
    "Hawaii": (17_990.0, 6_330.0),
}
ACA_FPL_2026 = {
    "contiguous": (15_960.0, 5_680.0),
    "Alaska": (19_950.0, 7_100.0),
    "Hawaii": (18_360.0, 6_530.0),
}

def projection_year(inputs: ModelInputs, age: int) -> int:
    return MODEL_BASE_YEAR + (age - inputs.starting_age)

def aca_poverty_guideline(state: str, household_size: int, year: int, inflation_rate: float) -> float:
    region = state if state in ("Alaska", "Hawaii") else "contiguous"
    if year <= 2026:
        first, additional = ACA_FPL_2025[region]
    elif year == 2027:
        first, additional = ACA_FPL_2026[region]
    else:
        first, additional = ACA_FPL_2026[region]
        factor = (1 + inflation_rate) ** (year - 2027)
        first *= factor
        additional *= factor
    return first + max(0, household_size - 1) * additional

def federal_deduction_mfj(age: int, year: int, federal_agi: float, inflation_factor: float) -> float:
    deduction = 32_200.0 * inflation_factor
    if age >= 65:
        deduction += 2 * 1_650.0 * inflation_factor
        if year <= 2028:
            max_enhanced = 12_000.0
            phaseout = max(0.0, federal_agi - 150_000.0) * 0.12
            deduction += max(0.0, max_enhanced - phaseout)
    return deduction

def net_investment_income_tax_mfj(federal_agi: float, net_investment_income: float) -> float:
    return 0.038 * min(max(0.0, net_investment_income), max(0.0, federal_agi - 250_000.0))



# 2026 Medicare MFJ IRMAA schedule. CMS generally determines the current
# premium from MAGI reported on the federal return from two years earlier.
# Values below are per beneficiary per month.
MEDICARE_2026_MFJ = [
    (218_000.0, 202.90, 0.00),
    (274_000.0, 284.10, 14.50),
    (342_000.0, 405.80, 37.50),
    (410_000.0, 527.50, 60.40),
    (750_000.0, 649.20, 83.30),
    (float("inf"), 689.90, 91.00),
]

def medicare_irmaa_annual_cost(
    age: int,
    current_year: int,
    lagged_magi: float,
    inflation_rate: float,
    beneficiaries: int = 2,
) -> tuple[float, float, float]:
    """
    Return annual Part B premium, Part D IRMAA, and total Medicare premium cost.

    The model assumes both spouses enroll in Medicare at 65 and both pay Part B.
    Part D base plan premiums are not modeled because they vary by plan; only
    the income-related Part D adjustment is included.

    2026 CMS thresholds/premiums are used as the base. For future years, both
    thresholds and premium amounts are modeled with general inflation. This is
    a research-model assumption, not a forecast of future CMS determinations.
    """
    if age < 65 or beneficiaries <= 0:
        return 0.0, 0.0, 0.0

    factor = (1 + inflation_rate) ** max(0, current_year - 2026)
    base_magi = lagged_magi / factor if factor else lagged_magi

    part_b_monthly = 202.90
    part_d_irmaa_monthly = 0.0
    for ceiling, part_b, part_d in MEDICARE_2026_MFJ:
        if base_magi <= ceiling:
            part_b_monthly = part_b * factor
            part_d_irmaa_monthly = part_d * factor
            break

    part_b_annual = part_b_monthly * 12 * beneficiaries
    part_d_irmaa_annual = part_d_irmaa_monthly * 12 * beneficiaries
    return part_b_annual, part_d_irmaa_annual, part_b_annual + part_d_irmaa_annual


def validate_inputs(inputs: ModelInputs) -> None:
    if inputs.starting_age < 0 or inputs.starting_age > 100:
        raise ValueError("Starting age must be between 0 and 100.")
    if inputs.ending_age < inputs.starting_age or inputs.ending_age > 100:
        raise ValueError("Projection end age must be between starting age and 100.")
    if inputs.roth_conversion_end_age < inputs.roth_conversion_start_age:
        raise ValueError("Conversion end age cannot be before conversion start age.")
    if inputs.investment_return <= -1:
        raise ValueError("Investment return must be greater than -100%.")
    if inputs.inflation_rate <= -1:
        raise ValueError("Inflation must be greater than -100%.")
    if inputs.aca_household_size < 1:
        raise ValueError("ACA household size must be at least 1.")
    if inputs.rmd_start_age not in (73, 75):
        raise ValueError("RMD start age must be 73 or 75.")

    nonnegative = {
        "Traditional IRA": inputs.ira_balance,
        "Roth IRA": inputs.roth_balance,
        "Brokerage": inputs.brokerage_balance,
        "Brokerage cost basis": inputs.brokerage_cost_basis,
        "Annual spending": inputs.annual_expenses,
        "Pension": inputs.pension_monthly,
        "Social Security": inputs.social_security_monthly,
        "ACA premium": inputs.aca_benchmark_premium,
        "Annual Roth conversion": inputs.annual_roth_conversion,
    }
    for label, value in nonnegative.items():
        if value is not None and value < 0:
            raise ValueError(f"{label} cannot be negative.")


def run_model(inputs: ModelInputs) -> List[Dict[str, float]]:
    """
    Run the year-by-year Farenor Roth model using a self-consistent annual
    cash-flow/tax iteration.

    Taxes, ACA cost, account withdrawals, realized brokerage gains and Roth
    conversion capacity are iterated together until the annual cash need is
    stable. Any cash surplus (including excess RMD cash) is reinvested in the
    brokerage account and added to cost basis rather than disappearing.
    """
    validate_inputs(inputs)

    rows: List[Dict[str, float]] = []
    previous = None
    remaining_cost_basis = max(0.0, inputs.brokerage_cost_basis)
    magi_history = {}

    for age in range(inputs.starting_age, inputs.ending_age + 1):
        inflation_factor = (1 + inputs.inflation_rate) ** (age - inputs.starting_age)
        year = projection_year(inputs, age)
        lagged_magi = magi_history.get(age - 2, 0.0)
        medicare_part_b, medicare_part_d_irmaa, medicare_total = medicare_irmaa_annual_cost(
            age=age,
            current_year=year,
            lagged_magi=lagged_magi,
            inflation_rate=inputs.inflation_rate,
            beneficiaries=2,
        )

        if previous is None:
            pre_ira = max(0.0, inputs.ira_balance)
            pre_roth = max(0.0, inputs.roth_balance)
            pre_brokerage = max(0.0, inputs.brokerage_balance)
        else:
            pre_ira = previous["IRA Balance"] * (1 + inputs.investment_return)
            pre_roth = previous["Roth Balance"] * (1 + inputs.investment_return)
            pre_brokerage = previous["Brokerage Balance"] * (1 + inputs.investment_return)

        pension = inputs.pension_monthly * 12 if inputs.pension_start_age and age >= inputs.pension_start_age else 0.0
        social_security = inputs.social_security_monthly * 12 if age >= inputs.social_security_start_age else 0.0
        external_cash_income = inputs.income + pension + social_security

        if age < 70:
            spending_factor = 1.0
        elif age < 80:
            spending_factor = inputs.real_spending_factor_70_79
        elif age < 90:
            spending_factor = inputs.real_spending_factor_80_89
        else:
            spending_factor = inputs.real_spending_factor_90_plus

        annual_expenses = inputs.annual_expenses * inflation_factor * spending_factor

        rmd_factor = RMD_FACTORS.get(age)
        if age >= inputs.rmd_start_age and rmd_factor:
            rmd_base = inputs.ira_balance if previous is None else previous["IRA Balance"]
            required_rmd = max(0.0, rmd_base / rmd_factor)
        else:
            required_rmd = 0.0

        withdrawal_order = inputs.pre_rmd_withdrawal_order if age < inputs.rmd_start_age else inputs.post_rmd_withdrawal_order
        planned_conversion = (
            inputs.annual_roth_conversion
            if inputs.roth_conversion_start_age <= age <= inputs.roth_conversion_end_age
            else 0.0
        )
        brokerage_dividends = pre_brokerage * inputs.brokerage_dividend_yield

        # Initial guess: spending shortfall plus required RMD floor.
        target_withdrawals = max(required_rmd, max(0.0, annual_expenses - external_cash_income))
        federal_income_tax = 0.0
        state_income_tax = 0.0
        net_aca_premium = 0.0
        aca_expected_contribution = 0.0
        aca_premium_tax_credit = 0.0
        aca_pct = None
        taxable_ss = 0.0
        ordinary_gross_income = 0.0
        federal_taxable_income = 0.0
        magi = 0.0
        basis_sold = 0.0
        realized_ltcg = 0.0
        preferential_income = 0.0
        conversion_applied = 0.0
        actual = {"Brokerage": 0.0, "Roth": 0.0, "IRA": 0.0}
        converged = False
        iterations = 0

        for iterations in range(1, 101):
            actual = allocate_withdrawals(
                target_withdrawals,
                required_rmd,
                {"IRA": pre_ira, "Roth": pre_roth, "Brokerage": pre_brokerage},
                withdrawal_order,
            )

            conversion_applied = min(planned_conversion, max(0.0, pre_ira - actual["IRA"]))

            if pre_brokerage <= 0 or actual["Brokerage"] <= 0:
                basis_sold = 0.0
            else:
                basis_ratio = remaining_cost_basis / pre_brokerage
                basis_sold = min(
                    remaining_cost_basis,
                    actual["Brokerage"] * max(0.0, min(1.0, basis_ratio)),
                )

            realized_ltcg = max(0.0, actual["Brokerage"] - basis_sold)
            preferential_income = brokerage_dividends + realized_ltcg

            ss_other_income = (
                inputs.income + pension + actual["IRA"] + conversion_applied
                + brokerage_dividends + realized_ltcg
            )
            taxable_ss = taxable_social_security(social_security, ss_other_income)

            ordinary_gross_income = (
                inputs.income + pension + actual["IRA"] + taxable_ss + conversion_applied
            )
            federal_agi = ordinary_gross_income + preferential_income
            year = projection_year(inputs, age)
            federal_deduction = federal_deduction_mfj(
                age, year, federal_agi, inflation_factor
            )
            federal_taxable_income = max(0.0, federal_agi - federal_deduction)
            regular_federal_income_tax = total_federal_tax(
                federal_taxable_income, preferential_income, inflation_factor
            )
            niit = net_investment_income_tax_mfj(federal_agi, preferential_income)
            federal_income_tax = regular_federal_income_tax + niit

            magi = federal_agi + max(0.0, social_security - taxable_ss)
            federal_poverty_level = aca_poverty_guideline(
                inputs.state_of_residence,
                inputs.aca_household_size,
                year,
                inputs.inflation_rate,
            )
            magi_as_pct_fpl = magi / federal_poverty_level if federal_poverty_level else 0.0
            aca_pct = aca_applicable_percentage(magi_as_pct_fpl, age)
            benchmark_premium = (
                inputs.aca_benchmark_premium * inflation_factor
                if inputs.aca_benchmark_premium is not None else None
            )

            if age >= 65 or benchmark_premium is None:
                aca_expected_contribution = 0.0
                aca_premium_tax_credit = 0.0
                net_aca_premium = 0.0
            else:
                aca_expected_contribution = (
                    benchmark_premium if magi_as_pct_fpl > 4 else magi * aca_pct
                )
                aca_premium_tax_credit = max(0.0, benchmark_premium - aca_expected_contribution)
                net_aca_premium = max(0.0, benchmark_premium - aca_premium_tax_credit)

            state_income_tax = estimated_state_income_tax(
                state=inputs.state_of_residence,
                inflation_factor=inflation_factor,
                age=age,
                other_income=inputs.income,
                pension=pension,
                ira_withdrawal=actual["IRA"],
                roth_conversion=conversion_applied,
                brokerage_dividends=brokerage_dividends,
                realized_ltcg=realized_ltcg,
                social_security=social_security,
            )

            total_estimated_tax = federal_income_tax + state_income_tax
            cash_need_from_portfolio = max(
                0.0,
                annual_expenses + total_estimated_tax + net_aca_premium + medicare_total - external_cash_income,
            )
            new_target = max(required_rmd, cash_need_from_portfolio)

            # Cap the target at total assets that can actually be distributed.
            max_distributable = pre_ira + pre_roth + pre_brokerage
            new_target = min(new_target, max_distributable)

            if abs(new_target - target_withdrawals) < 0.01:
                target_withdrawals = new_target
                converged = True
                break

            # Damping prevents oscillation near discontinuities such as ACA cliffs.
            target_withdrawals = 0.5 * target_withdrawals + 0.5 * new_target

        # Recalculate one final time at the converged/capped target.
        actual = allocate_withdrawals(
            target_withdrawals,
            required_rmd,
            {"IRA": pre_ira, "Roth": pre_roth, "Brokerage": pre_brokerage},
            withdrawal_order,
        )
        conversion_applied = min(planned_conversion, max(0.0, pre_ira - actual["IRA"]))

        if pre_brokerage <= 0 or actual["Brokerage"] <= 0:
            basis_sold = 0.0
        else:
            basis_ratio = remaining_cost_basis / pre_brokerage
            basis_sold = min(
                remaining_cost_basis,
                actual["Brokerage"] * max(0.0, min(1.0, basis_ratio)),
            )
        realized_ltcg = max(0.0, actual["Brokerage"] - basis_sold)
        preferential_income = brokerage_dividends + realized_ltcg
        ss_other_income = (
            inputs.income + pension + actual["IRA"] + conversion_applied
            + brokerage_dividends + realized_ltcg
        )
        taxable_ss = taxable_social_security(social_security, ss_other_income)
        ordinary_gross_income = inputs.income + pension + actual["IRA"] + taxable_ss + conversion_applied
        federal_agi = ordinary_gross_income + preferential_income
        year = projection_year(inputs, age)
        federal_deduction = federal_deduction_mfj(age, year, federal_agi, inflation_factor)
        federal_taxable_income = max(0.0, federal_agi - federal_deduction)
        regular_federal_income_tax = total_federal_tax(
            federal_taxable_income, preferential_income, inflation_factor
        )
        niit = net_investment_income_tax_mfj(federal_agi, preferential_income)
        federal_income_tax = regular_federal_income_tax + niit
        magi = federal_agi + max(0.0, social_security - taxable_ss)
        federal_poverty_level = aca_poverty_guideline(
            inputs.state_of_residence,
            inputs.aca_household_size,
            year,
            inputs.inflation_rate,
        )
        magi_as_pct_fpl = magi / federal_poverty_level if federal_poverty_level else 0.0
        aca_pct = aca_applicable_percentage(magi_as_pct_fpl, age)
        benchmark_premium = (
            inputs.aca_benchmark_premium * inflation_factor
            if inputs.aca_benchmark_premium is not None else None
        )
        if age >= 65 or benchmark_premium is None:
            aca_expected_contribution = 0.0
            aca_premium_tax_credit = 0.0
            net_aca_premium = 0.0
        else:
            aca_expected_contribution = benchmark_premium if magi_as_pct_fpl > 4 else magi * aca_pct
            aca_premium_tax_credit = max(0.0, benchmark_premium - aca_expected_contribution)
            net_aca_premium = max(0.0, benchmark_premium - aca_premium_tax_credit)
        state_income_tax = estimated_state_income_tax(
            state=inputs.state_of_residence,
            inflation_factor=inflation_factor,
            age=age,
            other_income=inputs.income,
            pension=pension,
            ira_withdrawal=actual["IRA"],
            roth_conversion=conversion_applied,
            brokerage_dividends=brokerage_dividends,
            realized_ltcg=realized_ltcg,
            social_security=social_security,
        )
        total_estimated_tax = federal_income_tax + state_income_tax
        cash_need_from_portfolio = max(
            0.0,
            annual_expenses + total_estimated_tax + net_aca_premium + medicare_total - external_cash_income,
        )

        total_withdrawn = actual["IRA"] + actual["Roth"] + actual["Brokerage"]
        total_cash_available = external_cash_income + total_withdrawn
        total_cash_uses = annual_expenses + total_estimated_tax + net_aca_premium + medicare_total
        cash_surplus_reinvested = max(0.0, total_cash_available - total_cash_uses)
        unfunded_cash_need = max(0.0, total_cash_uses - total_cash_available)

        ending_ira = max(0.0, pre_ira - actual["IRA"] - conversion_applied)
        ending_roth = max(0.0, pre_roth - actual["Roth"]) + conversion_applied
        ending_brokerage = max(0.0, pre_brokerage - actual["Brokerage"]) + cash_surplus_reinvested

        remaining_cost_basis = max(0.0, remaining_cost_basis - basis_sold) + cash_surplus_reinvested

        final_balance = ending_ira + ending_roth + ending_brokerage
        base_withdrawal_need = max(0.0, annual_expenses - external_cash_income)

        magi_history[age] = magi

        row = {
            "Age": age,
            "IRA Balance": ending_ira,
            "Roth Balance": ending_roth,
            "Brokerage Balance": ending_brokerage,
            "Pension": pension,
            "Social Security Income": social_security,
            "Income": inputs.income,
            "MAGI": magi,
            "ACA Payments": net_aca_premium,
            "Required Withdrawals": target_withdrawals,
            "Final Balance": final_balance,
            "Annual Expenses": annual_expenses,
            "Brokerage Withdrawal": actual["Brokerage"],
            "Roth Withdrawal": actual["Roth"],
            "IRA Withdrawal": actual["IRA"],
            "RMD Factor": rmd_factor or 0.0,
            "Required Minimum Distribution": required_rmd,
            "Taxable Social Security": taxable_ss,
            "Ordinary Gross Income": ordinary_gross_income,
            "Federal AGI": federal_agi,
            "Federal Deduction": federal_deduction,
            "Federal Taxable Income": federal_taxable_income,
            "Regular Federal Income Tax": regular_federal_income_tax,
            "Net Investment Income Tax": niit,
            "Total Federal Income Tax": federal_income_tax,
            "Brokerage Dividends": brokerage_dividends,
            "Brokerage Cost Basis": remaining_cost_basis,
            "Basis Sold": basis_sold,
            "Realized LTCG": realized_ltcg,
            "Preferential Income": preferential_income,
            "Roth Conversion": conversion_applied,
            "Estimated State Income Tax": state_income_tax,
            "Total Estimated Tax": total_estimated_tax,
            "Base Withdrawal Need": base_withdrawal_need,
            "Estimate Brokerage WD": actual["Brokerage"],
            "Estimate Roth WD": actual["Roth"],
            "Estimate IRA WD": actual["IRA"],
            "Projection Tax Year": year,
            "RMD Start Age": inputs.rmd_start_age,
            "ACA Benchmark Premium (Inflated)": benchmark_premium or 0.0,
            "ACA Federal Poverty Level": federal_poverty_level,
            "MAGI as % of FPL": magi_as_pct_fpl,
            "ACA Applicable %": aca_pct if aca_pct is not None else 0.0,
            "ACA Expected Contribution": aca_expected_contribution,
            "ACA Premium Tax Credit": aca_premium_tax_credit,
            "Net ACA Premium": net_aca_premium,
            "IRMAA Lookback MAGI": lagged_magi,
            "Medicare Part B Premium": medicare_part_b,
            "Medicare Part D IRMAA": medicare_part_d_irmaa,
            "Total Medicare Premium": medicare_total,
            "Roth Conversion Applied": conversion_applied,
            "Cash Need From Portfolio": cash_need_from_portfolio,
            "Cash Surplus Reinvested": cash_surplus_reinvested,
            "Unfunded Cash Need": unfunded_cash_need,
            "Annual Solver Iterations": iterations,
            "Annual Solver Converged": 1.0 if converged else 0.0,
            "Real Annual Expenses (Today's $)": annual_expenses / inflation_factor,
            "Real Final Balance (Today's $)": final_balance / inflation_factor,
        }

        rows.append(row)
        previous = row

    return rows


def scenario_summary(rows: List[Dict[str, float]]) -> Dict[str, float]:
    """Produce core metrics used by the Excel Roth Test sheet."""
    return {
        "Ending Real Wealth": rows[-1]["Real Final Balance (Today's $)"],
        "Lifetime Federal Tax": sum(
            row["Total Federal Income Tax"] for row in rows
        ),
        "Lifetime State Tax": sum(
            row["Estimated State Income Tax"] for row in rows
        ),
        "Lifetime ACA Premium": sum(
            row["Net ACA Premium"] for row in rows
        ),
        "Lifetime Medicare Premium": sum(
            row.get("Total Medicare Premium", 0.0) for row in rows
        ),
        "Lifetime Part D IRMAA": sum(
            row.get("Medicare Part D IRMAA", 0.0) for row in rows
        ),
        "Lifetime RMDs": sum(
            row["Required Minimum Distribution"] for row in rows
        ),
        "Ending IRA": rows[-1]["IRA Balance"],
        "Ending Roth": rows[-1]["Roth Balance"],
        "Ending Brokerage": rows[-1]["Brokerage Balance"],
        "Total Conversion": sum(
            row["Roth Conversion Applied"] for row in rows
        ),
        "Total Cash Surplus Reinvested": sum(
            row.get("Cash Surplus Reinvested", 0.0) for row in rows
        ),
        "Total Unfunded Cash Need": sum(
            row.get("Unfunded Cash Need", 0.0) for row in rows
        ),
        "First Unfunded Age": next(
            (row["Age"] for row in rows if row.get("Unfunded Cash Need", 0.0) > 0.01),
            None,
        ),
    }


if __name__ == "__main__":
    inputs = ModelInputs()
    results = run_model(inputs)
    summary = scenario_summary(results)

    print("Validated reference scenario: RC_25k_M65")
    for key, value in summary.items():
        print(f"{key}: {value:,.2f}")
