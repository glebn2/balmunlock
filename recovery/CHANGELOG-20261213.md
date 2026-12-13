# TWRP 3.7.1_12 for BALMUDA Phone · 20261213

One image for A101BM and X01A. [Installation guide](https://github.com/glebn2/twrp_device_balmuda_A101BM#installation). An unlocked bootloader is required.

## Changes since 20261031

- **Reboot → System leaves GApps untouched.** Entering recovery to collect logs and returning to Android no longer converts a working Google Play services APEX.
- **Advanced → GApps compatibility fix** replaces the automatic workaround. The confirmation screen shows the slot. The action checks available space and compares the APK and both XML files with the extracted payload before deleting the APEX. It stops on conflicting files.
- **A/B slots.** Recovery now waits for Boot Control to confirm a slot change and reports failures. Reboot recovery after switching slots before installing ZIPs.
- **EFS backup.** One local backup includes modemst1, modemst2, fsg and fsc with individual checksums. Keep these files private. EFS restore is disabled.

## MindTheGapps 17

For LineageOS 24.0-20261129 and other builds without EROFS, install the ROM and MindTheGapps, then run **Advanced → GApps compatibility fix** and swipe before the first Android boot. The action supports the Play services prodvic APEX.

Skip the fix on kernels with working native GMS APEX support. Already extracted GApps can stay in place. Do not reinstall GApps after a normal OTA. The October recovery still converts APEX on Reboot → System. Update both recovery slots if you use A/B OTA.

Tested on A101BM, including switching slots in both directions, verifying all four EFS images and extracting the November MindTheGapps payload. X01A was not retested for this release.

Image SHA-256
`5dc18aa3c9b3e3cbd3b8f17a221a185ccbed7963d2eafeeaf0a08a0689e690fe`
