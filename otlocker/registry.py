"""Registry abstraction with read-only collectors and guarded deletion.

The abstraction keeps collectors testable on non-Windows machines. The real
backend uses :mod:`winreg`; tests can supply an in-memory backend instead.
Opening a key for writing exists only in ``delete_value_if_unchanged``.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import sys
from typing import Iterable, Protocol

from .models import ScanIssue
from .registry_data import registry_data_fingerprint

try:  # pragma: no cover - import depends on the host OS
    import winreg as _winreg
except ImportError:  # pragma: no cover - exercised on Linux test hosts
    _winreg = None

HKEY_CLASSES_ROOT = 0x80000000
HKEY_CURRENT_USER = 0x80000001
HKEY_LOCAL_MACHINE = 0x80000002
HKEY_USERS = 0x80000003
KEY_READ = 0x20019
KEY_SET_VALUE = 0x0002
KEY_WOW64_64KEY = 0x0100
KEY_WOW64_32KEY = 0x0200

REG_NONE = 0
REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3
REG_DWORD = 4
REG_MULTI_SZ = 7
REG_QWORD = 11

USER_RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
USER_RUNONCE_PATH = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
_ALLOWED_DELETE_PATHS = frozenset(
    {USER_RUN_PATH.casefold(), USER_RUNONCE_PATH.casefold()}
)
_ALLOWED_DELETE_VIEWS = frozenset({0, KEY_WOW64_64KEY, KEY_WOW64_32KEY})

ROOT_NAMES = {
    HKEY_CLASSES_ROOT: "HKCR",
    HKEY_CURRENT_USER: "HKCU",
    HKEY_LOCAL_MACHINE: "HKLM",
    HKEY_USERS: "HKU",
}

REG_TYPE_NAMES = {
    REG_NONE: "REG_NONE",
    REG_SZ: "REG_SZ",
    REG_EXPAND_SZ: "REG_EXPAND_SZ",
    REG_BINARY: "REG_BINARY",
    REG_DWORD: "REG_DWORD",
    REG_MULTI_SZ: "REG_MULTI_SZ",
    REG_QWORD: "REG_QWORD",
}


class RegistryError(RuntimeError):
    """A registry operation failed."""


class RegistryChangedError(RegistryError):
    """A key/value disappeared or changed before a guarded operation."""


@dataclass(frozen=True, slots=True)
class RegistryValue:
    name: str
    data: object
    kind: int


@dataclass(frozen=True, slots=True)
class RegistryKey:
    root: int
    path: str
    view: int
    values: tuple[RegistryValue, ...] = ()
    subkeys: tuple[str, ...] = ()

    def value(self, name: str) -> RegistryValue | None:
        """Return a value using Windows' case-insensitive name semantics."""

        wanted = name.casefold()
        for value in self.values:
            if value.name.casefold() == wanted:
                return value
        return None

    def data(self, name: str, default: object = None) -> object:
        value = self.value(name)
        return default if value is None else value.data


@dataclass(frozen=True, slots=True)
class RegistryView:
    flag: int
    label: str = ""


DEFAULT_VIEW = RegistryView(0, "")


class RegistryBackend(Protocol):
    def read_key(
        self, root: int, path: str, view: int = 0
    ) -> RegistryKey | None: ...


class WinregBackend:
    """Read keys normally; expose one explicit compare-and-delete operation."""

    available = _winreg is not None

    def read_key(
        self, root: int, path: str, view: int = 0
    ) -> RegistryKey | None:
        if _winreg is None:
            raise RegistryError("Windows Registry API недоступен на этой ОС")

        try:
            with _winreg.OpenKey(root, path, 0, KEY_READ | view) as handle:
                values: list[RegistryValue] = []
                subkeys: list[str] = []
                index = 0
                while True:
                    try:
                        name, data, kind = _winreg.EnumValue(handle, index)
                    except OSError as exc:
                        if getattr(exc, "winerror", None) == 259:  # NO_MORE_ITEMS
                            break
                        raise
                    values.append(RegistryValue(name, data, kind))
                    index += 1

                index = 0
                while True:
                    try:
                        subkeys.append(_winreg.EnumKey(handle, index))
                    except OSError as exc:
                        if getattr(exc, "winerror", None) == 259:  # NO_MORE_ITEMS
                            break
                        raise
                    index += 1

                return RegistryKey(
                    root=root,
                    path=path,
                    view=view,
                    values=tuple(values),
                    subkeys=tuple(subkeys),
                )
        except FileNotFoundError:
            return None
        except OSError as exc:
            # OpenKey reports a missing key as WinError 2 rather than always
            # raising FileNotFoundError on every supported Python version.
            if getattr(exc, "winerror", None) == 2:
                return None
            raise RegistryError(
                f"Не удалось прочитать {root_name(root)}\\{path}: {exc}"
            ) from exc

    def delete_value_if_unchanged(
        self,
        root: int,
        path: str,
        name: str,
        view: int,
        expected_kind: int,
        expected_sha256: str,
    ) -> None:
        """Delete one value only if its type and data still match the snapshot.

        The caller also checks the entry category. This method independently
        enforces the root/path/view allowlist and has no set/create operation.
        """

        if not is_allowed_value_deletion(root, path, view):
            raise RegistryError(
                "Удаление по этому registry-пути запрещено политикой OtLocker"
            )
        if _winreg is None:
            raise RegistryError("Windows Registry API недоступен на этой ОС")
        location = key_location(root, path, registry_view_label(view))
        try:
            with _winreg.OpenKey(
                root, path, 0, KEY_READ | KEY_SET_VALUE | view
            ) as handle:
                data, kind = _winreg.QueryValueEx(handle, name)
                if (
                    kind != expected_kind
                    or registry_data_fingerprint(data) != expected_sha256
                ):
                    raise RegistryChangedError(
                        f"Значение изменилось перед удалением: {location} -> "
                        f"{display_value_name(name)}. Удаление отменено."
                    )
                _winreg.DeleteValue(handle, name)
        except RegistryChangedError:
            raise
        except OSError as exc:
            if (
                isinstance(exc, FileNotFoundError)
                or getattr(exc, "winerror", None) == 2
            ):
                raise RegistryChangedError(
                    f"Раздел или значение уже отсутствует: {location} -> "
                    f"{display_value_name(name)}. Удаление отменено."
                ) from exc
            raise RegistryError(f"Не удалось удалить {location}: {exc}") from exc


