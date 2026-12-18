"""Startup folders, including redirected folders stored in the registry."""

from __future__ import annotations

import os
from pathlib import Path
import re

from ..context import DirectorySource, ScanContext
from ..models import CollectorResult, Entry, ScanIssue
from ..registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    stringify,
)
from .common import join_details

CV = r"Software\Microsoft\Windows\CurrentVersion"
EXECUTABLE_SUFFIXES = {
    ".exe",
    ".dll",
    ".com",
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".js",
    ".jse",
    ".wsf",
    ".wsh",
    ".lnk",
    ".url",
    ".msi",
    ".scr",
    ".py",
    ".pyw",
    ".jar",
    ".hta",
    ".cpl",
    ".ocx",
    ".appref-ms",
}


def collect_startup(ctx: ScanContext) -> CollectorResult:
    result = CollectorResult()
    sources: list[DirectorySource] = list(ctx.startup_directories)
    for root, path, value_name, scope in (
        (HKEY_CURRENT_USER, CV + r"\Explorer\User Shell Folders", "Startup", "Текущий пользователь"),
        (HKEY_CURRENT_USER, CV + r"\Explorer\Shell Folders", "Startup", "Текущий пользователь"),
        (HKEY_LOCAL_MACHINE, CV + r"\Explorer\User Shell Folders", "Common Startup", "Компьютер"),
        (HKEY_LOCAL_MACHINE, CV + r"\Explorer\Shell Folders", "Common Startup", "Компьютер"),
    ):
        for located in ctx.reader.read(root, path, "startup", software=True):
            value = located.key.value(value_name)
            if value is None or not stringify(value.data).strip():
                continue
            expanded = _expand_environment(stringify(value.data))
            sources.append(DirectorySource(scope, Path(expanded), "Registry Startup folder"))

    visited: set[str] = set()
    for source in sources:
        identity = os.path.normcase(str(source.path)).casefold()
        if identity in visited:
            continue
        visited.add(identity)
        _scan_folder(result, source)
    return result


def _scan_folder(result: CollectorResult, source: DirectorySource) -> None:
    try:
        with os.scandir(source.path) as iterator:
            children = sorted(iterator, key=lambda item: item.name.casefold())
    except FileNotFoundError:
        return
    except OSError as exc:
        result.issues.append(
            ScanIssue("startup", f"Не удалось прочитать {source.path}: {exc}", "error")
        )
        return

    for child in children:
        if child.name.casefold() in {"desktop.ini", "thumbs.db"}:
            continue
        try:
            if not (child.is_file(follow_symlinks=False) or child.is_symlink()):
                continue
        except OSError:
            continue
        path = Path(child.path)
        suffix = path.suffix.casefold()
        details = join_details(
            source.kind,
            "Цель .lnk не декодирована" if suffix == ".lnk" else "",
        )
        result.entries.append(
            Entry(
                category="startup",
                name=child.name,
                command=str(path),
                location=str(source.path),
                kind="Startup folder " + (suffix or "file"),
                status="Файл в папке автозагрузки",
                details=details,
                scope=source.scope,
                autostart=True if suffix in EXECUTABLE_SUFFIXES else None,
            )
        )


def _expand_environment(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return os.environ.get(name, match.group(0))

    return re.sub(r"%([^%]+)%", replace, value)
