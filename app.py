
import os

from flask import Flask, render_template, request, Response
from io import StringIO
import csv

from farenor_roth_model import ModelInputs, run_model, scenario_summary, STATE_TAX_CONFIG

app = Flask(__name__)

CONVERSION_STRATEGIES = [25_000, 50_000, 75_000, 100_000, 150_000, 200_000]


def money(x):
    return f"${x:,.0f}"


def number(x):
    return f"{x:,.0f}"


def parse_float(name, default):
    raw = request.form.get(name, "")
    if raw == "":
        return default
    return float(
        raw.replace(",", "")
           .replace("$", "")
           .replace("%", "")
           .strip()
    )


def parse_int(name, default):
    raw = request.form.get(name, "")
    if raw == "":
        return default
    return int(float(raw.replace(",", "").strip()))


def build_inputs(annual_conversion=0.0):
    return ModelInputs(
        starting_age=parse_int("starting_age", 50),
        ending_age=parse_int("ending_age", 100),
        state_of_residence=request.form.get("state_of_residence", "").strip(),
        ira_balance=parse_float("ira_balance", 1_500_000),
        roth_balance=parse_float("roth_balance", 350_000),
        brokerage_balance=parse_float("brokerage_balance", 750_000),
        income=parse_float("income", 0),
        social_security_monthly=parse_float("social_security_monthly", 3_500),
        social_security_start_age=parse_int("social_security_start_age", 67),
        investment_return=parse_float("investment_return", 8) / 100,
        annual_expenses=parse_float("annual_expenses", 120_000),
        inflation_rate=parse_float("inflation_rate", 3) / 100,
        pension_monthly=parse_float("pension_monthly", 0),
        pension_start_age=parse_int("pension_start_age", 0),
        brokerage_cost_basis=parse_float("brokerage_cost_basis", 375_000),
        brokerage_dividend_yield=parse_float("brokerage_dividend_yield", 0) / 100,
        aca_benchmark_premium=parse_float("aca_benchmark_premium", 24_000),
        aca_household_size=parse_int("aca_household_size", 2),
        rmd_start_age=parse_int("rmd_start_age", 75),
        roth_conversion_start_age=parse_int("roth_conversion_start_age", 50),
        roth_conversion_end_age=parse_int("roth_conversion_end_age", 64),
        annual_roth_conversion=annual_conversion,
    )


def run_strategy_set():
    runs = []

    baseline_inputs = build_inputs(0.0)
    baseline_rows = run_model(baseline_inputs)
    baseline_summary = scenario_summary(baseline_rows)
    runs.append({
        "amount": 0,
        "label": "$0",
        "rows": baseline_rows,
        "summary": baseline_summary,
    })

    for amount in CONVERSION_STRATEGIES:
        inputs = build_inputs(amount)
        rows = run_model(inputs)
        summary = scenario_summary(rows)
        runs.append({
            "amount": amount,
            "label": f"${amount // 1000}k",
            "rows": rows,
            "summary": summary,
        })

    strategies = []
    for run in runs[1:]:
        s = run["summary"]
        strategies.append({
            "amount": run["amount"],
            "label": run["label"],
            "ending_real_wealth": s["Ending Real Wealth"],
            "delta_real_wealth": (
                s["Ending Real Wealth"]
                - baseline_summary["Ending Real Wealth"]
            ),
            "lifetime_federal_tax": s["Lifetime Federal Tax"],
            "lifetime_state_tax": s["Lifetime State Tax"],
            "lifetime_aca": s["Lifetime ACA Premium"],
            "lifetime_medicare": s["Lifetime Medicare Premium"],
            "lifetime_rmds": s["Lifetime RMDs"],
            "total_conversion": s["Total Conversion"],
            "unfunded_cash_need": s["Total Unfunded Cash Need"],
            "first_unfunded_age": s["First Unfunded Age"],
        })

    return baseline_inputs, baseline_summary, strategies, runs


