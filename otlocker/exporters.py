"""JSON and CSV exports for scan reports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import ScanReport

CSV_FIELDS = (
    "category",
    "name",
    "command",
    "location",
    "kind",
    "status",
    "details",
    "scope",
    "view",
    "autostart",
)


def export_report(report: ScanReport, destination: str | Path, fmt: str | None = None) -> Path:
    path = Path(destination)
    selected = (fmt or path.suffix.lstrip(".") or "json").casefold()
    path.parent.mkdir(parents=True, exist_ok=True)
    if selected == "json":
        path.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    elif selected == "csv":
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
            writer.writeheader()
            for entry in report.entries:
                row = entry.to_dict()
                writer.writerow(
                    {field: _csv_cell(row.get(field, "")) for field in CSV_FIELDS}
                )
    else:
        raise ValueError("Поддерживаются только форматы .json и .csv")
    return path


def _csv_cell(value: object) -> object:
    """Prevent spreadsheet formula execution when a report is opened in Excel."""

    if value is None:
        return ""
    if isinstance(value, bool):
        return value
    text = str(value)
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text
