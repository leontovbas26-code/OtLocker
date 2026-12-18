"""Data models for OtLocker's autostart inventory."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import __version__


@dataclass(slots=True)
class Entry:
    """One configured autostart or load-time extensibility point.

    ``autostart`` is None when an item is conditional (for example an IFEO
    debugger) or unknown. Registry source fields support the explicitly
    allowlisted GUI deletion operation; they are not general write permission.
    """

    category: str
    name: str
    command: str
    location: str
    kind: str = ""
    status: str = ""
    details: str = ""
    scope: str = ""
    view: str = ""
    autostart: bool | None = True
    # Internal source identity and optimistic-concurrency snapshot. These are
    # deliberately excluded from reports; deletion.py applies a strict allowlist.
    registry_root: int | None = field(default=None, repr=False, compare=False)
    registry_path: str = field(default="", repr=False, compare=False)
    registry_value_name: str = field(default="", repr=False, compare=False)
    registry_view: int = field(default=0, repr=False, compare=False)
    registry_kind: int | None = field(default=None, repr=False, compare=False)
    registry_data_sha256: str = field(default="", repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "name": self.name,
            "command": self.command,
            "location": self.location,
            "kind": self.kind,
            "status": self.status,
            "details": self.details,
            "scope": self.scope,
            "view": self.view,
            "autostart": self.autostart,
        }


@dataclass(slots=True)
class ScanIssue:
    category: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(slots=True)
class CollectorResult:
    entries: list[Entry] = field(default_factory=list)
    issues: list[ScanIssue] = field(default_factory=list)


@dataclass(slots=True)
class ScanReport:
    entries: list[Entry]
    issues: list[ScanIssue]
    computer: str
    user: str
    platform: str
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    version: str = __version__
    mode: str = "read-only"
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": "OtLocker",
            "version": self.version,
            "mode": self.mode,
            "generated_at": self.generated_at,
            "computer": self.computer,
            "user": self.user,
            "platform": self.platform,
            "entries": [entry.to_dict() for entry in self.entries],
            "issues": [issue.to_dict() for issue in self.issues],
            "limitations": self.limitations,
        }
