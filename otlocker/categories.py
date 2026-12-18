"""Categories shown inside the single «Автозагрузка» tab."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Category:
    id: str
    title: str
    description: str


CATEGORIES = (
    Category(
        "run",
        "Run",
        "Run, RunEx, RunServices и Policies\\Explorer\\Run; "
        "удаление только для HKCU\\...\\CurrentVersion\\Run",
    ),
    Category(
        "runonce",
        "RunOnce",
        "RunOnce, RunServicesOnce и RunOnceEx; "
        "удаление только для HKCU\\...\\CurrentVersion\\RunOnce",
    ),
    Category("startup", "Startup", "Личная и общая папки автозагрузки"),
    Category("winlogon", "Winlogon", "Shell, Userinit, Notify, GinaDLL и политика Shell"),
    Category("logonui", "LogonUI", "UIHost, Credential Providers и Credential Provider Filters"),
    Category("cmd", "Cmd line", "AutoRun, выполняемый при запуске cmd.exe"),
    Category("appinit", "AppInit_DLLs", "AppInit_DLLs и параметры их загрузки"),
    Category("bootexecute", "BootExecute", "BootExecute, SetupExecute и Execute"),
    Category("services", "Службы", "Все службы Win32 и их режим запуска"),
    Category("drivers", "Драйверы", "Драйверы ядра и файловых систем"),
    Category("tasks", "Планировщик задач", "XML-задачи Task Scheduler и наличие legacy .job"),
    Category("active_setup", "Active Setup", "Installed Components и значения StubPath"),
    Category("group_policy", "Group Policy", "Скрипты Startup, Shutdown, Logon и Logoff"),
    Category("ifeo", "IFEO / Hijacks", "Debugger, VerifierDlls и SilentProcessExit"),
    Category("explorer", "Explorer", "Shell-классы, обработчики и COM-расширения"),
    Category("ie", "Internet Explorer", "BHO, Toolbars и Extensions"),
    Category("known_dlls", "KnownDLLs", "Библиотеки из Session Manager\\KnownDLLs"),
    Category("lsa", "LSA", "Authentication, Notification и Security Packages"),
    Category("print", "Print Monitors", "DLL мониторов печати"),
    Category("network", "Network / Winsock", "NetworkProvider и состояние каталогов Winsock"),
    Category("codecs", "Codecs", "Legacy-драйверы и кодеки Drivers32"),
    Category("wmi", "WMI", "Фильтры, потребители и связки WMI event subscription"),
)

CATEGORY_TITLES = {category.id: category.title for category in CATEGORIES}
CATEGORY_DESCRIPTIONS = {
    category.id: category.description for category in CATEGORIES
}
CATEGORY_IDS = frozenset(CATEGORY_TITLES)

LIMITATIONS = (
    "Сканируются HKLM, текущий HKCU и доступные файлы локальной системы; "
    "выгруженные кусты других профилей и офлайн-образы Windows не читаются.",
    "Legacy-файлы планировщика .job и бинарные каталоги Winsock только "
    "обнаруживаются: их внутреннее содержимое не декодируется.",
    "Цели .lnk-ярлыков и не все COM-категории/расширения сторонних браузеров "
    "и Office декодируются; запись о самом объекте при этом сохраняется.",
    "Не анализируются MBR/VBR, UEFI, ядро, kernel callbacks, rootkits, "
    "патчинг файлов и DLL search-order hijacking без явной точки автозапуска.",
    "WMI читается через доступный WMIC и только для перечисленных классов "
    "подписок; отсутствующий или запрещённый WMIC отмечается в отчёте.",
    "OtLocker не проверяет подписи и репутацию, не загружает файлы в "
    "VirusTotal и не выносит вердикт «вирус/не вирус».",
    "Для полного чтения системных ключей, задач и WMI может потребоваться "
    "запуск от администратора; ошибки доступа показываются в отчёте.",
)
