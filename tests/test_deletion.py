from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import otlocker.deletion as deletion_module
from otlocker.collectors.run_keys import collect_run_keys
from otlocker.deletion import (
    RUN_PATH,
    RUNONCE_PATH,
    DeletionError,
    delete_entry,
    get_deletion_target,
)
from otlocker.registry import (
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    KEY_WOW64_32KEY,
    KEY_WOW64_64KEY,
    REG_BINARY,
    REG_MULTI_SZ,
    REG_SZ,
    RegistryView,
    registry_view_label,
)
from otlocker.registry_data import decode_registry_data
from tests.fake_registry import FakeRegistry
from tests.helpers import make_context

CV = r"Software\Microsoft\Windows\CurrentVersion"
NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"


class DeletionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.backup = self.root / "backup.json"
        self.journal = self.root / "journal.jsonl"
        self.registry = FakeRegistry()
        self.original_command = r"C:\Apps\app.exe"
        self.registry.add(
            HKEY_CURRENT_USER,
            RUN_PATH,
            {"App": self.original_command, "Keep": r"C:\Apps\keep.exe"},
        )
        self.entry = self._entry(HKEY_CURRENT_USER, RUN_PATH, "App")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _entry(
        self,
        root: int,
        path: str,
        name: str,
        view: int = 0,
    ):
        ctx = make_context(self.registry)
        ctx.reader.software_views = (RegistryView(view, registry_view_label(view)),)
        result = collect_run_keys(ctx)
        matches = [
            entry
            for entry in result.entries
            if entry.registry_root == root
            and entry.registry_path.casefold() == path.casefold()
            and entry.registry_value_name.casefold() == name.casefold()
            and entry.registry_view == view
        ]
        self.assertEqual(len(matches), 1, (root, path, name, view, result.entries))
        return matches[0]

    def _events(self) -> list[str]:
        return [
            json.loads(line)["event"]
            for line in self.journal.read_text(encoding="utf-8").splitlines()
        ]

    def test_only_exact_hkcu_run_and_runonce_paths_are_allowed(self) -> None:
        self.registry.add(HKEY_CURRENT_USER, RUNONCE_PATH, {"Once": "once.exe"})
        self.assertIsNotNone(get_deletion_target(self.entry))
        self.assertIsNotNone(
            get_deletion_target(self._entry(HKEY_CURRENT_USER, RUNONCE_PATH, "Once"))
        )

        disallowed = (
            (HKEY_LOCAL_MACHINE, RUN_PATH, "App"),
            (HKEY_CURRENT_USER, CV + r"\RunEx", "App"),
            (HKEY_CURRENT_USER, CV + r"\RunServices", "App"),
            (HKEY_CURRENT_USER, CV + r"\Policies\Explorer\Run", "App"),
            (HKEY_CURRENT_USER, CV + r"\RunServicesOnce", "Once"),
            (HKEY_CURRENT_USER, CV + r"\RunOnceEx\0001", "Once"),
            (HKEY_CURRENT_USER, NT_CV + r"\Windows", "load"),
            (
                HKEY_CURRENT_USER,
                NT_CV + r"\Terminal Server\Install" + "\\" + RUN_PATH,
                "App",
            ),
        )
        for root, path, name in disallowed:
            with self.subTest(root=root, path=path):
                self.registry.add(root, path, {name: "command.exe"})
                entry = self._entry(root, path, name)
                self.assertIsNone(get_deletion_target(entry))

        self.assertIsNone(get_deletion_target(replace(self.entry, category="winlogon")))
        self.assertIsNone(
            get_deletion_target(replace(self.entry, registry_root=HKEY_LOCAL_MACHINE))
        )
        self.assertIsNone(get_deletion_target(replace(self.entry, registry_path=RUN_PATH + "\\Child")))

    def test_delete_creates_backup_and_journal_and_removes_only_selected_value(self) -> None:
        result = delete_entry(
            self.entry,
            self.backup,
            backend=self.registry,
            journal_path=self.journal,
        )

        self.assertTrue(result.deleted)
        key = self.registry.read_key(HKEY_CURRENT_USER, RUN_PATH)
        self.assertIsNotNone(key)
        self.assertIsNone(key.value("App"))
        self.assertIsNotNone(key.value("Keep"))
        self.assertEqual(
            self.registry.delete_calls,
            [(HKEY_CURRENT_USER, RUN_PATH, "App", 0)],
        )

        payload = json.loads(self.backup.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "otlocker-registry-value-backup-v1")
        self.assertEqual(payload["target"]["root"], "HKCU")
        self.assertEqual(payload["target"]["path"], RUN_PATH)
        self.assertEqual(payload["value"]["name"], "App")
        self.assertEqual(payload["value"]["kind"], REG_SZ)
        self.assertEqual(
            decode_registry_data(payload["value"]["data"]), self.original_command
        )
        self.assertEqual(self._events(), ["delete_prepared", "deleted"])
        self.assertNotIn("registry_root", self.entry.to_dict())
        self.assertNotIn(self.original_command, self.journal.read_text(encoding="utf-8"))

    def test_runonce_default_value_is_supported_without_losing_its_empty_name(self) -> None:
        self.registry.add(HKEY_CURRENT_USER, RUNONCE_PATH, {"": "once.exe"})
        entry = self._entry(HKEY_CURRENT_USER, RUNONCE_PATH, "")
        self.assertEqual(entry.name, "(по умолчанию)")

        delete_entry(
            entry,
            self.backup,
            backend=self.registry,
            journal_path=self.journal,
        )

        key = self.registry.read_key(HKEY_CURRENT_USER, RUNONCE_PATH)
        self.assertIsNone(key.value(""))
        payload = json.loads(self.backup.read_text(encoding="utf-8"))
        self.assertEqual(payload["value"]["name"], "")

    def test_value_changed_after_scan_aborts_before_backup(self) -> None:
        self.registry.replace_value(
            HKEY_CURRENT_USER, RUN_PATH, "App", "changed.exe"
        )

        with self.assertRaisesRegex(DeletionError, "изменилось после сканирования"):
            delete_entry(
                self.entry,
                self.backup,
                backend=self.registry,
                journal_path=self.journal,
            )

        self.assertFalse(self.backup.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.registry.delete_calls, [])
        key = self.registry.read_key(HKEY_CURRENT_USER, RUN_PATH)
        self.assertEqual(key.value("App").data, "changed.exe")

    def test_value_changed_during_delete_is_not_overwritten_or_removed(self) -> None:
        registry = self.registry

        class ChangingRegistry(FakeRegistry):
            def delete_value_if_unchanged(
                self, root, path, name, view, expected_kind, expected_sha256
            ) -> None:
                self.replace_value(root, path, name, "new-value.exe", view=view)
                super().delete_value_if_unchanged(
                    root, path, name, view, expected_kind, expected_sha256
                )

        changing = ChangingRegistry()
        changing.keys = registry.keys
        changing._lock = registry._lock
        entry = self._entry(HKEY_CURRENT_USER, RUN_PATH, "App")

        with self.assertRaisesRegex(DeletionError, "Удаление не подтверждено"):
            delete_entry(
                entry,
                self.backup,
                backend=changing,
                journal_path=self.journal,
            )

        key = changing.read_key(HKEY_CURRENT_USER, RUN_PATH)
        self.assertEqual(key.value("App").data, "new-value.exe")
        self.assertEqual(self._events(), ["delete_prepared", "delete_failed"])
        payload = json.loads(self.backup.read_text(encoding="utf-8"))
        self.assertEqual(
            decode_registry_data(payload["value"]["data"]), self.original_command
        )

    def test_existing_backup_is_not_overwritten_and_nothing_is_deleted(self) -> None:
        self.backup.write_text("do not overwrite", encoding="utf-8")

        with self.assertRaisesRegex(DeletionError, "уже существует"):
            delete_entry(
                self.entry,
                self.backup,
                backend=self.registry,
                journal_path=self.journal,
            )

        self.assertEqual(self.backup.read_text(encoding="utf-8"), "do not overwrite")
        self.assertEqual(self.registry.delete_calls, [])
        self.assertFalse(self.journal.exists())

    def test_journal_failure_prevents_deletion_but_keeps_backup(self) -> None:
        with self.assertRaisesRegex(DeletionError, "журнал"):
            delete_entry(
                self.entry,
                self.backup,
                backend=self.registry,
                journal_path=self.root,
            )

        self.assertTrue(self.backup.exists())
        self.assertEqual(self.registry.delete_calls, [])
        key = self.registry.read_key(HKEY_CURRENT_USER, RUN_PATH)
        self.assertIsNotNone(key.value("App"))

    def test_backup_and_journal_must_be_different_files(self) -> None:
        with self.assertRaisesRegex(DeletionError, "разными файлами"):
            delete_entry(
                self.entry,
                self.backup,
                backend=self.registry,
                journal_path=self.backup,
            )
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.registry.delete_calls, [])

    def test_success_is_not_hidden_if_final_journal_write_fails(self) -> None:
        real_append = deletion_module._append_journal

        def fail_final_record(path, record) -> None:
            if record["event"] == "deleted":
                raise OSError("simulated journal failure")
            real_append(path, record)

        with patch.object(
            deletion_module, "_append_journal", side_effect=fail_final_record
        ):
            result = delete_entry(
                self.entry,
                self.backup,
                backend=self.registry,
                journal_path=self.journal,
            )

        self.assertTrue(result.deleted)
        self.assertIn("Значение удалено", result.journal_error)
        self.assertEqual(self._events(), ["delete_prepared"])
        key = self.registry.read_key(HKEY_CURRENT_USER, RUN_PATH)
        self.assertIsNone(key.value("App"))

    def test_registry_views_are_isolated(self) -> None:
        self.registry.add(
            HKEY_CURRENT_USER,
            RUN_PATH,
            {"ViewApp": "64.exe"},
            view=KEY_WOW64_64KEY,
        )
        self.registry.add(
            HKEY_CURRENT_USER,
            RUN_PATH,
            {"ViewApp": "32.exe"},
            view=KEY_WOW64_32KEY,
        )
        entry = self._entry(
            HKEY_CURRENT_USER, RUN_PATH, "ViewApp", view=KEY_WOW64_32KEY
        )

        delete_entry(
            entry,
            self.backup,
            backend=self.registry,
            journal_path=self.journal,
        )

        key64 = self.registry.read_key(
            HKEY_CURRENT_USER, RUN_PATH, KEY_WOW64_64KEY
        )
        key32 = self.registry.read_key(
            HKEY_CURRENT_USER, RUN_PATH, KEY_WOW64_32KEY
        )
        self.assertEqual(key64.value("ViewApp").data, "64.exe")
        self.assertIsNone(key32.value("ViewApp"))

    def test_backup_preserves_binary_and_multi_string_types(self) -> None:
        cases = (
            ("Binary", b"\x00\xff\x10", REG_BINARY),
            ("Multi", ["one", "two"], REG_MULTI_SZ),
        )
        for index, (name, data, kind) in enumerate(cases):
            with self.subTest(name=name):
                self.registry.add(
                    HKEY_CURRENT_USER, RUN_PATH, {name: (data, kind)}
                )
                entry = self._entry(HKEY_CURRENT_USER, RUN_PATH, name)
                backup = self.root / f"backup-{index}.json"
                journal = self.root / f"journal-{index}.jsonl"
                delete_entry(
                    entry, backup, backend=self.registry, journal_path=journal
                )
                payload = json.loads(backup.read_text(encoding="utf-8"))
                self.assertEqual(payload["value"]["kind"], kind)
                self.assertEqual(decode_registry_data(payload["value"]["data"]), data)


if __name__ == "__main__":
    unittest.main()
