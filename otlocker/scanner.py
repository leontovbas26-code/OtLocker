"""Scan orchestration.  Every collector is read-only."""

from __future__ import annotations

import getpass
import os
import platform
from collections.abc import Callable

from .categories import CATEGORIES, LIMITATIONS
from .context import ScanContext, windows_system_root
from .collectors.explorer import collect_explorer
from .collectors.group_policy import collect_group_policy
from .collectors.ifeo import collect_ifeo
from .collectors.run_keys import collect_run_keys
from .collectors.services import collect_services
from .collectors.startup import collect_startup
from .collectors.system import collect_system
from .collectors.tasks import collect_tasks
from .collectors.wmi import collect_wmi
from .collectors.winlogon import collect_winlogon
from .host import group_policy_directories, startup_directories
from .models import Entry, ScanIssue, ScanReport
from .registry import RegistryReader, WinregBackend, default_software_views

Collector = Callable[[ScanContext], object]

COLLECTORS = (
    collect_run_keys,
    collect_winlogon,
    collect_system,
    collect_services,
    collect_tasks,
    collect_startup,
    collect_group_policy,
    collect_ifeo,
    collect_explorer,
    collect_wmi,
)


def build_context(backend=None) -> ScanContext:
    issues: list[ScanIssue] = []
    backend = backend or WinregBackend()
    reader = RegistryReader(backend, issues, default_software_views())
    system_root = windows_system_root()
    return ScanContext(
        reader=reader,
        issues=issues,
        system_root=system_root,
        startup_directories=startup_directories(system_root),
        group_policy_directories=group_policy_directories(system_root),
    )


def scan(backend=None) -> ScanReport:
    ctx = build_context(backend)
    if not getattr(ctx.reader.backend, "available", True):
        ctx.issues.append(
            ScanIssue(
                "general",
                "OtLocker читает Windows Registry; запустите программу на Windows 10/11.",
                "error",
            )
        )
        return _report(ctx, [])
    return scan_context(ctx)


def scan_context(ctx: ScanContext) -> ScanReport:
    entries: list[Entry] = []
    for collector in COLLECTORS:
        try:
            result = collector(ctx)
            entries.extend(result.entries)
            ctx.issues.extend(result.issues)
        except Exception as exc:  # keep one broken optional source from hiding others
            ctx.issues.append(
                ScanIssue(
                    "general",
                    f"Коллектор {collector.__name__} завершился с ошибкой: "
                    f"{type(exc).__name__}: {exc}",
                    "error",
                )
            )
    return _report(ctx, entries)


def _report(ctx: ScanContext, entries: list[Entry]) -> ScanReport:
    unique_entries: list[Entry] = []
    seen_entries: set[tuple] = set()
    for entry in entries:
        identity = (
            tuple(sorted(entry.to_dict().items())),
            entry.registry_root,
            entry.registry_path.casefold(),
            entry.registry_value_name.casefold(),
            entry.registry_view,
            entry.registry_kind,
            entry.registry_data_sha256,
        )
        if identity in seen_entries:
            continue
        seen_entries.add(identity)
        unique_entries.append(entry)

    order = {category.id: index for index, category in enumerate(CATEGORIES)}
    unique_entries.sort(
        key=lambda entry: (
            order.get(entry.category, 999),
            entry.name.casefold(),
            entry.command.casefold(),
            entry.location.casefold(),
        )
    )

    unique_issues: list[ScanIssue] = []
    seen_issues: set[tuple[str, str, str]] = set()
    for issue in ctx.issues:
        identity = (issue.category, issue.message, issue.severity)
        if identity in seen_issues:
            continue
        seen_issues.add(identity)
        unique_issues.append(issue)

    try:
        user = getpass.getuser()
    except Exception:
        user = os.environ.get("USERNAME", "")
    return ScanReport(
        entries=unique_entries,
        issues=unique_issues,
        computer=os.environ.get("COMPUTERNAME") or platform.node(),
        user=user,
        platform=" ".join(
            part
            for part in (
                platform.system(),
                platform.release(),
                platform.version(),
                platform.machine(),
            )
            if part
        ),
        limitations=list(LIMITATIONS),
    )
