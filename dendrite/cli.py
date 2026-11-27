"""Command line interface."""

import argparse
import sys

from . import __version__, sound
from .devices import blackshark as bs
from .devices import nommo as nm
from .hidraw import DeviceNotFound, HidError


def _hex(data):
    return " ".join("%02x" % b for b in data)


def _onoff(value):
    return "on" if value else "off"


def _show(label, value):
    print("  %-20s %s" % (label, "?" if value is None else value))


def _parse_switch(text):
    text = text.lower()
    if text in ("on", "1", "yes", "true"):
        return True
    if text in ("off", "0", "no", "false"):
        return False
    raise ValueError("expected 'on' or 'off', got %r" % text)


def _bands_text(freqs, bands):
    def label(freq):
        return "%gk" % (freq / 1000) if freq >= 1000 else "%d" % freq
    return "  ".join("%s:%+d" % (label(f), b) for f, b in zip(freqs, bands))


# -- status ------------------------------------------------------------------
def print_headset_status():
    try:
        with bs.BlackShark.open() as headset:
            state = headset.snapshot()
    except DeviceNotFound:
        print("BlackShark V3 X HyperSpeed: not connected")
        return
    print("BlackShark V3 X HyperSpeed")
    if not state["online"]:
        print("  Dongle found, but the headset is off or not linked.")
        return
    battery = "%d%%" % state["battery"]
    if state.get("charging"):
        battery += " (charging)"
    _show("Battery", battery)
    _show("Firmware", state.get("firmware"))
    _show("EQ preset", state.get("eq_preset"))
    if state.get("eq_bands") is not None:
        _show("EQ bands (dB)", _bands_text(bs.EQ_BAND_HZ, state["eq_bands"]))
    sidetone = None
    if state.get("sidetone_enabled") is not None:
        sidetone = _onoff(state["sidetone_enabled"])
        if state.get("sidetone") is not None:
            sidetone += ", level %d/%d" % (state["sidetone"], bs.SIDETONE_MAX)
    _show("Sidetone", sidetone)
    if state.get("mic_muted") is not None:
        _show("Microphone", "muted" if state["mic_muted"] else "live")
    if state.get("mic_noise_reduction") is not None:
        _show("Mic noise reduction", _onoff(state["mic_noise_reduction"]))
    if state.get("dnd") is not None:
        _show("Do not disturb", _onoff(state["dnd"]))
    auto_off = None
    if state.get("auto_off_enabled") is not None:
        auto_off = "off"
        if state["auto_off_enabled"] and state.get("auto_off_seconds"):
            auto_off = "after %d min" % round(state["auto_off_seconds"] / 60)
    _show("Auto power-off", auto_off)


def print_nommo_status():
    try:
        with nm.Nommo.open() as speakers:
            state = speakers.snapshot()
    except DeviceNotFound:
        print("Nommo Chroma: not connected")
        return
    print("Nommo Chroma")
    _show("Firmware", state["firmware"])
    _show("EQ preset", state["eq_preset"])
    _show("Lighting", state["effect"])
    if state["brightness"] is not None:
        _show("Brightness", "%d%%" % state["brightness"])


def cmd_status(args):
    print_headset_status()
    print()
    print_nommo_status()


# -- headset -----------------------------------------------------------------
def cmd_headset(args):
    action = args.action
    if action == "status":
        print_headset_status()
        return
    with bs.BlackShark.open() as headset:
        if action == "battery":
            level = headset.battery()
            if level is None:
                print("headset is off or not linked")
                return 1
            print("%d%%%s" % (level, " (charging)" if headset.charging() else ""))
        elif action == "eq":
            if args.values:
                name = args.values[0].lower()
                if name not in bs.EQ_PRESETS:
                    raise ValueError("preset must be one of: %s"
                                     % ", ".join(bs.EQ_PRESETS))
                headset.set_eq_preset(name)
            print(headset.eq_preset())
            print(_bands_text(bs.EQ_BAND_HZ, headset.eq_bands()))
        elif action == "eq-bands":
            if args.values:
                headset.set_eq_bands([int(v) for v in args.values])
            print(_bands_text(bs.EQ_BAND_HZ, headset.eq_bands()))
        elif action == "sidetone":
            if args.values:
                value = args.values[0].lower()
                if value.isdigit():
                    level = int(value)
                    if level:
                        headset.set_sidetone(level)
                    headset.set_sidetone_enabled(level > 0)
                else:
                    headset.set_sidetone_enabled(_parse_switch(value))
            print("%s, level %d/%d" % (_onoff(headset.sidetone_enabled()),
                                       headset.sidetone(), bs.SIDETONE_MAX))
        elif action == "mic-nr":
            if args.values:
                headset.set_mic_noise_reduction(_parse_switch(args.values[0]))
            print(_onoff(headset.mic_noise_reduction()))
        elif action == "dnd":
            if args.values:
                headset.set_dnd(_parse_switch(args.values[0]))
            print(_onoff(headset.dnd()))
        elif action == "auto-off":
            if args.values:
                value = args.values[0].lower()
                if value.isdigit() and int(value) > 0:
                    headset.set_auto_off_enabled(True)
                    headset.set_auto_off_seconds(int(value) * 60)
                else:
                    headset.set_auto_off_enabled(_parse_switch(value))
            if headset.auto_off_enabled():
                print("after %d min" % round(headset.auto_off_seconds() / 60))
            else:
                print("off")


