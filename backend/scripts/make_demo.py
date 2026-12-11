"""Generate samples/startup_valuation.xlsx, the demo workbook.

A 36-month SaaS model with a DCF valuation and a handful of deliberate,
realistic mistakes for the risk scanner to find:
  * hardcoded constants   P&L hosting cost (=B3*0.05), DCF control premium (*1.12)
  * formula drift         P&L!S5 adds COGS instead of subtracting it
  * hardcoded override    P&L!X8 marketing typed in as a number
  * orphan assumption     Assumptions!B17 "Marketing Inflation" feeds nothing
  * circular references   DCF interest <-> debt (3 years) and Summary!B8 check total
  * hidden input          hidden sheet "_Admin" holds a payroll tax factor
  * single point of failure  Monthly Revenue Growth drives most of the model

Run:  python scripts/make_demo.py
"""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter as L

MONTHS = 36
OUT = Path(__file__).resolve().parents[2] / "samples" / "startup_valuation.xlsx"

BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF2CC")


def main() -> None:
    wb = Workbook()

    # ------------------------------------------------------------ Assumptions
    a = wb.active
    a.title = "Assumptions"
    a["A1"] = "Startup Valuation Model — Assumptions"
    a["A1"].font = BOLD
    a["A2"], a["B2"] = "Assumption", "Value"
    rows = [
        ("Starting MRR", 140000, "#,##0"),           # B3
        ("Monthly Revenue Growth", 0.08, "0.0%"),   # B4
        ("Gross Margin", 0.78, "0.0%"),              # B5
        ("Monthly Churn", 0.015, "0.0%"),            # B6
        ("Starting Headcount", 10, "0"),             # B7
        ("Avg Monthly Salary", 8000, "#,##0"),       # B8
        ("Hires per Month", 0.5, "0.0"),             # B9
        ("Marketing % of Revenue", 0.15, "0.0%"),    # B10
        ("Tax Rate", 0.25, "0.0%"),                  # B11
        ("Discount Rate", 0.22, "0.0%"),             # B12
        ("Terminal Growth", 0.03, "0.0%"),           # B13
        ("Interest Rate on Debt", 0.09, "0.0%"),     # B14
        ("Opening Debt", 400000, "#,##0"),           # B15
        ("Opening Cash", 1500000, "#,##0"),          # B16
        ("Marketing Inflation", 0.03, "0.0%"),       # B17  orphan: nothing uses it
    ]
    for i, (label, value, fmt) in enumerate(rows, start=3):
        a.cell(i, 1, label)
        c = a.cell(i, 2, value)
        c.number_format = fmt
        c.fill = INPUT
    a.column_dimensions["A"].width = 28

    # ------------------------------------------------------------ hidden admin sheet
    h = wb.create_sheet("_Admin")
    h["A2"], h["B2"] = "Payroll Tax Factor", 1.15
    h.sheet_state = "hidden"

    # ------------------------------------------------------------ Revenue
    r = wb.create_sheet("Revenue")
    r["A1"] = "Revenue Build"
    r["A1"].font = BOLD
    r["A3"], r["A4"] = "MRR", "Revenue"
    for m in range(1, MONTHS + 1):
        col = L(m + 1)
        r[f"{col}2"] = f"M{m}"
        if m == 1:
            r[f"{col}3"] = "=Assumptions!$B$3"
        else:
            prev = L(m)
            r[f"{col}3"] = f"={prev}3*(1+Assumptions!$B$4-Assumptions!$B$6)"
        r[f"{col}4"] = f"={col}3"
        r[f"{col}3"].number_format = r[f"{col}4"].number_format = "#,##0"

    # ------------------------------------------------------------ P&L
    p = wb.create_sheet("P&L")
    p["A1"] = "Monthly P&L"
    p["A1"].font = BOLD
    labels = {3: "Revenue", 4: "COGS", 5: "Gross Profit", 6: "Headcount", 7: "Payroll",
              8: "Marketing", 9: "Hosting", 10: "Total Opex", 11: "EBITDA", 12: "Tax", 13: "Net Income"}
    for row, label in labels.items():
        p.cell(row, 1, label)
    for m in range(1, MONTHS + 1):
        c = L(m + 1)
        p[f"{c}2"] = f"M{m}"
        p[f"{c}3"] = f"=Revenue!{c}4"
        p[f"{c}4"] = f"={c}3*(1-Assumptions!$B$5)"
        p[f"{c}5"] = f"={c}3-{c}4"
        p[f"{c}6"] = "=Assumptions!$B$7" if m == 1 else f"={L(m)}6+Assumptions!$B$9"
        p[f"{c}7"] = f"={c}6*Assumptions!$B$8*'_Admin'!$B$2"
        p[f"{c}8"] = f"={c}3*Assumptions!$B$10"
        p[f"{c}9"] = f"={c}3*0.05"
        p[f"{c}10"] = f"=SUM({c}7:{c}9)"
        p[f"{c}11"] = f"={c}5-{c}10"
        p[f"{c}12"] = f"=MAX(0,{c}11*Assumptions!$B$11)"
        p[f"{c}13"] = f"={c}11-{c}12"
        for row in range(3, 14):
            p[f"{c}{row}"].number_format = "#,##0"
    p["S5"] = "=S3+S4"  # formula drift: should be =S3-S4
    p["X8"] = 41000      # hardcoded override in a row of formulas

    # ------------------------------------------------------------ DCF (annual)
    d = wb.create_sheet("DCF")
    d["A1"] = "Discounted Cash Flow"
    d["A1"].font = BOLD
    dl = {3: "Annual Revenue", 4: "Annual EBITDA", 5: "Interest Expense", 6: "Closing Debt",
          7: "Taxes", 8: "Free Cash Flow", 9: "Discount Factor", 10: "PV of FCF",
          12: "Terminal Value", 13: "PV of Terminal Value", 14: "Enterprise Value",
          15: "Equity Value", 16: "Valuation"}
    for row, label in dl.items():
        d.cell(row, 1, label)
    for y in range(1, 4):
        c = L(y + 1)
        first, last = L(2 + (y - 1) * 12), L(1 + y * 12)
        d[f"{c}2"] = f"Year {y}"
        d[f"{c}3"] = f"=SUM('P&L'!{first}3:{last}3)"
        d[f"{c}4"] = f"=SUM('P&L'!{first}11:{last}11)"
        # Circular: interest depends on closing debt, which depends on interest.
        d[f"{c}5"] = f"={c}6*Assumptions!$B$14"
        opening = "Assumptions!$B$15" if y == 1 else f"{L(y)}6"
        d[f"{c}6"] = f"={opening}+MAX(0,-({c}4-{c}5))"
        d[f"{c}7"] = f"=MAX(0,({c}4-{c}5)*Assumptions!$B$11)"
        d[f"{c}8"] = f"={c}4-{c}5-{c}7"
        d[f"{c}9"] = "=1/(1+Assumptions!$B$12)" if y == 1 else f"={L(y)}9/(1+Assumptions!$B$12)"
        d[f"{c}10"] = f"={c}8*{c}9"
    d["B12"] = "=D8*(1+Assumptions!$B$13)/(Assumptions!$B$12-Assumptions!$B$13)"
    d["B13"] = "=B12*D9"
    d["B14"] = "=SUM(B10:D10)+B13"
    d["B15"] = "=B14-D6+Assumptions!$B$16"
    d["B16"] = "=B15*1.12"  # hardcoded "control premium"
    for row in range(3, 17):
        for y in range(1, 4):
            d[f"{L(y + 1)}{row}"].number_format = "$#,##0"
    d["B9"].number_format = d["C9"].number_format = d["D9"].number_format = "0.000"

    # ------------------------------------------------------------ Summary
    s = wb.create_sheet("Summary")
    s["A1"] = "Investor Summary"
    s["A1"].font = BOLD
    s["A3"], s["B3"] = "Valuation", "=DCF!B16"
    s["A4"], s["B4"] = "Year 3 Revenue", "=DCF!D3"
    s["A5"], s["B5"] = "Year 3 EBITDA", "=DCF!D4"
    s["A6"], s["B6"] = "Ending Headcount", "=ROUND('P&L'!AK6,0)"
    s["A7"], s["B7"] = "Month 36 MRR", "=Revenue!AK3"
    s["A8"], s["B8"] = "Check Total", "=SUM(B3:B8)"  # circular: includes itself
    for row in range(3, 9):
        s[f"B{row}"].number_format = "$#,##0"
    s["B6"].number_format = "0"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
