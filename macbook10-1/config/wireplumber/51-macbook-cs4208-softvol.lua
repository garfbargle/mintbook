-- Enable PipeWire/WirePlumber software volume for MacBook10,1 CS4208 audio.
-- The internal speakers are fed via a digital link (converter 0x0a -> pin 0x1d)
-- with no hardware volume control; without soft-mixer the desktop volume slider
-- does not adjust speaker loudness.
--
-- Target: WirePlumber 0.4.x (Linux Mint 22.3 ships WirePlumber 0.4.17).
-- Installed to /etc/wireplumber/main.lua.d/51-macbook-cs4208-softvol.lua.
-- Undo: delete that file and run: systemctl --user restart wireplumber

table.insert(alsa_monitor.rules, {
  matches = {
    {
      { "device.name", "equals", "alsa_card.pci-0000_00_1f.3" },
    },
  },
  apply_properties = {
    ["api.alsa.soft-mixer"] = true,
  },
})
