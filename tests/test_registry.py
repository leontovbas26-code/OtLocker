from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from otlocker.collectors.explorer import collect_explorer
from otlocker.collectors.run_keys import collect_run_keys
from otlocker.context import ScanContext
from otlocker.registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    KEY_READ,
    KEY_SET_VALUE,
    KEY_WOW64_32KEY,
    KEY_WOW64_64KEY,
    REG_SZ,
    USER_RUN_PATH,
    RegistryChangedError,
    RegistryError,
    RegistryReader,
    RegistryView,
    WinregBackend,
    multi_string,
    stringify,
)
from otlocker.registry_data import registry_data_fingerprint
from tests.fake_registry import FakeRegistry


class RegistryTests(unittest.TestCase):
    def test_software_views_are_scanned_separately(self) -> None:
        registry = FakeRegistry()
        path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        registry.add(HKEY_LOCAL_MACHINE, path, {"App64": "64.exe"}, view=KEY_WOW64_64KEY)
        registry.add(HKEY_LOCAL_MACHINE, path, {"App32": "32.exe"}, view=KEY_WOW64_32KEY)
        issues = []
        reader = RegistryReader(
            registry,
            issues,
            (
                RegistryView(KEY_WOW64_64KEY, "64-bit"),
                RegistryView(KEY_WOW64_32KEY, "32-bit"),
            ),
        )
        ctx = ScanContext(reader=reader, issues=issues)
        result = collect_run_keys(ctx)
        by_name = {entry.name: entry for entry in result.entries}
        self.assertEqual(by_name["App64"].view, "64-bit")
        self.assertEqual(by_name["App32"].view, "32-bit")
        self.assertIn("[64-bit]", by_name["App64"].location)
        self.assertIn("[32-bit]", by_name["App32"].location)

    def test_com_resolution_stays_in_source_view(self) -> None:
        registry = FakeRegistry()
        clsid = "{12345678-1234-1234-1234-123456789ABC}"
        source = r"Software\Microsoft\Windows\CurrentVersion\Explorer\ShellServiceObjects"
        classes = r"Software\Classes\CLSID" + "\\" + clsid + r"\InProcServer32"
        for flag, label in ((KEY_WOW64_64KEY, "64"), (KEY_WOW64_32KEY, "32")):
            registry.add(HKEY_LOCAL_MACHINE, source, {clsid: label}, view=flag)
            registry.add(HKEY_LOCAL_MACHINE, classes, {"": label + ".dll"}, view=flag)
        issues = []
        reader = RegistryReader(
            registry,
            issues,
            (RegistryView(KEY_WOW64_64KEY, "64-bit"), RegistryView(KEY_WOW64_32KEY, "32-bit")),
        )
        result = collect_explorer(ScanContext(reader=reader, issues=issues))
        commands = {entry.view: entry.command for entry in result.entries}
        self.assertEqual(commands["64-bit"], "64.dll")
        self.assertEqual(commands["32-bit"], "32.dll")

    def test_winreg_delete_rechecks_data_and_uses_only_value_write_access(self) -> None:
        winreg = MagicMock()
        handle = winreg.OpenKey.return_value.__enter__.return_value
        winreg.QueryValueEx.return_value = ("app.exe", REG_SZ)
        with patch("otlocker.registry._winreg", winreg):
            WinregBackend().delete_value_if_unchanged(
                HKEY_CURRENT_USER,
                USER_RUN_PATH,
                "App",
                0,
                REG_SZ,
                registry_data_fingerprint("app.exe"),
            )

        winreg.OpenKey.assert_called_once_with(
            HKEY_CURRENT_USER,
            USER_RUN_PATH,
            0,
            KEY_READ | KEY_SET_VALUE,
        )
        winreg.DeleteValue.assert_called_once_with(handle, "App")

    def test_winreg_delete_rejects_changes_and_disallowed_paths_before_write(self) -> None:
        winreg = MagicMock()
        winreg.QueryValueEx.return_value = ("changed.exe", REG_SZ)
        with patch("otlocker.registry._winreg", winreg):
            with self.assertRaises(RegistryChangedError):
                WinregBackend().delete_value_if_unchanged(
                    HKEY_CURRENT_USER,
                    USER_RUN_PATH,
                    "App",
                    0,
                    REG_SZ,
                    registry_data_fingerprint("original.exe"),
                )
            winreg.DeleteValue.assert_not_called()

            winreg.reset_mock()
            with self.assertRaises(RegistryError):
                WinregBackend().delete_value_if_unchanged(
                    HKEY_LOCAL_MACHINE,
                    USER_RUN_PATH,
                    "App",
                    0,
                    REG_SZ,
                    registry_data_fingerprint("changed.exe"),
                )
            with self.assertRaises(RegistryError):
                WinregBackend().delete_value_if_unchanged(
                    HKEY_CURRENT_USER,
                    USER_RUN_PATH + r"\Child",
                    "App",
                    0,
                    REG_SZ,
                    registry_data_fingerprint("changed.exe"),
                )
            winreg.OpenKey.assert_not_called()

    def test_registry_text_helpers_preserve_lists_and_limit_binary_dump(self) -> None:
        self.assertEqual(multi_string(["one", "two"]), ["one", "two"])
        self.assertEqual(multi_string("one\r\ntwo"), ["one", "two"])
        self.assertNotIn("FF FF FF", stringify(b"\xff" * 100, binary_limit=2))


if __name__ == "__main__":
    unittest.main()
