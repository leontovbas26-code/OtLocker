# OtLocker — техническая документация

**Версия программы:** 0.2.0

**Назначение документа:** описание фактических функций текущей версии OtLocker.

## 1. Назначение

OtLocker — портативная программа на Python для инвентаризации точек автозагрузки и загрузки компонентов Windows. Она показывает:

- имя объекта;
- команду, путь или идентификатор;
- точное расположение в реестре, файловой системе или WMI;
- тип объекта;
- состояние;
- дополнительные сведения;
- область — компьютер, текущий пользователь, классы Windows, планировщик или WMI;
- 32/64-bit представление реестра;
- оценку условия запуска.

Сканирование, командная строка и экспорт отчётов работают только на чтение. В графическом интерфейсе дополнительно доступно ограниченное удаление отдельных значений из двух пользовательских разделов `HKCU Run/RunOnce`.

OtLocker не выполняет найденные команды, скрипты, задачи и COM-серверы. Программа не запускает, не останавливает и не отключает найденные службы, драйверы и задачи.

## 2. Требования и запуск

### Требования

- Windows 10 или Windows 11 — целевые системы.
- Python 3.10 или новее.
- Стандартный модуль `tkinter` для графического интерфейса.
- Модуль `winreg` для работы с реестром Windows.
- WMIC — только для необязательного чтения WMI-подписок.

Внешние Python-пакеты не требуются. Для чтения некоторых системных разделов, задач и WMI могут потребоваться права администратора. Повышение прав не расширяет разрешённый список операций удаления.

### Графический интерфейс

```text
py -3 run_otlocker.py
```

При ассоциации `.pyw` с Python можно запустить двойным щелчком:

```text
run_otlocker.pyw
```

Это исходный файл запуска, а не `.exe` и не скомпилированная программа.

Через пакет:

```text
py -3 -m otlocker
```

### Командная строка

```text
py -3 run_otlocker.py --cli
```

На системе без Windows Registry CLI формирует пустой отчёт и сообщение о недоступности реестра. Для фактической инвентаризации нужна Windows.

## 3. Графический интерфейс

### Вкладка «Автозагрузка»

Все категории находятся в одной общей вкладке. Слева отображается список категорий с количеством найденных записей. Справа показываются описание выбранной категории и таблица.

Колонки таблицы:

| Колонка | Содержимое |
|---|---|
| Имя | Имя значения, службы, задачи, файла или компонента |
| Команда / объект | Команда, путь, CLSID, скрипт или другое представление объекта |
| Расположение | Раздел реестра, файл, каталог или WMI-класс |
| Состояние | Режим запуска, включение, условность или ограничение чтения |
| Подробности | Параметры, триггеры, типы действий и дополнительные метаданные |

Доступны вертикальная и горизонтальная прокрутка.

### Поиск

Поле «Поиск» выполняет регистронезависимый поиск подстроки внутри выбранной категории. Проверяются:

- имя;
- команда или объект;
- расположение;
- состояние;
- подробности.

Поиск не скрывает и не удаляет данные в системе. Он только фильтрует строки текущего отчёта.

### Карточка записи

При выборе строки ниже таблицы показывается её полное представление в формате JSON. Область предназначена только для чтения; отображаемый текст не выполняется.

### Обновление

Кнопка «Обновить» запускает новое сканирование в фоновом потоке. Автоматическое сканирование также выполняется после открытия окна. Во время сканирования и удаления повторный запуск этих операций блокируется.

### Ошибки и ограничения

Отдельная вкладка «Ошибки и ограничения» содержит:

- ошибки доступа и разбора;
- предупреждения и информационные сообщения;
- категорию каждой проблемы;
- ограничения текущего сканирования;
- правила и область доступного удаления.

Ошибка одного необязательного источника не останавливает остальные коллекторы.

### Экспорт из GUI

Кнопки «Экспорт JSON» и «Экспорт CSV» сохраняют текущий отчёт в выбранный файл. До завершения первого сканирования экспорт недоступен.

### Строка состояния

Внизу окна показываются:

- ход сканирования или удаления;
- общее число записей;
- число ошибок и предупреждений;
- результат экспорта;
- результат удаления.

## 4. Параметры командной строки

