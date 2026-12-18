"""Optional read-only WMI event-subscription inventory via Windows WMIC."""

from __future__ import annotations

import csv
import io
import locale
import subprocess

from ..context import ScanContext
from ..models import CollectorResult, Entry, ScanIssue


def collect_wmi(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    queries = (
        ("__EventFilter", "Name,Query,QueryLanguage", "filter"),
        (
            "CommandLineEventConsumer",
            "Name,CommandLineTemplate,ExecutablePath",
            "command",
        ),
        (
            "ActiveScriptEventConsumer",
            "Name,ScriptText,ScriptingEngine",
            "script",
        ),
        ("__FilterToConsumerBinding", "Filter,Consumer", "binding"),
    )
    for class_name, properties, kind in queries:
        rows = _query(ctx, result, class_name, properties)
        if rows is None:
            # Continue with the other classes: one unavailable class must not
            # hide consumers or bindings that are still readable.
            continue
        for row in rows:
            _append_row(result, kind, row)
    return result


def _query(
    ctx: ScanContext,
    result: CollectorResult,
    class_name: str,
    properties: str,
) -> list[dict[str, str]] | None:
    executable = str(ctx.system_root / "System32" / "wbem" / "wmic.exe")
    args = [
        executable,
        "/namespace:\\\\root\\subscription",
        "path",
        class_name,
        "get",
        properties,
        "/format:csv",
    ]
    try:
        completed = ctx.command_runner(args, timeout=ctx.command_timeout)
    except FileNotFoundError:
        result.issues.append(
            ScanIssue(
                "wmi",
                "WMIC не найден; WMI-подписки не сканированы. "
                "Это read-only ограничение, а не ошибка автозагрузки.",
                "info",
            )
        )
        return None
    except (OSError, subprocess.TimeoutExpired) as exc:
        result.issues.append(
            ScanIssue("wmi", f"Не удалось запросить WMI {class_name}: {exc}", "error")
        )
        return None

    stdout = _decode(completed.stdout)
    stderr = _decode(completed.stderr)
    if completed.returncode != 0:
        result.issues.append(
            ScanIssue(
                "wmi",
                f"WMIC {class_name} вернул код {completed.returncode}: "
                + (stderr.strip()[:500] or stdout.strip()[:500]),
                "error",
            )
        )
        return None
    try:
        text = stdout.replace("\r\n", "\n").replace("\r", "\n")
        return [
            {str(key): str(value) for key, value in row.items() if key is not None}
            for row in csv.DictReader(io.StringIO(text))
            if any(str(value).strip() for value in row.values() if value is not None)
        ]
    except (csv.Error, UnicodeError) as exc:
        result.issues.append(
            ScanIssue("wmi", f"Не удалось разобрать ответ WMIC {class_name}: {exc}")
        )
        return None


def _append_row(result: CollectorResult, kind: str, row: dict[str, str]) -> None:
    def get(name: str) -> str:
        wanted = name.casefold()
        for key, value in row.items():
            if key.casefold() == wanted:
                return value.strip()
        return ""

    name = get("Name") or kind
    if kind == "filter":
        command = get("Query") or "(Query не указан)"
        details = "WMI event filter; сам по себе не запускает потребителя"
        entry_kind = "WMI __EventFilter"
        autostart = None
    elif kind == "command":
        command = get("CommandLineTemplate") or get("ExecutablePath") or "(команда не указана)"
        details = "WMI CommandLineEventConsumer; активен только со связкой"
        entry_kind = "WMI CommandLineEventConsumer"
        autostart = None
    elif kind == "script":
        command = get("ScriptText") or "(ScriptText не указан)"
        details = "WMI ActiveScriptEventConsumer; " + get("ScriptingEngine")
        entry_kind = "WMI ActiveScriptEventConsumer"
        autostart = None
    else:
        filter_path = get("Filter")
        consumer_path = get("Consumer")
        name = "WMI binding"
        command = filter_path + " → " + consumer_path
        details = "Связка фильтра и потребителя WMI"
        entry_kind = "WMI __FilterToConsumerBinding"
        autostart = True

    result.entries.append(
        Entry(
            category="wmi",
            name=name,
            command=_short(command),
            location="root\\subscription\\" + entry_kind,
            kind=entry_kind,
            status="Только чтение",
            details=details,
            scope="WMI",
            autostart=autostart,
        )
    )


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:256]:
        return data.decode("utf-16-le", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(locale.getpreferredencoding(False), errors="replace")


def _short(value: str, limit: int = 4000) -> str:
    return value if len(value) <= limit else value[:limit] + "…"
