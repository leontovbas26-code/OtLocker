"""Run/RunOnce family of registry autostart locations."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult
from ..registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    display_value_name,
    multi_string,
    stringify,
)
from .common import child_key, non_empty_values, value_entry

CV = r"Software\Microsoft\Windows\CurrentVersion"
NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"

# category, registry path, optional allowed value names
SPECS = (
    ("run", CV + r"\Run", None),
    ("run", CV + r"\RunEx", None),
    ("run", CV + r"\RunServices", None),
    ("run", CV + r"\Policies\Explorer\Run", None),
    ("run", NT_CV + r"\Windows", frozenset({"load", "run"})),
    ("runonce", CV + r"\RunOnce", None),
    ("runonce", CV + r"\RunServicesOnce", None),
    ("runonce", CV + r"\RunOnceEx", None),
    # Terminal Server maintains install-time shadow copies of these keys.
    ("run", NT_CV + r"\Terminal Server\Install" + "\\" + CV + r"\Run", None),
    ("runonce", NT_CV + r"\Terminal Server\Install" + "\\" + CV + r"\RunOnce", None),
    ("runonce", NT_CV + r"\Terminal Server\Install" + "\\" + CV + r"\RunOnceEx", None),
)


def collect_run_keys(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for category, path, allowed in SPECS:
            for located in ctx.reader.read(root, path, category, software=True):
                for value in non_empty_values(located.key):
                    if allowed is not None and value.name.casefold() not in allowed:
                        continue
                    detail_parts: list[str] = []
                    if "terminal server\\install" in path.casefold():
                        detail_parts.append(
                            "Terminal Server install shadow; проверьте также активный ключ"
                        )
                    if category == "runonce" and value.name.startswith("!"):
                        detail_parts.append("Значение удаляется после выполнения команды")
                    elif category == "runonce" and value.name.startswith("*"):
                        detail_parts.append("Запуск разрешён даже в безопасном режиме")
                    details = "; ".join(detail_parts)
                    result.entries.append(
                        value_entry(
                            category,
                            located,
                            value,
                            details=details,
                        )
                    )

                if path.casefold().endswith("\\runonceex"):
                    _collect_runonceex_children(ctx, result, located, category)
    _collect_terminal_server_startup(ctx, result)
    return result


def _collect_terminal_server_startup(ctx: ScanContext, result: CollectorResult) -> None:
    """RDP and Citrix can launch programs when a remote session starts."""

    for path, label in (
        (r"SYSTEM\CurrentControlSet\Control\Terminal Server\Wds\rdpwd", "RDP"),
        (r"SYSTEM\CurrentControlSet\Control\Terminal Server\Wds\icawd", "Citrix"),
    ):
        for located in ctx.reader.read(HKEY_LOCAL_MACHINE, path, "run"):
            sources = []
            direct = located.key.value("StartupPrograms")
            if direct is not None:
                sources.append((located, direct))
            for subkey_name in located.key.subkeys:
                if subkey_name.casefold() != "startupprograms":
                    continue
                child = child_key(ctx.reader, located, subkey_name, "run")
                if child is not None:
                    sources.extend((child, value) for value in non_empty_values(child.key))
            for source, value in sources:
                if not stringify(value.data).strip():
                    continue
                items: list[str] = []
                for raw in multi_string(value.data):
                    items.extend(part.strip() for part in raw.split(",") if part.strip())
                for index, item in enumerate(items, 1):
                    result.entries.append(
                        value_entry(
                            "run",
                            source,
                            value,
                            name=f"{label} StartupPrograms[{index}]",
                            command=item,
                            details=label + " remote-session startup; запуск условный",
                            autostart=None,
                        )
                    )


def _collect_runonceex_children(
    ctx: ScanContext,
    result: CollectorResult,
    parent,
    category: str,
) -> None:
    # RunOnceEx stores commands in numbered/named child keys.  Walk a small
    # bounded tree because some installations add another grouping level.
    queue = [parent]
    visited: set[tuple[int, str, int]] = set()
    while queue:
        current = queue.pop(0)
        identity = (
            current.key.root,
            current.key.path.casefold(),
            current.key.view,
        )
        if identity in visited:
            continue
        visited.add(identity)
        for subkey_name in current.key.subkeys:
            child = child_key(ctx.reader, current, subkey_name, category)
            if child is None:
                continue
            queue.append(child)
            for value in non_empty_values(child.key):
                details = "RunOnceEx"
                if value.name.casefold() == "dllname":
                    details += "; DLL-обработчик RunOnceEx"
                result.entries.append(
                    value_entry(
                        category,
                        child,
                        value,
                        name=f"{subkey_name}\\{display_value_name(value.name)}",
                        details=details,
                    )
                )
            # Avoid unbounded traversal on a damaged or linked registry tree.
            if len(visited) >= 256:
                return