| Параметр | Функция |
|---|---|
| `--cli` | Сканировать без открытия GUI |
| `--quiet` | Не печатать каждую запись; итоги, проблемы и экспорт сохраняются |
| `--export PATH` | Сохранить отчёт и завершить работу; также переводит программу в CLI-режим |
| `--format` | Явно выбрать формат `json` или `csv` независимо от расширения файла |
| `--list-categories` | Вывести категории и их описания без сканирования |
| `--version` | Вывести версию программы |

Примеры:

```text
py -3 run_otlocker.py --list-categories
py -3 run_otlocker.py --version
py -3 run_otlocker.py --cli --quiet
py -3 run_otlocker.py --cli --export otlocker-report.json
py -3 run_otlocker.py --cli --export otlocker-report.csv --format csv
py -3 run_otlocker.py --export report.json
```

В обычном CLI-режиме для каждой записи печатаются категория, имя, команда, расположение, состояние и подробности, если они заданы. Проблемы выводятся в `stderr`, после чего печатается общий счётчик.

Параметров удаления в CLI нет. Код возврата `0` после сканирования не означает отсутствие проблем: их число выводится отдельно. Код `2` используется при ошибке запуска GUI или сохранения отчёта.

## 5. Структура записи и отчёта

Каждая запись имеет следующие публичные поля:

| Поле | Описание |
|---|---|
| `category` | Идентификатор категории |
| `name` | Отображаемое имя |
| `command` | Команда, путь, идентификатор или текстовое представление данных |
| `location` | Источник записи |
| `kind` | Тип объекта или действия |
| `status` | Состояние |
| `details` | Дополнительные сведения |
| `scope` | Область объекта |
| `view` | Представление реестра, если применимо |
| `autostart` | `true`, `false` или `null` |

Значение `autostart` — оценка конкретного коллектора:

- `true` — объект относится к автоматическому или активному механизму;
- `false` — механизм отключён или не относится к автоматическому запуску;
- `null` — запуск условный, зависит от другого компонента либо неизвестен.

Это не гарантия фактического выполнения объекта.

Перед выводом записи дедуплицируются и сортируются по категории, имени, команде и расположению. Одинаковые проблемы также дедуплицируются.

## 6. Полный список категорий и читаемых источников

### 6.1. Run (`run`)

Читаются `HKLM` и текущий `HKCU`:

- `Software\Microsoft\Windows\CurrentVersion\Run`;
- `Software\Microsoft\Windows\CurrentVersion\RunEx`;
- `Software\Microsoft\Windows\CurrentVersion\RunServices`;
- `Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run`;
- `Software\Microsoft\Windows NT\CurrentVersion\Windows`, значения `Load` и `Run`;
- Terminal Server install shadow-копии `Run`.

Дополнительно в `HKLM` обрабатываются:

- RDP `Wds\rdpwd\StartupPrograms`;
- Citrix `Wds\icawd\StartupPrograms`;
- прямые значения и дочерний раздел `StartupPrograms`;
- списки из нескольких строк и команд, разделённых запятыми;
- ActiveSync/Windows Mobile `AutoStartOnConnect` и `AutoStartOnDisconnect`.

RDP, Citrix и ActiveSync помечаются как условный запуск.

### 6.2. RunOnce (`runonce`)

Читаются `HKLM` и текущий `HKCU`:

- `CurrentVersion\RunOnce`;
- `CurrentVersion\RunServicesOnce`;
- `CurrentVersion\RunOnceEx` и дочерние разделы;
- Terminal Server install shadow-копии `RunOnce` и `RunOnceEx`.

Дочерние разделы `RunOnceEx` читаются с защитой от зацикливания и ограничением в 256 посещённых разделов. `DllName` отдельно помечается как DLL-обработчик.

Для имён значений учитываются префиксы:

- `!` — значение удаляется после выполнения команды;
- `*` — запуск разрешён даже в безопасном режиме.

### 6.3. Startup (`startup`)

Обнаруживаются личная и общая папки Startup через:

- Windows known folders `SHGetFolderPathW`;
- `APPDATA` и `PROGRAMDATA`;
- `Explorer\User Shell Folders`;
- `Explorer\Shell Folders`;
- значения `Startup` и `Common Startup`;
- раскрытие переменных окружения вида `%NAME%`.

Повторяющиеся пути удаляются. Каталог читается без рекурсии. Показываются обычные файлы и символические ссылки; `desktop.ini` и `thumbs.db` пропускаются.

