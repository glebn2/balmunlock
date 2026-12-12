"""ADB restarts during read-only backup/readback must never replay a flash."""
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_recovery_both as fixture
recovery = fixture.recovery


class ReadRetryTests(unittest.TestCase):
    setUp = fixture.BothTests.setUp
    sleep = fixture.BothTests.sleep
    verify = fixture.BothTests.verify
    writes = fixture.BothTests.writes
    execute = fixture.BothTests.execute

    def fail_dd(self, *, persistent=False, code=255, after=None, partition="recovery_a"):
        original = self.host.run
        failures = []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if (args[0] == "adb" and args[3:4] == ["shell"] and len(args) == 5 and
                    args[4].startswith("dd if=/dev/block/by-name/" + partition + " ") and
                    (persistent or not failures)):
                failures.append(args)
                temporary = next(word[3:] for word in args[4].split() if word.startswith("of="))
                self.host.temporary[temporary] = self.host.temporary[temporary][:-20]
                result.returncode = code
                result.stdout = result.stderr = ""
                if after:
                    after()
            return result
        return failures, patch.object(recovery.subprocess, "run", side_effect=interrupted)

    def test_second_dd_cut_short_by_adbd_restart_is_repeated_and_verified(self):
        self.host.use_slot("a")  # Real report: b backed up, then adbd dies during a.
        originals = dict(self.host.partitions)
        failures, transport = self.fail_dd()
        with transport:
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failures), 1)
        dd_a = [args for args, _ in self.host.calls if len(args) == 5 and
                args[3] == "shell" and args[4].startswith("dd if=/dev/block/by-name/recovery_a ")]
        self.assertEqual(len(dd_a), 2)
        for name, original in originals.items():
            record = self.flow.state["partitions"][name]
            self.assertEqual((self.flow.folder / record["backup"]).read_bytes(), original)
            self.assertEqual(record["original_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.host.slot, "a")
        self.assertEqual(len(self.writes()), 2)
        self.assertEqual(self.flow.state["phase"], "completed")

    def test_persistent_disconnect_is_bounded_and_never_flashes(self):
        failures, transport = self.fail_dd(persistent=True)
        with transport, self.assertRaises(recovery.RecoveryReadInterrupted):
            self.execute()
        self.assertEqual(len(failures), 3)
        self.assertFalse(self.writes())

    def test_regular_dd_error_is_not_retried(self):
        failures, transport = self.fail_dd(code=1)
        with transport, self.assertRaises(recovery.RecoveryError):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertFalse(self.writes())

    def test_slot_change_after_disconnect_stops_before_repeating_read(self):
        failures, transport = self.fail_dd(after=lambda: self.host.use_slot("a"))
        with transport, self.assertRaises(recovery.RecoveryError):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertFalse(self.writes())

    def test_another_device_after_disconnect_is_not_accepted(self):
        failures, transport = self.fail_dd(after=lambda: setattr(self.host, "other_serial", True))
        with transport, self.assertRaises(recovery.RecoveryError):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertFalse(self.writes())

    def test_partial_pull_is_replaced_before_local_backup_is_accepted(self):
        original, pulls = self.host.run, []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if args[0] == "adb" and args[3:4] == ["pull"]:
                pulls.append(args)
                if len(pulls) == 1:
                    Path(args[-1]).write_bytes(b"partial")
                    result.returncode = 255
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(pulls), 3)
        for record in self.flow.state["partitions"].values():
            data = (self.flow.folder / record["backup"]).read_bytes()
            self.assertEqual(len(data), recovery.IMAGE_SIZE)
            self.assertEqual(hashlib.sha256(data).hexdigest(), record["original_sha256"])

    def fail_pull(self, *, persistent=False, stderr=None, after=None):
        original, failures = self.host.run, []
        def interrupted(args, **kwargs):
            if args[0] == "adb" and args[3:4] == ["pull"]:
                # A retry must replace the partial file, not append to it.
                self.assertFalse(Path(args[-1]).exists())
            result = original(args, **kwargs)
            if (args[0] == "adb" and args[3:4] == ["pull"] and
                    (persistent or not failures)):
                failures.append(args)
                Path(args[-1]).write_bytes(self.data[:len(self.data) * 40 // 100])
                result.returncode, result.stdout = 1, ""
                result.stderr = f"[ 40%] {args[4]}\n" if stderr is None else stderr
                if after:
                    after(args[4])
            return result
        return failures, patch.object(recovery.subprocess, "run", side_effect=interrupted)

    def test_log_does_not_save_all_phone_properties(self):
        self.host.props["unrelated.private.key"] = "TEST_PRIVATE_VALUE"
        self.host.recovery_props["sys.usb.state"] = "mtp,adb"
        self.assertEqual(self.execute(), 0)
        log = (self.flow.folder / "recovery-install.log").read_text(encoding="utf-8")
        self.assertNotIn("TEST_PRIVATE_VALUE", log)
        self.assertIn("[sys.usb.state]: [mtp,adb]", log)

    def test_adb_to_mtp_switch_before_backup(self):
        self.host.mode = "recovery"
        self.flow.serial = "SERIAL"
        self.flow.slot = self.host.slot
        original = self.host.run
        transitions = []
        def switching(args, **kwargs):
            if args[3:] == ["shell", "getprop"]:
                if 3 <= self.host.now < 4:
                    transitions.append("disconnected")
                    return recovery.subprocess.CompletedProcess(args, 1, "", "device offline")
                mode = "adb" if self.host.now < 4 else "mtp,adb"
                transitions.append(mode)
                self.host.recovery_props.update({"sys.usb.state": mode, "sys.usb.config": mode})
            return original(args, **kwargs)
        with patch.object(recovery.subprocess, "run", side_effect=switching):
            self.flow.check_twrp(settle_usb=True)
        self.assertIn("disconnected", transitions)
        self.assertEqual(transitions[-1], "mtp,adb")
        self.assertLess(self.host.now, 8)
        self.assertFalse(self.writes())

    def test_no_mtp_is_allowed_after_a_bounded_grace_period(self):
        self.host.mode = "recovery"
        self.flow.serial = "SERIAL"
        self.flow.slot = self.host.slot
        self.host.recovery_props.update({"sys.usb.state": "adb", "sys.usb.config": "adb"})
        self.flow.check_twrp(settle_usb=True)
        self.assertEqual(self.host.now, 8)

    def test_mismatched_usb_config_never_starts_backup(self):
        self.host.mode = "recovery"
        self.flow.serial = "SERIAL"
        self.flow.slot = self.host.slot
        self.host.recovery_props.update({"sys.usb.state": "adb", "sys.usb.config": "mtp,adb"})
        with self.assertRaisesRegex(recovery.RecoveryError, "USB configuration"):
            self.flow.check_twrp(timeout=5, settle_usb=True)
        self.assertFalse(self.writes())

    def test_progress_only_exit_one_retries_and_verifies_both_from_a(self):
        self.host.use_slot("a")
        self.host.partitions["recovery_b"] = self.data  # Matches the actual support log.
        originals = dict(self.host.partitions)
        failures, transport = self.fail_pull()
        with transport:
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failures), 1)
        self.assertEqual([args[4] for args, _ in self.writes()], ["recovery_a"])
        self.assertEqual(self.host.slot, "a")
        for name, original in originals.items():
            record = self.flow.state["partitions"][name]
            self.assertEqual((self.flow.folder / record["backup"]).read_bytes(), original)
        calls = [args for args, _ in self.host.calls]
        pulls = [i for i, args in enumerate(calls) if args[3:4] == ["pull"]]
        self.assertEqual(len(pulls), 3)
        between = calls[pulls[0] + 1:pulls[1]]
        for command in (["shell", "getprop"], ["shell", "id", "-u"],
                        ["shell", "sha256sum", failures[0][4]],
                        ["shell", "sha256sum", "/dev/block/by-name/recovery_b"]):
            self.assertTrue(any(args[3:] == command for args in between), command)
        log = (self.flow.folder / "recovery-install.log").read_text(encoding="utf-8")
        self.assertIn("Backup pull retry 1/2", log)
        self.assertIn(f"'partial_bytes': {len(self.data) * 40 // 100}", log)
        self.assertIn("'free_bytes':", log)
        self.assertIn("'exit_code': 1", log)

    def test_persistent_progress_only_pull_is_bounded_and_never_flashes(self):
        failures, transport = self.fail_pull(persistent=True)
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "attempt 3/3"):
            self.execute()
        self.assertEqual(len(failures), 3)
        self.assertFalse(self.writes())
        self.assertEqual(self.flow.state["phase"], "backup_transfer")
        self.assertEqual(self.flow.state["backup_transfer"]["exit_code"], 1)
        self.assertFalse(list(self.flow.folder.glob("*.before-install.img")))
        self.assertTrue(list(self.flow.folder.glob("*.part")))

    def test_silent_pull_failure_retries_with_english_message(self):
        self.flow.lang = "en"
        failures, transport = self.fail_pull(stderr="")
        with transport:
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failures), 1)
        self.assertIn("Backup download failed. Rechecking TWRP, phone, slot and source hash", sys.stdout.getvalue())

    def test_explicit_pull_file_error_is_not_retried(self):
        failures, transport = self.fail_pull(stderr="adb: error: cannot create file: Permission denied")
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "attempt 1/3"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertFalse(self.writes())

    def test_changed_ram_source_stops_before_second_pull(self):
        failures, transport = self.fail_pull(after=lambda path: self.host.temporary.update({path: b"changed"}))
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "Original recovery changed"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 1)
        self.assertFalse(self.writes())

    def test_changed_partition_stops_before_second_pull(self):
        failures, transport = self.fail_pull(after=lambda _: self.host.partitions.update({"recovery_a": b"changed"}))
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "Original recovery changed"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 1)
        self.assertFalse(self.writes())

    def test_slot_change_after_failed_pull_stops_before_second_pull(self):
        failures, transport = self.fail_pull(after=lambda _: self.host.use_slot("a"))
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "identity mismatch"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 1)
        self.assertFalse(self.writes())

    def test_other_phone_after_failed_pull_stops_before_second_pull(self):
        failures, transport = self.fail_pull(after=lambda _: setattr(self.host, "other_serial", True))
        with transport, self.assertRaisesRegex(recovery.RecoveryError, "Another phone"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 1)
        self.assertFalse(self.writes())

    def test_no_host_space_stops_before_pull(self):
        with patch.object(recovery.shutil, "disk_usage", return_value=SimpleNamespace(free=0)), \
                self.assertRaisesRegex(recovery.RecoveryError, "Not enough host disk space"):
            self.execute()
        self.assertFalse(any(args[3:4] == ["pull"] for args, _ in self.host.calls))
        self.assertFalse(self.writes())

    def test_host_disk_full_after_partial_pull_stops_before_retry(self):
        failures, transport = self.fail_pull()
        with transport, patch.object(recovery.shutil, "disk_usage", side_effect=[
                SimpleNamespace(free=recovery.IMAGE_SIZE * 4), SimpleNamespace(free=0), SimpleNamespace(free=0)]), \
                self.assertRaisesRegex(recovery.RecoveryError, "Not enough host disk space"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 1)
        self.assertFalse(self.writes())

    def test_host_storage_error_keeps_adb_exit_in_log_and_never_flashes(self):
        failures, transport = self.fail_pull()
        with transport, patch.object(recovery.shutil, "disk_usage", side_effect=[
                SimpleNamespace(free=recovery.IMAGE_SIZE * 4), OSError("disk disconnected")]), \
                self.assertRaisesRegex(recovery.RecoveryError, "Cannot inspect the host backup file"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertEqual(self.flow.state["backup_transfer"]["exit_code"], 1)
        self.assertEqual(self.flow.state["backup_transfer"]["storage_error"], "disk disconnected")
        self.assertFalse(self.writes())

    def test_lost_cleanup_reply_does_not_repeat_backup_or_flash(self):
        original, failed = self.host.run, []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:6] == ["shell", "rm", "-f"] and not failed:
                failed.append(args)
                result.returncode = 255  # File was removed, reply was lost.
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(self.writes()), 2)
        self.assertEqual(sum(args[3:4] == ["pull"] for args, _ in self.host.calls), 2)

    def test_disconnect_during_final_hash_does_not_replay_flash(self):
        original, failed = self.host.run, []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if len(self.writes()) == 2 and args[3:5] == ["shell", "sha256sum"] and not failed:
                failed.append(args)
                result.returncode = 255
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(self.writes()), 2)
        self.assertEqual(self.flow.state["phase"], "completed")

    def test_flash_returning_255_is_never_retried(self):
        original = self.host.run
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if args[0] == "fastboot" and args[3:4] == ["flash"]:
                result.returncode = 255
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted), self.assertRaises(recovery.RecoveryError):
            self.execute()
        self.assertEqual(len(self.writes()), 1)

    def test_restart_during_initial_twrp_properties_is_waited_out(self):
        original, failed = self.host.run, []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if self.host.mode == "recovery" and args[3:] == ["shell", "getprop"] and not failed:
                failed.append(args)
                result.returncode = 255
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failed), 1)
        self.assertEqual(len(self.writes()), 2)

    def test_read_retry_refuses_device_writes_or_unowned_paths(self):
        self.flow.bind_slot("_b")
        self.flow.both_slots = True
        self.flow.folder = self.root
        for args in (("reboot", "bootloader"),
                     ("shell", "dd if=/tmp/input of=/dev/block/by-name/recovery_a"),
                     ("shell", "rm", "-f", "/dev/block/by-name/recovery_a"),
                     ("pull", "/dev/block/by-name/recovery_a", str(self.root / "unexpected"))):
            with self.subTest(args=args), self.assertRaises(recovery.RecoveryError):
                self.flow.adb_read(*args)
        self.assertFalse(self.host.calls)

    def test_windows_adb_pull_read_error_retries_and_succeeds(self):
        failures, transport = self.fail_pull(stderr="adb: error: failed to read copy response\n")
        with transport:
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failures), 1)

    def test_windows_unsigned_minus_one_exit_code_retries(self):
        original, failures = self.host.run, []
        def interrupted(args, **kwargs):
            result = original(args, **kwargs)
            if args[0] == "adb" and args[3:4] == ["pull"] and not failures:
                failures.append(args)
                result.returncode, result.stdout, result.stderr = 0xFFFFFFFF, "", ""
            return result
        with patch.object(recovery.subprocess, "run", side_effect=interrupted):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failures), 1)

    def test_unwritable_disk_on_storage_error_still_fails_cleanly_without_flash(self):
        failures, transport = self.fail_pull()
        original_save = self.flow.save
        def fail_after_pull(phase, **fields):
            if phase == "backup_transfer" and fields.get("backup_transfer", {}).get("storage_error"):
                raise OSError("drive gone")
            return original_save(phase, **fields)
        with transport, patch.object(recovery.shutil, "disk_usage", side_effect=[
                SimpleNamespace(free=recovery.IMAGE_SIZE * 4), OSError("drive gone")]), \
                patch.object(self.flow, "save", side_effect=fail_after_pull), \
                self.assertRaisesRegex(recovery.RecoveryError, "Cannot inspect the host backup file"):
            self.execute()
        self.assertEqual(len(failures), 1)
        self.assertFalse(self.writes())

    def test_uppercase_sha256_from_twrp_is_accepted(self):
        original = self.host.run
        def uppercase(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:5] == ["shell", "sha256sum"] and "/tmp/" in args[5]:
                parts = result.stdout.split()
                if len(parts) == 2:
                    result.stdout = f"{parts[0].upper()}  {parts[1]}\n"
            return result
        with patch.object(recovery.subprocess, "run", side_effect=uppercase):
            self.assertEqual(self.execute(), 0)
