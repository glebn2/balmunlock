import unittest
from unittest.mock import patch
import test_recovery_both as fixture
import recovery_restore


class RestoreTests(unittest.TestCase):
    def setUp(self):
        fixture.BothTests.setUp(self)
        patch.object(recovery_restore, "IMAGE_SIZE", len(self.data)).start()
    sleep = fixture.BothTests.sleep
    verify = fixture.BothTests.verify
    writes = fixture.BothTests.writes
    execute = fixture.BothTests.execute

    def prepare(self):
        originals = dict(self.host.partitions)
        self.execute()
        self.host.calls.clear()
        recovery_restore.load_session(self.flow, self.flow.folder)
        return originals

    def test_auto_select_only_matching_session_with_confirmation(self):
        import shutil
        from session_store import directory_key
        originals = self.prepare()
        foreign = self.flow.folder.parents[1] / directory_key("OTHER") / "session"
        shutil.copytree(self.flow.folder, foreign)
        with patch("builtins.input", side_effect=["yes"]) as prompt:
            self.assertEqual(recovery_restore.run(self.root, None, "en"), 0)
        prompt.assert_called_once()
        self.assertEqual(self.host.partitions, originals)

    def test_multiple_backups_require_choice_then_confirmation(self):
        import shutil
        self.prepare()
        shutil.copytree(self.flow.folder, self.flow.folder.parent / "20250101T010101Z-00000000")
        with patch("builtins.input", side_effect=["1", ""]) as prompt:
            self.assertEqual(recovery_restore.run(self.root, None, "en"), 0)
        self.assertEqual(prompt.call_count, 2)
        self.assertFalse(self.writes())
        self.assertTrue(all(a[1:] == ["devices"] for a, _ in self.host.calls))

    def test_incomplete_sibling_prevents_silent_fallback(self):
        self.prepare()
        (self.flow.folder.parent / "unfinished").mkdir()
        with patch("builtins.input", side_effect=["yes"]):
            self.assertEqual(recovery_restore.run(self.root, None, "en"), 1)
        self.assertFalse(self.writes())

    def test_wrong_live_serial_cannot_select_manual_session(self):
        self.prepare()
        self.host.other_serial = True
        with patch("builtins.input", side_effect=[str(self.flow.folder), "yes"]):
            self.assertEqual(recovery_restore.run(self.root, None, "en"), 1)
        self.assertFalse(self.writes())

    def test_mutation_after_backup_verification_forbids_first_flash(self):
        self.prepare()
        original = self.flow.check_bootloader
        def change_on_write(*args, **kwargs):
            original(*args, **kwargs)
            (self.flow.folder / "recovery_a.before-install.img.sha256").write_text("changed")
        with patch.object(self.flow, "check_bootloader", side_effect=change_on_write), self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.restore(self.flow)
        self.assertFalse(self.writes())

    def test_restores_both_and_verifies_original_hashes(self):
        originals = self.prepare()
        recovery_restore.restore(self.flow)
        self.assertEqual(self.host.partitions, originals)
        self.assertEqual(len(self.writes()), 2)
        self.assertEqual(self.host.slot, "b")
        self.assertEqual(self.flow.state["phase"], "recovery_restore_verified")

    def test_from_fastboot_skips_already_restored_partition(self):
        originals = self.prepare()
        self.host.mode = "fastboot"
        self.host.partitions["recovery_a"] = originals["recovery_a"]
        recovery_restore.restore(self.flow)
        self.assertEqual(self.host.partitions, originals)
        self.assertEqual(len(self.writes()), 1)

    def test_failed_restore_write_is_not_repeated(self):
        self.prepare()
        self.host.flash_failure = True
        with self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.restore(self.flow)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(self.flow.state["phase"], "recovery_restore_started")

    def test_wrong_slot_stops_before_write(self):
        self.prepare()
        self.host.use_slot("a")
        with self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.restore(self.flow)
        self.assertFalse(self.writes())

    def test_corrupt_backup_is_rejected_before_device_access(self):
        self.prepare()
        (self.flow.folder / "recovery_a.before-install.img").write_bytes(b"bad")
        with self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.load_session(self.flow, self.flow.folder)
        self.assertFalse(self.host.calls)

    def test_reboot_lost_reply_checks_destination_without_repeat(self):
        original = self.host.run
        def lost(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:4] == ["reboot"]:
                result.returncode = 1
            return result
        with patch.object(fixture.recovery.subprocess, "run", side_effect=lost):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(sum(args[3:4] == ["reboot"] for args, _ in self.host.calls), 3)

    def test_pull_timeout_retries_with_validated_backup(self):
        original, failed = self.host.run, []
        def lost(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:4] == ["pull"] and not failed:
                failed.append(args)
                raise fixture.recovery.subprocess.TimeoutExpired(args, 180)
            return result
        with patch.object(fixture.recovery.subprocess, "run", side_effect=lost):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failed), 1)

    def test_persistent_pull_timeout_stops_after_three_attempts(self):
        original, failed = self.host.run, []
        def lost(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:4] == ["pull"]:
                failed.append(args)
                raise fixture.recovery.subprocess.TimeoutExpired(args, 180)
            return result
        with patch.object(fixture.recovery.subprocess, "run", side_effect=lost), self.assertRaises(fixture.recovery.RecoveryError):
            self.execute()
        self.assertEqual(len(failed), 3)
        self.assertFalse(self.writes())

    def test_locked_restore_stops_before_ram_boot_or_write(self):
        self.prepare()
        self.host.mode = "fastboot"
        self.host.unlocked = "no"
        with self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.restore(self.flow)
        self.assertFalse(self.writes())
        self.assertFalse(any(args[3:4] == ["boot"] for args, _ in self.host.calls))

    def test_other_phone_restore_stops_without_writes(self):
        self.prepare()
        self.host.other_serial = True
        with self.assertRaises(fixture.recovery.RecoveryError):
            recovery_restore.restore(self.flow)
        self.assertFalse(self.writes())

    def test_wrong_restored_readback_never_reports_success(self):
        self.prepare()
        self.host.readback_bad = True
        with self.assertRaisesRegex(fixture.recovery.RecoveryError, "hash mismatch"):
            recovery_restore.restore(self.flow)
        self.assertEqual(len(self.writes()), 2)
        self.assertNotEqual(self.flow.state["phase"], "recovery_restore_verified")

    def test_menu_restore_dispatch(self):
        from unittest.mock import ANY
        import unlock
        with patch("sys.argv", ["unlock.py"]), patch("builtins.input", return_value="4"), \
                patch.object(recovery_restore, "run", return_value=0) as called:
            self.assertEqual(unlock.main(), 0)
        called.assert_called_once_with(ANY, None, ANY, False, True)

    def test_recover_with_recovery_session_dispatches_without_unlock(self):
        import unlock
        with patch("sys.argv", ["unlock.py", "--recover", "--recovery-session", "saved-folder"]), \
                patch.object(recovery_restore, "run", return_value=0) as called:
            self.assertEqual(unlock.main(), 0)
        self.assertEqual(called.call_args.args[1], "saved-folder")

    def test_recovery_session_requires_recover(self):
        import unlock
        with patch("sys.argv", ["unlock.py", "--recovery-session", "saved-folder"]), self.assertRaises(SystemExit):
            unlock.main()

    def test_read_timeout_rechecks_twrp_and_repeats_read(self):
        original, failed = self.host.run, []
        def lost(args, **kwargs):
            result = original(args, **kwargs)
            if args[3:5] == ["shell", "sha256sum"] and not failed:
                failed.append(args)
                raise fixture.recovery.subprocess.TimeoutExpired(args, 120)
            return result
        with patch.object(fixture.recovery.subprocess, "run", side_effect=lost):
            self.assertEqual(self.execute(), 0)
        self.assertEqual(len(failed), 1)

    def test_failed_reboot_without_transition_never_flashes(self):
        original = self.host.run
        def lost(args, **kwargs):
            if args[3:] == ["reboot", "bootloader"]:
                self.host.calls.append((args, kwargs))
                return fixture.recovery.subprocess.CompletedProcess(args, 1, "", "closed")
            return original(args, **kwargs)
        with patch.object(fixture.recovery.subprocess, "run", side_effect=lost), self.assertRaises(fixture.recovery.RecoveryError):
            self.execute()
        self.assertFalse(self.writes())
        self.assertEqual(sum(args[3:4] == ["reboot"] for args, _ in self.host.calls), 1)

    def test_relative_dotdot_session_path_is_accepted(self):
        self.prepare()
        dotdot = self.flow.folder.parent / ".." / self.flow.folder.parent.name / self.flow.folder.name
        fresh = fixture.recovery.RecoveryInstaller(self.root, lang="en")
        recovery_restore.load_session(fresh, dotdot)
        self.assertEqual(fresh.folder, self.flow.folder)

    def test_single_quoted_interactive_path_is_accepted(self):
        originals = self.prepare()
        # A backup on a different drive isn't in the install directory.
        elsewhere = self.root / "other-copy"
        elsewhere.mkdir()
        with patch("builtins.input", side_effect=[f"'{self.flow.folder}'", "yes"]):
            self.assertEqual(recovery_restore.run(elsewhere, None, "en", False, True), 0)
        self.assertEqual(self.host.partitions, originals)

    def test_missing_original_sha256_fails_cleanly_without_keyerror(self):
        import json
        self.prepare()
        receipt = self.flow.folder / "state.json"
        state = json.loads(receipt.read_text(encoding="utf-8"))
        del state["partitions"]["recovery_a"]["original_sha256"]
        receipt.write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(recovery_restore.run(self.root, str(self.flow.folder), "en", False, True), 1)
        self.assertFalse(self.host.calls)

    def test_verbose_restore_error_prints_technical_detail(self):
        import contextlib, io
        out = io.StringIO()
        missing = self.root / "does-not-exist"
        with contextlib.redirect_stdout(out):
            self.assertEqual(recovery_restore.run(self.root, str(missing), "ru", True, True), 1)
        self.assertIn("does-not-exist", out.getvalue())

    def test_restore_prints_progress_and_flash_warning(self):
        import contextlib, io
        self.prepare()
        self.flow.lang = "en"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            recovery_restore.restore(self.flow)
        text = out.getvalue()
        self.assertIn("Restoring recovery_a from backup; do not disconnect USB.", text)
        self.assertIn("Keep Read Only", text)

    def test_restore_after_slot_switch_warns_about_initial_slot(self):
        import contextlib, io
        self.prepare()
        self.flow.lang = "en"
        self.flow.state["initial_slot"] = "a"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            recovery_restore.restore(self.flow)
        self.assertIn("slot a", out.getvalue())

    def test_restore_recovery_rejects_session_flag(self):
        import unlock
        with patch("sys.argv", ["unlock.py", "--restore-recovery", "saved-folder", "--session", "legacy"]), \
                self.assertRaises(SystemExit):
            unlock.main()

    def test_restore_unidentified_fastboot_does_not_ask_for_android(self):
        self.prepare()
        self.flow.lang = "en"
        original = self.host.run
        def unidentified(args, **kwargs):
            if args == ["fastboot", "devices"]:
                return fixture.recovery.subprocess.CompletedProcess(args, 0, "????????????\tfastboot\n", "")
            return original(args, **kwargs)
        with patch.object(fixture.recovery.subprocess, "run", side_effect=unidentified), \
                self.assertRaises(fixture.recovery.RecoveryError) as error:
            recovery_restore.restore(self.flow)
        self.assertNotIn("Android", str(error.exception))
        self.assertIn("Reconnect the USB cable", str(error.exception))
