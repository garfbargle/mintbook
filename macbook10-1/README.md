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
| **Wake from sleep** | Apple S3X NVMe (`0000:01:00.0`) enters PCIe `D3cold` in S3 and hangs on resume; Broadcom `brcmfmac` (`0000:02:00.0`) firmware wedges across S3 (`msgbuf` timeouts / `commonring -12`) and blocks the next suspend | [`macbook10-1-nvme-sleep.service`](config/systemd/macbook10-1-nvme-sleep.service) + [`macbook10-1-sleep`](config/systemd/system-sleep/macbook10-1-sleep) keep NVMe `d3cold_allowed=0` and unload/reload `brcmfmac` across sleep |
| **Internal speakers & mic** | Cirrus `CS4208` (`106b:6600`) leaves digital speaker amp (`0x0a` → `0x1d`) uninitialized, and S3 deep sleep resets firmware coefficients, pin defaults, and converter `0x0a` 4-channel count (`0x03` → `0x00`) | [`bin/audio-install`](bin/audio-install) builds upstream `leifliddy/macbook12-audio-driver` via DKMS with [`cs4208-s3-snapshot-resume.patch`](config/audio/cs4208-s3-snapshot-resume.patch) (snapshots firmware state at probe and restores on S3 resume) + WirePlumber 0.4 soft-mixer Lua rule |
| **USB-C HDMI audio** | USB-C DP-to-HDMI hubs (e.g. Anker `CS52xx` bridges) report `ext_flag=0` in EDID block 0 even when a valid CEA-861 HDMI audio block exists at DDC bytes 128–255, leaving `eld_valid=0` and hiding HDMI in Sound | [`bin/hdmi-edid-fix`](bin/hdmi-edid-fix) + [`90-macbook10-1-hdmi-edid.rules`](config/udev/90-macbook10-1-hdmi-edid.rules) + [`macbook10-1-hdmi-edid.service`](config/systemd/macbook10-1-hdmi-edid.service) auto-repair the hidden CEA-861 block via debugfs `edid_override` on boot/hotplug and reset cleanly on disconnect |
| **FaceTime HD webcam** | Broadcom `14e4:1570` (`03:00.0`) has no in-tree V4L2 driver | [`bin/camera-install`](bin/camera-install) extracts firmware `5.60.0` + `1675_01XX.dat` setfile, installs upstream `patjak/facetimehd` via DKMS (848×588 @ 30 fps with active VT-d IOMMU), and protects S3 sleep |
| **JIS → US typing** | Tiny JIS spacebar and narrow 1u Backspace | [`bin/jis-keys`](bin/jis-keys) maps `英数` (102) & `かな` (101) → `space`, `¥` (132) → `BackSpace` (Right Shift untouched) |
| **CPU & power graph** | Want at-a-glance view of CPU, thermals, and power | Native Cinnamon applet [`mintbook-cpu@garfbargle`](applet/mintbook-cpu@garfbargle/) with app-colored stacked bands, live CPU °C + Apple SMC palm-rest °C + live wattage hover tooltip, and glass [`cpu-menu`](bin/cpu-menu) popup |
| **Speaker acoustics DSP** | Miniature CS4208 micro-speakers sound thin/harsh on raw PCM and clip/buzz at high volume | [`bin/acoustics`](bin/acoustics) + [`acoustics/mintbook_acoustics.c`](acoustics/mintbook_acoustics.c) compile a native C LADSPA DSP (`0.54%` of 1 core) inside PipeWire `filter-chain.service`: sub-bass harmonic synthesis ("missing fundamental"), 24 dB/oct subsonic protection, 5-band A1534 enclosure EQ, >280 Hz M/S stereo widener, soft-knee leveler & brickwall limiter, live zero-dropout profiles (`Balanced`/`Voice`/`Late Night`/`Bypass`), and automatic bypass on headphones/HDMI/Bluetooth |
| **Ambient light & keyboard** | Hardware `acpi-als` light sensor is unused; screen brightness stays static and keyboard LEDs stay lit in daylight & idle | [`bin/sense`](bin/sense) drives `acpi_video0` (90 steps) and `spi::kbd_backlight` (255 steps) silently via `logind` D-Bus (zero root, zero OSD spam): Weber-Fechner perceptual auto-brightness that learns manual F1/F2 offsets, plus daylight auto-off and 25s typing-idle fade for keyboard LEDs |
| **Instant Spotlight (`Cmd+Space`)** | No instant universal launcher / command palette on Cinnamon | [`bin/spotlight`](bin/spotlight) + native C `<1.4ms` socket trigger [`spotlight/spotlight_trigger.c`](spotlight/spotlight_trigger.c) open a pre-warmed Retina glass command palette for open windows, apps, offline math/unit/world-clock conversions, in-RAM clipboard history (`cb`), recent files, live Mintbook hardware controls (Acoustics/Sense/Theme/Power), and a live hardware vitals footer |
| **Quick Share (`mintdrop`)** | Native LAN + Android Quick Share file & link sharing with zero idle daemon | [`bin/mintdrop-install`](bin/mintdrop-install) arms systemd socket `:8771`, Nemo right-click **"Send with Mintdrop"**, and panel icon [`mintbook-drop@garfbargle`](applet/mintbook-drop@garfbargle/) |
| **Screenshots** | MacBook keyboards have no `Print` key, and Cinnamon's `gnome-screenshot --area` pops up a modal Save dialog whose clipboard clears on close | [`bin/screenshot-keys`](bin/screenshot-keys) + [`bin/snap`](bin/snap) + [`bin/snap-toast`](bin/snap-toast) bind `Cmd+Shift+3/4/5` to silent `~/Desktop` capture (+ `Ctrl` for clipboard) with a bottom-right Retina thumbnail toast, right-click Copy/Open/Trash, and persistent X11 clipboard |
| **Auto Light / Dark** | No built-in sunrise/sunset theme switching on Cinnamon | [`bin/sun-theme`](bin/sun-theme) computes exact local sunrise/sunset offline (NOAA math) and switches GTK, Cinnamon shell, and portal color-scheme in sync |
| **Video decode** | YouTube serves AV1 (software `dav1d` CPU burn on fanless i7-7Y75) even though Intel HD 615 decodes VP9/H.264/HEVC in silicon | [`bin/firefox-video`](bin/firefox-video) disables AV1 only in Firefox `user.js` so YouTube serves hardware-decoded VP9/H.264 |
| **Thermals & polish** | `thermald` starts before `coretemp`/`intel_rapl_msr` load (runs blind with zero zones); tiny 1× login box; 2 GB disk swapfile only; `ModemManager` spams logs | Early `modules-load.d` + `thermald` drop-in, `enable-hidpi=on`, `zstd` zram (`ram / 2`), optional [`bin/service-trim`](bin/service-trim), and [`bin/sleep-report`](bin/sleep-report) |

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

