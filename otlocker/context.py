"""Dependencies and host paths passed to collectors."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import subprocess
from typing import Protocol

from .models import ScanIssue
from .registry import RegistryReader


@dataclass(frozen=True, slots=True)
class DirectorySource:
    scope: str
    path: Path
    kind: str = ""


class CommandRunner(Protocol):
    def __call__(
        self, args: list[str], *, timeout: int
    ) -> subprocess.CompletedProcess[bytes]: ...


def run_readonly_command(
    args: list[str], *, timeout: int
) -> subprocess.CompletedProcess[bytes]:
    """Run a fixed read-only system query, never through a command shell."""

    return subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        check=False,
        timeout=timeout,
    )


def windows_system_root() -> Path:
    return Path(os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows")


@dataclass(slots=True)
class ScanContext:
    reader: RegistryReader
    issues: list[ScanIssue]
    system_root: Path = field(default_factory=windows_system_root)
    startup_directories: tuple[DirectorySource, ...] = ()
    group_policy_directories: tuple[DirectorySource, ...] = ()
    command_runner: CommandRunner = run_readonly_command
    command_timeout: int = 15
    clsid_cache: dict[str, object] = field(default_factory=dict)

    @property
    def task_directory(self) -> Path:
        return self.system_root / "System32" / "Tasks"

    @property
    def legacy_task_directory(self) -> Path:
        return self.system_root / "Tasks"