def build_line_chart(runs):
    all_values = [
        row["Real Final Balance (Today's $)"]
        for run in runs
        for row in run["rows"]
    ]

    ymin = min(0.0, min(all_values))
    ymax = max(all_values)
    if ymax <= ymin:
        ymax = ymin + 1.0

    left, right = 72.0, 870.0
    top, bottom = 24.0, 300.0
    width = right - left
    height = bottom - top

    first_age = runs[0]["rows"][0]["Age"]
    last_age = runs[0]["rows"][-1]["Age"]
    age_span = max(1, last_age - first_age)
    value_span = ymax - ymin

    series = []
    for idx, run in enumerate(runs):
        points = []
        for row in run["rows"]:
            age = row["Age"]
            value = row["Real Final Balance (Today's $)"]
            x = left + ((age - first_age) / age_span) * width
            y = bottom - ((value - ymin) / value_span) * height
            points.append(f"{x:.1f},{y:.1f}")
        series.append({
            "amount": run["amount"],
            "label": run["label"],
            "points": " ".join(points),
            "class_name": f"series-{idx}",
        })

    # Axis labels: every 5 years plus first/last
    age_ticks = []
    for age in range(first_age, last_age + 1):
        if age == first_age or age == last_age or age % 5 == 0:
            x = left + ((age - first_age) / age_span) * width
            age_ticks.append({"age": age, "x": x})

    # Five y-axis ticks
    y_ticks = []
    for i in range(5):
        frac = i / 4
        value = ymin + frac * value_span
        y = bottom - frac * height
        y_ticks.append({
            "value": value,
            "label": f"${value/1_000_000:.1f}M" if abs(value) >= 1_000_000 else f"${value/1_000:.0f}k",
            "y": y,
        })

    return {
        "series": series,
        "age_ticks": age_ticks,
        "y_ticks": y_ticks,
        "left": left,
        "right": right,
        "top": top,
        "bottom": bottom,
    }


def run_full_audit():
    all_rows = []
    for amount in [0] + CONVERSION_STRATEGIES:
        inputs = build_inputs(amount)
        rows = run_model(inputs)
        for r in rows:
            all_rows.append({
                "Strategy": "No conversion" if amount == 0 else f"${amount//1000}k/yr",
                "Annual Conversion Strategy": amount,
                "Conversion Start Age": inputs.roth_conversion_start_age,
                "Conversion End Age": inputs.roth_conversion_end_age,
                **r,
            })
    return all_rows


@app.route("/", methods=["GET", "POST"])
def index():
    ran = request.method == "POST"
    error = None

    try:
        if ran and not request.form.get("state_of_residence", "").strip():
            inputs = build_inputs()
            baseline_summary = None
            strategies = []
            chart = None
            best = None
            ran = False
            error = "Select a state of residence before running the model."
        elif ran:
            inputs, baseline_summary, strategies, runs = run_strategy_set()
            chart = build_line_chart(runs)
            best = max(strategies, key=lambda x: x["ending_real_wealth"])
        else:
            inputs = ModelInputs()
            baseline_summary = None
            strategies = []
            chart = None
            best = None
    except (ValueError, TypeError) as exc:
        inputs = build_inputs()
        baseline_summary = None
        strategies = []
        chart = None
        best = None
        ran = False
        error = str(exc)

    return render_template(
        "index.html",
        inputs=inputs,
        ran=ran,
        error=error,
        states=sorted(STATE_TAX_CONFIG.keys()),
        baseline_summary=baseline_summary,
        strategies=strategies,
        chart=chart,
        best=best,
        money=money,
        number=number,
        model_version="1.0-RC1",
        tax_basis_year="2026",
    )


@app.route("/healthz")
def healthz():
    return {"status": "ok", "model_version": "1.0-RC1"}, 200


@app.route("/download-summary", methods=["POST"])
def download_summary():
    _, baseline, strategies, _ = run_strategy_set()

    rows = [{
        "Strategy": "No conversion",
        "Annual Conversion": 0,
        "Ending Real Wealth": baseline["Ending Real Wealth"],
        "Delta vs No Conversion": 0,
        "Lifetime Federal Tax": baseline["Lifetime Federal Tax"],
        "Lifetime State Tax": baseline["Lifetime State Tax"],
        "Lifetime ACA Premium": baseline["Lifetime ACA Premium"],
        "Lifetime Medicare Premium": baseline["Lifetime Medicare Premium"],
        "Lifetime RMDs": baseline["Lifetime RMDs"],
        "Total Conversion": baseline["Total Conversion"],
        "Total Unfunded Cash Need": baseline["Total Unfunded Cash Need"],
        "First Unfunded Age": baseline["First Unfunded Age"],
    }]

    for s in strategies:
        rows.append({
            "Strategy": s["label"],
            "Annual Conversion": s["amount"],
            "Ending Real Wealth": s["ending_real_wealth"],
            "Delta vs No Conversion": s["delta_real_wealth"],
            "Lifetime Federal Tax": s["lifetime_federal_tax"],
            "Lifetime State Tax": s["lifetime_state_tax"],
            "Lifetime ACA Premium": s["lifetime_aca"],
            "Lifetime Medicare Premium": s["lifetime_medicare"],
            "Lifetime RMDs": s["lifetime_rmds"],
            "Total Conversion": s["total_conversion"],
            "Total Unfunded Cash Need": s["unfunded_cash_need"],
            "First Unfunded Age": s["first_unfunded_age"],
        })

    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            'attachment; filename="farenor_roth_strategy_comparison.csv"'
        },
    )


@app.route("/download-full-audit", methods=["POST"])
def download_full_audit():
    rows = run_full_audit()
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            'attachment; filename="farenor_roth_full_audit.csv"'
        },
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)
