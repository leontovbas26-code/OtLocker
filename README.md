# OtLocker

**OtLocker** — портативный просмотрщик точек автозагрузки и загрузки компонентов Windows. Сканирование, экспорт и CLI работают **только на чтение**. В GUI добавлено одно ограниченное изменение: удаление выбранного значения из двух разрешённых пользовательских разделов `HKCU Run/RunOnce` с резервной копией, подтверждением и журналом. Программа не отключает, не останавливает и не запускает найденные объекты.

Это не обход антивируса и не универсальное удаление вирусов. Наличие записи само по себе не означает, что она вредоносная.

## Запуск на Windows

Целевая система канала — Windows 10 Pro 22H2; проект ориентирован и на Windows 11, но реальные чтение и удаление registry нужно проверять на целевой машине или тестовой VM.

Требуется Python 3.10+ с обычным модулем `tkinter` (в стандартном установщике python.org он обычно уже есть). Внешние пакеты, компиляция и файлы `.bat`, `.ps1`, `.vbs` не нужны.

```text
py -3 run_otlocker.py
```

Если установщик Python ассоциировал `.pyw` с Python, для двойного щелчка можно использовать `run_otlocker.pyw`. Это не `.exe` и не скомпилированный файл.

Для более полного чтения системных разделов можно запустить ту же команду из терминала с правами администратора. Для удаления своей записи `HKCU` права администратора обычно не нужны. Повышение прав не расширяет список разрешённых путей.

В окне есть одна общая вкладка **«Автозагрузка»**. Слева выбирается категория, справа показываются записи, их команды и точные расположения. Доступны поиск, полная карточка записи и экспорт.

### Удаление значения в GUI

Кнопка **«Удалить значение…»** активна только для отдельного значения в одном из двух точных разделов:

```text
HKCU\Software\Microsoft\Windows\CurrentVersion\Run
HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce
```

Порядок операции:

1. Выберите запись и нажмите кнопку. Это реальное удаление значения реестра, а не скрытие строки таблицы.
2. Выберите имя нового JSON backup. Существующий файл перезаписываться не будет; без успешного backup удаление не начинается.
3. Проверьте показанные раздел, имя и данные значения и отдельно подтвердите операцию.
4. OtLocker повторно читает значение и сверяет его тип и SHA-256 с сканированием. При изменении или исчезновении значения операция отменяется. Перед удалением backend ещё раз проверяет данные, открыв ключ только с правами чтения и `KEY_SET_VALUE`.
5. После операции список автоматически обновляется.

Backup сохраняет исходное имя, тип и данные в типизированном JSON, включая двоичные данные и `REG_MULTI_SZ`. Автоматической кнопки восстановления нет: восстановление выполняется вручную. Журнал по умолчанию находится в `%LOCALAPPDATA%\OtLocker\deletions.jsonl` (при отсутствии `%LOCALAPPDATA%` — `~/.otlocker/deletions.jsonl`). Сначала записывается событие подготовки, затем результат; если итоговый журнал недоступен после удаления, GUI отдельно предупреждает об этом.

**Не разрешены:** `HKLM`, `HKU`, `RunEx`, `RunServices`, `RunServicesOnce`, `RunOnceEx` и дочерние ключи, Terminal Server shadow keys, `Winlogon`, `BootExecute`, `AppInit_DLLs`, IFEO, службы, драйверы, задачи, WMI, файлы Startup и все остальные источники. CLI не имеет аргументов удаления. Политика двух путей проверяется и в GUI/сервисе, и непосредственно в registry backend.

### Командная строка

```text
py -3 run_otlocker.py --list-categories
py -3 run_otlocker.py --cli --quiet
py -3 run_otlocker.py --cli --export otlocker-report.json
py -3 run_otlocker.py --cli --export otlocker-report.csv --format csv
```

JSON содержит метаданные, записи, ошибки доступа и ограничения. Поле `mode: read-only` описывает сканирование и экспорт; ограниченное удаление доступно только через отдельное действие в GUI. CSV открывается в Excel; используется UTF-8 with BOM.

## Категории