# 8. Mintbook Acoustics (native C psychoacoustic speaker DSP + headphone auto-bypass)
macbook10-1/bin/acoustics install

# 9. Mintbook Sense (hardware ALS auto-brightness + daylight/idle keyboard backlight)
macbook10-1/bin/sense install

# 10. Mintbook Spotlight (instant Cmd+Space Retina glass command palette & hardware hub)
macbook10-1/bin/spotlight install
```

### System fixes (root via `sudo` or GUI `pkexec`)

```bash
# Palm rejection, NVMe D3cold + Wi-Fi/camera S3 hook, thermald RAPL/coretemp fix, zram, login HiDPI
sudo macbook10-1/bin/system-install

# Internal speakers (CS4208 DKMS driver + WirePlumber 0.4 softvol)
sudo macbook10-1/bin/audio-install

# USB-C HDMI audio auto-repair (udev + boot service for hubs with EDID ext_flag=0)
sudo macbook10-1/bin/hdmi-edid-fix --install

# FaceTime HD webcam (firmware 5.60.0 + 1675_01XX.dat + patjak/facetimehd DKMS)
sudo macbook10-1/bin/camera-install

# Mintdrop Avahi LAN advertisement (uses GUI pkexec prompt)
macbook10-1/bin/mintdrop-install --advert

# Optional: disable unused ModemManager / switcheroo-control / kerneloops
sudo macbook10-1/bin/service-trim
```

Log out once for palm rejection (`libinput` quirk) and `MOZ_USE_XINPUT2=1` smooth scrolling to take effect, and reboot once to load the CS4208 speaker DKMS module (the camera loads live without rebooting when VT-d IOMMU succeeds).

### Verify & Measure

```bash
macbook10-1/bin/doctor                  # read-only health check (no sudo)
macbook10-1/bin/acoustics status        # show active DSP profile, PipeWire node & port
macbook10-1/bin/acoustics profile voice # live zero-dropout switch: balanced|voice|night|bypass
macbook10-1/bin/sense status            # show live ALS lux, display bias & keyboard LED state
macbook10-1/bin/spotlight status        # show Cmd+Space daemon, C trigger & live vitals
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
macbook10-1/bin/acoustics uninstall
macbook10-1/bin/sense uninstall
macbook10-1/bin/spotlight uninstall
macbook10-1/bin/cpu-applet-install --uninstall
macbook10-1/bin/mintdrop-install --revert
macbook10-1/bin/firefox-video --undo
sudo macbook10-1/bin/service-trim --undo
sudo macbook10-1/bin/camera-install --uninstall
sudo macbook10-1/bin/system-install --uninstall
sudo macbook10-1/bin/audio-install --uninstall
```

See [docs/hardware.md](docs/hardware.md) for measured hardware details and differences from `MacBook8,1`.
