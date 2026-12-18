"""Read Task Scheduler XML files without invoking any task action."""

from __future__ import annotations

import os
from pathlib import Path
import xml.etree.ElementTree as ET

from ..context import ScanContext
from ..models import CollectorResult, Entry, ScanIssue
from .common import join_details

MAX_TASK_BYTES = 4 * 1024 * 1024


def collect_tasks(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    _scan_directory(ctx, result, ctx.task_directory)
    if ctx.legacy_task_directory != ctx.task_directory:
        _scan_directory(ctx, result, ctx.legacy_task_directory)
    return result


def _scan_directory(
    ctx: ScanContext,
    result: CollectorResult,
    directory: Path,
) -> None:
    if not directory.exists():
        return

    def onerror(exc: OSError) -> None:
        result.issues.append(
            ScanIssue("tasks", f"Не удалось обойти {directory}: {exc}", "error")
        )

    for root, dirs, files in os.walk(directory, onerror=onerror, followlinks=False):
        dirs.sort()
        files.sort()
        for filename in files:
            path = Path(root) / filename
            if filename.casefold().endswith(".job"):
                _append_legacy(result, directory, path)
                continue
            try:
                if path.stat().st_size > MAX_TASK_BYTES:
                    result.issues.append(
                        ScanIssue(
                            "tasks",
                            f"Файл задачи слишком большой и пропущен: {path}",
                        )
                    )
                    continue
                raw = path.read_bytes()
            except OSError as exc:
                result.issues.append(
                    ScanIssue("tasks", f"Не удалось прочитать {path}: {exc}", "error")
                )
                continue
            if not _looks_like_xml(raw):
                continue
            try:
                task_name = _task_name(directory, path)
                result.entries.extend(_parse_task(raw, task_name, str(path)))
            except (ET.ParseError, UnicodeError, ValueError) as exc:
                result.issues.append(
                    ScanIssue("tasks", f"Не удалось разобрать задачу {path}: {exc}")
                )


def _looks_like_xml(raw: bytes) -> bool:
    prefix = raw[:4096]
    # UTF-16 XML has zero bytes between ASCII characters.  Checking the
    # original bytes also handles XML without a BOM.
    return (
        b"<" in prefix
        or b"<\x00" in prefix
        or b"\x00<" in prefix
    )


def _decode_xml(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    if b"\x00" in raw[:256]:
        # Task Scheduler commonly writes UTF-16 LE without a BOM.
        if raw[:2] == b"<\x00":
            return raw.decode("utf-16-le")
        if raw[:2] == b"\x00<":
            return raw.decode("utf-16-be")
    return raw.decode("utf-8")


def _task_name(directory: Path, path: Path) -> str:
    relative = path.relative_to(directory)
    parts = list(relative.parts)
    if parts and parts[-1].casefold().endswith(".xml"):
        parts[-1] = parts[-1][:-4]
    return "\\" + "\\".join(parts)


def _parse_task(raw: bytes, task_name: str, location: str) -> list[Entry]:
    text = _decode_xml(raw)
    # Avoid entity expansion and external entity surprises in untrusted files.
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("DTD/ENTITY в XML задачи запрещены")
    root = ET.fromstring(text)
    if _local(root.tag) != "Task":
        raise ValueError("корневой элемент не Task")

    registration = _child(root, "RegistrationInfo")
    author = _text(registration, "Author") if registration is not None else ""
    description = _text(registration, "Description") if registration is not None else ""

    settings = _child(root, "Settings")
    enabled = _bool_text(_text(settings, "Enabled") if settings is not None else "", True)
    hidden = _bool_text(_text(settings, "Hidden") if settings is not None else "", False)

    triggers: list[str] = []
    has_active_trigger = False
    triggers_element = _child(root, "Triggers")
    if triggers_element is not None:
        for trigger in list(triggers_element):
            trigger_name = _local(trigger.tag)
            if not trigger_name.endswith("Trigger"):
                continue
            trigger_enabled = _bool_text(_text(trigger, "Enabled"), True)
            has_active_trigger = has_active_trigger or trigger_enabled
            label = trigger_name
            if not trigger_enabled:
                label += " (отключён)"
            start = _text(trigger, "StartBoundary")
            if start:
                label += f": {start}"
            triggers.append(label)

    principal_text = ""
    principals = _child(root, "Principals")
    if principals is not None:
        principal = _child(principals, "Principal")
        if principal is not None:
            identity = _text(principal, "UserId") or _text(principal, "GroupId")
            run_level = _text(principal, "RunLevel")
            logon_type = _text(principal, "LogonType")
            principal_text = join_details(identity, run_level, logon_type)

    status = "Включена" if enabled else "Отключена"
    if hidden:
        status += "; скрыта"
    details = join_details(
        "Триггеры: " + " | ".join(triggers) if triggers else "Триггеры не заданы",
        "Principal: " + principal_text if principal_text else "",
        "Author: " + author if author else "",
        description,
    )

    actions_element = _child(root, "Actions")
    actions = list(actions_element) if actions_element is not None else []
    if not actions:
        return [
            Entry(
                category="tasks",
                name=task_name,
                command="(действия не указаны)",
                location=location,
                kind="Task Scheduler",
                status=status,
                details=details,
                scope="Планировщик Windows",
                autostart=enabled and has_active_trigger,
            )
        ]

    entries: list[Entry] = []
    for index, action in enumerate(actions, 1):
        action_name = _local(action.tag)
        command, kind, action_details = _parse_action(action, action_name)
        entries.append(
            Entry(
                category="tasks",
                name=task_name + (f" [{index}]" if len(actions) > 1 else ""),
                command=command,
                location=location,
                kind=kind,
                status=status,
                details=join_details(details, action_details),
                scope="Планировщик Windows",
                autostart=enabled and has_active_trigger,
            )
        )
    return entries


def _parse_action(action: ET.Element, action_name: str) -> tuple[str, str, str]:
    if action_name == "Exec":
        command = _text(action, "Command")
        arguments = _text(action, "Arguments")
        working = _text(action, "WorkingDirectory")
        full_command = join_details(command, arguments) if arguments else command
        # join_details uses a semicolon for metadata; command lines should stay
        # recognizable, so use a plain space between executable and arguments.
        if command and arguments:
            full_command = command + " " + arguments
        return (
            full_command or "(команда не указана)",
            "Task Exec",
            "WorkingDirectory=" + working if working else "",
        )
    if action_name == "ComHandler":
        class_id = _text(action, "ClassId")
        return class_id or "(CLSID не указан)", "Task COM handler", "COM action"
    if action_name == "SendEmail":
        fields = [
            _text(action, "From"),
            _text(action, "To"),
            _text(action, "Subject"),
            _text(action, "Server"),
        ]
        return " | ".join(field for field in fields if field), "Task SendEmail", "Email action"
    if action_name == "ShowMessage":
        return (
            join_details(_text(action, "Title"), _text(action, "Body")),
            "Task ShowMessage",
            "Message action",
        )
    return (
        f"(действие {action_name} не разобрано)",
        "Task " + action_name,
        "Неизвестный тип действия",
    )


def _append_legacy(result: CollectorResult, directory: Path, path: Path) -> None:
    result.entries.append(
        Entry(
            category="tasks",
            name=_task_name(directory, path),
            command="(legacy .job; бинарный формат не декодирован)",
            location=str(path),
            kind="Task Scheduler 1.0",
            status="Только обнаружение",
            details="Для содержимого нужен отдельный парсер .job",
            scope="Планировщик Windows",
            autostart=None,
        )
    )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(element: ET.Element | None, name: str) -> ET.Element | None:
    if element is None:
        return None
    wanted = name.casefold()
    for child in list(element):
        if _local(child.tag).casefold() == wanted:
            return child
    return None


def _text(element: ET.Element | None, name: str) -> str:
    child = _child(element, name)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _bool_text(text: str, default: bool) -> bool:
    if not text:
        return default
    return text.strip().casefold() in {"true", "1", "yes"}
