<p align="center">
  <img src="assets/icon.svg" width="72" height="72" alt="Mintbook">
</p>

# Mintbook

Hardware fixes, measured diagnostics, and desktop tooling for running **Linux Mint 22.3 (Zena)** on 12-inch Retina MacBooks (`A1534`).

Each machine lives in its own folder so settings, hardware workarounds, and desktop environments stay cleanly separated:

| Folder | Machine | Desktop | Highlights |
|---|---|---|---|
| **[`macbook8-1/`](macbook8-1/README.md)** | **MacBook8,1** · Early 2015 · Core M · 8 GB | Linux Mint 22.3 · **XFCE** | Full glass desktop + dock, `mintdrop` Quick Share, SPI DMA blacklist, `s2idle`, CS4208 clock-latch speaker driver, Bluetooth DSDT override, FaceTime HD camera |
| **[`macbook10-1/`](macbook10-1/README.md)** | **MacBook10,1** · Mid 2017 · Core i7-7Y75 · 16 GB | Linux Mint 22.3 · **Cinnamon** | Palm rejection quirk, NVMe `d3cold` S3 wake fix, CS4208 speaker DKMS + WirePlumber 0.4 softvol, JIS → US touch-typing keymap, native Cinnamon CPU activity graph applet, zram, login HiDPI |

## License

Mintbook is [MIT licensed](LICENSE). Third-party notices and adapted upstream sources are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
