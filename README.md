# balmunlock

**Русский** · [English](README.en.md)

Утилита для разблокировки загрузчика **BALMUDA Phone (A101BM / X01A)** и установки **TWRP** на Windows (без WSL) и Linux. Основана на [E2r7hN07Fl47/unmuda](https://github.com/E2r7hN07Fl47/unmuda).

> **Разблокировка стирает все пользовательские данные.** Сохраните фото и файлы заранее. Бэкап `chkcode` нужен только для восстановления служебного раздела. Установка и откат TWRP на уже разблокированном телефоне данные не стирают.

Язык интерфейса выбирается автоматически по системе (RU/EN); переопределить можно флагами `--lang ru` или `--lang en`.

- [Совместимость](#compatibility)
- [Windows: быстрый старт](#windows)
- [Драйверы (Zadig)](#drivers)
- [TWRP и откат recovery](#twrp)
- [Linux](#linux)
- [Бэкапы и восстановление](#recovery)
- [Флаги и диагностика](#diagnostics)
- [Как это работает](#limitations)
- [Авторы и лицензия](#development)

<a id="compatibility"></a>
## Совместимость

Поддерживаются **A101BM** и **X01A** (образ TWRP общий).

| Сценарий | Требования |
| --- | --- |
| **Штатный анлок** | Стоковый **Android 12** (SDK 31, сборки `1.220–1.280`, патч безопасности раньше `2024-06-01`). Обновляться именно до `1.280` не обязательно — проверено на A101BM `1.220PO` и `1.280PO`. |
| **Повторный анлок из кастомной ROM** | LineageOS / другая система с включённым **Rooted debugging** («Отладка с root» в настройках разработчика; Magisk/su не используется). Если после анлока Android уходит в TWRP с `init_user0_failed`, выполните **Wipe → Format Data** (обычного Wipe Data недостаточно). |
| **Установка / обновление TWRP** | Любой Android (сток или кастом) с **уже разблокированным** загрузчиком. Root не нужен. |

<a id="setup"></a>
<a id="windows"></a>
## Windows: быстрый старт

1. Скачайте `balmunlock-vVERSION-windows-x64.zip` из [GitHub Releases](https://github.com/glebn2/balmunlock/releases) (Python, ADB/fastboot, драйверный пресет и TWRP уже внутри).
2. Распакуйте **весь архив** в отдельную папку с правом записи (рядом с `balmunlock.exe` должны остаться `_internal`, `platform-tools`, `tools`, `recovery`).
3. На телефоне: **О телефоне** → 7 раз по номеру сборки → в **Для разработчиков** включите **Отладку по USB** и **Заводскую разблокировку (OEM unlocking)**.
4. Подключите телефон кабелем с передачей данных, выберите «Передача файлов», разблокируйте экран и подтвердите запрос отладки.
5. Откройте PowerShell в папке с `balmunlock.exe` и запустите:

<a id="usage"></a>
```powershell
.\balmunlock.exe
```

В стартовом меню выберите действие:
1. **Только разблокировка загрузчика** (`--unlock`)
2. **Только TWRP** — нужен уже разблокированный загрузчик (`--install-recovery`)
3. **Разблокировка + TWRP** — сначала анлок, затем после первичной настройки Android и включения отладки установка TWRP (`--unlock-and-recovery`)
4. **Восстановить recovery из бэкапа** — откат прерванной или ненужной установки TWRP (`--recover --recovery-session` / `--restore-recovery`)

Во время анлока программа сама проверит fastboot, сделает две копии `chkcode`, переведёт телефон в загрузчик и дождётся вашего подтверждения. На BALMUDA Phone выберите **Unlock the bootloader** кнопками громкости и подтвердите выбор по подсказке на экране. Программа вернёт исходный `chkcode` и перезагрузит телефон.

<a id="drivers"></a>
### Драйверы (Zadig)

**В пунктах 1 и 3 просто дождитесь проверки fastboot.** Если нужный WinUSB уже есть на компьютере, но Windows выбрала другой драйвер, balmunlock предложит исправление. Нажмите **«Да»** в запросе Windows для `FastbootDriver.exe`. Оставьте телефон подключённым. Программа сама проверит связь и продолжит тот же сеанс.

При первой установке дождитесь подсказки про [Zadig](https://zadig.akeo.ie/). Установите указанный драйвер и оставьте окно balmunlock открытым. Программа повторит поиск сама.

| Режим | Что выбрать в Zadig | Драйвер |
| --- | --- | --- |
| **Fastboot** | `Device → Load Preset Device → tools/balmuda-fastboot.cfg` (USB ID `18D1:D00D`) | **WinUSB** |
| **DIAG** | `Options → List All Devices` → **`BALMUDA_Android (Interface 0)`**, все три поля USB ID: **`0482` `0A9D` `00`** (**не** `Interface 1 / 01` и **не** `Interface 2 / 02`) | **WinUSB** |

<details>
<summary>Если автоматический выбор драйвера не сработал</summary>

Windows может оставить прежний WinUSB даже после успешной установки пресета, особенно при подключении другого телефона.

1. Оставьте подключённым только нужный телефон в fastboot. В Диспетчере устройств (`devmgmt.msc`) найдите Android. В *Свойства → Сведения → ИД оборудования* проверьте `USB\VID_18D1&PID_D00D`.
2. Выберите *Обновить драйвер → Найти драйверы на этом компьютере → Выбрать из списка → Android Bootloader Interface*. Если его нет, нажмите *Установить с диска* и укажите `Android_Bootloader_Interface.inf`, созданный Zadig с пресетом выше. Номера `oem*.inf` на каждом ПК свои.
3. Оставьте окно открытым. Программа продолжит проверку автоматически. Если время ожидания истекло и появился запрос повтора, введите `yes`. При необходимости переподключите USB-кабель, оставив телефон в fastboot.

Автовыбор в интерактивной Windows-сборке применяется только при начальной проверке fastboot. Требуется один подходящий пакет из хранилища Windows и один подключённый загрузчик с ожидаемым серийным номером. Программа не удаляет другие пакеты. Для продолжения fastboot должен подтвердить серийный номер. При запуске из исходников или с `--non-interactive` автоматической установки нет.

</details>

<details>
<summary>Запуск из исходников и сборка Windows EXE</summary>

1. Установите [Python 3.13 x64](https://www.python.org/downloads/windows/) и [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows). Для сборки Windows нужен штатный компилятор .NET Framework 4.x (`Framework64\v4.0.30319\csc.exe`).
2. Распакуйте [Android Platform-Tools](https://developer.android.com/tools/releases/platform-tools) в `host-tools/platform-tools`.
3. Создайте venv и установите зависимости:

```powershell
python -m venv .\host-tools\python
& .\host-tools\python\Scripts\python.exe -m pip install --require-hashes -r .\requirements-windows.txt
& .\tools\host-python.ps1 tools/unlock.py
```

Сборка portable ZIP (образ TWRP берётся из `recovery/`, `--recovery-image PATH` или `--recovery-archive-url`; `--without-recovery` собирает без образа):

```powershell
& .\host-tools\python\Scripts\python.exe -m pip install --require-hashes -r .\build-support\requirements.txt
& .\host-tools\python\Scripts\python.exe build-support/build_windows.py
```

Проверка SHA-256 релизного архива: `Get-FileHash .\balmunlock-vVERSION-windows-x64.zip -Algorithm SHA256`. Тесты без телефона: `& .\tools\host-python.ps1 -m unittest discover -s tests -v`.

</details>

<a id="twrp"></a>
## TWRP и откат recovery

В комплект входит **TWRP 3.7.1_12-BALMUDA_Phone (20261031)** (расшифровка `/data`, ADB/MTP, ZIP/sideload, бэкапы, fastbootd).

- **Установка (пункт 2 или 3):** стартуйте из загруженного Android с отладкой по USB. По умолчанию TWRP ставится в текущий активный слот (`yes`). Можно ввести `a`/`b` (с переключением активного слота) или **`both`** (прошивает `recovery_a` и `recovery_b`, не меняя активный слот — удобно перед OTA).
- Перед записью утилита временно загружает TWRP (на экране выберите **Keep Read Only**), сохраняет оригиналы на ПК, проверяет SHA-256 и только потом прошивает отличающиеся разделы. Обрывы и таймауты чтения/скачивания бэкапа автоматически повторяются (до 3 попыток с перепроверкой телефона и хешей); **команды записи (`flash`) никогда не повторяются автоматически**.
- После проверки телефон остаётся в TWRP (для загрузки Android: **Reboot → System**; если меняли слот вручную, верните исходный слот для прежней системы).
- **Другой образ TWRP:** замените единственный `.img` в папке `recovery/` или укажите `--recovery-image PATH`. Проверка образа на ПК: `.\balmunlock.exe --check-recovery-image`. [Ручная инструкция](recovery/INSTALL.md).

При загрузке TWRP телефон может на несколько секунд переподключиться по USB для передачи файлов. Если копирование прервалось, оставьте кабель подключённым. Перед повторной попыткой программа проверит телефон, слот и исходные данные. До проверки всех выбранных бэкапов запись recovery не начнётся.

### Откат recovery из бэкапа (пункт 4)

Если прошивка recovery прервалась или нужно вернуть сохранённый оригинал:
1. Подключите тот же телефон в **fastboot** или **TWRP**.
2. Выберите **пункт 4** (или запустите `.\balmunlock.exe --recover --recovery-session "путь"` / `--restore-recovery "путь"`).
3. Программа найдёт и проверит бэкапы подключённого телефона. Проверьте дату, прошивку и разделы. Если появится список, введите номер нужного сеанса. При отсутствии локальных копий можно вставить путь к сохранённой папке. Для подтверждения введите `yes`. Enter отменяет операцию.

   Бэкап сохраняет содержимое на момент установки. Пометка `[TWRP: …]` означает, что указанный раздел уже содержал выбранный TWRP. Для возврата заводского recovery нужен более ранний бэкап.
4. Программа проверит загрузчик и бэкапы, временно загрузит сохранённый TWRP, восстановит только отличающиеся разделы и сверит хеши. Активный слот не меняется; после проверки телефон останется во временном TWRP.

> Бэкапы хранятся в `recovery-sessions/device-…/<UTC>-<id>/`. При копировании на флешку или другой диск **сохраняйте родительскую папку `device-…` вместе с `<UTC>-<id>`** — пункт 4 проверяет привязку каталога к серийному номеру.

<a id="linux"></a>
## Linux

Установите Python 3.9+, PyUSB, libusb-1.0, ADB и fastboot (или выполните `nix-shell` для Nix):

```bash
sudo apt install python3 python3-venv python3-pip libusb-1.0-0 adb fastboot
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -r tools/requirements.txt
bash unlock.sh
```

Настройте udev-права для DIAG (`0482:0A9D`) и fastboot (`18D1:D00D`); если DIAG занят `qcserial`, отвяжите его от `Interface 0`. Для запуска из исходников положите образ TWRP из [архива](https://github.com/glebn2/balmunlock/releases/download/v0.7.0/TWRP-3.7.1_12-BALMUDA_Phone-20261031.zip) в `recovery/`. Продолжение восстановления анлока: `bash unlock.sh --recover`.

<a id="recovery"></a>
## Бэкапы и восстановление анлока

Каждый телефон получает отдельную папку `sessions/device-…/` рядом с `balmunlock.exe` (для TWRP — `recovery-sessions/device-…/`). Не удаляйте их и при обновлении программы переносите `sessions/` и `recovery-sessions/` целиком.

Если анлок прервался — **не запускайте полный анлок с нуля**. Запустите `.\balmunlock.exe` (или `.\balmunlock.exe --recover`): утилита сама найдёт сеанс по серийнику, проверит обе копии `chkcode_backup*.bin` + `chkcode_backup.device.json` и предложит безопасно довести восстановление до конца. Во время записи `Ctrl+C` откладывается до завершения команды и сохранения журнала, но физический обрыв USB оно не отменяет — не дёргайте кабель при прошивке.

<a id="diagnostics"></a>
## Флаги и диагностика

| Флаг | Назначение |
| --- | --- |
| `--unlock` / `--install-recovery` / `--unlock-and-recovery` | Прямой запуск пунктов 1–3 без меню |
| `--recover` | Продолжить восстановление служебного раздела `chkcode` после прерванного анлока |
| `--recover --recovery-session [PATH]` или `--restore-recovery [PATH]` | Откат recovery из сохранённой папки `recovery-sessions/...` (пункт 4) |
| `--recovery-image PATH` / `--check-recovery-image` | Указать или проверить образ TWRP без подключения телефона |
| `--list-sessions` / `--session SERIAL_OR_KEY` | Показать или выбрать сохранённый сеанс анлока (`legacy` — старые файлы 0.1/0.2 в корне) |
| `--preflight` | Проверить зависимости на ПК без ADB/USB |
| `--verbose` | Печатать технический вывод команд в консоль (в `balmunlock.log` он пишется всегда) |
| `--prepare` / `--unlock-prepared` | Раздельные шаги подготовки бэкапов и анлока |
| `--guided` / `--non-interactive` / `--lang ru\|en` | Управление интерактивом и языком |

<details>
<summary>Типичные проблемы и низкоуровневые инструменты</summary>

- **ADB offline / unauthorized:** разблокируйте экран, подтвердите запрос отладки и введите `yes`.
- **Fastboot не виден.** Проверьте [привязку WinUSB и GUID](#drivers). При `????` fastboot уже видит устройство, но не прочитал серийный номер. Переподключите кабель или смените USB-порт.
- **DIAG `no langid` / Access denied:** поставьте WinUSB именно на `Interface 0` (`0482 0A9D 00`), закройте сторонние ADB-утилиты (контроллер сам останавливает ADB-сервер на время работы с DIAG).
- **`fs_sys_call_diag` не запускается (пустой `sysprop`):** ручная альтернатива upstream: `.\balmunlock.exe --internal-tool cve31317.py --cmd "setprop ctl.start fs_sys_call_diag ;" --check-prop init.svc.fs_sys_call_diag=running` (на Linux: `python tools/cve31317.py ...`).
- Перед публикацией `balmunlock.log` / `recovery-install.log` / `balmunlock-last-error.txt` удаляйте серийный номер и личные данные.
- Низкоуровневые скрипты в `tools/` (`backup_chkcode.py`, `unlock_chkcode.py`, `restore_chkcode.py`, `cve31317.py`, `cve_cleanup.py`, `kdiag_shell.py`, `diag_transport.py`, `fs_sys_call.py`) при прямом запуске обходят проверки контроллера. Унаследованные `exfil.py` и `at_console.py` не используются основным сценарием.

</details>

<a id="limitations"></a>
## Как это работает

На стоковом Android 12 утилита использует метод upstream (CVE-2024-31317 → включение USB DIAG → доступ к `chkcode` через `fs_sys_call_diag` → временная метка `LOOTBFCK` для `fastboot flashing unlock` → возврат исходного `chkcode`). На кастомных ROM с Rooted debugging тот же сценарий выполняется через ADB root. Форк добавляет привязку к серийному номеру, раннюю проверку fastboot, двойные бэкапы с SHA-256, журналы состояния, блокировку второго процесса, очистку временных настроек, установку и откат TWRP. Прошивка системных разделов, GSI, GPT и relock в утилиту не входят.

<a id="development"></a>
## Авторы и лицензия

- Исходный проект и исследования Kyocera: [E2r7hN07Fl47/unmuda](https://github.com/E2r7hN07Fl47/unmuda) ([E2r7hN07Fl47](https://github.com/E2r7hN07Fl47), Mamkin_Xakep, [radio_mudrec](https://4pda.to/forum/index.php?showuser=9245164), [Stoobyy](https://github.com/Stoobyy); благодарности Meta Red Team X, Google Android Security Team, JD Labs, agg23, rabits).
- Сопровождение форка: [glebn2](https://github.com/glebn2) (версии 0.1–0.3 выходили под именем `unmuda`, с 0.4.0 — `balmunlock`; сеансы совместимы).
- Лицензия — [GNU GPL v3](LICENSE). Утилита предоставляется без гарантий.
