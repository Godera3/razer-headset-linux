"""
core.py
=======
High-level API for the Barracuda X Chroma.
"""
import os, time
from . import device, protocol

EQ_MODES = {
    "game": 0x07,
    "music": 0x08,
    "movie": 0x09,
    "custom": 0xFF
}

REVERSE_EQ_MODES = {v: k for k, v in EQ_MODES.items()}

def _read_property(prop_id: int, retries: int = 3, delay: float = 0.1) -> bytes | None:
    """Send GET request and read response for a property."""
    dev = device.find_hidraw()
    for attempt in range(retries):
        try:
            device.send_output(dev, protocol.build_get(prop_id))
            time.sleep(delay)
            buf = device.get_feature(dev, 0x02, size=64)
            if len(buf) >= 14 and buf[10] == prop_id:
                return buf
        except Exception:
            pass
        time.sleep(delay * (attempt + 1))
    return None

def get_battery() -> int:
    """Get battery percentage. Returns -1 if headset off/disconnected."""
    result = get_battery_detailed()
    if result["connected"]:
        return result["level"]
    return -1

def get_battery_detailed() -> dict:
    """
    Get detailed battery info.
    Returns dict: {"level": int, "charging": bool, "connected": bool, "link_state": int}
    link_state: 1 = 2.4GHz dongle, 0 = Bluetooth

    Charging is its own property (0x2A "actively charging"). It must not be
    read from the battery property: every property reply carries 0x01 in
    byte 11, so the old buf[11] & 0x01 test was permanently true.
    """
    # Property 0x21: Battery level (byte 13)
    buf = _read_property(0x21)
    if buf is None:
        return {"level": -1, "charging": False, "connected": False, "link_state": 1}

    level = buf[13]

    # Level 255 or negative means unknown/disconnected
    if level < 0 or level > 100:
        return {"level": -1, "charging": False, "connected": False, "link_state": 1}

    # Read link state to determine connection type
    link_state = get_link_state()

    charging_buf = _read_property(0x2A)
    charging = bool(charging_buf[13]) if charging_buf is not None and len(charging_buf) > 13 else False

    return {"level": level, "charging": charging, "connected": True, "link_state": link_state}

def set_eq(mode_str: str):
    mode = EQ_MODES.get(mode_str.lower())
    if mode is None:
        raise ValueError(f"Unknown EQ mode: {mode_str}. Options: {list(EQ_MODES.keys())}")
    dev = device.find_hidraw()
    device.send_output(dev, protocol.build_set(0x13, bytes([mode])))

def get_eq() -> str:
    """Get current EQ mode as string."""
    buf = _read_property(0x13)
    if buf and len(buf) >= 14:
        val = buf[13]
        return REVERSE_EQ_MODES.get(val, f"0x{val:02X}")
    return "unknown"

def set_lights_off():
    dev = device.find_hidraw()
    device.send_output(dev, protocol.build_set(0x40, bytes([0x00])))

def set_lights_on():
    dev = device.find_hidraw()
    device.send_output(dev, protocol.build_set(0x40, bytes([0x0C])))

def get_lights_state() -> bool:
    """Reads Property 0x40 to see if lights are on."""
    buf = _read_property(0x40)
    if buf and len(buf) >= 14 and buf[10] == 0x40:
        return buf[13] != 0x00
    return False

def set_sidetone(on: bool):
    dev = device.find_hidraw()
    payload = protocol.build_set(0x18, bytes([0x01 if on else 0x00]))
    device.send_output(dev, payload)

def set_sidetone_volume(percent: int):
    """Set sidetone volume. Percent 0-100 maps to hardware 0-15."""
    percent = max(0, min(100, percent))
    hw_val = round((percent / 100.0) * 15)

    dev = device.find_hidraw()
    payload = protocol.build_set(0x19, bytes([hw_val]))
    device.send_output(dev, payload)

def get_sidetone_volume() -> int:
    """Get sidetone volume as percentage 0-100."""
    buf = _read_property(0x19)
    if buf and len(buf) >= 14 and buf[10] == 0x19:
        hw_val = buf[13]
        return round((hw_val / 15.0) * 100)
    return -1

def listen_events():
    dev = device.find_hidraw()
    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    try:
        while True:
            try:
                data = os.read(fd, 64)
            except BlockingIOError:
                time.sleep(0.01)
                continue
            if not data or data[0] != 0x02:
                continue
            if len(data) >= 14 and data[10] == 0x13:
                val = data[13]
                mode_name = REVERSE_EQ_MODES.get(val, f"0x{val:02X}")
                print(f"-> Headset physically changed EQ to: {mode_name}")
    except KeyboardInterrupt:
        pass
    finally:
        os.close(fd)

def set_color(r: int, g: int, b: int):
    """Sets a static color (Stops the current loop)."""
    dev = device.find_hidraw()
    payload = protocol.build_set(0x0F, bytes([0x01, 0x01, 0x01, 0x01, 0x00, 0x00, r, g, b]))
    device.send_output(dev, payload)

def get_link_state() -> int:
    """Reads Property 0x20. Returns 1 for 2.4GHz, 0 for Bluetooth."""
    buf = _read_property(0x20)
    if buf and len(buf) >= 14 and buf[10] == 0x20:
        return buf[13]
    return 1

def get_firmware_version() -> str:
    """Reads Property 0x03 (DEVICE_INFO) for firmware version."""
    buf = _read_property(0x03)
    if buf and len(buf) >= 20:
        # Firmware version typically in bytes 13-16 or similar
        # Format varies; return raw hex if parsing fails
        try:
            major = buf[13]
            minor = buf[14]
            patch = buf[15]
            build = buf[16]
            return f"{major}.{minor}.{patch}.{build}"
        except Exception:
            return f"0x{buf[13:17].hex()}"
    return "Unknown"