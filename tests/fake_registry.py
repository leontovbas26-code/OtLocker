"""In-memory RegistryBackend used by the cross-platform unit tests."""

from __future__ import annotations

from dataclasses import replace
import threading

from otlocker.registry import (
    REG_SZ,
    RegistryChangedError,
    RegistryError,
    RegistryKey,
    RegistryValue,
    is_allowed_value_deletion,
)
from otlocker.registry_data import registry_data_fingerprint


class FakeRegistry:
    available = True

    def __init__(self) -> None:
        self.keys: dict[tuple[int, str, int], RegistryKey] = {}
        self.delete_calls: list[tuple[int, str, str, int]] = []
        self._lock = threading.RLock()

    def add(self, root: int, path: str, values=None, subkeys=(), view: int = 0) -> RegistryKey:
        normalized_values = []
        for name, data in (values or {}).items():
            if isinstance(data, RegistryValue):
                normalized_values.append(data)
            elif isinstance(data, tuple) and len(data) == 2 and isinstance(data[1], int):
                # Convenient explicit form: (data, REG_DWORD).
                normalized_values.append(RegistryValue(name, data[0], data[1]))
            else:
                normalized_values.append(RegistryValue(name, data, REG_SZ))
        key = RegistryKey(
            root=root,
            path=path,
            view=view,
            values=tuple(normalized_values),
            subkeys=tuple(subkeys),
        )
        identity = (root, path.casefold(), view)
        previous = self.keys.get(identity)
        if previous is not None:
            key = replace(
                key,
                values=previous.values + key.values,
                subkeys=tuple(dict.fromkeys(previous.subkeys + key.subkeys)),
            )
        self.keys[identity] = key
        self._attach_to_parent(root, path, view)
        return key

    def _attach_to_parent(self, root: int, path: str, view: int) -> None:
        if "\\" not in path:
            return
        parent_path, child_name = path.rsplit("\\", 1)
        parent_identity = (root, parent_path.casefold(), view)
        parent = self.keys.get(parent_identity)
        if parent is None:
            parent = RegistryKey(root=root, path=parent_path, view=view)
        if child_name not in parent.subkeys:
            parent = replace(parent, subkeys=parent.subkeys + (child_name,))
        self.keys[parent_identity] = parent
        self._attach_to_parent(root, parent_path, view)

    def read_key(self, root: int, path: str, view: int = 0) -> RegistryKey | None:
        with self._lock:
            return self.keys.get((root, path.casefold(), view))

    def replace_value(
        self,
        root: int,
        path: str,
        name: str,
        data: object,
        kind: int = REG_SZ,
        view: int = 0,
    ) -> None:
        with self._lock:
            identity = (root, path.casefold(), view)
            key = self.keys[identity]
            values = tuple(
                value for value in key.values if value.name.casefold() != name.casefold()
            ) + (RegistryValue(name, data, kind),)
            self.keys[identity] = replace(key, values=values)

    def delete_value_if_unchanged(
        self,
        root: int,
        path: str,
        name: str,
        view: int,
        expected_kind: int,
        expected_sha256: str,
    ) -> None:
        if not is_allowed_value_deletion(root, path, view):
            raise RegistryError("Удаление по этому registry-пути запрещено политикой")
        with self._lock:
            self.delete_calls.append((root, path, name, view))
            identity = (root, path.casefold(), view)
            key = self.keys.get(identity)
            value = key.value(name) if key is not None else None
            if key is None or value is None:
                raise RegistryChangedError("Раздел или значение уже отсутствует")
            if (
                value.kind != expected_kind
                or registry_data_fingerprint(value.data) != expected_sha256
            ):
                raise RegistryChangedError("Значение изменилось перед удалением")
            self.keys[identity] = replace(
                key,
                values=tuple(
                    item for item in key.values if item.name.casefold() != name.casefold()
                ),
            )
