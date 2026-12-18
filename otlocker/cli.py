"""Command-line and GUI entry points."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .categories import CATEGORIES
from .exporters import export_report
from .scanner import scan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="otlocker",
        description="OtLocker — read-only инвентаризация автозагрузки Windows.",
    )
    parser.add_argument("--cli", action="store_true", help="сканировать без графического интерфейса")
    parser.add_argument("--export", metavar="PATH", help="сохранить отчёт в .json или .csv и выйти")
    parser.add_argument("--format", choices=("json", "csv"), help="явно указать формат экспорта")
    parser.add_argument("--quiet", action="store_true", help="не печатать каждую запись в CLI")
    parser.add_argument("--list-categories", action="store_true", help="показать категории и выйти")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_categories:
        for category in CATEGORIES:
            print(f"{category.id:15} {category.title}: {category.description}")
        return 0
    if not args.cli and not args.export:
        try:
            from .gui import run_gui
        except ImportError as exc:
            print(f"Не удалось запустить GUI: {exc}", file=sys.stderr)
            return 2
        run_gui()
        return 0

    report = scan()
    if not args.quiet:
        for entry in report.entries:
            print(f"[{entry.category}] {entry.name}")
            print(f"  Команда: {entry.command}")
            print(f"  Где:     {entry.location}")
            if entry.status:
                print(f"  Статус:  {entry.status}")
            if entry.details:
                print(f"  Детали:  {entry.details}")
    for issue in report.issues:
        print(f"[{issue.severity}] [{issue.category}] {issue.message}", file=sys.stderr)
    print(
        f"OtLocker: {len(report.entries)} записей, {len(report.issues)} ошибок/предупреждений; "
        "режим только чтения.",
        file=sys.stderr if report.issues else sys.stdout,
    )
    if args.export:
        try:
            path = export_report(report, args.export, args.format)
        except (OSError, ValueError) as exc:
            print(f"Не удалось сохранить отчёт: {exc}", file=sys.stderr)
            return 2
        print(f"Отчёт сохранён: {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
