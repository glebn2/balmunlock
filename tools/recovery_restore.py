"""Choose a matching, validated backup and require confirmation before recovery rollback."""
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil

import runtime_paths
from recovery_install import RecoveryInstaller, RecoveryError
from recovery_image import IMAGE_SIZE, file_hash
from session_store import regular_path, valid_serial, directory_key
from session_lock import session_lock
from ui_language import error_message


def _clean_input_path(raw):
    value = raw.strip()
    while len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


def _normalize_session_folder(folder):
    raw = Path(folder)
    candidate = Path(os.path.abspath(str(raw)))
    if not raw.is_absolute() and not candidate.exists():
        launch_cwd = getattr(runtime_paths, "LAUNCH_CWD", None)
        if launch_cwd is not None:
            alternate = Path(os.path.abspath(str(Path(launch_cwd) / raw)))
            if alternate.exists():
                candidate = alternate
    return candidate


def load_session(flow, folder):
    folder = _normalize_session_folder(folder)
    regular_path(folder)
    receipt = folder / "state.json"
    regular_path(receipt)
    state = json.loads(receipt.read_text(encoding="utf-8"))
    if not isinstance(state, dict):
        raise RecoveryError("Invalid recovery receipt", "Некорректный журнал recovery")
    serial, slot = state.get("serial"), state.get("slot")
    targets = state.get("target_partitions")
    if (not valid_serial(serial) or slot not in ("a", "b") or
            folder.parent.name != directory_key(serial) or
            not isinstance(targets, list) or not targets or
            any(name not in ("recovery_a", "recovery_b") for name in targets) or len(set(targets)) != len(targets)):
        raise RecoveryError("Invalid recovery session identity", "Некорректный сеанс recovery")
    if flow.serial is not None and flow.serial != serial:
        raise RecoveryError("Backup belongs to a different phone", "Бэкап относится к другому телефону")
    flow.serial, flow.slot, flow.initial_slot = serial, slot, slot
    flow.both_slots = len(targets) == 2
    if set(flow.partitions) != set(targets):
        raise RecoveryError("Recovery targets disagree with the slot", "Разделы не соответствуют слоту сеанса")
    if flow.env.get("ANDROID_SERIAL") not in (None, "", serial):
        raise RecoveryError("ANDROID_SERIAL selects another phone", "ANDROID_SERIAL указывает на другой телефон")
    flow.env["ANDROID_SERIAL"] = serial
    flow.folder, flow.state = folder, state
    flow.image_hash = state.get("image_sha256")
    regular_path(folder / "recovery.img")
    flow.check_selected_image(folder / "recovery.img")
    if not isinstance(state.get("partitions"), dict):
        raise RecoveryError("Missing backup records", "Нет записей о бэкапах")
    for name in flow.partitions:
        record = state.get("partitions", {}).get(name, {})
        expected_hash = record.get("original_sha256") if isinstance(record, dict) else None
        if (not isinstance(record, dict) or record.get("backup") != name + ".before-install.img" or
                record.get("original_bytes") != IMAGE_SIZE or
                not isinstance(expected_hash, str) or re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None):
            raise RecoveryError("Complete recovery backups required", "Нужны полные бэкапы всех выбранных recovery")
        path = folder / record["backup"]
        regular_path(path)
        regular_path(path.with_suffix(".img.sha256"))
        if path.stat().st_size != IMAGE_SIZE:
            raise RecoveryError(f"The {name} host backup size is invalid. No flash allowed.",
                                f"Размер бэкапа {name} на ПК не совпадает с ожидаемым. Запись запрещена.")
        digest = file_hash(path)
        if path.with_suffix(".img.sha256").read_text(encoding="ascii").split() != [digest, path.name]:
            raise RecoveryError("Backup checksum file mismatch", "Контрольная сумма бэкапа не совпала")
        if digest != expected_hash:
            raise RecoveryError(f"The {name} host backup changed. No flash allowed.",
                                f"Бэкап {name} на ПК изменился. Запись запрещена.")


