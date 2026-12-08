#!/usr/bin/env python3
import sys
import os
import argparse
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from headset import core

def add_json_arg(parser):
    parser.add_argument("--json", action="store_true", help="Output JSON instead of human-readable text")

def main():
    parser = argparse.ArgumentParser(description="Razer Barracuda X Chroma Linux CLI", add_help=False)
    subparsers = parser.add_subparsers(dest="command", required=True)

    battery_parser = subparsers.add_parser("battery", help="Get current battery percentage", add_help=False)
    add_json_arg(battery_parser)

    listen_parser = subparsers.add_parser("listen", help="Listen for physical button presses", add_help=False)
    add_json_arg(listen_parser)

    lights_off_parser = subparsers.add_parser("lights-off", help="Turn off the Chroma lighting", add_help=False)
    add_json_arg(lights_off_parser)

    lights_on_parser = subparsers.add_parser("lights-on", help="Turn on the Chroma lighting", add_help=False)
    add_json_arg(lights_on_parser)

    eq_parser = subparsers.add_parser("eq", help="Set the EQ preset", add_help=False)
    add_json_arg(eq_parser)
    eq_parser.add_argument("mode", choices=["game", "music", "movie", "custom"], help="EQ Mode")

    sidetone_parser = subparsers.add_parser("sidetone", help="Set sidetone on/off", add_help=False)
    add_json_arg(sidetone_parser)
    sidetone_parser.add_argument("state", choices=["on", "off"], help="Sidetone state")

    sidetone_vol_parser = subparsers.add_parser("sidetone-volume", help="Set sidetone volume (0-100)", add_help=False)
    add_json_arg(sidetone_vol_parser)
    sidetone_vol_parser.add_argument("percent", type=int, help="Volume percentage")

    # Add global help
    parser.add_argument("-h", "--help", action="help", help="Show this help message and exit")

    args = parser.parse_args()

    try:
        if args.command == "battery":
            result = core.get_battery_detailed()
            if args.json:
                print(json.dumps(result))
            else:
                if result["connected"]:
                    status = "Charging" if result["charging"] else "Discharging"
                    print(f"Battery: {result['level']}% ({status})")
                else:
                    print("Battery: Disconnected")
        elif args.command == "listen":
            core.listen_events()
        elif args.command == "lights-off":
            core.set_lights_off()
            if not args.json:
                print("Lights turned off.")
        elif args.command == "lights-on":
            core.set_lights_on()
            if not args.json:
                print("Lights turned on.")
        elif args.command == "eq":
            core.set_eq(args.mode)
            if not args.json:
                print(f"EQ set to {args.mode}.")
        elif args.command == "sidetone":
            core.set_sidetone(args.state == "on")
            if not args.json:
                print(f"Sidetone turned {args.state}.")
        elif args.command == "sidetone-volume":
            core.set_sidetone_volume(args.percent)
            if not args.json:
                print(f"Sidetone volume set to {args.percent}%.")
    except Exception as e:
        if getattr(args, 'json', False):
            print(json.dumps({"error": str(e), "connected": False, "level": -1, "charging": False}))
        else:
            print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()