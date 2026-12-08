# razer-headset-linux

Linux userspace driver and control tools for Razer Barracuda X Chroma (USB dongle: 1532:0574).

## Features

- **Battery** — Level %, charging status, link state (2.4GHz/Bluetooth)
- **EQ Presets** — Game / Music / Movie / Custom
- **Sidetone** — On/off + volume (0-100%)
- **Chroma Lighting** — On/off + static RGB color
- **Firmware Version** — Read device firmware
- **Physical Button Events** — Listen for EQ mode changes from headset buttons
- **Daemons** — Volume watcher, sidetone watcher, mute watcher
- **Cinnamon Applet** — Battery status in panel (razer-battery@Godera3)

## Hardware Support

| Device | VID:PID | Connection | Status |
|--------|---------|------------|--------|
| Barracuda X Chroma | 1532:0574 | 2.4GHz dongle | ✅ Full |
| Barracuda X (non-Chroma) | 1532:0574 | 2.4GHz dongle | ⚠️ Untested |
| Other Razer USB headsets | 1532:* | USB | ⚠️ Untested |

## Installation

```bash
git clone https://github.com/Godera3/razer-headset-linux.git
cd razer-headset-linux

# Install CLI + daemons + applet
sudo ./install.sh

# Or manually:
# 1. Copy headset/headset/ to /usr/local/lib/razer-headset/
# 2. Copy cli/barracuda to /usr/local/bin/
# 3. Copy daemon *.service to ~/.config/systemd/user/
# 4. Copy applet/razer-battery@Godera3/ to ~/.local/share/cinnamon/applets/
# 5. Copy 51-razer-barracuda-profile.lua to ~/.config/wireplumber/main.lua.d/
# 6. systemctl --user daemon-reload && systemctl --user enable --now razer-*
```

## WirePlumber Fix (Required for Audio)

The headset defaults to Digital Stereo (IEC958) which outputs at very low volume. The WirePlumber config forces Analog Stereo as the default profile:

```lua
# ~/.config/wireplumber/main.lua.d/51-razer-barracuda-profile.lua
device_defaults.profile_priorities = {
  {
    matches = { { "device.name", "matches", "alsa_card.usb-MediaTek_Inc_Razer_Barracuda_X_Chroma*" } },
    priorities = {
      "output:analog-stereo+input:mono-fallback",
      "output:analog-stereo",
      "output:iec958-stereo+input:mono-fallback",
      "output:iec958-stereo",
      "pro-audio",
      "off",
    },
  },
}
```

## Usage

### CLI
```bash
# Battery
barracuda battery
# Battery: 86% (Discharging)

# EQ presets
barracuda eq game
barracuda eq music
barracuda eq movie

# Sidetone
barracuda sidetone on
barracuda sidetone-volume 50

# Chroma lighting
barracuda lights-on
barracuda lights-off

# Static RGB color (stops breathing effect)
python3 -c "from headset import core; core.set_color(255, 0, 0)"

# Listen for physical button presses
barracuda listen
# -> Headset physically changed EQ to: music
```

### Daemons (systemd user services)
```bash
# Volume changes from headset wheel
systemctl --user enable --now razer-volume-daemon

# Sidetone changes from headset button
systemctl --user enable --now razer-sidetone-daemon

# Mute button
systemctl --user enable --now razer-mute-watcher
```

## Protocol Reference

| Property | Name | Direction | Values |
|----------|------|-----------|--------|
| 0x03 | Device Info | GET | Firmware version |
| 0x13 | EQ Mode | GET/SET | 0x07=Game, 0x08=Music, 0x09=Movie, 0xFF=Custom |
| 0x18 | Sidetone | GET/SET | 0x00=Off, 0x01=On |
| 0x19 | Sidetone Volume | GET/SET | 0-15 (maps to 0-100%) |
| 0x20 | Link State | GET | 1=2.4GHz, 0=Bluetooth |
| 0x21 | Battery Level | GET | 0-100% (255=unknown) |
| 0x2A | Charging | GET | 0x01=Charging, 0x00=Discharging |
| 0x40 | Chroma Lighting | GET/SET | 0x00=Off, 0x0C=On (breathing) |
| 0x0F | Static RGB Color | SET | [01,01,01,01,00,00,R,G,B] |

## Requirements

- Linux kernel with hidraw support
- `python3-hid` (for hidraw access) or direct sysfs
- `systemd` (user services for daemons)
- `WirePlumber` + config override (for audio profile fix)
- `Cinnamon` (for panel applet)

## License

MIT