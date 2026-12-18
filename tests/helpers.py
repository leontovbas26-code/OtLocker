from __future__ import annotations

from pathlib import Path
import subprocess

from otlocker.context import ScanContext
from otlocker.registry import DEFAULT_VIEW, RegistryReader


class FakeRunner:
    def __init__(self, responses=None) -> None:
        self.responses = responses or {}
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], *, timeout: int):
        self.calls.append(args)
        class_name = args[3] if len(args) > 3 else ""
        response = self.responses.get(class_name, (0, b"", b""))
        if isinstance(response, Exception):
            raise response
        code, stdout, stderr = response
        return subprocess.CompletedProcess(args, code, stdout, stderr)


def make_context(registry, system_root: Path | None = None, runner=None) -> ScanContext:
    issues = []
    reader = RegistryReader(registry, issues, (DEFAULT_VIEW,))
    return ScanContext(
        reader=reader,
        issues=issues,
        system_root=system_root or Path("/otlocker-test-no-windows"),
        command_runner=runner or FakeRunner(),
    )
