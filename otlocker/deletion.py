"""Narrow, audited deletion for two per-user Run/RunOnce registry keys.

No other registry root, path, child key, service, task, or file is mutable through
this module. The GUI supplies a user-chosen backup destination; the CLI has no
entry point to this operation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Protocol

from . import __version__
from .models import Entry
from .registry import (
    RegistryError,
    RegistryKey,
    RegistryValue,
    USER_RUN_PATH,
    USER_RUNONCE_PATH,
    WinregBackend,
    display_value_name,
    is_allowed_value_deletion,
    key_location,
    reg_type_name,
    registry_view_label,
    root_name,
)
from .registry_data import (
    RegistryDataError,
    encode_registry_data,
    registry_data_fingerprint,
)

RUN_PATH = USER_RUN_PATH
RUNONCE_PATH = USER_RUNONCE_PATH
_ALLOWED_PATHS = {
    RUN_PATH.casefold(): ("run", RUN_PATH),
    RUNONCE_PATH.casefold(): ("runonce", RUNONCE_PATH),
}


class DeletionError(RuntimeError):
    """The requested deletion was rejected or could not be confirmed."""


@dataclass(frozen=True, slots=True)
class DeletionTarget:
    category: str
    root: int
    path: str
    value_name: str
    view: int
    kind: int
    data_sha256: str

    @property
    def location(self) -> str:
        return key_location(self.root, self.path, registry_view_label(self.view))

    @property
    def display_name(self) -> str:
        return display_value_name(self.value_name)


@dataclass(frozen=True, slots=True)
class DeletionResult:
    deleted: bool
    backup_path: Path
    journal_path: Path
    location: str
    value_name: str
    journal_error: str = ""


class DeletionBackend(Protocol):
    def read_key(
        self, root: int, path: str, view: int = 0
    ) -> RegistryKey | None: ...

    def delete_value_if_unchanged(
        self,
        root: int,
        path: str,
        name: str,
        view: int,
        expected_kind: int,
        expected_sha256: str,
    ) -> None: ...


def get_deletion_target(entry: Entry) -> DeletionTarget | None:
    """Return a target only for the two exact HKCU paths approved by the user."""

    if not isinstance(entry.registry_path, str) or not is_allowed_value_deletion(
        entry.registry_root, entry.registry_path, entry.registry_view
    ):
        return None
    allowed = _ALLOWED_PATHS.get(entry.registry_path.casefold())
    if allowed is None or entry.category != allowed[0]:
        return None
    kind = entry.registry_kind
    digest = entry.registry_data_sha256
    if isinstance(kind, bool) or not isinstance(kind, int) or kind < 0:
        return None
    if not isinstance(digest, str) or len(digest) != 64:
        return None
    try:
        int(digest, 16)
    except ValueError:
        return None
    if not isinstance(entry.registry_value_name, str):
        return None
    return DeletionTarget(
        category=entry.category,
        root=entry.registry_root,
        path=allowed[1],
        value_name=entry.registry_value_name,
        view=entry.registry_view,
        kind=kind,
        data_sha256=digest.casefold(),
    )


def default_journal_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / ".otlocker"
    if local_app_data:
        base = base / "OtLocker"
    return base / "deletions.jsonl"


def delete_entry(
    entry: Entry,
    backup_path: str | Path,
    *,
    backend: DeletionBackend | None = None,
    journal_path: str | Path | None = None,
) -> DeletionResult:
    """Back up, journal, revalidate, and delete one allowlisted registry value."""

    target = get_deletion_target(entry)
    if target is None:
        raise DeletionError(
            "Удаление разрешено только для значений HKCU\\...\\CurrentVersion\\Run "
            "и HKCU\\...\\CurrentVersion\\RunOnce."
        )
    registry = backend or WinregBackend()
    if not getattr(registry, "available", True):
        raise DeletionError("Удаление registry доступно только на Windows.")

    backup = Path(backup_path)
    journal = Path(journal_path) if journal_path is not None else default_journal_path()
    if _path_identity(backup) == _path_identity(journal):
        raise DeletionError("Файл резервной копии и журнал должны быть разными файлами.")

    current = _read_and_validate(registry, target)
    try:
        current_digest = registry_data_fingerprint(current.data)
        backup_payload = _backup_payload(entry, target, current, current_digest)
    except (RegistryDataError, TypeError, ValueError) as exc:
        raise DeletionError(
            f"Не удалось подготовить резервную копию; удаление не выполнялось: {exc}"
        ) from exc
    _write_new_backup(backup, backup_payload)

    try:
        _append_journal(
            journal,
            {
                "event": "delete_prepared",
                "timestamp": _timestamp(),
                "version": __version__,
                "target": _target_dict(target),
                "backup_path": str(backup.absolute()),
            },
        )
    except OSError as exc:
        raise DeletionError(
            f"Не удалось записать журнал, поэтому удаление не выполнялось: {exc}. "
            f"Резервная копия сохранена: {backup}"
        ) from exc

    try:
        # The backend checks the current value again while holding the write handle.
        registry.delete_value_if_unchanged(
            target.root,
            target.path,
            target.value_name,
            target.view,
            current.kind,
            current_digest,
        )
    except (RegistryError, OSError, RegistryDataError) as exc:
        journal_error = ""
        try:
            _append_journal(
                journal,
                {
                    "event": "delete_failed",
                    "timestamp": _timestamp(),
                    "version": __version__,
                    "target": _target_dict(target),
                    "backup_path": str(backup.absolute()),
                    "error": str(exc),
                },
            )
        except OSError as journal_exc:
            journal_error = f" Дополнительно не удалось записать итог в журнал: {journal_exc}."
        raise DeletionError(
            f"Удаление не подтверждено: {exc}. Обновите список и проверьте значение. "
            f"Резервная копия: {backup}.{journal_error}"
        ) from exc

    result = DeletionResult(
        deleted=True,
        backup_path=backup,
        journal_path=journal,
        location=target.location,
        value_name=target.display_name,
    )
    try:
        _append_journal(
            journal,
            {
                "event": "deleted",
                "timestamp": _timestamp(),
                "version": __version__,
                "target": _target_dict(target),
                "backup_path": str(backup.absolute()),
            },
        )
    except OSError as exc:
        return DeletionResult(
            deleted=True,
            backup_path=backup,
            journal_path=journal,
            location=target.location,
            value_name=target.display_name,
            journal_error=(
                f"Значение удалено, но итог не удалось записать в журнал: {exc}"
            ),
        )
    return result


def _read_and_validate(
    registry: DeletionBackend, target: DeletionTarget
) -> RegistryValue:
    try:
        key = registry.read_key(target.root, target.path, target.view)
    except (RegistryError, OSError) as exc:
        raise DeletionError(f"Не удалось повторно прочитать значение: {exc}") from exc
    if key is None:
        raise DeletionError(
            f"Раздел уже отсутствует: {target.location}. Удаление отменено."
        )
    value = key.value(target.value_name)
    if value is None:
        raise DeletionError(
            f"Значение уже отсутствует: {target.location} -> {target.display_name}. "
            "Удаление отменено."
        )
    try:
        unchanged = (
            value.kind == target.kind
            and registry_data_fingerprint(value.data) == target.data_sha256
        )
    except RegistryDataError as exc:
        raise DeletionError(f"Не удалось проверить значение: {exc}") from exc
    if not unchanged:
        raise DeletionError(
            f"Значение изменилось после сканирования: {target.location} -> "
            f"{target.display_name}. Удаление отменено; обновите список."
        )
    return value


def _backup_payload(
    entry: Entry,
    target: DeletionTarget,
    value: RegistryValue,
    current_digest: str,
) -> dict[str, object]:
    return {
        "schema": "otlocker-registry-value-backup-v1",
        "tool": "OtLocker",
        "version": __version__,
        "created_at": _timestamp(),
        "operation": "delete_value",
        "target": _target_dict(target),
        "value": {
            "name": value.name,
            "kind": value.kind,
            "type": reg_type_name(value.kind),
            "data": encode_registry_data(value.data),
            "sha256": current_digest,
        },
        "source_entry": {
            "category": entry.category,
            "name": entry.name,
            "command": entry.command,
            "location": entry.location,
        },
        "note": "JSON preserves the original value for manual restoration; OtLocker has no restore button.",
    }


def _target_dict(target: DeletionTarget) -> dict[str, object]:
    return {
        "category": target.category,
        "root": root_name(target.root),
        "path": target.path,
        "view": target.view,
        "view_label": registry_view_label(target.view),
        "value_name": target.value_name,
        "kind": target.kind,
        "type": reg_type_name(target.kind),
        "scan_sha256": target.data_sha256,
    }


def _write_new_backup(path: Path, payload: dict[str, object]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = (
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        with path.open("xb") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise DeletionError(
            f"Файл резервной копии уже существует: {path}. "
            "Выберите другое имя; удаление не выполнялось."
        ) from exc
    except (OSError, TypeError, ValueError) as exc:
        raise DeletionError(
            f"Не удалось создать резервную копию, поэтому удаление не выполнялось: {exc}"
        ) from exc


def _append_journal(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _path_identity(path: Path) -> str:
    return os.path.normcase(str(path.absolute())).casefold()


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()