# -- speakers ----------------------------------------------------------------
def cmd_nommo(args):
    action = args.action
    if action == "status":
        print_nommo_status()
        return
    with nm.Nommo.open() as speakers:
        if action == "eq":
            if args.values:
                name = args.values[0].lower()
                if name not in nm.EQ_PRESETS:
                    raise ValueError("preset must be one of: %s"
                                     % ", ".join(nm.EQ_PRESETS))
                speakers.set_eq_preset(name)
            print(speakers.eq_preset())
        elif action == "brightness":
            if args.values:
                speakers.set_brightness(int(args.values[0]))
            print("%d%%" % speakers.brightness())
        elif action == "light":
            if not args.values:
                raise ValueError(
                    "usage: dendrite nommo light off|static RRGGBB|"
                    "breathing [RRGGBB [RRGGBB]]|spectrum|wave [left|right]")
            effect = args.values[0].lower()
            rest = args.values[1:]
            if effect == "wave":
                speakers.apply_effect(
                    effect, direction=rest[0].lower() if rest else "left")
            else:
                speakers.apply_effect(
                    effect, [nm.parse_color(c) for c in rest])
            print("ok")


# -- PC-side sound -----------------------------------------------------------
def _resolve_sink(keyword, fallback_keyword):
    name = sound.find_sink(keyword or fallback_keyword)
    if name is None:
        raise sound.SoundError(
            "no output matching %r; see 'dendrite sound sinks'"
            % (keyword or fallback_keyword))
    return name


def cmd_sound(args):
    action = args.action
    if action == "sinks":
        for name, description in sound.list_sinks():
            print("%-70s %s" % (name, description))
    elif action == "eq":
        if args.values and args.values[0].lower() == "off":
            sound.disable_eq()
            print("software EQ off")
            return
        if len(args.values) != len(sound.EQ_BAND_HZ):
            raise ValueError("give %d band gains in dB (or 'off')"
                             % len(sound.EQ_BAND_HZ))
        sink = _resolve_sink(args.sink, "nommo")
        sound.enable_eq(sink, [float(v) for v in args.values], args.bass)
        if args.default:
            sound.set_default_sink(sound.EQ_SINK)
        print("software EQ on -> %s (output device 'Dendrite EQ')" % sink)
    elif action == "surround":
        if not args.values or args.values[0].lower() == "off":
            sound.disable_surround()
            print("virtual surround off")
            return
        sink = _resolve_sink(args.sink, "blackshark")
        sound.enable_surround(sink, args.values[0])
        if args.default:
            sound.set_default_sink(sound.SURROUND_SINK)
        print("virtual surround on -> %s (output device "
              "'Dendrite Virtual Surround')" % sink)


# -- diagnostics -------------------------------------------------------------
def cmd_raw(args):
    values = [int(v, 16) for v in args.bytes]
    if args.device == "headset":
        if len(values) < 2:
            raise ValueError("usage: dendrite raw headset CLASS CMD [ARGS...]")
        with bs.BlackShark.open() as headset:
            print(_hex(headset.exchange(values[0], values[1],
                                        bytes(values[2:]))))
    else:
        if len(values) < 3:
            raise ValueError(
                "usage: dendrite raw nommo CLASS CMD SIZE [ARGS...]")
        with nm.Nommo.open() as speakers:
            print(_hex(speakers.exchange(values[0], values[1], values[2],
                                         bytes(values[3:]))))


