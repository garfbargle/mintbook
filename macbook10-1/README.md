# Mintbook — MacBook10,1 (Mid 2017 · Cinnamon)

<p align="center">
  <strong>MacBook10,1</strong> · Mid 2017 · fanless Core i7-7Y75 · 16 GB RAM · 2304 × 1440<br>
  Linux Mint 22.3 (Zena) · Cinnamon 6.6 · kernel 7.0 (HWE)
</p>

Hardware fixes, Japanese (JIS) touch-typing key mapping, and a native Cinnamon panel CPU activity graph for the 2017 12-inch Retina MacBook (`MacBook10,1`).

Unlike the [MacBook8,1 (2015 · XFCE)](../macbook8-1/README.md) setup, **MacBook10,1 + Cinnamon works far better out of the box** — Bluetooth (`hci0`), SPI keyboard/trackpad boot, VA-API hardware video decode (`iHD`), HiDPI scaling, and standard UEFI GRUB all work natively without DSDT overrides, DMA blacklists, or a custom XFCE theme stack. This directory only adds the fixes that actually matter on this machine.

---

## What this fixes

| Area | Symptom on stock Mint 22.3 | Fix in `macbook10-1/` |
|---|---|---|
| **Palm rejection & smooth scroll** | `Apple SPI Keyboard` reports `Vendor=0000` (so stock DWT never fires); touchpad scroll distance `15` is jumpy and Firefox lacks `MOZ_USE_XINPUT2=1` pixel scrolling | [`config/libinput/local-overrides.quirks`](config/libinput/local-overrides.quirks) fixes DWT + [`bin/touchpad-feel`](bin/touchpad-feel) sets scroll distance `30` and `MOZ_USE_XINPUT2=1` |
| **Wake from sleep** | Apple S3X NVMe (`0000:01:00.0`) enters PCIe `D3cold` in S3 and hangs on resume; Broadcom `brcmfmac` (`0000:02:00.0`) wedges across S3; `LID0`/`XHC1`/`ARPT` wake open-lid S3 sleeps within ~4 s (creating a 10-minute wake loop) | [`macbook10-1-nvme-sleep.service`](config/systemd/macbook10-1-nvme-sleep.service) + [`macbook10-1-sleep`](config/systemd/system-sleep/macbook10-1-sleep) keep NVMe `d3cold_allowed=0`, unload/reload `brcmfmac` & `facetimehd`, disable spurious `XHC1`/`ARPT`/`RP*` wakeups, and temporarily disable `LID0` only for open-lid sleeps (closing the lid still wakes on open) |
| **Internal speakers & mic** | Cirrus `CS4208` (`106b:6600`) leaves digital speaker amp (`0x0a` → `0x1d`) uninitialized; speakers silent (stereo internal mic works natively) | [`bin/audio-install`](bin/audio-install) builds upstream `leifliddy/macbook12-audio-driver` via DKMS (Ubuntu HWE 7.0) + WirePlumber 0.4 soft-mixer Lua rule (scales both speakers and mic) |
| **FaceTime HD webcam** | Broadcom `14e4:1570` (`03:00.0`) has no in-tree V4L2 driver | [`bin/camera-install`](bin/camera-install) extracts firmware `5.60.0` + `1675_01XX.dat` setfile, installs upstream `patjak/facetimehd` via DKMS (848×588 @ 30 fps with active VT-d IOMMU), and protects S3 sleep |
| **JIS → US typing** | Tiny JIS spacebar and narrow 1u Backspace | [`bin/jis-keys`](bin/jis-keys) maps `英数` (102) & `かな` (101) → `space`, `¥` (132) → `BackSpace` (Right Shift untouched) |
| **CPU graph** | Want at-a-glance view of which processes are taking up CPU | Native Cinnamon applet [`mintbook-cpu@garfbargle`](applet/mintbook-cpu@garfbargle/) with app-colored stacked bands, live CPU °C + top-process hover tooltip, and glass [`cpu-menu`](bin/cpu-menu) popup |
| **Quick Share (`mintdrop`)** | Native LAN + Android Quick Share file & link sharing with zero idle daemon | [`bin/mintdrop-install`](bin/mintdrop-install) arms systemd socket `:8771`, Nemo right-click **"Send with Mintdrop"**, and panel icon [`mintbook-drop@garfbargle`](applet/mintbook-drop@garfbargle/) |
| **Screenshots** | MacBook keyboards have no `Print` key, Cinnamon's `gnome-screenshot --area` pops up a modal Save dialog, and `grouped-window-list`'s `super-num-hotkeys` overwrites `Cmd+Shift+3/5` at login | [`bin/screenshot-keys`](bin/screenshot-keys) + [`bin/snap`](bin/snap) + [`bin/snap-toast`](bin/snap-toast) disable conflicting `super-num-hotkeys` (restored on `--revert`) and bind `Cmd+Shift+3/4/5` to silent `~/Desktop` capture (+ `Ctrl` for clipboard) with a bottom-right Retina thumbnail toast and persistent X11 clipboard |
| **Snappy `Cmd` / Mint menu** | `power-saver` (`EPP=power`) pins Kaby Lake-Y at ~600 MHz, and Cinnamon's `PopupMenuManager` briefly focuses `StBin.menu` before `searchEntry`, triggering ~280–1,080 redundant `StWidget` style passes (420–730+ ms `Cmd` → paint) | [`bin/input-boost-install`](bin/input-boost-install) lifts HWP EPP to `performance` on key/button press (dropping back after 2 s idle) + [`bin/fast-menu-install`](bin/fast-menu-install) enables [`mintbook-fast-menu@garfbargle`](extension/mintbook-fast-menu@garfbargle/) to focus `searchEntry` directly (cutting style recalcs to 14 and `menu.open()` to ~9–12 ms) |
| **Auto Light / Dark** | No built-in sunrise/sunset theme switching on Cinnamon | [`bin/sun-theme`](bin/sun-theme) computes exact local sunrise/sunset offline (NOAA math) and switches GTK, Cinnamon shell, and portal color-scheme in sync |
| **Video decode** | YouTube serves AV1 (software `dav1d` CPU burn on fanless i7-7Y75) even though Intel HD 615 decodes VP9/H.264/HEVC in silicon | [`bin/firefox-video`](bin/firefox-video) disables AV1 only in Firefox `user.js` so YouTube serves hardware-decoded VP9/H.264 |
| **Thermals & polish** | `thermald` starts before `coretemp`/`intel_rapl_msr` load (runs blind with zero zones); tiny 1× login box; 2 GB disk swapfile only; `mintreport-tray` polls `/proc` every 10 s (~5 min CPU/day); `ModemManager`/`casper-md5check` log/fail at boot | Early `modules-load.d` + `thermald` drop-in, `hwp_dynamic_boost=1` + EPP tmpfiles, `enable-hidpi=on`, `zstd` zram (`ram / 2`), optional [`bin/service-trim`](bin/service-trim) (system + `--user`), and [`bin/sleep-report`](bin/sleep-report) |