@dataclass(frozen=True, slots=True)
class LocatedKey:
    key: RegistryKey
    location: str
    scope: str
    view: str


class RegistryReader:
    """Read keys in the appropriate 32/64-bit views and collect errors."""

    def __init__(
        self,
        backend: RegistryBackend,
        issues: list[ScanIssue],
        software_views: Iterable[RegistryView] = (DEFAULT_VIEW,),
    ) -> None:
        self.backend = backend
        self.issues = issues
        self.software_views = tuple(software_views)

    def read(
        self,
        root: int,
        path: str,
        category: str,
        *,
        software: bool = False,
    ) -> list[LocatedKey]:
        views = self.software_views if software else (DEFAULT_VIEW,)
        found: list[LocatedKey] = []
        for view in views:
            located = self.read_single(root, path, category, view)
            if located is not None:
                found.append(located)
        return found

    def read_single(
        self,
        root: int,
        path: str,
        category: str,
        view: RegistryView = DEFAULT_VIEW,
    ) -> LocatedKey | None:
        try:
            key = self.backend.read_key(root, path, view.flag)
        except RegistryError as exc:
            self.issues.append(ScanIssue(category, str(exc), "error"))
            return None
        except OSError as exc:
            self.issues.append(
                ScanIssue(
                    category,
                    f"Не удалось прочитать {root_name(root)}\\{path}: {exc}",
                    "error",
                )
            )
            return None
        if key is None:
            return None
        view_label = view.label
        if not view_label and key.view == KEY_WOW64_64KEY:
            view_label = "64-bit"
        elif not view_label and key.view == KEY_WOW64_32KEY:
            view_label = "32-bit"
        return LocatedKey(
            key=key,
            location=key_location(root, path, view_label),
            scope=scope_name(root),
            view=view_label,
        )


def root_name(root: int) -> str:
    return ROOT_NAMES.get(root, f"0x{root:08X}")


def scope_name(root: int) -> str:
    return {
        HKEY_LOCAL_MACHINE: "Компьютер",
        HKEY_CURRENT_USER: "Текущий пользователь",
        HKEY_USERS: "Профили пользователей",
        HKEY_CLASSES_ROOT: "Классы Windows",
    }.get(root, root_name(root))


def registry_view_label(view: int) -> str:
    return {
        KEY_WOW64_64KEY: "64-bit",
        KEY_WOW64_32KEY: "32-bit",
    }.get(view, "")


def is_allowed_value_deletion(root: object, path: object, view: object) -> bool:
    """Defense-in-depth policy check for the only mutable registry locations."""

    return (
        root == HKEY_CURRENT_USER
        and isinstance(path, str)
        and path.casefold() in _ALLOWED_DELETE_PATHS
        and isinstance(view, int)
        and not isinstance(view, bool)
        and view in _ALLOWED_DELETE_VIEWS
    )


def key_location(root: int, path: str, view: str = "") -> str:
    base = root_name(root) + ("\\" + path if path else "")
    return base + (f" [{view}]" if view else "")


def default_software_views() -> tuple[RegistryView, ...]:
    """Return distinct registry views without duplicate default-view scans."""

    if os.name != "nt":
        return (DEFAULT_VIEW,)
    architecture = (
        os.environ.get("PROCESSOR_ARCHITEW6432")
        or os.environ.get("PROCESSOR_ARCHITECTURE")
        or ""
    ).casefold()
    is_64_bit_os = architecture in {"amd64", "arm64", "ia64"} or sys.maxsize > 2**32
    if is_64_bit_os:
        return (
            RegistryView(KEY_WOW64_64KEY, "64-bit"),
            RegistryView(KEY_WOW64_32KEY, "32-bit"),
        )
    return (DEFAULT_VIEW,)


def reg_type_name(kind: int) -> str:
    return REG_TYPE_NAMES.get(kind, f"REG_UNKNOWN_{kind}")


def stringify(data: object, *, binary_limit: int = 24) -> str:
    """Convert registry data to display text without executing it."""

    if data is None:
        return ""
    if isinstance(data, bytes):
        prefix = data[:binary_limit].hex(" ").upper()
        suffix = " …" if len(data) > binary_limit else ""
        return f"<байты: {len(data)}; {prefix}{suffix}>"
    if isinstance(data, (tuple, list)):
        return " | ".join(stringify(item, binary_limit=binary_limit) for item in data)
    return str(data)


def multi_string(data: object) -> list[str]:
    if data is None:
        return []
    if isinstance(data, (list, tuple)):
        return [str(item) for item in data if str(item)]
    text = str(data)
    return [line for line in text.replace("\r", "").split("\n") if line]


def display_value_name(name: str) -> str:
    return name if name else "(по умолчанию)"
