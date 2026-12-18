"""System-level load points: cmd, AppInit, boot execute, LSA and others."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult, Entry
from ..registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    display_value_name,
    multi_string,
    reg_type_name,
    stringify,
)
from .common import child_key, join_details, non_empty_values, value_entry

NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"
CV = r"Software\Microsoft\Windows\CurrentVersion"
SESSION_MANAGER = r"SYSTEM\CurrentControlSet\Control\Session Manager"
SERVICES = r"SYSTEM\CurrentControlSet\Services"


def collect_system(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    _collect_cmd(ctx, result)
    _collect_appinit(ctx, result)
    _collect_boot_execute(ctx, result)
    _collect_known_dlls(ctx, result)
    _collect_lsa(ctx, result)
    _collect_print_monitors(ctx, result)
    _collect_network(ctx, result)
    _collect_codecs(ctx, result)
    _collect_active_setup(ctx, result)
    _collect_active_sync(ctx, result)
    return result


def _collect_cmd(ctx: ScanContext, result: CollectorResult) -> None:
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for located in ctx.reader.read(
            root, r"Software\Microsoft\Command Processor", "cmd", software=True
        ):
            value = located.key.value("AutoRun")
            if value is None or not stringify(value.data).strip():
                continue
            result.entries.append(
                value_entry(
                    "cmd",
                    located,
                    value,
                    name="cmd.exe AutoRun",
                    details="Выполняется при запуске cmd.exe; cmd /d отключает AutoRun",
                    autostart=None,
                )
            )

    # These are separate from Command Processor AutoRun and are easy to miss.
    for path, value_names, label in (
        (r"SYSTEM\Setup", {"cmdline"}, "SYSTEM\\Setup\\CmdLine"),
        (
            r"SYSTEM\CurrentControlSet\Control\WOW",
            {"cmdline", "wowcmdline"},
            "WOW command line",
        ),
    ):
        for located in ctx.reader.read(HKEY_LOCAL_MACHINE, path, "cmd"):
            for value in non_empty_values(located.key):
                if value.name.casefold() not in value_names:
                    continue
                result.entries.append(
                    value_entry(
                        "cmd",
                        located,
                        value,
                        name=label + "\\" + value.name,
                        details="Отдельная командная строка запуска; условный запуск",
                        autostart=None,
                    )
                )


def _collect_appinit(ctx: ScanContext, result: CollectorResult) -> None:
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE, NT_CV + r"\Windows", "appinit", software=True
    ):
        value = located.key.value("AppInit_DLLs")
        load = located.key.value("LoadAppInit_DLLs")
        required = located.key.value("RequireSignedAppInit_DLLs")
        if value is None or not stringify(value.data).strip():
            continue
        load_enabled = bool(load and _as_int(load.data))
        details = join_details(
            "LoadAppInit_DLLs=" + (stringify(load.data) if load else "не задано"),
            "RequireSignedAppInit_DLLs="
            + (stringify(required.data) if required else "не задано"),
        )
        result.entries.append(
            value_entry(
                "appinit",
                located,
                value,
                name="AppInit_DLLs",
                status="Загрузка включена" if load_enabled else "Загрузка отключена",
                details=details,
                autostart=load_enabled,
            )
        )


def _collect_boot_execute(ctx: ScanContext, result: CollectorResult) -> None:
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE, SESSION_MANAGER, "bootexecute"
    ):
        for value in non_empty_values(located.key):
            if value.name.casefold() not in {"bootexecute", "setupexecute", "execute"}:
                continue
            items = multi_string(value.data)
            if not items:
                items = [stringify(value.data)]
            for index, item in enumerate(items, 1):
                result.entries.append(
                    value_entry(
                        "bootexecute",
                        located,
                        value,
                        name=f"{value.name}[{index}]",
                        command=item,
                        details="Выполняется Session Manager до запуска оболочки",
                    )
                )


def _collect_known_dlls(ctx: ScanContext, result: CollectorResult) -> None:
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE, SESSION_MANAGER + r"\KnownDLLs", "known_dlls"
    ):
        for value in non_empty_values(located.key):
            is_directory = value.name.casefold() in {"dlldirectory", "dlldirectory32"}
            result.entries.append(
                value_entry(
                    "known_dlls",
                    located,
                    value,
                    details=(
                        "Каталог поиска KnownDLLs; не исполняемый файл"
                        if is_directory
                        else "Библиотека KnownDLLs; загрузка зависит от процесса"
                    ),
                    autostart=None,
                )
            )


def _collect_lsa(ctx: ScanContext, result: CollectorResult) -> None:
    path = r"SYSTEM\CurrentControlSet\Control\Lsa"
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, path, "lsa"):
        for value in non_empty_values(located.key):
            if value.name.casefold() not in {
                "authentication packages",
                "notification packages",
                "security packages",
            }:
                continue
            for item in multi_string(value.data):
                result.entries.append(
                    value_entry(
                        "lsa",
                        located,
                        value,
                        name=f"{value.name}: {item}",
                        command=item,
                        details="Пакет безопасности/LSA; загружается LSASS",
                        autostart=None,
                    )
                )


def _collect_print_monitors(ctx: ScanContext, result: CollectorResult) -> None:
    path = r"SYSTEM\CurrentControlSet\Control\Print\Monitors"
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, path, "print"):
        for monitor_name in located.key.subkeys:
            monitor = child_key(ctx.reader, located, monitor_name, "print")
            if monitor is None:
                continue
            driver = monitor.key.value("Driver")
            if driver is None or not stringify(driver.data).strip():
                continue
            result.entries.append(
                value_entry(
                    "print",
                    monitor,
                    driver,
                    name=monitor_name,
                    details="DLL монитора печати; загружается спулером",
                    autostart=None,
                )
            )


def _collect_network(ctx: ScanContext, result: CollectorResult) -> None:
    order_path = r"SYSTEM\CurrentControlSet\Control\NetworkProvider\Order"
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, order_path, "network"):
        order = located.key.value("ProviderOrder")
        if order is None:
            continue
        provider_names: list[str] = []
        for raw_name in multi_string(order.data):
            provider_names.extend(
                part.strip() for part in raw_name.split(",") if part.strip()
            )
        for provider_name in provider_names:
            provider_path = SERVICES + "\\" + provider_name + r"\NetworkProvider"
            providers = ctx.reader.read(HKEY_LOCAL_MACHINE, provider_path, "network")
            if not providers:
                result.entries.append(
                    Entry(
                        category="network",
                        name=provider_name,
                        command=provider_name,
                        location=located.location,
                        kind="NetworkProvider order",
                        details="ProviderOrder; регистрация NetworkProvider не найдена",
                        scope=located.scope,
                        view=located.view,
                        autostart=None,
                    )
                )
            for provider in providers:
                path_value = provider.key.value("ProviderPath")
                class_value = provider.key.value("Class")
                display = provider.key.value("Name")
                command = (
                    stringify(path_value.data)
                    if path_value is not None
                    else provider_name
                )
                result.entries.append(
                    Entry(
                        category="network",
                        name=stringify(display.data) if display else provider_name,
                        command=command,
                        location=provider.location,
                        kind="NetworkProvider",
                        details=join_details(
                            "ProviderOrder",
                            "Class=" + stringify(class_value.data) if class_value else "",
                            "ProviderPath не задан" if path_value is None else "",
                        ),
                        scope=provider.scope,
                        view=provider.view,
                        autostart=None,
                    )
                )

    # Autoruns also decodes these binary catalogs.  We deliberately preserve
    # their presence and size rather than dumping or guessing at binary data.
    winsock_path = SERVICES + r"\WinSock2\Parameters"
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, winsock_path, "network"):
        for value in located.key.values:
            if value.name.casefold() not in {
                "protocol_catalog9",
                "namespace_catalog5",
            }:
                continue
            size = len(value.data) if isinstance(value.data, bytes) else 0
            result.entries.append(
                Entry(
                    category="network",
                    name=value.name,
                    command=f"<бинарный каталог Winsock: {size} байт>",
                    location=located.location,
                    kind=reg_type_name(value.kind),
                    status="Только обнаружение",
                    details="Содержимое каталога не декодировано; нужен отдельный парсер Winsock LSP",
                    scope=located.scope,
                    view=located.view,
                    autostart=None,
                )
            )


def _collect_codecs(ctx: ScanContext, result: CollectorResult) -> None:
    for located in ctx.reader.read(
        HKEY_LOCAL_MACHINE, NT_CV + r"\Drivers32", "codecs", software=True
    ):
        for value in non_empty_values(located.key):
            result.entries.append(
                value_entry(
                    "codecs",
                    located,
                    value,
                    details="Legacy codec/driver; загружается при обращении к медиа",
                    autostart=None,
                )
            )


def _collect_active_setup(ctx: ScanContext, result: CollectorResult) -> None:
    path = r"Software\Microsoft\Active Setup\Installed Components"
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for located in ctx.reader.read(root, path, "active_setup", software=True):
            for component_name in located.key.subkeys:
                component = child_key(
                    ctx.reader, located, component_name, "active_setup"
                )
                if component is None:
                    continue
                stub = component.key.value("StubPath")
                if stub is None or not stringify(stub.data).strip():
                    continue
                display = component.key.value("ComponentName")
                version = component.key.value("Version")
                installed = component.key.value("IsInstalled")
                status = ""
                if installed is not None:
                    status = "Установлен" if _as_int(installed.data) else "Не установлен"
                result.entries.append(
                    value_entry(
                        "active_setup",
                        component,
                        stub,
                        name=stringify(display.data) if display else component_name,
                        status=status,
                        details=join_details(
                            "Active Setup StubPath",
                            "Version=" + stringify(version.data) if version else "",
                        ),
                        autostart=None,
                    )
                )


def _collect_active_sync(ctx: ScanContext, result: CollectorResult) -> None:
    base = r"Software\Microsoft\Windows CE Services"
    for leaf in ("AutoStartOnConnect", "AutoStartOnDisconnect"):
        for located in ctx.reader.read(
            HKEY_LOCAL_MACHINE, base + "\\" + leaf, "run", software=True
        ):
            for value in non_empty_values(located.key):
                result.entries.append(
                    value_entry(
                        "run",
                        located,
                        value,
                        name=leaf + "\\" + display_value_name(value.name),
                        details="ActiveSync/Windows Mobile; "
                        + ("запуск при подключении" if leaf == "AutoStartOnConnect" else "запуск при отключении"),
                        autostart=None,
                    )
                )


def _as_int(data: object) -> int:
    try:
        return int(data)
    except (TypeError, ValueError):
        return 0
