"""Command line interface.

Every setting in the control panel is also reachable from here, so it can
be scripted or bound to a key. Run an action without a value to read it.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__, server, sound
from .devices import blackshark as bs
from .devices import nommo as nm
from .hidraw import DeviceNotFound, HidError


def _hex(data: bytes) -> str:
    return " ".join(f"{b:02x}" for b in data)


def _onoff(value: bool) -> str:
    return "on" if value else "off"


def _show(label: str, value) -> None:
    print(f"  {label:<20} {'?' if value is None else value}")


def _parse_switch(text: str) -> bool:
    text = text.lower()
    if text in ("on", "1", "yes", "true"):
        return True
    if text in ("off", "0", "no", "false"):
        return False
    raise ValueError(f"expected 'on' or 'off', got {text!r}")


def _switch(values, read, write) -> None:
    """The common on/off action: write if a value was given, then report."""
    if values:
        write(_parse_switch(values[0]))
    print(_onoff(read()))


def _bands_text(freqs, bands) -> str:
    def label(freq):
        return f"{freq / 1000:g}k" if freq >= 1000 else str(freq)
    return "  ".join(f"{label(f)}:{b:+d}" for f, b in zip(freqs, bands))


def _lighting_text(lighting: nm.Lighting | None) -> str | None:
    if lighting is None:
        return None
    parts = [lighting.effect] + [nm.format_color(c) for c in lighting.colors]
    if lighting.effect == "wave":
        parts.append(lighting.direction)
    return " ".join(parts)


# -- status ------------------------------------------------------------------
def print_headset_status() -> None:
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
    battery = f"{state['battery']}%"
    if state.get("charging"):
        battery += " (charging)"
    _show("Battery", battery)
    _show("Firmware", state.get("firmware"))
    _show("EQ preset", state.get("eq_preset"))
    if state.get("eq_bands") is not None:
        _show("EQ bands (dB)", _bands_text(bs.EQ_BAND_HZ, state["eq_bands"]))
    sidetone = state.get("sidetone")
    if sidetone is not None:
        sidetone = f"{sidetone}/{bs.SIDETONE_MAX}" if sidetone else "off"
    _show("Mic monitoring", sidetone)
    if state.get("mic_muted") is not None:
        _show("Microphone", "muted" if state["mic_muted"] else "live")
    for label, key in (("Noise cancellation", "mic_noise_cancellation"),
                       ("Mute voice prompt", "mic_mute_prompt"),
                       ("Do not disturb", "dnd")):
        if state.get(key) is not None:
            _show(label, _onoff(state[key]))
    auto_off = None
    if state.get("auto_off_enabled") is not None:
        auto_off = "off"
        if state["auto_off_enabled"] and state.get("auto_off_seconds"):
            auto_off = f"after {round(state['auto_off_seconds'] / 60)} min"
    _show("Power saving", auto_off)


def print_speakers_status() -> None:
    try:
        with nm.Nommo.open() as speakers:
            state = speakers.snapshot()
    except DeviceNotFound:
        print("Nommo Chroma: not connected")
        return
    print("Nommo Chroma")
    _show("Firmware", state["firmware"])
    _show("EQ preset", state["eq_preset"])
    _show("Lighting", _lighting_text(state["lighting"]))
    if state["brightness"] is not None:
        _show("Brightness", f"{state['brightness']}%")


def cmd_status(args) -> None:
    print_headset_status()
    print()
    print_speakers_status()


# -- headset -----------------------------------------------------------------
def cmd_headset(args):
    action, values = args.action, args.values
    if action == "status":
        print_headset_status()
        return None
    with bs.BlackShark.open() as headset:
        if action == "battery":
            level = headset.battery()
            if level is None:
                print("headset is off or not linked")
                return 1
            print(f"{level}%{' (charging)' if headset.charging() else ''}")
        elif action == "eq":
            if values:
                name = values[0].lower()
                if name not in bs.EQ_PRESETS:
                    raise ValueError(
                        f"preset must be one of: {', '.join(bs.EQ_PRESETS)}")
                headset.set_eq_preset(name)
            print(headset.eq_preset())
            print(_bands_text(bs.EQ_BAND_HZ, headset.eq_bands()))
        elif action == "eq-bands":
            if values and values[0].lower() == "reset":
                preset = headset.eq_preset()
                if preset not in bs.EQ_FACTORY_CURVES:
                    raise ValueError(f"no factory curve known for {preset}")
                headset.set_eq_bands(bs.EQ_FACTORY_CURVES[preset])
            elif values:
                headset.set_eq_bands([int(v) for v in values])
            print(_bands_text(bs.EQ_BAND_HZ, headset.eq_bands()))
        elif action == "sidetone":
            if values:
                value = values[0].lower()
                headset.set_sidetone(0 if value == "off" else int(value))
            level = headset.sidetone()
            print(f"{level}/{bs.SIDETONE_MAX}" if level else "off")
        elif action == "noise-cancellation":
            _switch(values, headset.mic_noise_cancellation,
                    headset.set_mic_noise_cancellation)
        elif action == "mute-prompt":
            _switch(values, headset.mic_mute_prompt,
                    headset.set_mic_mute_prompt)
        elif action == "dnd":
            _switch(values, headset.dnd, headset.set_dnd)
        elif action == "auto-off":
            if values:
                value = values[0].lower()
                if value.isdigit() and int(value) > 0:
                    headset.set_auto_off_seconds(int(value) * 60)
                    headset.set_auto_off_enabled(True)
                else:
                    headset.set_auto_off_enabled(_parse_switch(value))
            if headset.auto_off_enabled():
                print(f"after {round(headset.auto_off_seconds() / 60)} min")
            else:
                print("off")
    return None


# -- speakers ----------------------------------------------------------------
def cmd_speakers(args) -> None:
    action, values = args.action, args.values
    if action == "status":
        print_speakers_status()
        return
    with nm.Nommo.open() as speakers:
        if action == "eq":
            if values:
                name = values[0].lower()
                if name not in nm.EQ_PRESETS:
                    raise ValueError(
                        f"preset must be one of: {', '.join(nm.EQ_PRESETS)}")
                speakers.set_eq_preset(name)
            print(speakers.eq_preset())
        elif action == "brightness":
            if values:
                speakers.set_brightness(int(values[0]))
            print(f"{speakers.brightness()}%")
        elif action == "light":
            if values:
                effect, rest = values[0].lower(), values[1:]
                if effect == "wave":
                    lighting = nm.Lighting(
                        effect, direction=rest[0].lower() if rest else "left")
                else:
                    lighting = nm.Lighting(
                        effect, tuple(nm.parse_color(c) for c in rest))
                speakers.set_lighting(lighting)
            print(_lighting_text(speakers.lighting()))


# -- PC-side sound -----------------------------------------------------------
def _resolve_sink(keyword: str | None, fallback_keyword: str) -> str:
    wanted = keyword or fallback_keyword
    name = sound.find_sink(wanted)
    if name is None:
        raise sound.SoundError(
            f"no output matching {wanted!r}; see 'dendrite sound sinks'")
    return name


def cmd_sound(args) -> None:
    action, values = args.action, args.values
    if action == "sinks":
        for name, description in sound.list_sinks():
            print(f"{name:<70} {description}")
    elif action == "eq":
        if values and values[0].lower() == "off":
            sound.disable_eq()
            print("software EQ off")
            return
        if len(values) != len(sound.EQ_BAND_HZ):
            raise ValueError(
                f"give {len(sound.EQ_BAND_HZ)} band gains in dB (or 'off')")
        sink = _resolve_sink(args.sink, "nommo")
        sound.enable_eq(sink, [float(v) for v in values], args.bass)
        if args.default:
            sound.set_default_sink(sound.EQ_SINK)
        print(f"software EQ on -> {sink} (output device '{sound.EQ_LABEL}')")
    elif action == "surround":
        if not values or values[0].lower() == "off":
            sound.disable_surround()
            print("virtual surround off")
            return
        sink = _resolve_sink(args.sink, "blackshark")
        sound.enable_surround(sink, values[0])
        if args.default:
            sound.set_default_sink(sound.SURROUND_SINK)
        print(f"virtual surround on -> {sink} "
              f"(output device '{sound.SURROUND_LABEL}')")


# -- diagnostics -------------------------------------------------------------
def cmd_raw(args) -> None:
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
                "usage: dendrite raw speakers CLASS CMD SIZE [ARGS...]")
        with nm.Nommo.open() as speakers:
            print(_hex(speakers.exchange(values[0], values[1], values[2],
                                         bytes(values[3:]))))


# -- control panel -----------------------------------------------------------
def cmd_panel(args) -> int:
    from . import launcher
    if args.demo:
        from .demo import build_demo_hub as build
    else:
        from .panel import build_hub as build
    return launcher.run_panel(
        build(), port=args.port, open_browser=args.command == "gui",
        app_window=not getattr(args, "tab", False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dendrite",
        description="Control the Razer BlackShark V3 X HyperSpeed and "
                    "Nommo Chroma on Linux.")
    parser.add_argument("--version", action="version",
                        version=f"dendrite {__version__}")
    sub = parser.add_subparsers(dest="command")

    for name, summary in (
            ("gui", "open the control panel"),
            ("serve", "run the control panel without opening a browser")):
        panel = sub.add_parser(name, help=summary)
        panel.add_argument("--port", type=int, default=server.DEFAULT_PORT,
                           help="port to listen on (default %(default)s)")
        panel.add_argument("--demo", action="store_true",
                           help="use simulated devices instead of real ones")
        if name == "gui":
            panel.add_argument(
                "--tab", action="store_true",
                help="open a tab in your default browser instead of an "
                     "app window")
        panel.set_defaults(func=cmd_panel)

    sub.add_parser("status", help="show both devices").set_defaults(
        func=cmd_status)

    headset = sub.add_parser(
        "headset", help="BlackShark V3 X HyperSpeed",
        description="Run an action without a value to read the setting.",
        epilog="examples: dendrite headset eq game | "
               "dendrite headset eq-bands 2 1 0 0 -1 0 1 2 3 2 | "
               "dendrite headset eq-bands reset | "
               "dendrite headset sidetone 8 | dendrite headset auto-off 30")
    headset.add_argument(
        "action", nargs="?", default="status",
        choices=["status", "battery", "eq", "eq-bands", "sidetone",
                 "noise-cancellation", "mute-prompt", "dnd", "auto-off"])
    headset.add_argument("values", nargs="*")
    headset.set_defaults(func=cmd_headset)

    speakers = sub.add_parser(
        "speakers", help="Nommo Chroma",
        description="Run an action without a value to read the setting.",
        epilog="examples: dendrite speakers eq game | "
               "dendrite speakers brightness 60 | "
               "dendrite speakers light static 00ff88 | "
               "dendrite speakers light breathing ff0000 0000ff | "
               "dendrite speakers light wave right")
    speakers.add_argument(
        "action", nargs="?", default="status",
        choices=["status", "eq", "brightness", "light"])
    speakers.add_argument("values", nargs="*")
    speakers.set_defaults(func=cmd_speakers)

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
    raw.add_argument("device", choices=["headset", "speakers"])
    raw.add_argument("bytes", nargs="+")
    raw.set_defaults(func=cmd_raw)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args) or 0
    except (HidError, sound.SoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
