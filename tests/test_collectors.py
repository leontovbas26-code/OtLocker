from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otlocker.collectors.explorer import collect_explorer
from otlocker.collectors.group_policy import collect_group_policy
from otlocker.collectors.ifeo import collect_ifeo
from otlocker.collectors.run_keys import collect_run_keys
from otlocker.collectors.services import collect_services
from otlocker.collectors.system import collect_system
from otlocker.collectors.winlogon import collect_winlogon
from otlocker.registry import (
    HKEY_CLASSES_ROOT,
    HKEY_CURRENT_USER,
    HKEY_LOCAL_MACHINE,
    REG_DWORD,
    REG_MULTI_SZ,
    RegistryValue,
)
from tests.fake_registry import FakeRegistry
from tests.helpers import make_context

CV = r"Software\Microsoft\Windows\CurrentVersion"
NT_CV = r"Software\Microsoft\Windows NT\CurrentVersion"
SESSION = r"SYSTEM\CurrentControlSet\Control\Session Manager"
SERVICES = r"SYSTEM\CurrentControlSet\Services"


class RunAndSystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = FakeRegistry()
        self.ctx = make_context(self.registry)

    def test_run_runonce_cmd_appinit_boot_and_active_setup(self) -> None:
        self.registry.add(HKEY_LOCAL_MACHINE, CV + r"\Run", {"One": r"C:\Apps\one.exe"})
        self.registry.add(HKEY_CURRENT_USER, CV + r"\Run", {"User": r"C:\Apps\user.exe"})
        self.registry.add(HKEY_LOCAL_MACHINE, CV + r"\RunOnceEx\0001", {"Install": r"C:\setup.exe /s"})
        self.registry.add(HKEY_CURRENT_USER, r"Software\Microsoft\Command Processor", {"AutoRun": "echo ready"})
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            NT_CV + r"\Windows",
            {
                "AppInit_DLLs": r"C:\Tools\inject.dll",
                "LoadAppInit_DLLs": (1, REG_DWORD),
                "RequireSignedAppInit_DLLs": (1, REG_DWORD),
            },
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            SESSION,
            {"BootExecute": RegistryValue("BootExecute", ["autocheck autochk *", r"C:\boot.exe"], REG_MULTI_SZ)},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            r"Software\Microsoft\Active Setup\Installed Components\{ABC}",
            {"StubPath": r"C:\setup\active.exe", "ComponentName": "Active component", "IsInstalled": (1, REG_DWORD)},
        )

        run_result = collect_run_keys(self.ctx)
        system_result = collect_system(self.ctx)
        entries = run_result.entries + system_result.entries

        self.assertIn(("run", r"C:\Apps\one.exe"), {(e.category, e.command) for e in entries})
        self.assertIn(("run", r"C:\Apps\user.exe"), {(e.category, e.command) for e in entries})
        self.assertTrue(any(e.category == "runonce" and "setup.exe" in e.command for e in entries))
        self.assertTrue(any(e.category == "cmd" and e.command == "echo ready" for e in entries))
        appinit = next(e for e in entries if e.category == "appinit")
        self.assertEqual(appinit.status, "Загрузка включена")
        self.assertTrue(appinit.autostart)
        self.assertEqual(len([e for e in entries if e.category == "bootexecute"]), 2)
        self.assertTrue(any(e.category == "active_setup" and e.command.endswith("active.exe") for e in entries))

    def test_winlogon_and_credential_provider_com_resolution(self) -> None:
        clsid = "{12345678-1234-1234-1234-123456789ABC}"
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            NT_CV + r"\Winlogon",
            {"Shell": "explorer.exe", "Userinit": r"C:\Windows\system32\userinit.exe,", "UIHost": r"C:\Windows\System32\LogonUI.exe"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            NT_CV + r"\Winlogon\Notify\TestHandler",
            {"DLLName": r"C:\Tools\notify.dll"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            CV + r"\Authentication\Credential Providers" + "\\" + clsid,
            {"": "Test credential provider"},
        )
        self.registry.add(
            HKEY_CLASSES_ROOT,
            r"CLSID" + "\\" + clsid + r"\InProcServer32",
            {"": r"C:\Tools\provider.dll"},
        )

        result = collect_winlogon(self.ctx)
        self.assertTrue(any(e.category == "winlogon" and e.command == "explorer.exe" for e in result.entries))
        self.assertTrue(any(e.category == "winlogon" and "notify.dll" in e.command for e in result.entries))
        provider = next(e for e in result.entries if e.category == "logonui" and "provider.dll" in e.command)
        self.assertEqual(provider.name, "Test credential provider")
        self.assertIsNone(provider.autostart)

    def test_services_and_drivers_keep_start_mode_and_service_dll(self) -> None:
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            SERVICES + r"\AppService",
            {
                "DisplayName": "Application service",
                "Type": (0x10, REG_DWORD),
                "Start": (2, REG_DWORD),
                "ImagePath": r"C:\Windows\System32\svchost.exe -k apps",
            },
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            SERVICES + r"\AppService\Parameters",
            {"ServiceDll": r"C:\Tools\app-service.dll"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            SERVICES + r"\KernelDriver",
            {"Type": (1, REG_DWORD), "Start": (0, REG_DWORD), "ImagePath": r"\SystemRoot\System32\drivers\kernel.sys"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            SERVICES + r"\DisabledService",
            {"Type": (0x10, REG_DWORD), "Start": (4, REG_DWORD), "ImagePath": r"C:\Tools\disabled.exe"},
        )

        result = collect_services(self.ctx)
        service = next(e for e in result.entries if e.name == "Application service")
        self.assertEqual(service.category, "services")
        self.assertTrue(service.autostart)
        self.assertIn("ServiceDll=", service.details)
        driver = next(e for e in result.entries if e.command.endswith("kernel.sys"))
        self.assertEqual(driver.category, "drivers")
        self.assertEqual(driver.status, "Загрузка ядра (boot)")
        disabled = next(e for e in result.entries if e.command.endswith("disabled.exe"))
        self.assertFalse(disabled.autostart)
        self.assertEqual(disabled.status, "Отключено")

    def test_unresolved_clsid_is_reported_without_aborting(self) -> None:
        clsid = "{FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF}"
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            CV + r"\Explorer\ShellServiceObjects",
            {clsid: "Missing class"},
        )
        result = collect_explorer(self.ctx)
        entry = next(e for e in result.entries if e.category == "explorer")
        self.assertEqual(entry.command, clsid)
        self.assertIn("не найдена", entry.details)

    def test_additional_cmd_rdp_and_active_sync_locations(self) -> None:
        self.registry.add(HKEY_LOCAL_MACHINE, r"SYSTEM\Setup", {"CmdLine": r"C:\setup\setup.exe"})
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\WOW",
            {"cmdline": r"C:\Tools\wow.exe", "wowcmdline": r"C:\Tools\wow16.exe"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Terminal Server\Wds\rdpwd",
            {"StartupPrograms": r"rdpclip,C:\Tools\remote.exe"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            r"Software\Microsoft\Windows CE Services\AutoStartOnConnect",
            {"Device": r"C:\Tools\sync.exe"},
        )
        entries = collect_run_keys(self.ctx).entries + collect_system(self.ctx).entries
        self.assertTrue(any(e.category == "cmd" and "setup.exe" in e.command for e in entries))
        self.assertTrue(any(e.category == "cmd" and "wow16.exe" in e.command for e in entries))
        self.assertTrue(any(e.category == "run" and "remote.exe" in e.command for e in entries))
        self.assertTrue(any(e.category == "run" and "sync.exe" in e.command for e in entries))

    def test_ifeo_explorer_and_group_policy(self) -> None:
        clsid = "{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}"
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            NT_CV + r"\Image File Execution Options\notepad.exe",
            {"Debugger": r"C:\Tools\debugger.exe"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            NT_CV + r"\Image File Execution Options\notepad.exe\SilentProcessExit",
            {"MonitorProcess": r"C:\Tools\monitor.exe", "ReportingMode": (1, REG_DWORD)},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            CV + r"\Explorer\ShellServiceObjects",
            {clsid: "Test shell object"},
        )
        self.registry.add(
            HKEY_CLASSES_ROOT,
            r"CLSID" + "\\" + clsid + r"\InProcServer32",
            {"": r"C:\Tools\shell.dll"},
        )
        self.registry.add(
            HKEY_LOCAL_MACHINE,
            CV + r"\Group Policy\Scripts\Startup\0",
            {"Script": "logon.py", "Parameters": "--once", "FileSysPath": r"C:\Scripts"},
        )

        ifeo = collect_ifeo(self.ctx)
        explorer = collect_explorer(self.ctx)
        policy = collect_group_policy(self.ctx)
        self.assertTrue(any(e.category == "ifeo" and "debugger.exe" in e.command for e in ifeo.entries))
        self.assertTrue(any(e.category == "ifeo" and "monitor.exe" in e.command for e in ifeo.entries))
        self.assertTrue(any(e.category == "explorer" and "shell.dll" in e.command for e in explorer.entries))
        self.assertTrue(any(e.category == "group_policy" and e.command == r"C:\Scripts\logon.py --once" for e in policy.entries))


if __name__ == "__main__":
    unittest.main()
