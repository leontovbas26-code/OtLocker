from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from otlocker.collectors.startup import collect_startup
from otlocker.collectors.tasks import collect_tasks
from otlocker.collectors.wmi import collect_wmi
from otlocker.context import DirectorySource
from otlocker.exporters import export_report
from otlocker.models import Entry, ScanReport
from tests.fake_registry import FakeRegistry
from tests.helpers import FakeRunner, make_context


TASK_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Author>Test Author</Author><Description>Test task</Description></RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled></BootTrigger>
    <LogonTrigger><Enabled>true</Enabled><StartBoundary>2026-01-01T00:00:00</StartBoundary></LogonTrigger>
  </Triggers>
  <Principals><Principal><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><Enabled>true</Enabled><Hidden>false</Hidden></Settings>
  <Actions>
    <Exec><Command>C:\\Tools\\task.exe</Command><Arguments>--safe</Arguments><WorkingDirectory>C:\\Tools</WorkingDirectory></Exec>
    <ComHandler><ClassId>{12345678-1234-1234-1234-123456789ABC}</ClassId></ComHandler>
  </Actions>
</Task>
"""


class FileCollectorTests(unittest.TestCase):
    def test_extensionless_xml_tasks_and_legacy_job(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task_dir = root / "System32" / "Tasks" / "Microsoft" / "Test"
            task_dir.mkdir(parents=True)
            (task_dir / "ExtensionlessTask").write_text(TASK_XML, encoding="utf-8")
            (task_dir / "Disabled.xml").write_text(
                TASK_XML.replace("<Enabled>true</Enabled>", "<Enabled>false</Enabled>", 1)
                .replace("<BootTrigger>", "<TimeTrigger>", 1)
                .replace("</BootTrigger>", "</TimeTrigger>", 1),
                encoding="utf-8",
            )
            (task_dir / "Broken.xml").write_text("<Task>", encoding="utf-8")
            legacy_dir = root / "Tasks"
            legacy_dir.mkdir()
            (legacy_dir / "Old.job").write_bytes(b"binary job")

            ctx = make_context(FakeRegistry(), root)
            result = collect_tasks(ctx)
            self.assertTrue(any(e.name.startswith(r"\Microsoft\Test\ExtensionlessTask") and "task.exe --safe" in e.command for e in result.entries))
            self.assertTrue(any(e.kind == "Task COM handler" for e in result.entries))
            self.assertTrue(any(e.kind == "Task Scheduler 1.0" for e in result.entries))
            self.assertTrue(any("Broken.xml" in issue.message for issue in result.issues))
            self.assertTrue(all("Password" not in e.command for e in result.entries))

    def test_utf16_task_xml(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task_dir = root / "System32" / "Tasks"
            task_dir.mkdir(parents=True)
            (task_dir / "Utf16.xml").write_bytes(TASK_XML.encode("utf-16"))
            result = collect_tasks(make_context(FakeRegistry(), root))
            self.assertTrue(any("task.exe" in e.command for e in result.entries))

    def test_utf16_without_bom_and_disabled_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            task_dir = root / "System32" / "Tasks"
            task_dir.mkdir(parents=True)
            (task_dir / "NoBom.xml").write_bytes(TASK_XML.encode("utf-16-le"))
            disabled_trigger = TASK_XML.replace(
                "<BootTrigger><Enabled>true</Enabled></BootTrigger>",
                "<BootTrigger><Enabled>false</Enabled></BootTrigger>",
            ).replace(
                "<LogonTrigger><Enabled>true</Enabled>",
                "<LogonTrigger><Enabled>false</Enabled>",
            )
            (task_dir / "DisabledTriggers.xml").write_text(disabled_trigger, encoding="utf-8")
            result = collect_tasks(make_context(FakeRegistry(), root))
            self.assertTrue(any("NoBom" in e.name for e in result.entries))
            disabled = [e for e in result.entries if "DisabledTriggers" in e.name]
            self.assertTrue(disabled)
            self.assertTrue(all(e.autostart is False for e in disabled))

    def test_startup_folder_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            startup = root / "Startup"
            startup.mkdir()
            (startup / "app.lnk").write_bytes(b"shortcut")
            (startup / "notes.txt").write_text("not an executable", encoding="utf-8")
            (startup / "desktop.ini").write_text("hidden", encoding="utf-8")
            ctx = make_context(FakeRegistry(), root)
            ctx.startup_directories = (DirectorySource("Текущий пользователь", startup),)
            result = collect_startup(ctx)
            self.assertEqual(len(result.entries), 2)
            self.assertTrue(any(e.name == "app.lnk" and e.autostart for e in result.entries))
            self.assertTrue(any(e.name == "notes.txt" and e.autostart is None for e in result.entries))

            report = ScanReport(result.entries, result.issues, "TEST", "user", "test")
            json_path = export_report(report, root / "report.json")
            csv_path = export_report(report, root / "report.csv")
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["mode"], "read-only")
            self.assertEqual(len(payload["entries"]), 2)
            with csv_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertIn("command", rows[0])

    def test_csv_cells_cannot_become_spreadsheet_formulas(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            entry = Entry(
                category="run",
                name="=HYPERLINK(\"https://invalid.example\")",
                command="=1+1",
                location="HKLM\\Test",
            )
            report = ScanReport([entry], [], "TEST", "user", "test")
            path = export_report(report, root / "formula.csv")
            with path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
            self.assertTrue(row["command"].startswith("'="))
            self.assertTrue(row["name"].startswith("'="))

    def test_wmi_csv_is_data_not_execution(self) -> None:
        responses = {
            "__EventFilter": (0, b"Name,Query,QueryLanguage\r\nFilter1,SELECT * FROM __InstanceCreationEvent,WQL\r\n", b""),
            "CommandLineEventConsumer": (0, b"Name,CommandLineTemplate,ExecutablePath\r\nConsumer1,C:\\Tools\\consumer.exe,c:\\Tools\\consumer.exe\r\n", b""),
            "ActiveScriptEventConsumer": (0, b"Name,ScriptText,ScriptingEngine\r\n", b""),
            "__FilterToConsumerBinding": (0, b"Filter,Consumer\r\nFilterRef,ConsumerRef\r\n", b""),
        }
        runner = FakeRunner(responses)
        ctx = make_context(FakeRegistry(), runner=runner)
        result = collect_wmi(ctx)
        self.assertEqual(len(result.entries), 3)
        self.assertTrue(any(e.category == "wmi" and "consumer.exe" in e.command for e in result.entries))
        self.assertTrue(any(e.autostart for e in result.entries if e.kind == "WMI __FilterToConsumerBinding"))
        self.assertTrue(all(call[0].endswith("System32/wbem/wmic.exe") or call[0].endswith("System32\\wbem\\wmic.exe") for call in runner.calls))


if __name__ == "__main__":
    unittest.main()