Для известных исполняемых и запускаемых расширений устанавливается `autostart=true`. Список включает `.exe`, `.dll`, `.com`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.jse`, `.wsf`, `.wsh`, `.lnk`, `.url`, `.msi`, `.scr`, `.py`, `.pyw`, `.jar`, `.hta`, `.cpl`, `.ocx` и `.appref-ms`. Для остальных файлов условие запуска остаётся неизвестным.

Цель `.lnk` не декодируется.

### 6.4. Winlogon (`winlogon`)

Читаются `HKLM` и текущий `HKCU`:

- `Shell`;
- `Userinit`;
- `GinaDLL` с пометкой legacy;
- `AppSetup`;
- `VMApplet`;
- `Taskman`;
- `IconServiceLib`;
- `Notify\DLLName` и DLL обработчиков в дочерних разделах;
- `GPExtensions\DllName` и дочерние расширения;
- `AlternateShells\AvailableShells` и вложенные описания;
- policy `CurrentVersion\Policies\System\Shell`.

Значения `UIHost` и `LogonUI` относятся к категории LogonUI, а `CmdLine` — к Cmd line.

### 6.5. LogonUI (`logonui`)

Обрабатываются:

- Winlogon `UIHost` и `LogonUI`;
- `CurrentVersion\Authentication\LogonUI`;
- `Windows NT\CurrentVersion\Authentication\LogonUI`;
- значения `UIHost`, `LogonUI`, `Shell`, `AppPath`, `Executable`;
- Credential Providers;
- Credential Provider Filters;
- PLAP Providers в обеих ветках `Authentication`.

CLSID провайдеров разрешается в COM-сервер без создания COM-объекта.

### 6.6. Cmd line (`cmd`)

Показываются:

- `Software\Microsoft\Command Processor\AutoRun` в `HKLM` и текущем `HKCU`;
- `HKLM\SYSTEM\Setup\CmdLine`;
- `HKLM\SYSTEM\CurrentControlSet\Control\WOW\cmdline`;
- `wowcmdline`;
- Winlogon `CmdLine`.

Для `AutoRun` сохраняется примечание, что `cmd /d` отключает эту функцию. Эти механизмы помечаются как условные.

### 6.7. AppInit_DLLs (`appinit`)

Читается `HKLM\Software\Microsoft\Windows NT\CurrentVersion\Windows`:

- `AppInit_DLLs`;
- `LoadAppInit_DLLs`;
- `RequireSignedAppInit_DLLs`.

По `LoadAppInit_DLLs` формируется состояние «Загрузка включена» или «Загрузка отключена». Оба параметра сохраняются в подробностях. Программные ключи читаются в отдельных registry views.

### 6.8. BootExecute (`bootexecute`)

Читается `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager`:

- `BootExecute`;
- `SetupExecute`;
- `Execute`.

Элементы `REG_MULTI_SZ` разделяются на отдельные записи с индексами. Они описываются как команды Session Manager до запуска оболочки.

### 6.9. Службы (`services`)

Перечисляются дочерние разделы `HKLM\SYSTEM\CurrentControlSet\Services`, которые классифицированы как службы Win32.

Извлекаются:

- `DisplayName`;
- `ImagePath`;
- `Type`;
- `Start`;
- `Parameters\ServiceDll` или прямой `ServiceDll`;
- `DelayedAutoStart`;
- признак interactive process.

Поддерживаются режимы:

| Значение `Start` | Отображение |
|---|---|
| 0 | Загрузка ядра (boot) |
| 1 | Системный запуск |
| 2 | Автоматически |
| 3 | Вручную |
| 4 | Отключено |

Отложенный автоматический запуск показывается отдельно. Различаются own process и shared process службы Win32.

### 6.10. Драйверы (`drivers`)

Из того же раздела `Services` выделяются драйверы по битам `Type`:

- kernel driver;
- file-system driver;
- adapter;
- recognizer driver.

Если `Type` отсутствует, используется эвристика по `.sys` в `ImagePath`. Показываются путь, режим запуска, тип драйвера и доступный `ServiceDll`.

### 6.11. Планировщик задач (`tasks`)

Рекурсивно читаются:

- `%SystemRoot%\System32\Tasks`;
- `%SystemRoot%\Tasks`, если это другой каталог.

Символические ссылки при рекурсивном чтении не используются. Файлы размером более 4 МиБ пропускаются с предупреждением.

Поддерживаются XML в UTF-8 и UTF-16, включая UTF-16 без BOM и XML-файлы без расширения `.xml`. DTD и ENTITY отклоняются. Корневой элемент должен быть `Task`.

Извлекаются:

- автор и описание;
- `Enabled` и `Hidden`;
- типы триггеров, их состояние и `StartBoundary`;
- `UserId` или `GroupId`, `RunLevel`, `LogonType`;
- действия `Exec`: команда, аргументы и рабочий каталог;
- `ComHandler`: CLSID;
- `SendEmail`: отправитель, получатель, тема и сервер;
- `ShowMessage`: заголовок и текст;
- неизвестные типы действий с соответствующей пометкой.

Задача без действий тоже показывается. Итоговый `autostart` зависит от состояния задачи и наличия включённого триггера.

Legacy `.job` только обнаруживается; бинарное содержимое не декодируется. Действия задач не выполняются.

### 6.12. Active Setup (`active_setup`)

Читаются `HKLM` и `HKCU`:

```text
Software\Microsoft\Active Setup\Installed Components
```

Для дочерних компонентов извлекаются `StubPath`, `ComponentName`, `Version` и `IsInstalled`. Отображаются состояние установки и версия.

### 6.13. Group Policy (`group_policy`)

Читаются `HKLM` и текущий `HKCU`:

- `CurrentVersion\Group Policy\Scripts`;
- `Policies\Microsoft\Windows\System\Scripts`.

Рекурсия ограничена глубиной 5. Поддерживаются значения:

- `Script`;
- `PSScripts`;
- `Command`;
- `LogonScript`;
- `LogoffScript`;
- `StartupScript`;
- `ShutdownScript`.

Дополнительно учитываются `Parameters`, `FileSysPath`, `DisplayName` и `Enabled`. Относительные пути объединяются с `FileSysPath`, параметры добавляются к команде.

Отдельно читается `HKCU\Environment\UserInitMprLogonScript`.

Из локальных каталогов показываются файлы Machine Startup/Shutdown и User Logon/Logoff под `%SystemRoot%\System32\GroupPolicy`.

### 6.14. IFEO / Hijacks (`ifeo`)

Читаются:

- `HKLM\Software\Microsoft\Windows NT\CurrentVersion\Image File Execution Options` и дочерние разделы приложений;
- глобальный `SilentProcessExit`;
- `AeDebug`.

Глубина вложенности ограничена 4. Как отдельные записи поддерживаются:

- `Debugger`;
- `VerifierDlls`;
- `MonitorProcess`;
- `DllString`;
- `DllName`;
- `FilterFullPath`;
- `CommandLine`;
- `GlobalFlag`.

`ReportingMode` учитывается в подробностях поддерживаемых записей. Эти записи помечаются как условные. `GlobalFlag` отдельно описывается как флаг, а не команда запуска.

### 6.15. Explorer (`explorer`)

Читаются `HKLM` и текущий `HKCU`:

- Shell Service Objects;
- Shared Task Scheduler;
- Shell Execute Hooks;
- Browser Helper Objects;
- MyComputer NameSpace;
- RemoteComputer NameSpace;
- ControlPanel NameSpace;
- Desktop NameSpace.

Из `HKCR` читаются обработчики для:

- `*`: ContextMenuHandlers, PropertySheetHandlers, CopyHookHandlers, DragDropHandlers;
- `Directory`: ContextMenuHandlers и CopyHookHandlers;
- `Directory\Background`: ContextMenuHandlers;
- `Folder`: ContextMenuHandlers, PropertySheetHandlers, ColumnHandlers, DragDropHandlers;
- `AllFilesystemObjects`: ContextMenuHandlers.

CLSID по возможности разрешается в `InProcServer32` или `LocalServer32`. Нестандартная регистрация без CLSID сохраняется с пометкой, что текст может быть описанием, а не командой.

### 6.16. Internet Explorer (`ie`)

Читаются `HKLM` и текущий `HKCU`:

- `Internet Explorer\Toolbar\WebBrowser`;
- `Internet Explorer\Toolbar\Explorer`;
- дочерние разделы `Toolbar`;
- дочерние разделы `Extensions`.

Для Extensions обрабатываются `Exec`, `Script`, `CLSID` и `ToolBandCLSID`. COM-классы разрешаются без создания COM-объекта. Содержимое `Exec` и `Script` только показывается.

### 6.17. KnownDLLs (`known_dlls`)

Читается:

```text
HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\KnownDLLs
```

Показываются непустые значения. `DllDirectory` и `DllDirectory32` помечаются как каталоги поиска, а не исполняемые файлы. Загрузка остальных библиотек описывается как зависящая от процесса.

### 6.18. LSA (`lsa`)

Читается `HKLM\SYSTEM\CurrentControlSet\Control\Lsa`:

- `Authentication Packages`;
- `Notification Packages`;
- `Security Packages`.

Элементы списков разделяются на отдельные записи и помечаются как пакеты, загружаемые LSASS.

### 6.19. Print Monitors (`print`)

Читаются дочерние разделы:

```text
HKLM\SYSTEM\CurrentControlSet\Control\Print\Monitors
```

Для каждого монитора показывается значение `Driver` и пометка о загрузке DLL спулером.

### 6.20. Network / Winsock (`network`)

Обрабатывается `NetworkProvider\Order\ProviderOrder`, включая списки и значения через запятую. Для каждого провайдера читается соответствующий `Services\<имя>\NetworkProvider`:

- `ProviderPath`;
- `Class`;
- `Name`.

Если регистрация провайдера не найдена, сохраняется отдельная запись об этом.

Для `WinSock2\Parameters` показываются наличие и размер бинарных `Protocol_Catalog9` и `Namespace_Catalog5`. Их содержимое не декодируется.

### 6.21. Codecs (`codecs`)

Читается `HKLM\Software\Microsoft\Windows NT\CurrentVersion\Drivers32`. Показываются непустые значения как legacy codecs/drivers с условной загрузкой при обращении к медиа.

### 6.22. WMI (`wmi`)

Через локальный `%SystemRoot%\System32\wbem\wmic.exe` читается пространство `root\subscription`.

Запрашиваются независимо:

| Класс | Поля |
|---|---|
| `__EventFilter` | `Name`, `Query`, `QueryLanguage` |
| `CommandLineEventConsumer` | `Name`, `CommandLineTemplate`, `ExecutablePath` |
| `ActiveScriptEventConsumer` | `Name`, `ScriptText`, `ScriptingEngine` |
| `__FilterToConsumerBinding` | `Filter`, `Consumer` |

Ответ WMIC разбирается как CSV. Поддерживаются UTF-16, UTF-8 и системная кодировка. Ошибка одного класса не скрывает остальные.

Фильтры и потребители помечаются как условные; связка фильтра и потребителя получает `autostart=true`. Поле `command` в WMI-записях ограничивается 4000 символами для отображения.

WMIC может отсутствовать или быть отключён. Таймаут запроса по умолчанию — 15 секунд.

## 7. Разрешение COM-классов

Для найденных CLSID проверяются:

- `InProcServer32`;
- `LocalServer32`;
- значение по умолчанию;
- запасные значения `ServerExecutable` и `CommandLine`.

Учитываются регистрации `HKCR`, `HKLM\Software\Classes` и `HKCU\Software\Classes`. При явном 32/64-bit источнике поиск остаётся в том же registry view. Кэш зависит от CLSID и view, поэтому сервер из другого представления не подставляется.

Если сервер не найден, исходный CLSID и сообщение о неразрешённой регистрации сохраняются в отчёте. `CoCreateInstance` и запуск COM-сервера не используются.

## 8. Registry views и отображение данных

На 64-bit Windows программные разделы читаются отдельно как:

- `64-bit`;
- `32-bit`.

Это позволяет показывать записи, связанные с `Wow6432Node`, не смешивая их с 64-bit регистрациями. На 32-bit системе используется представление по умолчанию.

Двоичные значения в таблице показываются как общий размер и первые 24 байта в hex. Списки отображаются через ` | `. Пустые значения обычно пропускаются коллекторами.

Внутренние идентификаторы источника и SHA-256, используемые для безопасного удаления, не добавляются в обычные JSON/CSV-отчёты.

## 9. Экспорт JSON

JSON сохраняется в UTF-8 с отступами. Родительские каталоги создаются автоматически.

Структура:

```json
{
  "tool": "OtLocker",
  "version": "0.2.0",
  "mode": "read-only",
  "generated_at": "ISO-8601 timestamp",
  "computer": "COMPUTER",
  "user": "USER",
  "platform": "OS platform details",
  "entries": [
    {
      "category": "run",
      "name": "Example",
      "command": "C:\\Apps\\example.exe",
      "location": "HKCU\\...\\Run",
      "kind": "REG_SZ",
      "status": "",
      "details": "",
      "scope": "Текущий пользователь",
      "view": "64-bit",
      "autostart": true
    }
  ],
  "issues": [
    {
      "category": "tasks",
      "message": "Description",
      "severity": "warning"
    }
  ],
  "limitations": [
    "Description"
  ]
}
```

Поле `mode: read-only` описывает сканирование и экспорт. Оно не означает отсутствие отдельной ограниченной операции удаления в GUI.

## 10. Экспорт CSV

CSV сохраняется в `UTF-8 with BOM` для удобного открытия в Excel. Колонки идут в следующем порядке:

1. `category`
2. `name`
3. `command`
4. `location`
5. `kind`
6. `status`
7. `details`
8. `scope`
9. `view`
10. `autostart`

Если текст ячейки после пробелов начинается с `=`, `+`, `-` или `@`, перед ним добавляется апостроф. Это предотвращает интерпретацию содержимого как формулы электронной таблицы.

Формат выбирается явным `--format`, затем расширением файла; без обоих параметров используется JSON. Поддерживаются только JSON и CSV.

## 11. Удаление значения в GUI

### Разрешённые расположения

Удалить можно только отдельное значение, включая значение по умолчанию, из одного из двух точных разделов:

```text
HKCU\Software\Microsoft\Windows\CurrentVersion\Run
HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce
```

Поддерживаются представление по умолчанию, а также 32-bit и 64-bit views. Удаляется значение, а не весь раздел.

Кнопка «Удалить значение…» активна только когда:

- выбрана запись из одного из этих разделов;
- категория соответствует разделу;
- сохранены тип и fingerprint исходных данных;
- не выполняются сканирование или другое удаление.

### Порядок операции

1. Пользователь выбирает запись и нажимает кнопку удаления.
2. Выбирается путь нового JSON backup. Существующий файл не перезаписывается.
3. В подтверждении показываются раздел, имя, данные, путь backup и путь журнала.
4. Значение повторно читается и сравнивается с сканированием по типу и SHA-256 типизированных данных.
5. Создаётся backup и записывается событие `delete_prepared`. Без успешного backup или начальной записи журнала удаление не начинается.
6. Backend независимо проверяет root, путь и view, повторно читает значение и только затем вызывает `DeleteValue`.
7. Записывается `deleted` или `delete_failed`, после чего список обновляется.

Ключ открывается с `KEY_READ | KEY_SET_VALUE` только для этой операции. Повторная проверка уменьшает вероятность удаления устаревшей записи, но не является транзакцией Windows Registry.

Если не удалось записать итоговый журнал после успешного удаления, GUI показывает отдельное предупреждение. Пока фоновое удаление выполняется, закрыть окно кнопкой закрытия нельзя.

### Запрещённые операции

Не поддерживаются:

- удаление из `HKLM`, `HKU` или других профилей;
- `RunEx`, `RunServices`, `RunServicesOnce`;
- `RunOnceEx` и дочерние разделы;
- Terminal Server shadow keys;
- `Winlogon`, `LogonUI`, `BootExecute`, `AppInit_DLLs`;
- IFEO, Explorer, IE, LSA, KnownDLLs, Network, Codecs;
- службы, драйверы, задачи, Startup, Group Policy и WMI;
- создание и изменение значений;
- удаление разделов и файлов;
- отключение, остановка или запуск объектов;
- удаление через CLI.

Автоматического восстановления из backup нет.

## 12. Формат резервной копии

Backup использует схему:

```text
otlocker-registry-value-backup-v1
```

В файл сохраняются:

- версия OtLocker;
- UTC-время создания;
- операция `delete_value`;
- root, путь, view, имя значения и категория;
- числовой и текстовый тип registry value;
- исходные данные;
- SHA-256 типизированных данных;
- fingerprint сканирования;
- исходные category, name, command и location.

Данные кодируются с сохранением типа:

| Тип | Представление |
|---|---|
| `None` | `{"type":"none"}` |
| `bool` | `type` и `value` |
| `int` | десятичное число строкой, чтобы не терять точность QWORD |
| `str` | `type` и `value` |
| `bytes` | Base64 |
| `list` | рекурсивный массив `items` |
| `tuple` | рекурсивный массив `items` с отдельным типом |

SHA-256 вычисляется от канонического JSON типизированных данных. Это fingerprint значения, а не хеш всего backup-файла.

## 13. Журнал удаления

Журнал — UTF-8 JSONL, по одному JSON-объекту на строку. По умолчанию используется:

```text
%LOCALAPPDATA%\OtLocker\deletions.jsonl
```

Если `%LOCALAPPDATA%` не задана:

```text
~/.otlocker/deletions.jsonl
```

События:

- `delete_prepared` — backup создан, операция подготовлена;
- `deleted` — удаление завершено;
- `delete_failed` — backend-удаление не подтверждено, сохраняется текст ошибки.

Ошибки до записи `delete_prepared` показываются в GUI, но не всегда попадают в журнал. В записи журнала входят UTC-время, версия, целевой раздел и значение, путь backup; для ошибки дополнительно сохраняется `error`. Backup и журнал должны быть разными файлами. После каждого события выполняются `flush` и `fsync`.

## 14. Ограничения

- Отображаются только источники, перечисленные в этой документации; универсального списка всех возможных механизмов запуска нет.
- Читаются локальные `HKLM`, текущий `HKCU`, нужные классы `HKCR` и доступные файлы. Офлайн-кусты реестра и выгруженные профили других пользователей не подключаются.
- Legacy `.job` и бинарные каталоги Winsock только обнаруживаются.
- Цели `.lnk` не декодируются.
- Показаны не все COM-категории и расширения современных браузеров и Office.
- Не анализируются MBR/VBR, UEFI, kernel callbacks, rootkits, изменение системных файлов и DLL search-order hijacking без явной регистрации.
- Не выполняются проверка цифровых подписей, репутации, онлайн-проверка и автоматическая классификация объектов.
- Программа не отправляет найденные файлы или отчёты в сеть.
- WMI зависит от наличия и доступности WMIC.
- Ошибки доступа показываются в отчёте; они могут уменьшать полноту результатов.
- Реальные known folders, WMIC, GUI и операции с Windows Registry требуют проверки на целевой Windows-системе.

## 15. Структура проекта

| Путь | Назначение |
|---|---|
| `run_otlocker.py` | Portable launcher |
| `run_otlocker.pyw` | Launcher для ассоциированного двойного щелчка |
| `otlocker/__main__.py` | Запуск через `python -m otlocker` |
| `otlocker/cli.py` | Параметры и вывод CLI |
| `otlocker/gui.py` | Tkinter-интерфейс |
| `otlocker/scanner.py` | Оркестрация коллекторов, дедупликация и сортировка |
| `otlocker/categories.py` | Категории, описания и ограничения |
| `otlocker/models.py` | Записи, проблемы и отчёт |
| `otlocker/registry.py` | Чтение реестра, views и guarded deletion |
| `otlocker/registry_data.py` | Типизированное кодирование и fingerprint данных |
| `otlocker/deletion.py` | Allowlist, backup, журнал и удаление |
| `otlocker/exporters.py` | JSON и CSV |
| `otlocker/host.py` | Обнаружение Startup и Group Policy каталогов |
| `otlocker/context.py` | Общие зависимости и read-only command runner |
| `otlocker/collectors/` | Коллекторы категорий и COM-разрешение |
| `tests/` | In-memory registry, временные файлы и mocked winreg-тесты |

## 16. Проверка и тесты

Команды:

```text
python -m compileall -q otlocker tests run_otlocker.py run_otlocker.pyw
python -W error -m unittest discover -v
python run_otlocker.py --list-categories
python run_otlocker.py --cli --quiet
```

Текущий набор содержит 29 тестов. Проверяются:

- коллекторы и дополнительные расположения;
- 32/64-bit registry views;
- COM-разрешение в исходном view;
- UTF-16 XML без BOM;
- отключённые триггеры;
- Startup и Group Policy файлы;
- JSON/CSV-экспорт и защита CSV-ячеек;
- allowlist удаления;
- сохранение строковых, двоичных и multi-string данных;
- неизменность соседних значений и views;
- отказ при изменении значения;
- существующий backup;
- ошибки журнала;
- mocked `winreg` и запрет открытия неподходящих путей на запись.

Тесты используют in-memory registry, временные каталоги и mocked `winreg`. Они не заменяют проверку реального GUI и реестра на Windows. Найденные команды, COM-классы и задачи тесты не выполняют.

## 17. Конфиденциальность данных

Отчёты, backup и журнал могут содержать:

- имя компьютера и пользователя;
- локальные пути;
- команды и аргументы;
- текст скриптов;
- параметры задач и групповых политик.

Эти файлы следует хранить и передавать как конфиденциальные данные.