def session_label(folder, state):
    try:
        stamp = datetime.strptime(folder.name.split("-")[0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        when = stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError, OverflowError):
        when = folder.name
    targets = " + ".join(state["target_partitions"])
    same_image = [name for name in state["target_partitions"]
                  if state["partitions"][name]["original_sha256"] == state["image_sha256"]]
    label = f"{when}  {state.get('model', '')}  {state.get('android_build', '')}  {targets}"
    if same_image:
        label += "  [TWRP: " + ", ".join(same_image) + "]"
    return label


def choose_backup(flow):
    """Discovery uses the live serial only. Never bind to the newest folder by default."""
    found = flow.connections(expect_android=False)
    if len(found) != 1 or next(iter(found.values())) not in ({"fastboot"}, {"recovery"}):
        flow.fail("Подключите один телефон в TWRP или fastboot.",
                  "Connect one phone in TWRP or fastboot.")
    serial = next(iter(found))
    if flow.env.get("ANDROID_SERIAL") not in (None, "", serial):
        flow.fail("ANDROID_SERIAL указывает на другой телефон.", "ANDROID_SERIAL selects another phone.")
    flow.serial = serial
    base = flow.root / "recovery-sessions"
    regular_path(base)
    owner = base / directory_key(serial)
    regular_path(owner)
    candidates = []
    invalid = 0
    if owner.is_dir():
        flow.say("Проверяю бэкапы этого телефона...", "Checking this phone's backups...")
        for folder in sorted(owner.iterdir(), reverse=True):
            if not folder.is_dir():
                continue
            trial = RecoveryInstaller(flow.root, flow.lang, interactive=False)
            trial.serial = serial
            try:
                load_session(trial, folder)
            except (ValueError, OSError, RecoveryError) as error:
                invalid += 1
                flow.say(f"Пропускаю неполный или повреждённый сеанс {folder.name}.",
                         f"Skipping incomplete or invalid session {folder.name}.")
                if flow.verbose:
                    print(str(error))
                continue
            candidates.append((folder, session_label(folder, trial.state)))
    if len(candidates) == 1 and not invalid:
        return candidates[0][0]
    if candidates:
        flow.say("Выберите бэкап по номеру или вставьте путь к другой папке. Enter — выход.",
                 "Choose a backup by number or paste a different session folder. Enter to exit.")
        for number, (folder, label) in enumerate(candidates, 1):
            print(f"{number}. {label}  [{folder.name}]", flush=True)
    else:
        flow.say("Здесь нет проверенных бэкапов этого телефона. Вставьте путь к папке сеанса или нажмите Enter для выхода.",
                 "No verified backups here for this phone. Paste the session folder or press Enter to exit.")
    value = _clean_input_path(input())
    if value.isascii() and value.isdigit():
        if 1 <= int(value) <= len(candidates):
            return candidates[int(value) - 1][0]
        flow.fail("Нет такого номера бэкапа.", "No such backup number.")
    return value or None


def restore(flow):
    if any(shutil.which(tool) is None for tool in ("adb", "fastboot")):
        flow.fail("Не найдены ADB/fastboot. Проверьте файлы программы.", "ADB/fastboot not found. Check the app files.")
    flow.clean_unlock_session()
    flow.say("Проверяю подключение телефона (нужен загрузчик fastboot или TWRP)...",
             "Checking phone connection (bootloader fastboot or TWRP required)...")
    found = flow.connections(expect_android=False)
    modes = found.get(flow.serial)
    if modes not in ({"fastboot"}, {"recovery"}):
        raise RecoveryError("Connect the same phone in bootloader or TWRP",
                            "Подключите тот же телефон в загрузчике или TWRP")
    if modes == {"recovery"}:
        flow.say("Телефон в TWRP. Перевожу в загрузчик для проверки разблокировки и слота...",
                 "Phone is in TWRP. Rebooting to bootloader to verify unlock state and active slot...")
        flow.check_twrp()
        flow.reboot_checked("adb", "bootloader")
    flow.say("Проверяю загрузчик и активный слот. При необходимости установите драйвер fastboot 18D1:D00D "
             "(Windows: WinUSB, preset tools/balmuda-fastboot.cfg) и переподключите кабель. Ожидание до 5 минут...",
             "Checking bootloader and active slot. If needed, install the 18D1:D00D fastboot driver "
             "(Windows: WinUSB, tools/balmuda-fastboot.cfg preset) and reconnect the cable. Waiting up to 5 minutes...")
    flow.check_bootloader()
    image = flow.folder / "recovery.img"
    regular_path(image)
    flow.check_selected_image(image)
    flow.say("Временно загружаю сохранённый TWRP для сверки разделов recovery. При вопросе на экране выберите Keep Read Only.",
             "Temporarily booting the saved TWRP to compare recovery hashes. Select Keep Read Only if prompted on the phone.")
    flow.fb("boot", str(image), timeout=120)
    flow.check_twrp(settle_usb=True)
    flow.say("Сверяю хеши текущих разделов recovery с бэкапами...",
             "Comparing current recovery partitions against backups...")
    expected = {p: flow.state["partitions"][p]["original_sha256"] for p in flow.partitions}
    pending = [p for p in flow.partitions if flow.block_hash(p) != expected[p]]
    if pending:
        flow.say(f"Отличаются разделы: {', '.join(pending)}. Перезагружаю в загрузчик для восстановления...",
                 f"Partitions differing from backup: {', '.join(pending)}. Rebooting to bootloader to restore...")
        flow.reboot_checked("adb", "bootloader")
        for partition in pending:
            flow.check_bootloader()
            flow.check_backups()
            flow.say(f"Восстанавливаю {partition} из бэкапа; не отключайте USB-кабель.",
                     f"Restoring {partition} from backup; do not disconnect USB.")
            with flow.signals.defer():
                flow.save("recovery_restore_started", restore_partition=partition)
                flow.fb("flash", partition, str(flow.folder / flow.state["partitions"][partition]["backup"]), timeout=None)
                flow.save("recovery_restore_written", restore_partition=partition)
            flow.signals.checkpoint()
        # Verify through the saved RAM-boot image even if the original is stock recovery.
        flow.say("Запись завершена. Временно загружаю TWRP для проверки хешей восстановленных recovery...",
                 "Write finished. Temporarily booting TWRP to verify restored recovery hashes...")
        flow.check_selected_image(image)
        flow.fb("boot", str(image), timeout=120)
        flow.check_twrp(settle_usb=True)
    else:
        flow.say("Разделы recovery уже совпадают с бэкапами; повторная запись не требуется.",
                 "Recovery partitions already match backups; no write needed.")
    for partition, digest in expected.items():
        if flow.block_hash(partition) != digest:
            raise RecoveryError("Restored recovery hash mismatch", "Хеш восстановленного recovery не совпал")
    flow.save("recovery_restore_verified", restored_partitions=flow.partitions)
    initial_slot = flow.state.get("initial_slot")
    if initial_slot in ("a", "b") and initial_slot != flow.slot:
        flow.say(f"Исходные recovery восстановлены и проверены. Активный слот {flow.slot} не менялся. "
                 f"Прежний Android находился в слоте {initial_slot}; перед его запуском верните этот активный слот. "
                 "Телефон во временном TWRP.",
                 f"Original recovery partitions restored and verified. Active slot {flow.slot} is unchanged. "
                 f"The previous Android was in slot {initial_slot}; select that active slot before booting it. "
                 "Phone is in temporary TWRP.")
    else:
        flow.say("Исходные recovery восстановлены и проверены. Активный слот не менялся. "
                 "Телефон во временном TWRP; для Android выберите Reboot → System.",
                 "Original recovery partitions restored and verified. Active slot unchanged. "
                 "Phone is in temporary TWRP; choose Reboot -> System for Android.")


def run(root, folder=None, lang="ru", verbose=False, interactive=True):
    flow = RecoveryInstaller(root, lang, interactive, verbose)
    try:
        with session_lock(Path(root) / ".unlock.lock"), flow.signals:
            if not interactive:
                raise RecoveryError("Recovery restore requires interactive confirmation",
                                    "Восстановление recovery требует подтверждения")
            if folder is None:
                folder = choose_backup(flow)
                if not folder:
                    return 0
            load_session(flow, folder)
            label = session_label(flow.folder, flow.state)
            if any(flow.state["partitions"][p]["original_sha256"] == flow.image_hash for p in flow.partitions):
                flow.say("В отмеченных разделах бэкап уже содержит выбранный TWRP. Заводской recovery из него не вернуть.",
                         "The marked backups already contain the selected TWRP and cannot restore stock recovery.")
            flow.say(f"Сеанс {flow.folder.name}\n{label}\nТелефон {flow.serial}, слот {flow.slot}. "
                     "Восстановить из этого бэкапа? Введите yes. Enter — выход. Слот не переключается.",
                     f"Session {flow.folder.name}\n{label}\nPhone {flow.serial}, slot {flow.slot}. "
                     "Restore this backup? Type yes. Enter to exit. The active slot will not change.")
            answer = input().strip()
            if answer.lower() != "yes":
                return 0
            restore(flow)
            return 0
    except (OSError, ValueError, RuntimeError, KeyboardInterrupt, EOFError) as error:
        message = error_message(error, lang)
        if flow.folder:
            try:
                flow.log(f"RESTORE STOP: {error}")
            except OSError:
                pass
        flow.say(f"Восстановление остановлено: {message}. Сохраните бэкапы и журнал; повторной записи нет.",
                 f"Restore stopped: {message}. Keep backups and log; no automatic repeat write.")
        if verbose:
            print(str(error), flush=True)
        return 1
