"""Export the same report payload shown by the executive dashboard."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MONEY = {"spend", "revenue", "cpc", "cpm", "cpa", "cac", "current", "proposed", "change",
         "projected_revenue", "baseline_revenue", "min", "max"}
RATES = {"ctr", "rate", "drop_off", "purchase_rate", "lift", "relative_lift", "ci_low", "ci_high"}
METRICS = {
    "CTR": "Clicks / impressions",
    "CPC": "Spend / clicks",
    "CPM": "Spend / impressions × 1,000",
    "CPA": "Spend / attributed purchase credit",
    "Paid media CAC": "Spend / attributed new-customer credit, where history is complete",
    "ROAS": "Attributed paid revenue / spend; excludes unattributed revenue",
    "Click-to-purchase rate": "Attributed purchase credit / clicks; reporting-period ratio, not a cohort probability",
    "Revenue": "Purchase revenue assigned by the selected model, including unattributed revenue in the total",
    "Funnel": "Unique click journeys, ordered stages, 24-hour conversion window",
    "A/B": "Intent to treat, two-sided Fisher exact p-value and Newcombe-Wilson 95% interval",
    "Spend": "Source-reported grain; N/A for unsupported device/geography filters or incomplete spend",
    "Dates": "UTC dates, start inclusive and end exclusive",
    "Budget": "Last seven observed days; last-touch ROAS; scenario assumptions and experiment holds",
    "N/A": "Missing input, unsupported source grain, or zero denominator",
}


def sheet(book, title, rows):
    page = book.create_sheet(title)
    if not rows:
        page.append(["No rows for this selection"])
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    page.append([key.replace("_", " ").title() for key in fields])
    for row in rows:
        page.append([row.get(field) for field in fields])
        for index, field in enumerate(fields, 1):
            cell = page.cell(page.max_row, index)
            if isinstance(cell.value, str):
                cell.data_type = "s"
            elif field in MONEY:
                cell.number_format = '"$"#,##0.00;[Red]-"$"#,##0.00'
            elif field in RATES:
                cell.number_format = "0.00%"
            elif field == "roas":
                cell.number_format = '0.00"x"'
    for cell in page[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="142D31")
        cell.alignment = Alignment(wrap_text=True)
    page.freeze_panes = "B2"
    page.auto_filter.ref = page.dimensions
    page.row_dimensions[1].height = 30
    for index, field in enumerate(fields, 1):
        length = max(len(str(row.get(field, ""))) for row in rows)
        page.column_dimensions[get_column_letter(index)].width = min(62, max(14, len(field) + 3, length + 2))


def workbook(report):
    book = Workbook()
    book.remove(book.active)
    metadata = report["filters"] | dict(currency=report["source"]["currency"],
               data="Synthetic demo" if report["source"]["synthetic"] else "Provided dataset",
               lookback_days=report["source"]["lookback_days"])
    sheet(book, "Executive summary", [metadata | report["summary"] | report["coverage"]])
    for key, title in (("campaigns", "Campaigns"), ("channels", "Channels"), ("devices", "Devices"),
                       ("geographies", "Geographies"), ("trend", "Daily trend"), ("attribution", "Attribution"),
                       ("reconciliation", "Reconciliation")):
        sheet(book, title, report[key])
    sheet(book, "Funnel", report["funnel"]["stages"])
    sheet(book, "Funnel by segment", [
        dict(dimension=group["dimension"], segment=group["segment"], identified=group["identified"]) | row
        for group in report["funnel_groups"] for row in group["stages"]
    ])
    sheet(book, "Experiments", [
        {key: value for key, value in test.items() if key not in {"arms", "interval"}} | arm |
        dict(ci_low=(test["interval"] or (None, None))[0], ci_high=(test["interval"] or (None, None))[1])
        for test in report["experiments"] for arm in test["arms"]
    ])
    plan = report["budget"] or {}
    sheet(book, "Budget scenarios", [
        dict(scenario=scenario["name"], assumption=plan["assumptions"]) | row
        for scenario in plan.get("scenarios", []) for row in scenario["rows"]
    ] or ([dict(status=plan["error"])] if "error" in plan else []))
    sheet(book, "Definitions", [dict(metric=key, definition=value) for key, value in METRICS.items()])
    output = BytesIO()
    book.save(output)
    return output.getvalue()
