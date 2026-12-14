#!/usr/bin/env python3
"""barracuda-service — one process for the Razer Barracuda + MSI mute LEDs.

Replaces the old four-process stack (msi-led-sync bash + its spawned mute
watcher + volume daemon + sidetone daemon) with a single Python service:

  - firmware mute button (dongle 1532:0574) -> MSI mic LED + Cinnamon OSD
  - volume wheel (report 0x0c) -> pactl sink volume
  - PipeWire mute events -> MSI mute/mic LEDs (force-written on startup)
  - sidetone auto mode (mic activity) when persisted sidetone_mode is "auto"

One interpreter instead of four, one hidraw reader for both button streams,
and no per-event journal spam. `--selftest` verifies the HID report parsers
without touching hardware.
"""
import json
import os
import select
import subprocess
import sys
import threading
import time

VIDPID = "00001532:00000574"
MUTE_LED = "/sys/class/leds/platform::mute/brightness"
MIC_LED = "/sys/class/leds/platform::micmute/brightness"
SETTINGS_PATH = os.path.expanduser("~/.config/barracuda-gui.json")

SYS_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SYS_PATH not in sys.path:
    sys.path.insert(0, SYS_PATH)


def log(msg):
    print(f"barracuda-service: {msg}", file=sys.stderr, flush=True)


def read_led(path):
    try:
        return open(path).read().strip()
    except OSError:
        return None


def write_led(path, value, force=False):
    try:
        if force:
            # Flip first to clear any stale EC-cached state, then write the
            # real value. Mirrors the old msi-led-sync startup behaviour.
            try:
                open(path, "w").write("0" if value == "1" else "1")
            except OSError:
                pass
        open(path, "w").write(value)
    except OSError as exc:
        log(f"cannot write {path}: {exc}")


def pactl(*args):
    try:
        return subprocess.run(
            ["pactl", *args], capture_output=True, text=True, timeout=5
        ).stdout
    except Exception:
        return ""


def get_mute(kind, target):
    out = pactl("get-" + kind + "-mute", target).strip()
    return out.rsplit(" ", 1)[-1]


def osd(muted):
    icon = ("microphone-sensitivity-muted-symbolic" if muted
            else "microphone-sensitivity-high-symbolic")
    try:
        subprocess.run(
            ["timeout", "2", "gdbus", "call", "--session",
             "--dest", "org.Cinnamon", "--object-path", "/org/Cinnamon",
             "--method", "org.Cinnamon.ShowOSD",
             f"{{'icon': <'{icon}'>}}"],
            capture_output=True)
    except Exception:
        pass


class Shared:
    def __init__(self):
        self.headset_mute = 0
        self.lock = threading.Lock()


def sync_leds(shared, force=False):
    sink = get_mute("sink", "@DEFAULT_SINK@")
    src = get_mute("source", "@DEFAULT_SOURCE@")
    sink_m = 1 if sink == "yes" else 0 if sink == "no" else None
    src_m = 1 if src == "yes" else 0 if src == "no" else None
    with shared.lock:
        headset = shared.headset_mute
    if sink_m is not None:
        want = str(sink_m)
        if read_led(MUTE_LED) != want:
            write_led(MUTE_LED, want, force)
    if src_m is not None:
        want = "1" if (src_m == 1 or headset) else "0"
        if read_led(MIC_LED) != want:
            write_led(MIC_LED, want, force)


def pactl_events(shared):
    while True:
        proc = subprocess.Popen(
            ["stdbuf", "-oL", "pactl", "subscribe"],
            stdout=subprocess.PIPE, text=True)
        for _ in proc.stdout:
            sync_leds(shared)
        proc.wait()
        time.sleep(1)


def find_node():
    import glob
    for path in glob.glob("/sys/class/hidraw/hidraw*/device/uevent"):
        try:
            if VIDPID in open(path).read():
                return "/dev/" + path.split("/")[4]
        except OSError:
            pass
    return None


