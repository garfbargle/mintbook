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
| **Wi-Fi** | Broadcom BCM4350 (`02:00.0`, `brcmfmac`) | Working; `macbook10-1-sleep` reloads if wedged post-resume |
| **Bluetooth** | Broadcom BCM4350C0 UART (`serial1-0` → `hci_uart_bcm`) | **Working natively** (`SSDC` is on separate `serial0-0`; no DSDT override needed) |
| **Keyboard / Trackpad** | Apple SPI (`00:1e.3` Sunrise Point-LP, `applespi`) | Working at boot (no Broadwell DMA race); **libinput quirk required for palm rejection** |
| **Audio** | Cirrus Logic CS4208 (`0x10134208`, SSID `0x106b6600`, PCI `00:1f.3`) | Headphones native; **speakers need `leifliddy/macbook12-audio-driver` DKMS + WirePlumber 0.4 softvol** |
| **Webcam** | Broadcom FaceTime HD (`03:00.0`, `14e4:1570`, 848×588) | Not installed by default (same `facetimehd` + `intel_iommu=off` path as MacBook8,1 if needed) |
| **Battery** | `BAT0` (`bq20z451`) | 76.6% health (32.4 / 42.3 Wh, 624 cycles) |

---

## Key Differences vs. MacBook8,1 (2015)

1. **No Bluetooth DSDT override needed**: On MacBook8,1, `SSDC` and `BLTH` shared one UART so `SSDC` blocked Bluetooth. On MacBook10,1 they sit on separate UARTs (`serial0-0` = `APPLE-UART-SSDC`, `serial1-0` = `BCM2E7C:APPLE-UART-BLTH`). The `BCM: firmware Patch file not found ('brcm/BCM.hcd')` kernel message is normal ROM-firmware behavior — do **not** drop an arbitrary `.hcd` into `/lib/firmware/brcm/`.
2. **No `dw_dmac_pci` SPI boot race**: MacBook10,1 uses Sunrise Point-LP (`00:1e.3` / `pxa2xx-spi.4`) rather than Broadwell's `pxa2xx_spi_pci` + `dw_dmac_pci` race.
3. **Cleaner speaker driver**: MacBook10,1 (`106b:6600`) does not have MacBook8,1's CS4208 PLL clock-latch quirk; upstream `leifliddy/macbook12-audio-driver` supports it directly on Ubuntu HWE 7.0 via `prepare.ubuntu-hwe.py` (installing to `/lib/modules/7.0.0-43-generic/updates/dkms/snd-hda-codec-cs420x.ko.zst`). Because `archive.ubuntu.com` rotates older HWE `.dsc`/`.diff.gz`/`.orig.tar.gz` files quickly, `bin/audio-install` automatically falls back to Launchpad (`launchpad.net/ubuntu/+archive/primary/+sourcefiles/...`) to stage the exact running kernel source into `/var/cache/macbook12-audio-driver/`. Note that Mint 22.3 ships **WirePlumber 0.4.17**, which requires Lua syntax (`/etc/wireplumber/main.lua.d/51-macbook-cs4208-softvol.lua`) rather than WirePlumber 0.5 SPA-JSON.
4. **NVMe `d3cold_allowed=0` for S3 deep sleep**: Baseline journal history showed 0/4 `PM: suspend entry (deep)` cycles logging a `PM: suspend exit` — the laptop held battery in true S3 sleep, then failed to wake cleanly because `0000:01:00.0/d3cold_allowed` defaulted to `1`. Disabling D3cold on `0000:01:00.0` at boot and pre-suspend addresses this directly while keeping S3 battery savings.
5. **JIS physical keyboard (`Apple SPI Keyboard`)**:
   - `keycode 102` (`KEY_MUHENKAN`, `英数` left of Space) → `space`
   - `keycode 101` (`KEY_KATAKANAHIRAGANA`, `かな` right of Space) → `space`
   - `keycode 132` (`KEY_YEN`, `¥` left of Backspace) → `BackSpace`
   - `keycode 97` (`KEY_RO`, left of Right Shift) left untouched.

---

## Optional Future Additions

- **FaceTime HD webcam**: Install `facetimehd` DKMS (848×588 sensor fix) + Apple firmware 1.43.0 + `intel_iommu=off` in `/etc/default/grub` (`sudo update-grub` applies directly on this machine's UEFI GRUB setup).
- **Sleep verification**: Run a short lid-close test after reboot and verify `journalctl -b | grep "PM: suspend"` shows both `entry (deep)` and `exit`, plus clean `cinnamon-screensaver` unlock and working audio/Wi-Fi.
