<p align="center">
  <img src="dendrite/web/assets/icon.svg" width="84" alt="">
</p>

<h1 align="center">Dendrite</h1>

<p align="center">
  A control panel for Razer audio gear on Linux.<br>
  What Synapse does on Windows, in one small window, with nothing required but Python.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Linux-ff8a4c?style=flat-square" alt="Platform: Linux">
  <img src="https://img.shields.io/badge/python-3.9%2B-ff8a4c?style=flat-square" alt="Python 3.9 or newer">
  <img src="https://img.shields.io/badge/required%20dependencies-none-ff8a4c?style=flat-square" alt="No required dependencies">
  <img src="https://img.shields.io/badge/audio-PipeWire-ff8a4c?style=flat-square" alt="Audio: PipeWire">
  <img src="https://img.shields.io/badge/license-GPL--2.0--or--later-ff8a4c?style=flat-square" alt="License: GPL-2.0-or-later">
</p>

<p align="center">
  <img src="docs/demo.gif" width="880" alt="Dragging the headset equalizer, switching presets, changing the speaker lighting and turning on virtual surround">
</p>

## What it does

- **Headset equalizer you can draw.** Four presets, each with its own
  10-band curve stored on the headset. Drag the curve, or sweep across it.
- **Speaker lighting with a live preview.** Pick an effect and colors and
  watch the rings on screen do what the ones on your desk do.
- **Bass from the keyboard.** The level the speakers' bass knob turns, as a
  slider. Synapse has no control for it.
- **Virtual 7.1 surround as a switch.** No download, no activation code.
- **A software equalizer for any output**, with changes you hear while you
  drag.
- **Battery in your tray.** An icon with the headset's charge, and a
  warning when it runs low.
- **Sound that follows the headset.** Switch it on and sound moves to it;
  switch it off and the speakers take over.
- **Everything scriptable.** Each setting is also a command.
- **No kernel module and nothing required beyond Python.** Settings live on
  the devices, so they keep working with Dendrite closed. Qt is optional,
  for the tray icon and a window of its own.

## Supported devices

| Device | USB ID | Settings |
|---|---|---|
| **Razer BlackShark V3 X HyperSpeed** | `1532:057d` dongle, `1532:057c` cable | Equalizer presets and curves, mic monitoring, mic noise cancellation, mute announcement, wireless power saving, do not disturb. Shows battery, charging, link and mute state. |
| **Razer Nommo Chroma** | `1532:0517` | Lighting effect, colors, brightness, equalizer preset, bass level. |
| **Any PipeWire output** | | 10-band equalizer with bass boost, virtual 7.1 surround for headphones. |

## Quick start

You need Python 3.9 or newer and a web browser. Optional extras:

| For | Install |
|---|---|
| PC sound (equalizer, surround) | PipeWire with `pactl`, `pw-cli`, `pw-dump` and its `filter-chain` user service, which current desktops ship |
| The tray icon and battery alerts | Qt for Python (`python-pyqt6` on Arch, or PySide6) |
| A window of its own, without a browser | Qt WebEngine as well (`python-pyqt6-webengine`) |

```sh
git clone https://github.com/viper9503/Dendrite.git
cd Dendrite
bash install.sh
```

The installer asks for `sudo` once, to add a udev rule that lets your user
talk to the devices. Everything else goes under `~/.local`. Replug the
devices, then open **Dendrite** from your application menu or run:

```sh
dendrite gui
```

No hardware at hand? Try it on simulated devices, straight from the
checkout:

```sh
python3 -m dendrite gui --demo
```

To update later, pull and run the installer again; it only asks for `sudo`
if the udev rule has changed. `bash uninstall.sh` removes everything.

On Arch-based systems there is also a package recipe:

```sh
cd packaging/aur && makepkg -si
```

## A look around

### Headset

Battery, link and mute state update by themselves. The headset keeps one
curve per preset, so editing a curve changes that preset until you press
Reset.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/headset-light.png">
  <img src="docs/headset.png" alt="The headset page: battery, equalizer, microphone and power settings">
</picture>

### Speakers

The panel reads the effect and colors back from the speakers, so it always
shows what they are really doing. The bass slider and the bass knob move
together.

The lighting preview moves while the window is in front and holds still
behind other windows, so a panel left open costs nothing.

![The speakers page: lighting preview, effects, colors, equalizer preset and bass](docs/speakers.png)

### PC sound