def cmd_selftest(args):
    """Check packet building against bytes captured from Razer Synapse."""
    failures = []

    def check(name, condition):
        print("%-52s %s" % (name, "ok" if condition else "FAIL"))
        if not condition:
            failures.append(name)

    report = bs.build_report(0x0E, 0x18, 0x80, b"\x00\x01")
    check("headset: get EQ preset",
          report[:11] == bytes.fromhex("07000e0000000218800001")
          and report[62] == 0x9B and len(report) == 64)
    report = bs.build_report(0x0F, 0x18, 0x00, bytes([0, 1, 0, 1]))
    check("headset: set EQ preset",
          report[:13] == bytes.fromhex("07000f00000004180000010001")
          and report[62] == 0x1C)
    report = bs.build_report(0x00, 0x07, 0x03, bytes([0x03, 0x84]))
    check("headset: set auto power-off 900 s",
          report[:11] == bytes.fromhex("0700000000000207030384")
          and report[62] == 0x81)
    raw = bytes.fromhex("000181010202020000020201")
    check("headset: decode EQ bands",
          [bs._decode_db(b) for b in raw[2:]] == [-1, 1, 2, 2, 2, 0, 0, 2, 2, 1])
    check("headset: encode EQ bands",
          bytes(bs._encode_db(b) for b in (-6, -1, 0, 6))
          == bytes([0x86, 0x81, 0x00, 0x06]))
    report = nm.build_report(0x04, 0x08, 0x02, 0x02, bytes([1, 0]))
    check("nommo: set EQ preset",
          report[:10] == bytes.fromhex("00040000000208020100")
          and report[88] == 0x09 and len(report) == 90)
    report = nm.build_report(0x3F, 0x0F, 0x02, 0x09,
                             bytes([1, 5, 1, 0, 0, 1, 0xFF, 0, 0]))
    check("nommo: static effect",
          report[:17] == bytes.fromhex("003f000000090f02010501000001ff0000"))
    conf = sound.eq_config("some_sink", [3, 0, 0, 0, 0, 0, 0, 0, 0, -2], 2)
    check("sound: EQ config",
          conf.count("bq_peaking") == 10 and '"Gain" = -5.0' in conf
          and 'target.object = "some_sink"' in conf)
    return 1 if failures else 0


def cmd_gui(args):
    try:
        from .gui import run
    except ImportError as exc:
        print("The GUI needs Qt for Python: sudo pacman -S pyside6\n(%s)"
              % exc, file=sys.stderr)
        return 1
    return run(tray=args.tray)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="dendrite",
        description="Control the Razer Nommo Chroma and BlackShark V3 X "
                    "HyperSpeed on Linux.")
    parser.add_argument("--version", action="version",
                        version="dendrite " + __version__)
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="show both devices").set_defaults(
        func=cmd_status)

    headset = sub.add_parser(
        "headset", help="BlackShark V3 X HyperSpeed",
        description="Run an action without a value to read the setting.",
        epilog="examples: dendrite headset eq game | "
               "dendrite headset eq-bands 2 1 0 0 -1 0 1 2 3 2 | "
               "dendrite headset sidetone 8 | dendrite headset auto-off 30")
    headset.add_argument(
        "action", nargs="?", default="status",
        choices=["status", "battery", "eq", "eq-bands", "sidetone", "mic-nr",
                 "dnd", "auto-off"])
    headset.add_argument("values", nargs="*")
    headset.set_defaults(func=cmd_headset)

    speakers = sub.add_parser(
        "nommo", help="Nommo Chroma",
        description="Run an action without a value to read the setting.",
        epilog="examples: dendrite nommo eq game | "
               "dendrite nommo brightness 60 | "
               "dendrite nommo light static 00ff88 | "
               "dendrite nommo light breathing ff0000 0000ff | "
               "dendrite nommo light wave right")
    speakers.add_argument(
        "action", nargs="?", default="status",
        choices=["status", "eq", "brightness", "light"])
    speakers.add_argument("values", nargs="*")
    speakers.set_defaults(func=cmd_nommo)

    snd = sub.add_parser(
        "sound", help="software EQ and virtual surround (PipeWire)",
        epilog="examples: dendrite sound eq 4 3 1 0 0 0 0 1 2 3 | "
               "dendrite sound eq off | "
               "dendrite sound surround ~/hrir.wav --default | "
               "dendrite sound surround off")
    snd.add_argument("action", choices=["sinks", "eq", "surround"])
    snd.add_argument("values", nargs="*")
    snd.add_argument("--sink", help="part of the output's name")
    snd.add_argument("--bass", type=float, default=0.0,
                     help="bass boost in dB, 0..12")
    snd.add_argument("--default", action="store_true",
                     help="make the processed output the default device")
    snd.set_defaults(func=cmd_sound)

    raw = sub.add_parser("raw", help="send a raw command (hex bytes)")
    raw.add_argument("device", choices=["headset", "nommo"])
    raw.add_argument("bytes", nargs="+")
    raw.set_defaults(func=cmd_raw)

    sub.add_parser("selftest", help="check packet encoding").set_defaults(
        func=cmd_selftest)

    gui = sub.add_parser("gui", help="open the control panel")
    gui.add_argument("--tray", action="store_true",
                     help="start hidden in the system tray")
    gui.set_defaults(func=cmd_gui)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except (HidError, sound.SoundError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
