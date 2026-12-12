"""Offline tests for Windows PnP hints. No attached phone or real registry needed."""
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

from test_safety import WorkflowFixture, unlock
import fastboot_driver as driver


OTHER = "{00000000-0000-0000-0000-000000000001}"
INSTANCE = r"USB\VID_18D1&PID_D00D\SERIAL"


class WinUSBTests(unittest.TestCase):
    def test_preset_and_detector_agree(self):
        preset = Path(driver.__file__).with_name("balmuda-fastboot.cfg").read_text()
        self.assertIn(f'GUID = "{driver.ANDROID_GUID}"', preset)

    def setUp(self):
        self.platform = self.enterContext(patch.object(driver, "os"))
        self.platform.name = "nt"
        self.binding = self.enterContext(patch.object(driver, "_binding", return_value=("oem9.inf", [OTHER])))
        self.published = self.enterContext(patch.object(driver, "_published", side_effect=lambda _, g: g == OTHER))

    def test_exact_active_instance_and_dynamic_inf(self):
        self.assertEqual(driver.wrong_winusb("SERIAL"), ("oem9.inf", OTHER))
        self.binding.assert_called_once_with(INSTANCE)
        self.assertEqual(self.published.call_args_list,
                         [call(INSTANCE, driver.ANDROID_GUID), call(INSTANCE, OTHER)])

    def test_ghost_or_already_published_android_interface(self):
        for active in (False, True):
            self.published.side_effect = lambda *_: active
            self.assertIsNone(driver.wrong_winusb("SERIAL"))

    def test_expected_guid_in_multi_string_and_bad_registry_data(self):
        for value in (None, ("oem3.inf", [OTHER, driver.ANDROID_GUID.lower()]),
                      ("oem3.inf", ["broken"]), ("bad\nname.inf", [OTHER])):
            self.binding.return_value = value
            self.assertIsNone(driver.wrong_winusb("SERIAL"))
        self.published.assert_not_called()

    def test_unavailable_registry_or_interface_is_inconclusive(self):
        self.published.side_effect = OSError()
        self.assertIsNone(driver.wrong_winusb("SERIAL"))
        self.binding.side_effect = PermissionError()
        self.assertIsNone(driver.wrong_winusb("SERIAL"))

    def test_skip_non_windows_or_unsafe_serial(self):
        for serial in (None, "", "???", "a\\b"):
            self.assertIsNone(driver.wrong_winusb(serial))
        self.platform.name = "posix"
        self.assertIsNone(driver.wrong_winusb("SERIAL"))
        self.binding.assert_not_called()


