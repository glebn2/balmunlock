"""Windows PnP diagnostics and optional per-device driver selection."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from uuid import UUID

from session_store import valid_serial


ANDROID_GUID = "{F72FE0D4-CBCB-407D-8814-9ED673D0DD6B}"


def live_bootloaders():
    """Only present 18D1:D00D instances. This VID/PID is shared by other OEMs."""
    if os.name != "nt":
        return []
    import ctypes as ct
    import winreg

    base = r"USB\VID_18D1&PID_D00D"
    locate = ct.WinDLL("cfgmgr32.dll").CM_Locate_DevNodeW
    locate.argtypes = [ct.POINTER(ct.c_ulong), ct.c_wchar_p, ct.c_ulong]
    result = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Enum\\" + base) as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                serial = winreg.EnumKey(key, index)
                if locate(ct.byref(ct.c_ulong()), base + "\\" + serial, 0) == 0:
                    result.append(serial)
    except FileNotFoundError:
        return []
    return result


def helper(serial, mode):
    if (os.name != "nt" or not valid_serial(serial) or mode not in ("--probe", "--request")
            or not getattr(sys, "frozen", False)):
        return None
    exe = Path(sys._MEIPASS) / "FastbootDriver.exe"
    try:
        return subprocess.run([str(exe), mode, serial], cwd=exe.parent,
                              timeout=30 if mode == "--probe" else None, check=False).returncode
    except (OSError, subprocess.TimeoutExpired):
        return None


def _published(instance, guid):
    """Query only currently enabled interfaces for this exact PnP instance."""
    import ctypes as ct

    size = ct.c_ulong()
    key = (ct.c_ubyte * 16).from_buffer_copy(UUID(guid).bytes_le)
    query = ct.WinDLL("cfgmgr32.dll").CM_Get_Device_Interface_List_SizeW
    query.argtypes = [ct.POINTER(ct.c_ulong), ct.c_void_p, ct.c_wchar_p, ct.c_ulong]
    query.restype = ct.c_ulong
    # CM_GET_DEVICE_INTERFACE_LIST_PRESENT = 0. Empty MULTI_SZ has no path.
    if query(ct.byref(size), key, instance, 0) != 0:
        raise OSError("Cannot query device interfaces")
    return size.value > 2


def _binding(instance):
    import winreg

    base = "SYSTEM\\CurrentControlSet\\"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base + "Enum\\" + instance) as node:
        if winreg.QueryValueEx(node, "Service")[0].lower() != "winusb":
            return None
        driver = winreg.QueryValueEx(node, "Driver")[0]
        with winreg.OpenKey(node, "Device Parameters") as params:
            guids = winreg.QueryValueEx(params, "DeviceInterfaceGUIDs")[0]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base + "Control\\Class\\" + driver) as key:
        inf = winreg.QueryValueEx(key, "InfPath")[0]
    return inf, [guids] if isinstance(guids, str) else guids


def wrong_winusb(serial):
    """Return evidence only for a live, conflicting binding. Stale keys are common."""
    if os.name != "nt" or not valid_serial(serial):
        return None
    instance = "USB\\VID_18D1&PID_D00D\\" + serial
    try:
        binding = _binding(instance)
        if not binding:
            return None
        inf, guids = binding
        if not re.fullmatch(r"[\w.-]+\.inf", inf, re.I):
            return None
        guids = ["{" + str(UUID(g)).upper() + "}" for g in guids]
        if ANDROID_GUID in guids or _published(instance, ANDROID_GUID):
            return None
        for guid in guids:
            if _published(instance, guid):
                return inf, guid
    except (OSError, ImportError, ValueError, TypeError, AttributeError):
        # A disappearing device or a restricted registry must not break polling.
        return None
    return None


class DriverHint:
    """Rate-limit PnP checks and avoid repeating a persistent warning."""

    def __init__(self, say, log, interactive=False):
        self.say = say
        self.log = log
        self.interactive = interactive
        self.attempted = False
        self.missing_hint = False
        self.repaired = False
        self.probe_status = None
        self.next_check = 5
        self.conflict = None

    def check(self, serial, elapsed):
        if os.name != "nt" or elapsed < self.next_check:
            return
        self.next_check = elapsed + 5
        match = wrong_winusb(serial)
        previous = self.conflict
        self.conflict = match
        # Recheck staging while Zadig is open. Once consent was requested,
        # do not loop on UAC cancellation or a delayed PnP refresh.
        if self.interactive and not self.attempted and valid_serial(serial):
            try:
                visible = live_bootloaders()
            except (OSError, ImportError, AttributeError):
                visible = []
            if not visible:
                return
            if len(visible) != 1 or visible[0].casefold() != serial.casefold():
                return
            if self.repair(serial):
                return
            if self.probe_status == 12:
                return  # PnP changed, a different service owns it, or Android GUID is already active.
            if not self.attempted and self.probe_status != 10 and match:
                if previous != match:
                    self.explain(match, polling=True)
            elif not self.attempted and not self.missing_hint:
                self.missing_hint = True
                self.say("Если fastboot пока не появился, в Zadig выберите Device > Load Preset Device > "
                         "tools/balmuda-fastboot.cfg и установите WinUSB для 18D1:D00D. Это окно оставьте открытым.",
                         "If fastboot is still missing, use Zadig > Device > Load Preset Device > "
                         "tools/balmuda-fastboot.cfg and install WinUSB for 18D1:D00D. Keep this window open.")
            return
        if match and previous != match and not self.attempted:
            self.explain(match, polling=True)

    def repair(self, serial):
        if not self.interactive or self.attempted:
            return False
        code = helper(serial, "--probe")
        self.probe_status = code
        if code != 0:
            if not self.missing_hint:
                self.log(f"Fastboot driver probe result={code}")
            return False
        self.attempted = True
        if self.conflict:
            inf, guid = self.conflict
            self.log(f"Fastboot 18D1:D00D WinUSB INF={inf} active={guid} missing={ANDROID_GUID}")
        self.say("Нужный драйвер fastboot уже есть на ПК.\n"
                 "Нажмите «Да» в окне Windows, чтобы подключить его только к этому телефону.",
                 "The fastboot driver is already on this PC.\n"
                 "Choose Yes in the Windows prompt to use it for this phone only.")
        status = helper(serial, "--request")
        self.log(f"Fastboot driver selection result={status}")
        if status == 0:
            self.repaired = True
            self.say("Проверяю соединение с fastboot...", "Checking the fastboot connection...")
            return True
        if status == 13:
            self.say("Windows не дала разрешение. Автоматический выбор отменён.",
                     "Windows did not grant permission. Automatic selection cancelled.")
        elif status == 15:
            self.say("Windows запросила перезагрузку ПК. Сначала завершите текущую проверку.",
                     "Windows requested a PC restart. Finish this check first.")
        else:
            self.say("Windows не подтвердила смену драйвера.", "Windows could not confirm the driver change.")
        if self.conflict:
            self.explain(self.conflict, polling=True)
        return False

    def explain(self, match, *, polling):
        inf, guid = match
        self.log(f"Fastboot 18D1:D00D WinUSB INF={inf} active={guid} missing={ANDROID_GUID}")
        ru = "Проверка продолжится автоматически до окончания ожидания." if polling else "После исправления повторите поиск."
        en = "Detection continues automatically until the timeout." if polling else "Search again after fixing the driver."
        self.say(
            f"Windows видит загрузчик 18D1:D00D. У WinUSB ({inf}) другой GUID интерфейса.\n"
            "1. Оставьте подключённым только нужный телефон. Откройте Диспетчер устройств (devmgmt.msc).\n"
            "2. Найдите Android с ИД оборудования USB\\VID_18D1&PID_D00D. Выберите «Обновить драйвер» > "
            "«Найти драйверы на этом компьютере» > «Выбрать из списка».\n"
            "3. Выберите Android Bootloader Interface. Если его нет, нажмите «Установить с диска» "
            "и укажите Android_Bootloader_Interface.inf, созданный Zadig с tools/balmuda-fastboot.cfg.\n"
            + ru,
            f"Windows sees bootloader 18D1:D00D. WinUSB ({inf}) has the wrong interface GUID.\n"
            "1. Leave only the target phone connected. Open Device Manager (devmgmt.msc).\n"
            "2. Find Android with hardware ID USB\\VID_18D1&PID_D00D. Choose Update driver > "
            "Browse my computer > Let me pick.\n"
            "3. Select Android Bootloader Interface. If missing, choose Have Disk and browse to "
            "Android_Bootloader_Interface.inf generated by Zadig with tools/balmuda-fastboot.cfg.\n"
            + en)