---

## Install

### User-space (no root required)

```bash
# 1. JIS -> US touch-typing keymap (Eisu/Kana -> Space, Yen -> BackSpace)
macbook10-1/bin/jis-keys apply

# 2. Calmer two-finger scrolling + Firefox XInput2 pixel-accurate smooth scrolling
macbook10-1/bin/touchpad-feel

# 3. Native Cinnamon CPU Activity Graph applet + glass process popup
macbook10-1/bin/cpu-applet-install

# 4. Mintdrop + Android Quick Share (socket :8771, Nemo action, Cinnamon panel icon)
macbook10-1/bin/mintdrop-install

# 5. Mac-style screenshot shortcuts (Cmd+Shift+3/4/5 -> ~/Desktop, +Ctrl -> clipboard)
macbook10-1/bin/screenshot-keys

# 6. Automatic sunrise/sunset Light <-> Dark mode (systemd user timer)
macbook10-1/bin/sun-theme install

# 7. Firefox hardware video decoding (disables software AV1, keeps hardware VP9/H.264)
macbook10-1/bin/firefox-video

# 8. Fast Mint menu focus (eliminates redundant StWidget restyles on menu open)
macbook10-1/bin/fast-menu-install

# 9. HWP input-boost (lifts CPU EPP on key/click press, restores power profile when idle)
macbook10-1/bin/input-boost-install

# 10. Optional: stop mintreport-tray 10s /proc polling (keeps daily system reports on)
macbook10-1/bin/service-trim --user
```

### System fixes (root via `sudo` or GUI `pkexec`)

```bash
# Palm rejection, NVMe D3cold + Wi-Fi/camera + ACPI wakeup S3 hook, thermald RAPL/coretemp fix, HWP boost, zram, login HiDPI
sudo macbook10-1/bin/system-install

# Internal speakers (CS4208 DKMS driver + WirePlumber 0.4 softvol)
sudo macbook10-1/bin/audio-install

# FaceTime HD webcam (firmware 5.60.0 + 1675_01XX.dat + patjak/facetimehd DKMS)
sudo macbook10-1/bin/camera-install

# Mintdrop Avahi LAN advertisement (uses GUI pkexec prompt)
macbook10-1/bin/mintdrop-install --advert

# Optional: disable unused ModemManager / switcheroo-control / kerneloops / casper-md5check
sudo macbook10-1/bin/service-trim
```

Log out once for palm rejection (`libinput` quirk) and `MOZ_USE_XINPUT2=1` smooth scrolling to take effect, and reboot once to load the CS4208 speaker DKMS module (the camera loads live without rebooting when VT-d IOMMU succeeds).

### Verify & Measure

```bash
macbook10-1/bin/doctor                  # read-only health check (no sudo)
macbook10-1/bin/camera-diag --capture   # FaceTime HD driver/firmware + 5-frame capture test
macbook10-1/bin/sun-theme status        # show today's sunrise/sunset & active Light/Dark mode
macbook10-1/bin/sleep-report arm        # arm before closing lid to measure overnight S3 drain
macbook10-1/bin/sleep-report show       # show duration, %/hr, W, and post-wake health
```

---

## Undo

Every change is cleanly reversible:

```bash
macbook10-1/bin/jis-keys revert
macbook10-1/bin/touchpad-feel --revert
macbook10-1/bin/screenshot-keys --revert
macbook10-1/bin/sun-theme uninstall
macbook10-1/bin/cpu-applet-install --uninstall
macbook10-1/bin/mintdrop-install --revert
macbook10-1/bin/firefox-video --undo
macbook10-1/bin/fast-menu-install --uninstall
macbook10-1/bin/input-boost-install --revert
macbook10-1/bin/service-trim --user --undo
sudo macbook10-1/bin/service-trim --undo
sudo macbook10-1/bin/camera-install --uninstall
sudo macbook10-1/bin/system-install --uninstall
sudo macbook10-1/bin/audio-install --uninstall
```

See [docs/hardware.md](docs/hardware.md) for measured hardware details and differences from `MacBook8,1`.
