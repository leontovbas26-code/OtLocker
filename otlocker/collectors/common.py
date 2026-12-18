"""Shared helpers for read-only collectors."""

from __future__ import annotations

from collections.abc import Iterator

from ..models import Entry
from ..registry import (
    LocatedKey,
    RegistryKey,
    RegistryReader,
    RegistryValue,
    RegistryView,
    display_value_name,
    reg_type_name,
    stringify,
)
from ..registry_data import registry_data_fingerprint


def child_key(
    reader: RegistryReader,
    parent: LocatedKey,
    name: str,
    category: str,
) -> LocatedKey | None:
    path = parent.key.path + ("\\" if parent.key.path else "") + name
    return reader.read_single(
        parent.key.root,
        path,
        category,
        RegistryView(parent.key.view, parent.view),
    )


def walk_children(
    reader: RegistryReader,
    parent: LocatedKey,
    category: str,
    *,
    max_depth: int = 4,
) -> Iterator[LocatedKey]:
    """Yield descendants breadth-first with cycle and depth protection."""

    queue: list[tuple[LocatedKey, int]] = [(parent, 0)]
    visited: set[tuple[int, str, int]] = set()
    while queue:
        current, depth = queue.pop(0)
        identity = (current.key.root, current.key.path.casefold(), current.key.view)
        if identity in visited:
            continue
        visited.add(identity)
        if depth:
            yield current
        if depth >= max_depth:
            continue
        for name in current.key.subkeys:
            child = child_key(reader, current, name, category)
            if child is not None:
                queue.append((child, depth + 1))


def value_entry(
    category: str,
    located: LocatedKey,
    value: RegistryValue,
    *,
    name: str | None = None,
    command: object | None = None,
    kind: str | None = None,
    status: str = "",
    details: str = "",
    autostart: bool | None = True,
) -> Entry:
    return Entry(
        category=category,
        name=name if name is not None else display_value_name(value.name),
        command=stringify(value.data if command is None else command),
        location=located.location,
        kind=kind or reg_type_name(value.kind),
        status=status,
        details=details,
        scope=located.scope,
        view=located.view,
        autostart=autostart,
        registry_root=located.key.root,
        registry_path=located.key.path,
        registry_value_name=value.name,
        registry_view=located.key.view,
        registry_kind=value.kind,
        registry_data_sha256=registry_data_fingerprint(value.data),
    )


def key_entry(
    category: str,
    located: LocatedKey,
    *,
    name: str,
    command: object,
    kind: str = "",
    status: str = "",
    details: str = "",
    autostart: bool | None = True,
) -> Entry:
    return Entry(
        category=category,
        name=name,
        command=stringify(command),
        location=located.location,
        kind=kind,
        status=status,
        details=details,
        scope=located.scope,
        view=located.view,
        autostart=autostart,
    )


def non_empty_values(key: RegistryKey) -> Iterator[RegistryValue]:
    for value in key.values:
        if stringify(value.data).strip():
            yield value


def join_details(*parts: object) -> str:
    return "; ".join(str(part) for part in parts if str(part).strip())


def clsid_from(text: object) -> str:
    """Extract a braced CLSID from a registry name/value, if present."""

    value = stringify(text).strip()
    start = value.find("{")
    end = value.find("}", start + 1) if start >= 0 else -1
    if start >= 0 and end > start:
        return value[start : end + 1]
    return ""