class PollTests(WorkflowFixture):
    isolate_bootloader_check = False

    def setUp(self):
        super().setUp()
        self.flow.serial = "SERIAL"
        self.flow.say = Mock()
        self.flow.detail = Mock()
        self.enter(patch.object(driver, "os")).name = "nt"
        self.check = self.enter(patch.object(driver, "wrong_winusb", return_value=("oem9.inf", OTHER)))

    def test_disconnect_between_list_and_state_query_is_repolled(self):
        import subprocess
        self.host.unlocked_at = 26
        original = self.host.run
        def disconnect(args, **kwargs):
            if args[3:] == ["oem", "device-info"] and self.host.now == 0:
                self.host.sleep(5)
                self.host.fastboot_delay = 26
                raise subprocess.TimeoutExpired(args, 5)
            return original(args, **kwargs)
        with patch.object(unlock.subprocess, "run", side_effect=disconnect):
            self.flow.wait_unlocked(timeout=40)
        self.assertEqual(self.host.now, 26)
        self.assertTrue(all(a[1:] == ["devices"] or a[3:] in (["oem","device-info"], ["getvar","is-userspace"])
                            for a, _ in self.host.calls))

    def test_read_timeout_is_bounded_and_fastbootd_is_never_success(self):
        self.host.unlocked_at = 0
        self.host.userspace = True
        with self.assertRaises(unlock.Stop):
            self.flow.wait_unlocked(timeout=3)
        with patch.object(self.flow, "unlocked", side_effect=unlock.CommandTimeout("slow")), self.assertRaises(unlock.Stop):
            self.flow.wait_unlocked(timeout=4)
        self.assertEqual(self.host.now, 7)
        self.assertFalse(self.flashed())

    def test_warn_once_and_keep_waiting_for_real_fastboot(self):
        with patch.object(self.flow, "_fastboot_rows",
                          side_effect=lambda: [] if self.host.now < 13 else [["SERIAL", "fastboot"]]):
            self.flow.wait_fastboot(20)
        self.assertEqual(self.host.now, 13)
        self.assertEqual(self.check.call_args_list, [call("SERIAL"), call("SERIAL")])
        self.flow.say.assert_called_once()
        for text in self.flow.say.call_args.args:
            text.encode("cp1251")  # Windows may redirect stdout through the ANSI code page.
            self.assertIn("oem9.inf", text)
            self.assertIn("Android Bootloader Interface", text)
        self.flow.detail.assert_called_once()
        self.assertNotIn("SERIAL", self.flow.detail.call_args.args[0])

    def test_conflict_is_not_a_connection(self):
        with patch.object(self.flow, "_fastboot_rows", return_value=[]), \
                self.assertRaises(unlock.FastbootDriverConflict):
            self.flow.wait_fastboot(12)
        self.assertEqual(self.host.now, 12)
        self.assertEqual(self.host.calls, [])

    def test_visible_other_device_and_question_marks_keep_their_own_hints(self):
        for token in ("OTHER", "????"):
            with patch.object(self.flow, "_fastboot_rows", return_value=[[token, "fastboot"]]), \
                    self.assertRaisesRegex(unlock.Stop, "same serial"):
                self.flow.wait_fastboot(7)
        self.check.assert_not_called()

    def test_interactive_bootloader_check_rebinds_then_requires_real_serial(self):
        self.flow.interactive = True
        self.host.properties["sys.boot_completed"] = "1"
        self.host.fastboot_delay = 10
        identity = {k: v for k, v in self.host.properties.items() if k.startswith("ro.")}
        with patch.object(driver, "live_bootloaders", return_value=["SERIAL"]), \
                patch.object(driver, "helper", side_effect=[0, 0]) as helper:
            self.flow.check_bootloader(identity)
        self.assertEqual(helper.call_args_list, [call("SERIAL", "--probe"), call("SERIAL", "--request")])
        self.assertGreaterEqual(self.host.now, 10)
        self.assertEqual(sum(args == ["adb", "-s", "SERIAL", "reboot", "bootloader"]
                             for args, _ in self.host.calls), 1)
        self.assertFalse(self.flashed())
        self.assertTrue(any("Fastboot видит ваш телефон" in c.args[0] for c in self.flow.say.call_args_list))

    def test_zadig_package_can_arrive_later(self):
        self.flow.interactive = True
        with patch.object(driver, "live_bootloaders", return_value=["SERIAL"]), \
                patch.object(driver, "helper", side_effect=[10, 0, 0]) as helper, \
                patch.object(self.flow, "_fastboot_rows",
                             side_effect=lambda: [] if self.host.now < 14 else [["SERIAL", "fastboot"]]):
            self.flow.wait_fastboot(20, setup_driver=True)
        self.assertEqual(helper.call_args_list, [call("SERIAL", "--probe"), call("SERIAL", "--probe"),
                                                 call("SERIAL", "--request")])
        self.assertEqual(sum("Zadig" in c.args[0] for c in self.flow.say.call_args_list), 1)

    def test_uac_cancel_or_success_without_transport_never_passes_or_reprompts(self):
        self.flow.interactive = True
        for status in (0, 13, 14, 15):
            with self.subTest(status=status), patch.object(driver, "live_bootloaders", return_value=["SERIAL"]), \
                    patch.object(driver, "helper", side_effect=[0, status]) as helper, \
                    patch.object(self.flow, "_fastboot_rows", return_value=[]), \
                    self.assertRaises(unlock.FastbootDriverConflict):
                self.flow.wait_fastboot(16, setup_driver=True)
            self.assertEqual(helper.call_args_list, [call("SERIAL", "--probe"), call("SERIAL", "--request")])
        self.assertFalse(self.host.calls)

    def test_no_elevation_for_wrong_device_or_unattended_or_later_wait(self):
        with patch.object(driver, "helper") as helper, patch.object(self.flow, "_fastboot_rows", return_value=[]):
            for targets, interactive, setup in (([], True, True), (["OTHER"], True, True),
                                                (["SERIAL", "OTHER"], True, True),
                                                (["SERIAL"], False, True), (["SERIAL"], True, False)):
                self.flow.interactive = interactive
                with patch.object(driver, "live_bootloaders", return_value=targets), self.assertRaises(unlock.Stop):
                    self.flow.wait_fastboot(11, setup_driver=setup)
        helper.assert_not_called()
