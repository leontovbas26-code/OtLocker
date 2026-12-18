"""Image File Execution Options and silent-process-exit load points."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult
from ..registry import HKEY_LOCAL_MACHINE, multi_string, stringify
from .common import child_key, join_details, non_empty_values, value_entry

NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"
IFEO = NT_CV + r"\Image File Execution Options"
EXECUTABLE_VALUES = {
    "debugger",
    "verifierdlls",
    "monitorprocess",
    "dllstring",
    "dllname",
    "filterfullpath",
    "commandline",
}


def collect_ifeo(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, IFEO, "ifeo", software=True):
        for app_name in located.key.subkeys:
            app = child_key(ctx.reader, located, app_name, "ifeo")
            if app is not None:
                _scan_tree(ctx, result, app, app_name, depth=0)
    # A few systems expose a separate global SilentProcessExit key.
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE,
        NT_CV + r"\SilentProcessExit",
        "ifeo",
        software=True,
    ):
        _scan_tree(ctx, result, located, "Global SilentProcessExit", depth=0)
    # AeDebug is a conditional debugger launched after an application crash.
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE, NT_CV + r"\AeDebug", "ifeo", software=True
    ):
        _scan_tree(ctx, result, located, "AeDebug", depth=0)
    return result


def _scan_tree(ctx: ScanContext, result: CollectorResult, located, label: str, depth: int) -> None:
    if depth > 4:
        return
    global_flags = located.key.value("GlobalFlag")
    reporting_mode = located.key.value("ReportingMode")
    for value in non_empty_values(located.key):
        normalized = value.name.casefold()
        if normalized in EXECUTABLE_VALUES:
            items = multi_string(value.data) if normalized == "verifierdlls" else [stringify(value.data)]
            for index, item in enumerate(items, 1):
                if not item:
                    continue
                result.entries.append(
                    value_entry(
                        "ifeo",
                        located,
                        value,
                        name=f"{label}\\{value.name}" + (f"[{index}]" if len(items) > 1 else ""),
                        command=item,
                        details=join_details(
                            "IFEO; запуск условный, при обращении к образу",
                            "GlobalFlag=" + stringify(global_flags.data) if global_flags else "",
                            "ReportingMode=" + stringify(reporting_mode.data) if reporting_mode else "",
                        ),
                        autostart=None,
                    )
                )
        elif normalized == "globalflag":
            result.entries.append(
                value_entry(
                    "ifeo",
                    located,
                    value,
                    name=f"{label}\\GlobalFlag",
                    details="Флаг IFEO; сам по себе не является командой запуска",
                    autostart=None,
                )
            )
    for subkey_name in located.key.subkeys:
        child = child_key(ctx.reader, located, subkey_name, "ifeo")
        if child is not None:
            _scan_tree(ctx, result, child, label + "\\" + subkey_name, depth + 1)
