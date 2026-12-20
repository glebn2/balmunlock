# TWRP 3.7.1_12 for BALMUDA Phone · 20261220

One image for A101BM and X01A. [Installation guide](https://github.com/glebn2/twrp_device_balmuda_A101BM#install). An unlocked bootloader is required.

## Changes since 20261213

- **Format Data** no longer crashes when both A/B slots contain a ROM. Recovery checks for pending snapshot merges and restores logical partition mappings before formatting. It stops on mapping errors. You can install ZIPs in the same recovery session.
- **Slot handling.** Partition shortcuts now follow the active slot even when Android reassigns device numbers during a ROM installation.
- **Advanced → Clean install** adds an optional, swipe-confirmed wipe for switching ROMs or removing system add-ons. It formats data and metadata, then clears system, system_ext and product on the active slot.
- **Advanced → GApps fix** is the shorter name for the existing manual GApps compatibility fix.

**Clean install erases all user data, including internal storage, and removes the active OS.** Back up your files and have a full ROM ready via USB-OTG or ADB sideload before swiping. Install it before booting Android. Both slots share user data. Skip Clean install for normal updates. Ordinary Format Data leaves system add-ons in place.

Tested on A101BM. After Clean install, the unmodified December 18 LineageOS ZIP installed without restoring GApps or Magisk. All nine written images matched the ZIP and Android reached setup. X01A and a live OTA merge were not tested in this release.

Image SHA-256
`6ebdd3016e9a0daf1e4c0fbda56b8ece92e86234c753f8dada9ca85c516d9eeb`
