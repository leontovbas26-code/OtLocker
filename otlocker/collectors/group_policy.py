"""Group Policy logon/startup scripts and local script directories."""

from __future__ import annotations

import ntpath
import os
from pathlib import Path

from ..context import DirectorySource, ScanContext
from ..models import CollectorResult, Entry, ScanIssue
from ..registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    multi_string,
    stringify,
)
from .common import join_details, walk_children

CV = r"Software\Microsoft\Windows\CurrentVersion"
SCRIPT_BASE = CV + r"\Group Policy\Scripts"
POLICY_SCRIPT_BASE = r"Software\Policies\Microsoft\Windows\System\Scripts"


def collect_group_policy(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for base in (SCRIPT_BASE, POLICY_SCRIPT_BASE):
            for located in ctx.reader.read(root, base, "group_policy", software=True):
                keys = [located]
                keys.extend(walk_children(ctx.reader, located, "group_policy", max_depth=5))
                for key in keys:
                    _append_script_key(result, key, located)
    _collect_user_init_logon_script(ctx, result)
    for source in ctx.group_policy_directories:
        _scan_script_folder(result, source)
    return result


def _collect_user_init_logon_script(ctx: ScanContext, result: CollectorResult) -> None:
    for located in ctx.reader.read(
        HKEY_CURRENT_USER, "Environment", "group_policy"
    ):
        value = located.key.value("UserInitMprLogonScript")
        if value is None or not stringify(value.data).strip():
            continue
        result.entries.append(
            Entry(
                category="group_policy",
                name="UserInitMprLogonScript",
                command=stringify(value.data),
                location=located.location,
                kind="Environment logon script",
                details="Скрипт входа через UserInit/MPR",
                scope=located.scope,
                view=located.view,
                autostart=None,
            )
        )


def _append_script_key(result: CollectorResult, key, base) -> None:
    script_value = None
    for candidate in (
        "Script",
        "PSScripts",
        "Command",
        "LogonScript",
        "LogoffScript",
        "StartupScript",
        "ShutdownScript",
    ):
        script_value = key.key.value(candidate)
        if script_value is not None and stringify(script_value.data).strip():
            break
    if script_value is None or not stringify(script_value.data).strip():
        return

    parameters = key.key.value("Parameters")
    file_system_path = key.key.value("FileSysPath")
    display_name = key.key.value("DisplayName")
    enabled = key.key.value("Enabled")
    scripts = multi_string(script_value.data) or [stringify(script_value.data)]
    base_path = stringify(file_system_path.data) if file_system_path else ""
    params = stringify(parameters.data) if parameters else ""
    relative = key.key.path[len(base.key.path) :].lstrip("\\")

    for script in scripts:
        command = script
        if base_path and not ntpath.isabs(script):
            command = ntpath.join(base_path, script)
        if params:
            command += " " + params
        status = ""
        if enabled is not None:
            status = "Включен" if _as_int(enabled.data) else "Отключен"
        result.entries.append(
            Entry(
                category="group_policy",
                name=stringify(display_name.data) if display_name else (script or relative),
                command=command,
                location=key.location,
                kind="Group Policy script",
                status=status,
                details=join_details(
                    "Group Policy\\" + relative,
                    "FileSysPath=" + base_path if base_path else "",
                ),
                scope=key.scope,
                view=key.view,
                autostart=None if enabled is not None and not _as_int(enabled.data) else True,
            )
        )


def _scan_script_folder(result: CollectorResult, source: DirectorySource) -> None:
    if not source.path.exists():
        return

    def onerror(exc: OSError) -> None:
        result.issues.append(
            ScanIssue("group_policy", f"Не удалось обойти {source.path}: {exc}", "error")
        )

    for root, dirs, files in os.walk(source.path, onerror=onerror, followlinks=False):
        dirs.sort()
        for filename in sorted(files):
            path = Path(root) / filename
            result.entries.append(
                Entry(
                    category="group_policy",
                    name=filename,
                    command=str(path),
                    location=str(source.path),
                    kind="Group Policy script file",
                    status="Файл скрипта",
                    details=source.kind,
                    scope=source.scope,
                    autostart=None,
                )
            )


def _as_int(data: object) -> int:
    try:
        return int(data)
    except (TypeError, ValueError):
        return 0
