# MacBook10,1 Hardware Inventory & Measured Findings

Captured on **2026-11-29** on `cobo-MacBook-pink` (`MacBook10,1`, board `Mac-EE2EBD4B90B839A8`), running Linux Mint 22.3 (Zena) Cinnamon 6.6.9 on kernel `7.0.0-43-generic` (fallback `6.14.0-37-generic`).

---

## Hardware Summary

| Component | Live hardware | Status on Mint 22.3 Cinnamon |
|---|---|---|
| **CPU** | Intel Core i7-7Y75 (Kaby Lake, 2c/4t, fanless, HWP) | Working (`intel_pstate` active, `thermald` active) |
| **RAM / Swap** | 16 GB (`15Gi`) | Working; added `zstd` zram (`ram / 2`) alongside 2 GB `/swapfile` |
| **Storage** | 512 GB Apple S3X NVMe (`0000:01:00.0`) | Working; **`d3cold_allowed=0` required for S3 wake** |
| **Display / GPU** | `2304×1440` eDP-1 · Intel HD Graphics 615 | Working; HiDPI `2×` (`1152×720` logical DIPs), VA-API `iHD` (H.264/HEVC/VP9) |
| **Wi-Fi** | Broadcom BCM4350 (`02:00.0`, `brcmfmac`) | Working; **`macbook10-1-sleep` unloads `brcmfmac` before S3 and reloads on wake** |
| **Bluetooth** | Broadcom BCM4350C0 UART (`serial1-0` → `hci_uart_bcm`) | **Working natively** (`SSDC` is on separate `serial0-0`; no DSDT override needed) |
| **Keyboard / Trackpad** | Apple SPI (`00:1e.3` Sunrise Point-LP, `applespi`) | Working at boot (no Broadwell DMA race); **libinput quirk required for palm rejection** |
| **Audio** | Cirrus Logic CS4208 (`0x10134208`, SSID `0x106b6600`, PCI `00:1f.3`) | Headphones & stereo internal mic native; **speakers need `leifliddy/macbook12-audio-driver` DKMS + WirePlumber 0.4 softvol** (softvol also scales mic volume) |
| **Webcam** | Broadcom FaceTime HD (`03:00.0`, `14e4:1570`, 848×588 @ 30 fps) | **Working** via `bin/camera-install` (`patjak/facetimehd` 0.7.0.1 DKMS + firmware `5.60.0` + `1675_01XX.dat`, active VT-d IOMMU, S3 sleep hook) |
| **Battery** | `BAT0` (`bq20z451`) | 76.6% health (32.4 / 42.3 Wh, 624 cycles) |

---

## Key Differences vs. MacBook8,1 (2015)

1. **No Bluetooth DSDT override needed (note on warm reboots)**: On MacBook8,1, `SSDC` and `BLTH` shared one UART so `SSDC` blocked Bluetooth. On MacBook10,1 they sit on separate UARTs (`serial0-0` = `APPLE-UART-SSDC`, `serial1-0` = `BCM2E7C:APPLE-UART-BLTH`). The `BCM: firmware Patch file not found ('brcm/BCM.hcd')` kernel message is normal ROM-firmware behavior — do **not** drop an arbitrary `.hcd` into `/lib/firmware/brcm/`. If a warm reboot leaves `hci0` stuck at `00:00:00:00:00:00` (`command 0xfc18 tx timeout`), reloading `hci_uart` (`modprobe -r hci_uart && sleep 1 && modprobe hci_uart`, also automated by `bin/mintdrop-install --advert`) brings `hci0` straight back to `UP RUNNING`.
2. **No `dw_dmac_pci` SPI boot race**: MacBook10,1 uses Sunrise Point-LP (`00:1e.3` / `pxa2xx-spi.4`) rather than Broadwell's `pxa2xx_spi_pci` + `dw_dmac_pci` race.
3. **Cleaner speaker & mic audio**: MacBook10,1 (`106b:6600`) does not have MacBook8,1's CS4208 PLL clock-latch quirk; upstream `leifliddy/macbook12-audio-driver` supports it directly on Ubuntu HWE 7.0 via `prepare.ubuntu-hwe.py` (installing to `/lib/modules/7.0.0-43-generic/updates/dkms/snd-hda-codec-cs420x.ko.zst`). Because `archive.ubuntu.com` rotates older HWE `.dsc`/`.diff.gz`/`.orig.tar.gz` files quickly, `bin/audio-install` automatically falls back to Launchpad (`launchpad.net/ubuntu/+archive/primary/+sourcefiles/...`) to stage the exact running kernel source into `/var/cache/macbook12-audio-driver/`. Note that Mint 22.3 ships **WirePlumber 0.4.17**, which requires Lua syntax (`/etc/wireplumber/main.lua.d/51-macbook-cs4208-softvol.lua`) rather than WirePlumber 0.5 SPA-JSON. The stereo internal mic (`Node 0x19` → `Node 0x06`, `alsa_input.pci-0000_00_1f.3.analog-stereo`) works out of the box and scales cleanly via the same card-level PipeWire soft-mixer rule.
4. **S3 deep sleep (`NVMe d3cold_allowed=0` + `brcmfmac` / `facetimehd` unload/reload)**: Baseline journal history showed 0/4 `PM: suspend entry (deep)` cycles logging a `PM: suspend exit` because `0000:01:00.0/d3cold_allowed` defaulted to `1`. Disabling D3cold on `0000:01:00.0` cured S3 wake (`PM: suspend exit` + clean NVMe resume), but exposed a second S3 issue: Broadcom BCM4350 (`0000:02:00.0`) firmware does not survive S3 while `brcmfmac` stays bound — immediately on wake it logs `brcmf_msgbuf_query_dcmd: Timeout` / `Failed to reserve space in commonring` (`-12`) and then aborts the next suspend in `brcmf_pcie_pm_enter_D3` (`-5`). Unloading `brcmfmac_wcc`, `brcmfmac`, and (if loaded) `facetimehd` in `macbook10-1-sleep` `pre` and reloading them in `post` gives both Broadcom PCIe devices a clean probe & firmware upload on every wake.
5. **FaceTime HD webcam works with Intel VT-d IOMMU ON**: Upstream `patjak/facetimehd` (`0.7.0.1`+) + `patjak/facetimehd-firmware` (`5.60.0` from macOS 10.12.6, including sensor calibration file `1675_01XX.dat`) supports `MacBook10,1` natively — evaluating ACPI `\_SB_.PCI0.RP10.CMRA.CMPE` for sensor power and streaming native `848×588` YUY2 @ 30 fps with zero DMAR faults even with active Intel VT-d IOMMU (`intel_iommu=off` is NOT required on this machine, though `bin/camera-install` keeps it as an automatic fallback if a kernel ever hits DMAR faults).
6. **JIS physical keyboard (`Apple SPI Keyboard`)**:
   - `keycode 102` (`KEY_MUHENKAN`, `英数` left of Space) → `space`
   - `keycode 101` (`KEY_KATAKANAHIRAGANA`, `かな` right of Space) → `space`
   - `keycode 132` (`KEY_YEN`, `¥` left of Backspace) → `BackSpace`
   - `keycode 97` (`KEY_RO`, left of Right Shift) left untouched.
