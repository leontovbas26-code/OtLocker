"""Winlogon, LogonUI and credential-provider load points."""

from __future__ import annotations

from ..context import ScanContext
from ..models import CollectorResult, Entry
from ..registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    display_value_name,
    RegistryView,
    stringify,
)
from .com import resolve_clsid
from .common import child_key, clsid_from, join_details, non_empty_values, value_entry

NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"
CV = r"Software\Microsoft\Windows\CurrentVersion"

WINLOGON_VALUES = {
    "shell": ("winlogon", "Shell"),
    "userinit": ("winlogon", "Userinit"),
    "ginadll": ("winlogon", "GinaDLL (legacy)"),
    "appsetup": ("winlogon", "AppSetup"),
    "vmapplet": ("winlogon", "VMApplet"),
    "taskman": ("winlogon", "Taskman"),
    "iconservicelib": ("winlogon", "IconServiceLib"),
    "uihost": ("logonui", "LogonUI UIHost"),
    "logonui": ("logonui", "LogonUI"),
    "cmdline": ("cmd", "Winlogon CmdLine"),
}


def collect_winlogon(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    for root in (HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER):
        for located in ctx.reader.read(
            root, NT_CV + r"\Winlogon", "winlogon", software=True
        ):
            for value in non_empty_values(located.key):
                mapped = WINLOGON_VALUES.get(value.name.casefold())
                if mapped is None:
                    continue
                category, label = mapped
                details = label
                if value.name.casefold() == "ginadll":
                    details += "; на современных версиях Windows может игнорироваться"
                result.entries.append(
                    value_entry(
                        category,
                        located,
                        value,
                        name=label,
                        details=details,
                        autostart=None if category in {"logonui", "cmd"} else True,
                    )
                )
            _collect_notify(ctx, result, located)
            _collect_gp_extensions(ctx, result, located)
            _collect_alternate_shells(ctx, result, located)

        for located in ctx.reader.read(
            root,
            CV + r"\Policies\System",
            "winlogon",
            software=True,
        ):
            for value in non_empty_values(located.key):
                if value.name.casefold() == "shell":
                    result.entries.append(
                        value_entry(
                            "winlogon",
                            located,
                            value,
                            name="Policy Shell",
                            details="Shell задан политикой",
                        )
                    )

        _collect_logon_ui(ctx, result, root)
        _collect_credential_providers(ctx, result, root)
    return result


def _collect_notify(ctx: ScanContext, result: CollectorResult, parent) -> None:
    for notify_name in parent.key.subkeys:
        if notify_name.casefold() != "notify":
            continue
        notify = child_key(ctx.reader, parent, notify_name, "winlogon")
        if notify is None:
            continue
        direct_dll = notify.key.value("DLLName")
        if direct_dll is not None and stringify(direct_dll.data).strip():
            result.entries.append(
                value_entry(
                    "winlogon",
                    notify,
                    direct_dll,
                    name="Notify\\DLLName",
                    details="Winlogon notification DLL",
                    autostart=None,
                )
            )
        for handler_name in notify.key.subkeys:
            handler = child_key(ctx.reader, notify, handler_name, "winlogon")
            if handler is None:
                continue
            dll = handler.key.value("DLLName")
            if dll is not None and stringify(dll.data).strip():
                result.entries.append(
                    value_entry(
                        "winlogon",
                        handler,
                        dll,
                        name=f"Notify\\{handler_name}",
                        details="Winlogon notification DLL",
                        autostart=None,
                    )
                )
                continue
            default = handler.key.value("")
            if default is not None and stringify(default.data).lower().endswith(".dll"):
                result.entries.append(
                    value_entry(
                        "winlogon",
                        handler,
                        default,
                        name=f"Notify\\{handler_name}",
                        details="Winlogon notification DLL",
                        autostart=None,
                    )
                )


def _collect_gp_extensions(ctx: ScanContext, result: CollectorResult, parent) -> None:
    for subkey_name in parent.key.subkeys:
        if subkey_name.casefold() != "gpextensions":
            continue
        extensions = child_key(ctx.reader, parent, subkey_name, "winlogon")
        if extensions is None:
            continue
        direct_dll = extensions.key.value("DllName")
        if direct_dll is not None and stringify(direct_dll.data).strip():
            result.entries.append(
                value_entry(
                    "winlogon",
                    extensions,
                    direct_dll,
                    name="GPExtensions\\DllName",
                    details="Group Policy extension DLL",
                    autostart=None,
                )
            )
        for extension_name in extensions.key.subkeys:
            extension = child_key(ctx.reader, extensions, extension_name, "winlogon")
            if extension is None:
                continue
            dll = extension.key.value("DllName")
            if dll is not None and stringify(dll.data).strip():
                result.entries.append(
                    value_entry(
                        "winlogon",
                        extension,
                        dll,
                        name=f"GPExtensions\\{extension_name}",
                        details="Group Policy extension DLL; загружается Winlogon/Userenv",
                        autostart=None,
                    )
                )


def _collect_alternate_shells(ctx: ScanContext, result: CollectorResult, parent) -> None:
    for alternate_name in parent.key.subkeys:
        if alternate_name.casefold() != "alternateshells":
            continue
        alternate = child_key(ctx.reader, parent, alternate_name, "winlogon")
        if alternate is None:
            continue
        for available_name in alternate.key.subkeys:
            if available_name.casefold() != "availableshells":
                continue
            available = child_key(ctx.reader, alternate, available_name, "winlogon")
            if available is None:
                continue
            for value in non_empty_values(available.key):
                result.entries.append(
                    value_entry(
                        "winlogon",
                        available,
                        value,
                        name=f"AlternateShells\\AvailableShells\\{value.name}",
                        details="Альтернативная оболочка; запуск условный",
                        autostart=None,
                    )
                )
            for shell_name in available.key.subkeys:
                shell = child_key(ctx.reader, available, shell_name, "winlogon")
                if shell is None:
                    continue
                for value in non_empty_values(shell.key):
                    result.entries.append(
                        value_entry(
                            "winlogon",
                            shell,
                            value,
                            name=f"AlternateShells\\{shell_name}\\{value.name}",
                            details="Альтернативная оболочка; запуск условный",
                            autostart=None,
                        )
                    )


def _collect_logon_ui(ctx: ScanContext, result: CollectorResult, root: int) -> None:
    for base in (CV, NT_CV):
        path = base + r"\Authentication\LogonUI"
        for located in ctx.reader.read(root, path, "logonui", software=True):
            for value in non_empty_values(located.key):
                if value.name.casefold() not in {
                    "uihost",
                    "logonui",
                    "shell",
                    "apppath",
                    "executable",
                }:
                    continue
                result.entries.append(
                    value_entry(
                        "logonui",
                        located,
                        value,
                        name=f"LogonUI\\{display_value_name(value.name)}",
                        details="Компонент экрана входа",
                        autostart=None,
                    )
                )


def _collect_credential_providers(
    ctx: ScanContext, result: CollectorResult, root: int
) -> None:
    for base in (CV + r"\Authentication", NT_CV + r"\Authentication"):
        for leaf, label in (
            ("Credential Providers", "Credential Provider"),
            ("Credential Provider Filters", "Credential Provider Filter"),
            ("PLAP Providers", "PLAP Provider"),
        ):
            for located in ctx.reader.read(
                root, base + "\\" + leaf, "logonui", software=True
            ):
                for subkey_name in located.key.subkeys:
                    provider = child_key(ctx.reader, located, subkey_name, "logonui")
                    if provider is None:
                        continue
                    default = provider.key.value("")
                    description = stringify(default.data) if default else ""
                    clsid = clsid_from(subkey_name) or clsid_from(description)
                    if not clsid:
                        # Some registrations store the CLSID in a named value.
                        for value in provider.key.values:
                            clsid = clsid_from(value.data)
                            if clsid:
                                break
                    if not clsid:
                        continue
                    resolved = resolve_clsid(
                        ctx,
                        clsid,
                        "logonui",
                        RegistryView(provider.key.view, provider.view),
                    )
                    result.entries.append(
                        Entry(
                            category="logonui",
                            name=description or subkey_name,
                            command=resolved.command,
                            location=join_details(provider.location, resolved.location),
                            kind=resolved.kind,
                            status="Загружается LogonUI/CredentialUI",
                            details=join_details(label, resolved.details),
                            scope=provider.scope,
                            view=provider.view,
                            autostart=None,
                        )
                    )
