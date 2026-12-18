"""Windows host-folder discovery used by the file-based collectors."""

from __future__ import annotations

import os
from pathlib import Path

from .context import DirectorySource


def startup_directories(system_root: Path) -> tuple[DirectorySource, ...]:
    sources: list[DirectorySource] = []
    if os.name == "nt":
        sources.extend(_known_startup_folders())
    appdata = os.environ.get("APPDATA")
    programdata = os.environ.get("PROGRAMDATA")
    if appdata:
        sources.append(
            DirectorySource(
                "Текущий пользователь",
                Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
                "Startup folder",
            )
        )
    if programdata:
        sources.append(
            DirectorySource(
                "Компьютер",
                Path(programdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "StartUp",
                "Common Startup folder",
            )
        )
    if not sources:
        # Useful for portable/test environments; normal Windows hosts use the
        # known-folder or environment-based paths above.
        sources.append(
            DirectorySource(
                "Текущий пользователь",
                system_root / "System32" / "config" / "systemprofile" / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
                "Startup folder",
            )
        )
    return _dedupe(sources)


def group_policy_directories(system_root: Path) -> tuple[DirectorySource, ...]:
    base = system_root / "System32" / "GroupPolicy"
    return (
        DirectorySource("Компьютер", base / "Machine" / "Scripts" / "Startup", "Machine Startup"),
        DirectorySource("Компьютер", base / "Machine" / "Scripts" / "Shutdown", "Machine Shutdown"),
        DirectorySource("Group Policy User", base / "User" / "Scripts" / "Logon", "User Logon"),
        DirectorySource("Group Policy User", base / "User" / "Scripts" / "Logoff", "User Logoff"),
    )


def _known_startup_folders() -> list[DirectorySource]:  # pragma: no cover - Windows only
    import ctypes

    result: list[DirectorySource] = []
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    # CSIDL_STARTUP and CSIDL_COMMON_STARTUP.  SHGetFolderPathW is still
    # available on the Windows 10 target and avoids localized folder names.
    for csidl, scope, kind in (
        (0x0007, "Текущий пользователь", "Startup folder"),
        (0x0018, "Компьютер", "Common Startup folder"),
    ):
        buffer = ctypes.create_unicode_buffer(32768)
        hr = shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
        if hr == 0 and buffer.value:
            result.append(DirectorySource(scope, Path(buffer.value), kind))
    return result


def _dedupe(sources: list[DirectorySource]) -> tuple[DirectorySource, ...]:
    result: list[DirectorySource] = []
    seen: set[str] = set()
    for source in sources:
        identity = os.path.normcase(str(source.path)).casefold()
        if identity in seen:
            continue
        seen.add(identity)
        result.append(source)
    return tuple(result)
