# balmunlock

[Русский](README.md) · **English**

A **BALMUDA Phone (A101BM / X01A)** bootloader unlock and **TWRP** installation utility for Windows (no WSL required) and Linux. Based on [E2r7hN07Fl47/unmuda](https://github.com/E2r7hN07Fl47/unmuda).

> **Unlocking erases all user data.** Back up photos and files beforehand. A `chkcode` backup only restores the service partition. Installing or restoring TWRP on an already unlocked phone does not wipe data.

Language is selected automatically from your OS (EN/RU); override with `--lang en` or `--lang ru`.

- [Compatibility](#compatibility)
- [Windows quick start](#windows)
- [Drivers (Zadig)](#drivers)
- [TWRP and recovery rollback](#twrp)
- [Linux](#linux)
- [Backups and recovery](#recovery)
- [CLI flags and diagnostics](#diagnostics)
- [How it works](#limitations)
- [Credits and license](#development)

<a id="compatibility"></a>
## Compatibility

Both **A101BM** and **X01A** are supported (shared TWRP image).

| Workflow | Requirements |
| --- | --- |
| **Stock unlock** | Stock **Android 12** (SDK 31, builds `1.220–1.280`, security patch earlier than `2024-06-01`). Updating specifically to `1.280` is not required — verified on A101BM `1.220PO` and `1.280PO`. |
| **Custom ROM re-unlock** | LineageOS / custom OS with **Rooted debugging** enabled in Developer options (Magisk/su is not used). If Android boots back into TWRP with `init_user0_failed`, run **Wipe → Format Data** (normal Wipe Data is not enough). |
| **Install / update TWRP** | Any stock or custom Android with an **already unlocked** bootloader. Root is not required. |

<a id="setup"></a>
<a id="windows"></a>
## Windows quick start

1. Download `balmunlock-vVERSION-windows-x64.zip` from [GitHub Releases](https://github.com/glebn2/balmunlock/releases) (Python, ADB/fastboot, driver preset, and TWRP are bundled).
2. Extract the **entire archive** to a writable folder (keep `_internal`, `platform-tools`, `tools`, and `recovery` beside `balmunlock.exe`).
3. On the phone: **About phone** → tap Build number 7 times → in **Developer options**, enable **USB debugging** and **OEM unlocking**.
4. Connect with a data-capable USB cable, pick File Transfer, unlock the screen, and authorize USB debugging.
5. Open PowerShell in the extracted folder and run:

<a id="usage"></a>
```powershell
.\balmunlock.exe --lang en
```

Choose an option from the start menu:
1. **Unlock bootloader only** (`--unlock`)
2. **TWRP only** — requires an unlocked bootloader (`--install-recovery`)
3. **Unlock + TWRP** — unlocks first, then installs TWRP after you finish Android setup and re-enable USB debugging (`--unlock-and-recovery`)
4. **Restore recovery from backup** — rolls back an interrupted or unwanted TWRP install (`--recover --recovery-session` / `--restore-recovery`)

During unlock, the app checks fastboot first, saves two verified `chkcode` backups, reboots into the bootloader, and asks you to confirm **Unlock the bootloader** on the phone (volume buttons + power on A101BM). Once confirmed, it restores the original `chkcode` and reboots.

<a id="drivers"></a>
### Drivers (Zadig)

Install drivers via [Zadig](https://zadig.akeo.ie/) when the utility switches the phone into each mode:

| Mode | What to select in Zadig | Driver |
| --- | --- | --- |
| **Fastboot** | `Device → Load Preset Device → tools/balmuda-fastboot.cfg` (USB ID `18D1:D00D`) | **WinUSB** |
| **DIAG** | `Options → List All Devices` → **`BALMUDA_Android (Interface 0)`**, all three USB ID boxes: **`0482` `0A9D` `00`** (**not** `Interface 1 / 01` or `Interface 2 / 02`) | **WinUSB** |

- If the phone is not detected within a few seconds after driver installation, **reconnect the USB cable** (keep the phone in its current mode) and enter `yes`.
- Windows may ask to bind the fastboot preset again for a second physical phone.
- If `18D1:D00D` is still not picked up, bind Zadig's generated `Android_Bootloader_Interface.inf` in Device Manager (*Update driver → Browse my computer → Let me pick → Have Disk*).

<details>
<summary>Running from source and building the Windows EXE</summary>

1. Install [Python 3.13 x64](https://www.python.org/downloads/windows/) and [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows).
2. Extract [Android Platform-Tools](https://developer.android.com/tools/releases/platform-tools) into `host-tools/platform-tools`.
3. Create a venv and install dependencies:

```powershell
python -m venv .\host-tools\python
& .\host-tools\python\Scripts\python.exe -m pip install --require-hashes -r .\requirements-windows.txt
& .\tools\host-python.ps1 tools/unlock.py --lang en
```

Build the portable ZIP (TWRP comes from `recovery/`, `--recovery-image PATH`, or `--recovery-archive-url`; pass `--without-recovery` to omit it):

```powershell
& .\host-tools\python\Scripts\python.exe -m pip install --require-hashes -r .\build-support\requirements.txt
& .\host-tools\python\Scripts\python.exe build-support/build_windows.py
```

Verify archive SHA-256: `Get-FileHash .\balmunlock-vVERSION-windows-x64.zip -Algorithm SHA256`. Host tests: `& .\tools\host-python.ps1 -m unittest discover -s tests -v`.

</details>

<a id="twrp"></a>
## TWRP and recovery rollback

The package bundles **TWRP 3.7.1_12-BALMUDA_Phone (20261031)** (`/data` decryption, ADB/MTP, ZIP/sideload, backups, fastbootd).

- **Install (option 2 or 3):** start from running Android with USB debugging authorized. By default TWRP installs to the active slot (`yes`). Enter `a`/`b` to switch slots, or **`both`** to flash `recovery_a` and `recovery_b` without changing the active slot (ideal before OTA).
- Before flashing, the app temporarily boots TWRP (select **Keep Read Only** if prompted), backs up originals to your PC, verifies SHA-256 hashes, and writes only differing partitions. Interrupted ADB reads and backup downloads retry up to 3 times after rechecking phone, slot, and hashes; **flash commands are never retried automatically**.
- Afterward the phone stays in TWRP (choose **Reboot → System** for Android; if you switched slots manually, switch back before booting the previous OS).
- **Custom TWRP build:** replace the single `.img` in `recovery/` or pass `--recovery-image PATH`. Offline image check: `.\balmunlock.exe --check-recovery-image`. [Manual instructions](recovery/INSTALL.md).

### Restore recovery from backup (option 4)

If a recovery flash was interrupted or you want to revert to your backup:
1. Connect the same phone in **fastboot** or **TWRP**.
2. Choose **option 4** (or run `.\balmunlock.exe --recover --recovery-session "path"` / `--restore-recovery "path"`).
3. Paste the session directory path `recovery-sessions/device-…/<UTC>-<id>`.
4. The app checks the bootloader and backups, temporarily boots the saved TWRP, restores only differing partitions, and verifies hashes. The active slot does not change; the phone stays in temporary TWRP afterward.

> Backups live under `recovery-sessions/device-…/<UTC>-<id>/`. When copying them to another drive, **keep the parent `device-…` directory together with `<UTC>-<id>`** — option 4 verifies that the parent directory matches the phone's serial.

<a id="linux"></a>
## Linux

Install Python 3.9+, PyUSB, libusb-1.0, ADB, and fastboot (or run `nix-shell` on Nix):

```bash
sudo apt install python3 python3-venv python3-pip libusb-1.0-0 adb fastboot
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -r tools/requirements.txt
bash unlock.sh --lang en
```

Configure udev rules for DIAG (`0482:0A9D`) and fastboot (`18D1:D00D`); if `qcserial` binds `Interface 0`, unbind it first. For source runs, extract the TWRP image from the [release archive](https://github.com/glebn2/balmunlock/releases/download/v0.7.0/TWRP-3.7.1_12-BALMUDA_Phone-20261031.zip) into `recovery/`. Resume unlock recovery with `bash unlock.sh --recover`.

<a id="recovery"></a>
## Backups and unlock recovery

Each phone gets its own `sessions/device-…/` folder beside `balmunlock.exe` (and `recovery-sessions/device-…/` for TWRP). Keep them safe and copy both folders intact when upgrading.

If unlocking is interrupted, **do not start a fresh unlock**. Run `.\balmunlock.exe` (or `.\balmunlock.exe --recover`): the app detects the phone by serial, validates both `chkcode_backup*.bin` copies and `chkcode_backup.device.json`, and guides safe recovery. `Ctrl+C` is deferred until an active partition write and receipt finish, but physical USB disconnects cannot be caught — do not unplug during a write.

<a id="diagnostics"></a>
## CLI flags and diagnostics

| Flag | Purpose |
| --- | --- |
| `--unlock` / `--install-recovery` / `--unlock-and-recovery` | Launch options 1–3 directly without the menu |
| `--recover` | Resume `chkcode` service-partition recovery after an interrupted unlock |
| `--recover --recovery-session [PATH]` or `--restore-recovery [PATH]` | Restore recovery from a saved `recovery-sessions/...` folder (option 4) |
| `--recovery-image PATH` / `--check-recovery-image` | Select or offline-verify a TWRP image without USB access |
| `--list-sessions` / `--session SERIAL_OR_KEY` | List or select a saved unlock session (`legacy` for 0.1/0.2 files in root) |
| `--preflight` | Check host dependencies without ADB/USB |
| `--verbose` | Print technical command output to the console (always logged to `balmunlock.log`) |
| `--prepare` / `--unlock-prepared` | Split backup preparation and unlock steps |
| `--guided` / `--non-interactive` / `--lang ru\|en` | Control prompts and UI language |

<details>
<summary>Common issues and low-level tools</summary>

- **ADB offline / unauthorized:** unlock the screen, accept USB debugging, and enter `yes`.
- **Fastboot missing / `????`:** install WinUSB for `18D1:D00D` using `balmuda-fastboot.cfg`, reconnect the USB cable, or try another USB port.
- **DIAG `no langid` / Access denied:** install WinUSB on `Interface 0` (`0482 0A9D 00`), and close any background ADB tools (the controller stops the ADB server automatically during DIAG access).
- **`fs_sys_call_diag` does not start (empty `sysprop`):** manual upstream alternative: `.\balmunlock.exe --internal-tool cve31317.py --cmd "setprop ctl.start fs_sys_call_diag ;" --check-prop init.svc.fs_sys_call_diag=running` (Linux: `python tools/cve31317.py ...`).
- Redact serial numbers and personal data before sharing `balmunlock.log`, `recovery-install.log`, or `balmunlock-last-error.txt`.
- Low-level scripts in `tools/` (`backup_chkcode.py`, `unlock_chkcode.py`, `restore_chkcode.py`, `cve31317.py`, `cve_cleanup.py`, `kdiag_shell.py`, `diag_transport.py`, `fs_sys_call.py`) bypass controller safety checks if invoked directly. Legacy `exfil.py` and `at_console.py` are not part of the main workflow.

</details>

<a id="limitations"></a>
## How it works

On stock Android 12, the utility follows the upstream flow (CVE-2024-31317 → USB DIAG → `chkcode` access via `fs_sys_call_diag` → temporary `LOOTBFCK` marker for `fastboot flashing unlock` → restore original `chkcode`). On custom ROMs with Rooted debugging, the same backup/mark/restore flow uses ADB root. The fork adds serial binding, early fastboot checks, dual SHA-256 backups, durable receipts, process locking, temporary setting cleanup, and TWRP install/rollback. System/GSI/GPT flashing and relocking are out of scope.

<a id="development"></a>
## Credits and license

- Original project & Kyocera research: [E2r7hN07Fl47/unmuda](https://github.com/E2r7hN07Fl47/unmuda) ([E2r7hN07Fl47](https://github.com/E2r7hN07Fl47), Mamkin_Xakep, [radio_mudrec](https://4pda.to/forum/index.php?showuser=9245164), [Stoobyy](https://github.com/Stoobyy); upstream credits Meta Red Team X, Google Android Security Team, JD Labs, agg23, rabits).
- Fork maintenance: [glebn2](https://github.com/glebn2) (versions 0.1–0.3 were released as `unmuda`, 0.4.0+ as `balmunlock`; sessions remain compatible).
- License: [GNU GPL v3](LICENSE). Provided without warranty.
