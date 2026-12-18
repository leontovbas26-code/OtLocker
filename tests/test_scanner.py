from __future__ import annotations

import unittest

from otlocker.registry import HKEY_LOCAL_MACHINE
from otlocker.scanner import scan_context
from tests.fake_registry import FakeRegistry
from tests.helpers import make_context


class ScannerTests(unittest.TestCase):
    def test_full_scan_keeps_going_when_optional_sources_are_empty(self) -> None:
        registry = FakeRegistry()
        clsid = "{FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF}"
        registry.add(
            HKEY_LOCAL_MACHINE,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\ShellServiceObjects",
            {clsid: "Unregistered test class"},
        )
        report = scan_context(make_context(registry))
        self.assertTrue(any(entry.command == clsid for entry in report.entries))
        self.assertFalse(
            any(issue.category == "general" for issue in report.issues),
            report.issues,
        )
        self.assertEqual(report.mode, "read-only")


if __name__ == "__main__":
    unittest.main()
