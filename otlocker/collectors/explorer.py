"""Common Explorer and Internet Explorer COM extensibility points."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult, Entry
from ..registry import (
    HKEY_CLASSES_ROOT,
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    RegistryView,
    stringify,
)
from .com import resolve_clsid
from .common import child_key, clsid_from, join_details, non_empty_values

CV = r"Software\Microsoft\Windows\CurrentVersion"
IE = r"Software\Microsoft\Internet Explorer"

VALUE_SPECS = (
    ("explorer", CV + r"\Explorer\ShellServiceObjects", "Shell Service Object"),
    ("explorer", CV + r"\Explorer\SharedTaskScheduler", "Shared Task Scheduler"),
    ("explorer", CV + r"\Explorer\ShellExecuteHooks", "Shell Execute Hook"),
    ("ie", IE + r"\Toolbar\WebBrowser", "Internet Explorer WebBrowser Toolbar"),
    ("ie", IE + r"\Toolbar\Explorer", "Internet Explorer Explorer Toolbar"),
)

SUBKEY_SPECS = (
    ("explorer", CV + r"\Explorer\Browser Helper Objects", "Browser Helper Object"),
    ("ie", IE + r"\Toolbar", "Internet Explorer Toolbar"),
    ("explorer", CV + r"\Explorer\MyComputer\NameSpace", "MyComputer NameSpace"),
    ("explorer", CV + r"\Explorer\RemoteComputer\NameSpace", "RemoteComputer NameSpace"),
    ("explorer", CV + r"\Explorer\ControlPanel\NameSpace", "ControlPanel NameSpace"),
    ("explorer", CV + r"\Explorer\Desktop\NameSpace", "Desktop NameSpace"),
)

CONTEXT_SPECS = (
    r"*\shellex\ContextMenuHandlers",
    r"*\shellex\PropertySheetHandlers",
    r"*\shellex\CopyHookHandlers",
    r"*\shellex\DragDropHandlers",
    r"Directory\shellex\ContextMenuHandlers",
    r"Directory\shellex\CopyHookHandlers",
    r"Directory\Background\shellex\ContextMenuHandlers",
    r"Folder\shellex\ContextMenuHandlers",
    r"Folder\shellex\PropertySheetHandlers",
    r"Folder\shellex\ColumnHandlers",
    r"Folder\shellex\DragDropHandlers",
    r"AllFilesystemObjects\shellex\ContextMenuHandlers",
)


def collect_explorer(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for category, path, label in VALUE_SPECS:
            for located in ctx.reader.read(root, path, category, software=True):
                for value in non_empty_values(located.key):
                    clsid = clsid_from(value.name) or clsid_from(value.data)
                    _append_com_entry(
                        ctx,
                        result,
                        category,
                        located,
                        label,
                        clsid,
                        stringify(value.data),
                        value.name,
                    )

        for category, path, label in SUBKEY_SPECS:
            for located in ctx.reader.read(root, path, category, software=True):
                for subkey_name in located.key.subkeys:
                    child = child_key(ctx.reader, located, subkey_name, category)
                    if child is None:
                        continue
                    default = child.key.value("")
                    description = stringify(default.data) if default else ""
                    clsid = clsid_from(subkey_name) or clsid_from(description)
                    if not clsid:
                        for value in child.key.values:
                            clsid = clsid_from(value.data)
                            if clsid:
                                break
                    _append_com_entry(
                        ctx,
                        result,
                        category,
                        child,
                        label,
                        clsid,
                        description,
                        subkey_name,
                    )
        _collect_ie_extensions(ctx, result, root)
    _collect_context_handlers(ctx, result)
    return result


def _append_com_entry(
    ctx: ScanContext,
    result: CollectorResult,
    category: str,
    located,
    label: str,
    clsid: str,
    description: str,
    fallback_name: str,
) -> None:
    if not clsid:
        # Keep non-standard registrations visible without claiming that a
        # plain description is an executable path.
        if description:
            result.entries.append(
                Entry(
                    category=category,
                    name=fallback_name,
                    command=description,
                    location=located.location,
                    kind=label,
                    details="CLSID не распознан; это может быть описание, а не команда",
                    scope=located.scope,
                    view=located.view,
                    autostart=None,
                )
            )
        return
    resolved = resolve_clsid(
        ctx,
        clsid,
        category,
        RegistryView(located.key.view, located.view),
    )
    result.entries.append(
        Entry(
            category=category,
            name=description or fallback_name or clsid,
            command=resolved.command,
            location=located.location + (" → " + resolved.location if resolved.location else ""),
            kind=resolved.kind,
            status="COM-объект; загрузка условная",
            details=join_details(label, resolved.details, clsid),
            scope=located.scope,
            view=located.view,
            autostart=None,
        )
    )


def _collect_ie_extensions(ctx: ScanContext, result: CollectorResult, root: int) -> None:
    path = IE + r"\Extensions"
    for located in ctx.reader.read(root, path, "ie", software=True):
        for subkey_name in located.key.subkeys:
            extension = child_key(ctx.reader, located, subkey_name, "ie")
            if extension is None:
                continue
            default = extension.key.value("")
            description = stringify(default.data) if default else subkey_name
            handled_clsids: set[str] = set()
            for value in non_empty_values(extension.key):
                normalized = value.name.casefold()
                if normalized in {"exec", "script"}:
                    result.entries.append(
                        Entry(
                            category="ie",
                            name=description + "\\" + value.name,
                            command=stringify(value.data),
                            location=extension.location,
                            kind="Internet Explorer " + value.name,
                            status="Загрузка условная",
                            details="IE Extensions; содержимое не выполняется OtLocker",
                            scope=extension.scope,
                            view=extension.view,
                            autostart=None,
                        )
                    )
                elif normalized in {"clsid", "toolbandclsid"}:
                    clsid = clsid_from(value.data) or clsid_from(value.name)
                    if clsid and clsid.casefold() not in handled_clsids:
                        handled_clsids.add(clsid.casefold())
                        _append_com_entry(
                            ctx,
                            result,
                            "ie",
                            extension,
                            "IE Extensions",
                            clsid,
                            description,
                            subkey_name,
                        )


def _collect_context_handlers(ctx: ScanContext, result: CollectorResult) -> None:
    for path in CONTEXT_SPECS:
        for located in ctx.reader.read(HKEY_CLASSES_ROOT, path, "explorer"):
            for subkey_name in located.key.subkeys:
                handler = child_key(ctx.reader, located, subkey_name, "explorer")
                if handler is None:
                    continue
                default = handler.key.value("")
                description = stringify(default.data) if default else ""
                clsid = (
                    clsid_from(subkey_name)
                    or clsid_from(description)
                )
                if not clsid:
                    for value in handler.key.values:
                        clsid = clsid_from(value.data)
                        if clsid:
                            break
                _append_com_entry(
                    ctx,
                    result,
                    "explorer",
                    handler,
                    "Explorer " + path,
                    clsid,
                    description,
                    subkey_name,
                )