Processing done on the computer, for any output. Each filter appears as an
extra output device and takes over as the default while it is on; switching
it off hands the default back.

"Follow the headset" moves the default output with the headset's power
button: to the headset when it comes on, back to the speakers when it goes
off, through surround or the equalizer if those are on. It only acts on the
change, so an output you pick by hand stays until the headset is next
switched. It needs Dendrite to be running, which is what the tray icon is
for.

Virtual surround works out of the box with the head model that PipeWire's
libraries install. To change how the virtual room sounds, point it at a
14-channel impulse response from the
[HeSuVi project](https://sourceforge.net/projects/hesuvi/) instead.

![The PC sound page: software equalizer and virtual surround](docs/sound.png)

### The window

`dendrite gui` shows the panel in a real window of its own when Qt WebEngine
is installed. Without it, the panel opens as an app-style window of a
Chromium-based browser if you have one, and as a tab in your default
browser otherwise. It works in Firefox too, and `--tab` always uses your
default browser. The helper behind it stops when you close the panel.

### The tray icon

```sh
dendrite tray                  # run it now
dendrite tray --autostart on   # and at every login
```

A headset in your system tray with its battery as a bar underneath: green,
amber, then red. It turns red at 20% and warns you once, and once more at
10%. A click opens the panel and another closes it, and the menu has "Start
at login" too. While only the tray is running the devices are asked once a
minute, plus a short "are you on?" to the headset every few seconds if
sound is set to follow it.

The icon is meant to be left running: about 90 MB of memory and next to no
processor time. The panel's window is a separate program that ends, and
gives everything back, when it is closed.

<p align="center">
  <img src="docs/tray.png" width="560" alt="The tray icon at different battery levels, on a dark and a light panel">
</p>

## Command line

Run an action without a value to read the current setting.

<details>
<summary><b>Headset</b></summary>

| Command | |
|---|---|
| `dendrite headset` | every setting at a glance |
| `dendrite headset battery` | battery and charging state |
| `dendrite headset eq game` | `default`, `game`, `music` or `movie` |
| `dendrite headset eq-bands 2 1 0 0 -1 0 1 2 3 2` | rewrite the active preset's curve, -6 to +6 dB |
| `dendrite headset eq-bands reset` | restore the active preset's factory curve |
| `dendrite headset sidetone 8` | mic monitoring, 0 to 15, or `off` |
| `dendrite headset noise-cancellation on` | microphone noise cancellation |
| `dendrite headset mute-prompt off` | the voice that announces mute and unmute (firmware 1.5+) |
| `dendrite headset auto-off 30` | power saving in minutes, or `off` |
| `dendrite headset dnd on` | block Bluetooth calls while on the dongle |

</details>

<details>
<summary><b>Speakers</b></summary>

| Command | |
|---|---|
| `dendrite speakers` | every setting at a glance |
| `dendrite speakers eq music` | `default`, `game`, `music` or `movie` |
| `dendrite speakers bass 70` | 0 to 100 |
| `dendrite speakers brightness 60` | 0 to 100 |
| `dendrite speakers light static 00ff88` | one color |
| `dendrite speakers light breathing ff0000 0000ff` | none (random), one or two colors |
| `dendrite speakers light spectrum` | also `wave left`, `wave right`, `off` |

</details>

<details>
<summary><b>PC sound</b></summary>

| Command | |
|---|---|
| `dendrite sound sinks` | list outputs |
| `dendrite sound eq 4 3 1 0 0 0 0 1 2 3 --bass 3` | 10 bands, -12 to +12 dB |
| `dendrite sound eq on` / `off` | |
| `dendrite sound surround on` / `off` | virtual 7.1 with the built-in head model |
| `dendrite sound surround ~/room.wav` | use a HeSuVi file of your own |
| `dendrite sound surround builtin` | go back to the built-in one |
| `dendrite sound follow on` / `off` | move sound to the headset while it is on |
| `--sink nommo` | play through the output whose name contains this |

</details>

`dendrite status` shows both devices, and `dendrite raw` sends a single raw
command for protocol work.

## Coming from Synapse

| In Synapse | In Dendrite |
|---|---|
| Headset equalizer, mic monitoring, noise cancellation, audio prompts, power saving, do not disturb | The same settings, stored on the headset |
| Nommo equalizer presets and brightness | The same, stored on the speakers |
| Static, breathing, spectrum cycling and wave | The speakers' built-in effects, which play without any software running |
| 7.1 Surround Sound | Virtual surround under PC sound |
| Bass boost and custom speaker EQ | Equalizer under PC sound |
| Volume and microphone sliders | Your desktop's volume control; Synapse only mirrors the Windows sliders |

Not covered yet: the Audio Meter and Tidal effects and Chroma Studio, which
Synapse draws on the PC and streams to the speakers, lights off with the
display, firmware updates and factory reset. See the
[roadmap](ROADMAP.md) for those and for what could come next.

## How it works

```mermaid
flowchart LR
    ui["Panel<br>(a web page)"] <-- "HTTP on 127.0.0.1" --> server["Dendrite<br>(Python)"]
    server -- hidraw --> headset["Headset"]
    server -- hidraw --> speakers["Speakers"]
    server -- "filter-chain configs" --> pipewire["PipeWire"]
```

The panel is a static web page served by a small local helper, which is the
only part that touches hardware. Device settings travel as HID feature
reports over `hidraw`. While the panel is open the helper keeps up with the
devices as cheaply as each one allows. The speakers announce every turn of
their knobs, so the bass slider follows at once with nothing to ask. The
headset's mute button and charging state are checked once a second, for the
page on screen only. Everything else is read every few seconds, and with
the window hidden or closed almost nothing is asked at all. PC sound is a pair of drop-in configs for PipeWire's
stock `filter-chain` service, which Dendrite switches on for its first
filter and off after its last, unless it was already running for something
else.

The helper listens on the loopback interface only. It checks the `Host` of
every request, refuses API requests that come from another site, and
accepts changes only as JSON, so a web page you visit cannot reach your
devices through it. There is no login, though: like the devices themselves,
the panel is open to any program running on your computer and to other
people logged in to it.

<details>
<summary><b>How is this different from OpenRazer?</b></summary>

[OpenRazer](https://openrazer.github.io/) is a driver project: kernel
modules and a background daemon for a very wide range of Razer devices,
used through separate front-ends such as Polychromatic. Dendrite is an app
for two devices. It talks to them from user space, with no kernel module
and no daemon, and brings its own interface.

For these two devices the coverage differs. OpenRazer drives the Nommo
Chroma's lighting but not its equalizer presets or bass level. For the
BlackShark V3 X HyperSpeed it had no released support when this was written
(November 2026), only an open pull request. PC-side sound is outside its
scope. Dendrite builds on OpenRazer's protocol work for the speaker
lighting and part of the headset. The two have not been tested side by
side.

</details>

<details>
<summary><b>Why not a hosted website with WebHID?</b></summary>

Chromium only lets a page send HID feature reports that the device's report
descriptor declares. The headset declares its control report, but the Nommo
Chroma does not, and WebUSB refuses HID and audio interfaces outright. A
local helper works for both devices and in every browser.

</details>

## Development

```
dendrite/
  devices/      one protocol module per device
  hidraw.py     feature reports over /dev/hidraw*
  sound.py      PipeWire filter-chain configs and live updates
  panel.py      what the UI may read and change, with validation
  hub.py        shared state, polling and change notifications
  server.py     HTTP API and static files
  desktop.py    tray icon and native window (the only part that needs Qt)
  launcher.py   how the panel gets opened: window, browser app window or tab
  web/          the UI: plain ES modules and CSS, no build step
tests/          protocol bytes, validation, the HTTP layer, the tray
tools/          browser checks and the script that makes the screenshots
packaging/aur/  PKGBUILD for Arch-based systems
```

```sh
python3 -m unittest discover -s tests   # no hardware needed
python3 tools/check_ui.py               # drives the panel in a headless browser
python3 tools/screenshots.py --demo     # regenerates docs/
```

Everything runs on simulated devices. The browser tools need a
Chromium-family browser, and the demo animation needs `ffmpeg`.

Wire formats, tested and untested commands, and the devices' event reports
are written down in [docs/protocol.md](docs/protocol.md). They come from
[openrazer](https://github.com/openrazer/openrazer) and from the command
definitions and logs of Razer Synapse 4.

## License

Dendrite is free software under the
[GNU General Public License, version 2 or later](LICENSE), the same license
as OpenRazer, whose protocol work it builds on.

---

Dendrite is not affiliated with or endorsed by Razer. Razer, BlackShark,
Nommo, Chroma and Synapse are trademarks of Razer Inc.