| Категория | Что читается |
|---|---|
| **Run** | `Run`, `RunEx`, `RunServices`, `Policies\Explorer\Run`, legacy `Windows\Load/Run`, Terminal Server install shadow keys, RDP/Citrix `StartupPrograms`, ActiveSync connect/disconnect |
| **RunOnce** | `RunOnce`, `RunServicesOnce`, `RunOnceEx` и его дочерние ключи |
| **Startup** | личная и общая папки Startup, включая перенаправленные пути из registry |
| **Winlogon** | `Shell`, `Userinit`, `Taskman`, `AppSetup`, `VmApplet`, `IconServiceLib`, `Notify`, `GPExtensions`, `GinaDLL`, alternate shells, policy `Shell` |
| **LogonUI** | `UIHost`, `LogonUI`, Credential Providers, Credential Provider Filters, PLAP Providers; CLSID разрешается без запуска COM-сервера |
| **Cmd line** | `Command Processor\AutoRun`, `SYSTEM\Setup\CmdLine`, WOW `cmdline`/`wowcmdline`, Winlogon `CmdLine` при его наличии |
| **AppInit_DLLs** | `AppInit_DLLs`, `LoadAppInit_DLLs`, `RequireSignedAppInit_DLLs` в 32/64-bit представлениях |
| **BootExecute** | `BootExecute`, `SetupExecute`, `Execute` в Session Manager |
| **Службы** | все зарегистрированные службы Win32, `ImagePath`, `Parameters\ServiceDll`, режим и отложенный запуск |
| **Драйверы** | драйверы ядра и файловых систем, включая boot/system/automatic/manual/disabled |
| **Планировщик задач** | XML-задачи Task Scheduler, включая файлы без расширения и UTF-16; legacy `.job` показывается как обнаруженный, но не декодируется |
| **Active Setup** | `Installed Components` и `StubPath` |
| **Group Policy** | `CurrentVersion\Group Policy\Scripts`, `Policies\Microsoft\Windows\System\Scripts`, локальные папки скриптов, `UserInitMprLogonScript` |
| **IFEO / Hijacks** | `Debugger`, `VerifierDlls`, `SilentProcessExit`, `MonitorProcess`, `DllString`, `FilterFullPath`, `AeDebug` |
| **Explorer** | Shell Service Objects, Shared Task Scheduler, Shell Execute Hooks, BHO, NameSpace, контекстные и другие распространённые shell handlers |
| **Internet Explorer** | Toolbars, Extensions, `Exec`, `Script`, COM-классы |
| **KnownDLLs** | `Session Manager\KnownDLLs` |
| **LSA** | Authentication Packages, Notification Packages, Security Packages |
| **Print Monitors** | DLL мониторов печати |
| **Network / Winsock** | NetworkProvider/ProviderOrder; бинарные каталоги Winsock только обнаруживаются |
| **Codecs** | legacy `Drivers32` |
| **WMI** | `__EventFilter`, `CommandLineEventConsumer`, `ActiveScriptEventConsumer`, `__FilterToConsumerBinding` через локальный read-only WMIC, если он установлен |

На 64-разрядной Windows программные ключи читаются в отдельных **64-bit** и **32-bit** registry views, поэтому `Wow6432Node` не теряется.

## Что ещё важно, но не входит в полный скан

Честно: универсального списка «абсолютно всех возможных автозагрузок» не существует, и этот проект не является ядерным или офлайн-форензик-анализатором.

- Читаются `HKLM`, текущий `HKCU` и доступные локальные файлы. Выгруженные кусты других пользователей и офлайн-образы Windows не подключаются.
- Старые бинарные `.job` и каталоги Winsock `Protocol_Catalog9`/`Namespace_Catalog5` только помечаются. Для их содержимого нужны отдельные парсеры.
- Цели `.lnk`-ярлыков не декодируются. Показаны не все COM-категории, расширения современных браузеров и Office.
- Не анализируются MBR/VBR, UEFI, kernel callbacks, rootkits, патчинг системных файлов и DLL search-order hijacking без явной регистрации.
- Нет проверки Authenticode, хэшей, VirusTotal и автоматического вердикта «вирус». OtLocker не отправляет файлы в сеть.
- WMI зависит от наличия и доступности устаревшего WMIC; ошибка или отсутствие WMIC отображается во вкладке **«Ошибки и ограничения»** и не прерывает остальной скан.

Отчёты, backup и журнал могут содержать имена пользователей, пути и текст скриптов. Храни их как конфиденциальные данные. Для проверки неизвестных программ и пробного удаления лучше использовать изолированную VM со снимком состояния.

## Тесты

Логика коллекторов и удаления тестируется без Windows на in-memory registry, временных файлах и mocked `winreg`:

```text
python -W error -m unittest discover -v
```

Тесты проверяют allowlist, backup/journal, повторную проверку изменённых данных, изоляцию registry views и запрет записи для неподходящих путей. Реальные чтение и удаление registry доступны только на Windows; перед использованием на рабочей системе проверь GUI и удаление на тестовой VM. Тесты не запускают найденные команды, COM-классы и задачи.

## Правила канала

Перед отправкой работы на «Недохакеры Lite» сверь её с актуальными правилами на официальном сайте: там есть ограничения на форматы файлов, компиляцию, вредоносные классы программ и отдельное предупреждение об чрезмерном использовании нейросети. OtLocker предназначен для анализа и инвентаризации, а не для обхода защит.

## Ссылки для сверки

- [Microsoft Sysinternals Autoruns](https://learn.microsoft.com/en-us/sysinternals/downloads/autoruns)
- [Microsoft: Run and RunOnce Registry Keys](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys)
- [Microsoft: cmd / AutoRun](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/cmd)
- [Microsoft: Credential Providers](https://learn.microsoft.com/en-us/windows/win32/secauthn/credential-providers-in-windows)