7. **Kaby Lake video decode (VP9 stays ON, AV1 off)**: Unlike Broadwell (`MacBook8,1`), Intel HD Graphics 615 (`iHD`) decodes VP9 8-bit/10-bit, H.264, VP8, and HEVC in hardware — only AV1 falls back to CPU. `bin/firefox-video` disables `media.av1.enabled` only, keeping 1440p60/4K60 VP9 on the GPU.
8. **`thermald` boot-order race**: Stock Mint starts `thermald.service` 2–3 seconds before `coretemp` and `intel_rapl_msr` load, causing `thermald` to log `NO RAPL sysfs present` / `No coretemp sysfs found` / `No Zones present` and run blind. Preloading `coretemp` + `intel_rapl_msr` via `/etc/modules-load.d/macbook10-1-thermal.conf` and ordering `thermald` after `systemd-modules-load.service` fixes this cleanly.
9. **Kaby Lake-Y HWP `EPP=power` pinning & Cinnamon Mint menu focus restyle**: Under `power-profiles-daemon`'s `power-saver` profile (`EPP=power`), the i7-7Y75 stays pinned at ~500–600 MHz even during 100% single-threaded UI bursts (`balanced` on battery uses `balance_power` ~1.3 GHz), turning `Cmd` (`Super_L`) → Mint menu into a 420–730+ ms stall. In addition, Cinnamon's `PopupMenuManager._onMenuOpenState` calls `menu.actor.grab_key_focus()` on the root `StBin.menu` (698 descendants) right before `menu@cinnamon.org` moves focus to `searchEntry`, causing ~280–1,080 redundant `StWidget` `style-changed` recalculations (~71% of `menu.open()`). Pairing `bin/fast-menu-install` (`mintbook-fast-menu@garfbargle`, cutting style recalcs to 14 and `menu.open()` from 187 ms → 33 ms at 600 MHz and 26 ms → 8–12 ms at boost clocks) with `bin/input-boost-install` (lifting HWP EPP on key-down via direct sysfs writes or `PowerProfiles.HoldProfile`, restoring after 2 s idle) brings `menu.open()` → first paint down to ~22 ms (~1 frame).
10. **Open-lid S3 instant-wake loop (`LID0` / GPE `0x6F` & `XHC1`/`ARPT`)**: Kernel logs showed 5/5 open-lid idle suspends waking back up within 4–7 seconds (repeating every 10 minutes via `sleep-inactive-battery-timeout`), while lid-closed suspend stayed asleep cleanly for 50 minutes (`PNP0C0D:00` and `/sys/firmware/acpi/interrupts/gpe6F` incremented on every resume, with `ACPI: button: The lid device is not compliant to SW_LID`). `macbook10-1-nvme-sleep.service` and `macbook10-1-sleep` disable non-input PCIe/USB wakeup triggers (`XHC1`, `ARPT`, `RP01`, `RP09`, `RP10`) while keeping `SPIT` keyboard wake active, and temporarily disable `LID0` only when `/proc/acpi/button/lid/LID0/state` is `open` (re-enabling `LID0` on resume so closing the lid still wakes when opened).
11. **Cinnamon `grouped-window-list` hotkey collision & `mintreport-tray` polling**: `grouped-window-list@cinnamon.org` enables `super-num-hotkeys` (`<Super><Shift>1..9`) by default, overwriting `Cmd+Shift+3/5` screenshot bindings at login (`launch-new-app-key-3/5 - Overwriting existing binding`); `bin/screenshot-keys` now disables `super-num-hotkeys` cleanly and restores it on `--revert`. Separately, stock `mintreport-tray` calls `psutil.process_iter()` twice every 10 seconds (~91 ms/tick, ~5+ min CPU/day) to check for Timeshift / automatic updates; `bin/service-trim --user` turns off `com.linuxmint.report automonitor` while keeping daily system reports enabled, and `sudo bin/service-trim` also disables the Mint Live ISO leftover `casper-md5check.service`.

---

## Optional Future Additions

- **Overnight S3 battery check**: Run `macbook10-1/bin/sleep-report arm` before closing the lid overnight and `macbook10-1/bin/sleep-report show` on wake to verify long-sleep %/hr drain.