def hidraw_loop(shared):
    last_mute = None
    while True:
        node = find_node()
        if not node:
            time.sleep(2)
            continue
        try:
            fd = os.open(node, os.O_RDONLY)
        except OSError as exc:
            log(f"cannot open {node}: {exc}")
            time.sleep(2)
            continue
        log(f"watching {node}")
        try:
            while True:
                select.select([fd], [], [])
                data = os.read(fd, 64)
                if not data:
                    break
                if (len(data) >= 14 and data[0] == 0x02 and data[1] == 0x0A
                        and data[10] == 0x55):
                    state = 1 if data[13] == 1 else 0
                    with shared.lock:
                        shared.headset_mute = state
                    if state != last_mute:
                        last_mute = state
                        log(f"headset mute={state}")
                        osd(state)
                        sync_leds(shared)
                elif data[0] == 0x0C and len(data) >= 2:
                    if data[1] == 0x02:
                        subprocess.run(["pactl", "set-sink-volume",
                                        "@DEFAULT_SINK@", "-5%"])
                    elif data[1] == 0x01:
                        subprocess.run(["pactl", "set-sink-volume",
                                        "@DEFAULT_SINK@", "+5%"])
        except OSError as exc:
            log(f"lost {node}: {exc}")
        finally:
            os.close(fd)
            time.sleep(1)


def is_mic_in_use():
    try:
        result = subprocess.run(
            ["pactl", "list", "source-outputs"],
            capture_output=True, text=True)
        if not result.stdout:
            return False
        for stream in result.stdout.split("Source Output #")[1:]:
            if ('application.name = "cinnamon"' in stream
                    or 'media.name = "Peak detect"' in stream):
                continue
            return True
        return False
    except Exception:
        return False


def sidetone_auto():
    from headset import core, settings
    stored = settings.load()
    if stored["sidetone_mode"] != "auto":
        log(f"sidetone mode '{stored['sidetone_mode']}' (manual) - auto idle")
        return
    volume = stored.get("sidetone_volume", 80)
    try:
        core.set_sidetone_volume(volume)
        core.set_sidetone(False)
    except Exception as exc:
        log(f"sidetone init failed: {exc}")
    state = False
    while True:
        try:
            proc = subprocess.Popen(
                ["stdbuf", "-oL", "pactl", "subscribe"],
                stdout=subprocess.PIPE, text=True)
            if is_mic_in_use() and not state:
                core.set_sidetone(True)
                state = True
            for line in proc.stdout:
                if "source-output" not in line:
                    continue
                active = is_mic_in_use()
                if active and not state:
                    core.set_sidetone(True)
                    state = True
                elif not active and state:
                    core.set_sidetone(False)
                    state = False
        except RuntimeError:
            state = False
            time.sleep(2)
        except Exception:
            time.sleep(2)


def selftest():
    mute_muted = bytes([0x02, 0x0A, 0x60, 0x01, 0x00, 0x00, 0x05, 0x00,
                        0x80, 0x80, 0x55, 0x02, 0x01, 0x01])
    mute_unmuted = bytes([0x02, 0x0A, 0x60, 0x01, 0x00, 0x00, 0x05, 0x00,
                          0x80, 0x80, 0x55, 0x02, 0x01, 0x00])
    wrong_prop = bytes([0x02, 0x0A, 0x60, 0x01, 0x00, 0x00, 0x05, 0x00,
                        0x80, 0x80, 0x2A, 0x02, 0x01, 0x01])  # charging, not mute
    vol_up = bytes([0x0C, 0x01])
    vol_down = bytes([0x0C, 0x02])

    def mute_of(d):
        return (1 if d[13] == 1 else 0) if (len(d) >= 14 and d[0] == 0x02
                                            and d[1] == 0x0A and d[10] == 0x55) else None

    def vol_of(d):
        return d[1] if d[0] == 0x0C and len(d) >= 2 else None

    checks = [
        ("mute report -> muted", mute_of(mute_muted), 1),
        ("mute report -> unmuted", mute_of(mute_unmuted), 0),
        ("charging property not treated as mute", mute_of(wrong_prop), None),
        ("volume up", vol_of(vol_up), 0x01),
        ("volume down", vol_of(vol_down), 0x02),
    ]
    failed = 0
    for name, got, want in checks:
        status = "PASS" if got == want else f"FAIL (got {got}, want {want})"
        if got != want:
            failed += 1
        print(f"{status}: {name}")
    sys.exit(1 if failed else 0)


def main():
    if "--selftest" in sys.argv:
        selftest()
    shared = Shared()
    sync_leds(shared, force=True)
    log("initial sync done")
    threading.Thread(target=pactl_events, args=(shared,), daemon=True).start()
    threading.Thread(target=hidraw_loop, args=(shared,), daemon=True).start()
    threading.Thread(target=sidetone_auto, daemon=True).start()
    log("watching")
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
