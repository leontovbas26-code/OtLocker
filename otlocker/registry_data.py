"""Lossless, tagged JSON encoding for the registry types used by OtLocker."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json


class RegistryDataError(ValueError):
    """Registry data cannot be represented without losing its type."""


def encode_registry_data(data: object) -> dict[str, object]:
    """Return a JSON-compatible value that preserves Python/registry types."""

    if data is None:
        return {"type": "none"}
    if isinstance(data, bool):
        return {"type": "bool", "value": data}
    if isinstance(data, int):
        # Decimal text avoids precision loss in external JSON consumers for QWORD.
        return {"type": "int", "value": str(data)}
    if isinstance(data, str):
        return {"type": "str", "value": data}
    if isinstance(data, bytes):
        return {
            "type": "bytes",
            "base64": base64.b64encode(data).decode("ascii"),
        }
    if isinstance(data, list):
        return {
            "type": "list",
            "items": [encode_registry_data(item) for item in data],
        }
    if isinstance(data, tuple):
        return {
            "type": "tuple",
            "items": [encode_registry_data(item) for item in data],
        }
    raise RegistryDataError(f"Неподдерживаемый тип данных registry: {type(data).__name__}")


def decode_registry_data(encoded: object) -> object:
    """Decode a value produced by :func:`encode_registry_data`."""

    if not isinstance(encoded, dict) or not isinstance(encoded.get("type"), str):
        raise RegistryDataError("Некорректное кодированное значение registry")
    kind = encoded["type"]
    if kind == "none" and set(encoded) == {"type"}:
        return None
    if kind in {"bool", "str"} and set(encoded) == {"type", "value"}:
        value = encoded["value"]
        if (kind == "bool" and isinstance(value, bool)) or (
            kind == "str" and isinstance(value, str)
        ):
            return value
    elif kind == "int" and set(encoded) == {"type", "value"}:
        value = encoded["value"]
        if isinstance(value, str):
            try:
                return int(value, 10)
            except ValueError as exc:
                raise RegistryDataError("Некорректное целое значение registry") from exc
    elif kind == "bytes" and set(encoded) == {"type", "base64"}:
        value = encoded["base64"]
        if isinstance(value, str):
            try:
                return base64.b64decode(value, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise RegistryDataError("Некорректные двоичные данные registry") from exc
    elif kind in {"list", "tuple"} and set(encoded) == {"type", "items"}:
        items = encoded["items"]
        if isinstance(items, list):
            decoded = [decode_registry_data(item) for item in items]
            return decoded if kind == "list" else tuple(decoded)
    raise RegistryDataError(f"Некорректное кодированное значение registry: {kind}")


def registry_data_fingerprint(data: object) -> str:
    """Hash canonical typed data for optimistic concurrency checking."""

    canonical = json.dumps(
        encode_registry_data(data),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
