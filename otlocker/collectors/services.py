"""Enumerate Win32 services and kernel/file-system drivers from the registry."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult, Entry
from ..registry import HKEY_LOCAL_MACHINE, stringify
from .common import child_key, join_details

SERVICES = r"SYSTEM\CurrentControlSet\Services"

START_MODES = {
    0: "Загрузка ядра (boot)",
    1: "Системный запуск",
    2: "Автоматически",
    3: "Вручную",
    4: "Отключено",
}

SERVICE_KERNEL_DRIVER = 0x01
SERVICE_FILE_SYSTEM_DRIVER = 0x02
SERVICE_ADAPTER = 0x04
SERVICE_RECOGNIZER_DRIVER = 0x08
SERVICE_WIN32_OWN_PROCESS = 0x10
SERVICE_WIN32_SHARE_PROCESS = 0x20
SERVICE_INTERACTIVE_PROCESS = 0x100


def collect_services(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for located in ctx.reader.read(HKEY_LOCAL_MACHINE, SERVICES, "services"):
        for service_name in located.key.subkeys:
            service = child_key(ctx.reader, located, service_name, "services")
            if service is None:
                continue
            _append_service(ctx, result, service, service_name)
    return result


def _append_service(ctx: ScanContext, result: CollectorResult, service, name: str) -> None:
    key = service.key
    type_value = key.value("Type")
    start_value = key.value("Start")
    image_value = key.value("ImagePath")
    display_value = key.value("DisplayName")

    service_type = _as_int(type_value.data) if type_value else 0
    image_path = stringify(image_value.data) if image_value else ""
    is_driver = bool(
        service_type
        & (
            SERVICE_KERNEL_DRIVER
            | SERVICE_FILE_SYSTEM_DRIVER
            | SERVICE_ADAPTER
            | SERVICE_RECOGNIZER_DRIVER
        )
    ) or (
        not service_type
        and image_path.casefold().split(" ", 1)[0].strip('"').endswith(".sys")
    )
    category = "drivers" if is_driver else "services"

    service_dll = ""
    for subkey_name in key.subkeys:
        if subkey_name.casefold() != "parameters":
            continue
        parameters = child_key(ctx.reader, service, subkey_name, category)
        if parameters is None:
            continue
        dll_value = parameters.key.value("ServiceDll")
        if dll_value is not None:
            service_dll = stringify(dll_value.data)
        break
    if not service_dll:
        direct_dll = key.value("ServiceDll")
        if direct_dll is not None:
            service_dll = stringify(direct_dll.data)

    start = _as_int(start_value.data) if start_value else -1
    status = START_MODES.get(start, "Режим запуска не указан")
    delayed = key.value("DelayedAutoStart")
    if start == 2 and delayed and _as_int(delayed.data):
        status += " (отложенный)"

    if is_driver:
        if service_type & SERVICE_FILE_SYSTEM_DRIVER:
            kind = "Драйвер файловой системы"
        else:
            kind = "Драйвер ядра"
    elif service_type & SERVICE_WIN32_SHARE_PROCESS:
        kind = "Служба Win32 (shared process)"
    elif service_type & SERVICE_WIN32_OWN_PROCESS:
        kind = "Служба Win32 (own process)"
    else:
        kind = "Служба Win32"

    command = image_path or service_dll or "(путь к исполняемому файлу не указан)"
    details = join_details(
        f"Имя службы: {name}",
        f"Type=0x{service_type:X}" if type_value else "Type не задан",
        f"ServiceDll={service_dll}" if service_dll and image_path else "",
        "Interactive" if service_type & SERVICE_INTERACTIVE_PROCESS else "",
    )
    result.entries.append(
        Entry(
            category=category,
            name=stringify(display_value.data) if display_value else name,
            command=command,
            location=service.location,
            kind=kind,
            status=status,
            details=details,
            scope=service.scope,
            view=service.view,
            autostart=(start in (0, 1, 2)) if start >= 0 else None,
        )
    )


def _as_int(data: object) -> int:
    try:
        return int(data)
    except (TypeError, ValueError):
        return 0
