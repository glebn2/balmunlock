"""Explicit recovery rollback from an existing, validated installer session."""
import json
from pathlib import Path

from recovery_install import RecoveryInstaller, RecoveryError
from recovery_image import IMAGE_SIZE, file_hash
from session_store import regular_path, valid_serial, directory_key
from session_lock import session_lock
from ui_language import error_message


def load_session(flow, folder):
    folder = Path(folder).absolute()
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
        if not isinstance(record, dict) or record.get("backup") != name + ".before-install.img" or record.get("original_bytes") != IMAGE_SIZE:
            raise RecoveryError("Complete recovery backups required", "Нужны полные бэкапы всех выбранных recovery")
        path = folder / record["backup"]
        regular_path(path)
        regular_path(path.with_suffix(".img.sha256"))
        digest = file_hash(path)
        if path.with_suffix(".img.sha256").read_text(encoding="ascii").split() != [digest, path.name]:
            raise RecoveryError("Backup checksum file mismatch", "Контрольная сумма бэкапа не совпала")
    flow.check_backups()


def restore(flow):
    flow.clean_unlock_session()
    found = flow.connections()
    modes = found.get(flow.serial)
    if modes not in ({"fastboot"}, {"recovery"}):
        raise RecoveryError("Connect the same phone in bootloader or TWRP",
                            "Подключите тот же телефон в загрузчике или TWRP")
    if modes == {"recovery"}:
        flow.check_twrp()
        flow.reboot_checked("adb", "bootloader")
    flow.check_bootloader()
    image = flow.folder / "recovery.img"
    regular_path(image)
    flow.check_selected_image(image)
    flow.fb("boot", str(image), timeout=120)
    flow.check_twrp()
    expected = {p: flow.state["partitions"][p]["original_sha256"] for p in flow.partitions}
    pending = [p for p in flow.partitions if flow.block_hash(p) != expected[p]]
    if pending:
        flow.reboot_checked("adb", "bootloader")
        for partition in pending:
            flow.check_bootloader()
            flow.check_backups()
            with flow.signals.defer():
                flow.save("recovery_restore_started", restore_partition=partition)
                flow.fb("flash", partition, str(flow.folder / flow.state["partitions"][partition]["backup"]), timeout=None)
                flow.save("recovery_restore_written", restore_partition=partition)
            flow.signals.checkpoint()
        # Verify through the saved RAM-boot image even if the original is stock recovery.
        flow.check_selected_image(image)
        flow.fb("boot", str(image), timeout=120)
        flow.check_twrp()
    for partition, digest in expected.items():
        if flow.block_hash(partition) != digest:
            raise RecoveryError("Restored recovery hash mismatch", "Хеш восстановленного recovery не совпал")
    flow.save("recovery_restore_verified", restored_partitions=flow.partitions)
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
                flow.say("Вставьте путь к папке сеанса recovery-sessions/.../<дата-id>:",
                         "Paste the recovery-sessions/.../<date-id> session directory:")
                folder = input().strip().strip('"')
                if not folder:
                    return 0
            load_session(flow, folder)
            flow.say(f"Телефон: {flow.serial}, слот {flow.slot}. Вернуть из бэкапов: {', '.join(flow.partitions)}? "
                     "Введите yes. Слот не переключается.",
                     f"Phone: {flow.serial}, slot {flow.slot}. Restore backups: {', '.join(flow.partitions)}? "
                     "Type yes. The active slot will not change.")
            if input().strip().lower() != "yes":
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
        return 1
