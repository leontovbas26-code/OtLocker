"""Read-only resolution of common COM class registrations."""

from __future__ import annotations

from dataclasses import dataclass

from ..context import ScanContext
from ..registry import (
    DEFAULT_VIEW,
    HKEY_CLASSES_ROOT,
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    LocatedKey,
    RegistryView,
    stringify,
)
from .common import child_key


@dataclass(frozen=True, slots=True)
class ResolvedClass:
    clsid: str
    command: str
    location: str
    kind: str
    details: str = ""


def resolve_clsid(
    ctx: ScanContext,
    clsid: str,
    category: str,
    view: RegistryView = DEFAULT_VIEW,
) -> ResolvedClass:
    """Resolve InProcServer32/LocalServer32 without instantiating the class.

    In particular, this function never calls CoCreateInstance: opening a
    suspicious registration must not execute its server.  Explicit 32/64-bit
    source views stay in that view instead of borrowing another view's DLL.
    """

    normalized = clsid.strip().casefold()
    cache_key = f"{normalized}|{view.flag}"
    cached = ctx.clsid_cache.get(cache_key)
    if cached is not None:
        return cached  # type: ignore[return-value]

    class_path = f"CLSID\\{clsid}"
    classes_path = f"Software\\Classes\\CLSID\\{clsid}"
    if view.flag:
        # Do not let the process-default HKCR view satisfy a request for the
        # other architecture.  Per-user classes are considered first.
        candidates = (
            (HKEY_CURRENT_USER, classes_path, view, True),
            (HKEY_LOCAL_MACHINE, classes_path, view, True),
            (HKEY_CLASSES_ROOT, class_path, view, False),
        )
    else:
        candidates = (
            (HKEY_CLASSES_ROOT, class_path, DEFAULT_VIEW, False),
            (HKEY_LOCAL_MACHINE, classes_path, None, True),
            (HKEY_CURRENT_USER, classes_path, None, True),
        )

    fallback: ResolvedClass | None = None
    for root, path, selected_view, software in candidates:
        if selected_view is None:
            keys = ctx.reader.read(root, path, category, software=software)
        else:
            key = ctx.reader.read_single(root, path, category, selected_view)
            keys = [key] if key is not None else []
        for class_key in keys:
            if fallback is None:
                fallback = ResolvedClass(
                    clsid=clsid,
                    command=clsid,
                    location=class_key.location,
                    kind="COM CLSID",
                    details="Сервер InProcServer32/LocalServer32 не найден",
                )
            resolved = _resolve_class_key(ctx, class_key, clsid, category)
            if resolved is not None:
                ctx.clsid_cache[cache_key] = resolved
                return resolved

    result = fallback or ResolvedClass(
        clsid=clsid,
        command=clsid,
        location="",
        kind="COM CLSID",
        details="Регистрация CLSID не найдена",
    )
    ctx.clsid_cache[cache_key] = result
    return result


def _resolve_class_key(
    ctx: ScanContext,
    class_key: LocatedKey,
    clsid: str,
    category: str,
) -> ResolvedClass | None:
    for subkey_name in class_key.key.subkeys:
        normalized = subkey_name.casefold()
        if normalized not in {"inprocserver32", "localserver32"}:
            continue
        server = child_key(ctx.reader, class_key, subkey_name, category)
        if server is None:
            continue
        default = server.key.value("")
        if default is None or not stringify(default.data).strip():
            # Some LocalServer32 registrations use a named executable value
            # instead of the default value.
            for value_name in ("ServerExecutable", "CommandLine"):
                candidate = server.key.value(value_name)
                if candidate is not None and stringify(candidate.data).strip():
                    default = candidate
                    break
        if default is None or not stringify(default.data).strip():
            continue
        is_dll = normalized == "inprocserver32"
        return ResolvedClass(
            clsid=clsid,
            command=stringify(default.data),
            location=f"{class_key.location} → {server.location}",
            kind="COM InProcServer32" if is_dll else "COM LocalServer32",
            details="CLSID разрешён без запуска COM-сервера",
        )
    return None
