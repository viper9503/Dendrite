# Dendrite

A control panel for Razer audio gear on Linux. It does for these devices
what Razer Synapse does on Windows, in a browser window, with no kernel
module and no dependencies beyond Python.

![The headset page: battery, equalizer, microphone and power settings](docs/headset.png)

## Supported devices

| Device | USB ID | What you can control |
|---|---|---|
| Razer BlackShark V3 X HyperSpeed | `1532:057d` (dongle), `1532:057c` (USB cable) | Equalizer presets and their 10-band curves, mic monitoring, mic noise cancellation, mute announcement, wireless power saving, do not disturb. Shows battery, charging, link and mute state. |
| Razer Nommo Chroma | `1532:0517` | Lighting effect, colors, brightness, equalizer preset. |

Any PipeWire output also gets a software equalizer with bass boost, and
headphones get virtual 7.1 surround.

Settings are written to the devices themselves, so they keep working with
Dendrite closed.

## Install

Dendrite needs Python 3.9 or newer and a web browser. The PC sound page also
needs PipeWire with its command line tools (`pactl`, `pw-cli`, `pw-dump`)
and its `filter-chain` systemd user service, which most current desktops
ship.

```sh
git clone https://github.com/viper9503/Dendrite.git
cd Dendrite
bash install.sh
```

The installer asks for `sudo` once, to add a udev rule that lets your user
talk to the devices. Everything else goes under `~/.local`. Replug the
devices afterwards, then start Dendrite from your application menu or with:

```sh
dendrite gui
```

To look around without the hardware, run it straight from the checkout with
simulated devices:

```sh
python3 -m dendrite gui --demo
```

`bash uninstall.sh` removes it again.

## The control panel

`dendrite gui` opens the panel in its own window if a Chromium-based browser
is installed, and in a tab of your default browser otherwise (`--tab` forces
a tab). It stops by itself a few seconds after you close it.

**Headset.** Pick an equalizer preset, or drag the curve to reshape it. The
headset stores one curve per preset, so an edit changes that preset until
you press Reset. Battery level and the mute button's state update live.

**Speakers.** Choose a lighting effect and watch it on the preview before you
look at your desk. The panel reads the effect and colors back from the
speakers, so it always shows what they are really doing.

![The speakers page with the lighting preview](docs/speakers.png)

**PC sound.** A 10-band equalizer and bass boost for any output, and virtual
surround for headphones. Each one appears as an extra output device and
becomes the default while it is on. Dragging the equalizer changes the sound
immediately, with no gap in playback. Dendrite switches PipeWire's
`filter-chain` service on for its first filter and off after its last,
unless the service was already running for something else.

![The PC sound page](docs/sound.png)

Virtual surround needs a 14-channel HeSuVi impulse response (`.wav`). The
[HeSuVi project](https://sourceforge.net/projects/hesuvi/) publishes many.

## Command line

Everything in the panel can also be scripted. Run an action without a value
to read the current setting.

| Headset | |
|---|---|
| `dendrite headset` | status of every setting |
| `dendrite headset battery` | battery and charging state |
| `dendrite headset eq game` | `default`, `game`, `music` or `movie` |
| `dendrite headset eq-bands 2 1 0 0 -1 0 1 2 3 2` | rewrite the active preset's curve, -6 to +6 dB |
| `dendrite headset eq-bands reset` | restore the active preset's factory curve |
| `dendrite headset sidetone 8` | mic monitoring, 0 to 15, or `off` |
| `dendrite headset noise-cancellation on` | microphone noise cancellation |
| `dendrite headset mute-prompt off` | voice that announces mute and unmute (firmware 1.5+) |
| `dendrite headset auto-off 30` | power saving in minutes, or `off` |
| `dendrite headset dnd on` | block Bluetooth calls while on the dongle |

| Speakers | |
|---|---|
| `dendrite speakers` | status of every setting |
| `dendrite speakers eq music` | `default`, `game`, `music` or `movie` |
| `dendrite speakers brightness 60` | 0 to 100 |
| `dendrite speakers light static 00ff88` | one color |
| `dendrite speakers light breathing ff0000 0000ff` | none (random), one or two colors |
| `dendrite speakers light spectrum` / `wave right` / `off` | |

| PC sound | |
|---|---|
| `dendrite sound sinks` | list outputs |
| `dendrite sound eq 4 3 1 0 0 0 0 1 2 3 --bass 3` | 10 bands, -12 to +12 dB |
| `dendrite sound surround ~/hrir.wav` | virtual 7.1 for headphones |
| `dendrite sound eq off` / `surround off` | |
| `--sink nommo` | play through the output whose name contains this |

`dendrite status` shows both devices, and `dendrite raw` sends a raw command
for protocol work.

## Coming from Synapse

| In Synapse | In Dendrite |
|---|---|
| Headset equalizer presets and band sliders | Same, stored on the headset |
| Mic monitoring, noise cancellation, audio prompts | Same, stored on the headset |
| Wireless power saving, do not disturb | Same, stored on the headset |
| Nommo equalizer presets, brightness | Same, stored on the speakers |
| Nommo quick effects: static, breathing, spectrum cycling, wave | The speakers' built-in effects, which keep playing without any software running |
| Volume and microphone level sliders | Your desktop's volume control (Synapse only mirrors the Windows sliders) |
| THX Spatial Audio / 7.1 Surround | Virtual surround under PC sound |
| Bass boost and custom speaker EQ | Equalizer under PC sound |

Not covered: the Audio Meter and Tidal effects and Chroma Studio (Synapse
renders those on the PC and streams them frame by frame), switching the
lighting off with the display, firmware updates and factory reset.

## How it works

```
 browser UI  <-- HTTP + server-sent events -->  dendrite server  --> hidraw    --> headset, speakers
 (dendrite/web)        127.0.0.1:3637            (Python stdlib)  --> PipeWire  --> filter-chain
```

The panel is a static web page served by a small local server, which is the
only part that touches hardware. Device settings travel as HID feature
reports over `hidraw`; PC sound is a pair of drop-in configs for PipeWire's
stock `filter-chain.service`.

The server listens on the loopback interface only. It checks the `Host` of
every request, refuses API requests that come from another site, and
accepts changes only as JSON, so a web page you visit cannot reach your
devices through it. There is no login, though: like the devices themselves,
the panel is open to any program running on your computer and to other
people logged in to it.

**Why not a hosted website with WebHID?** Chromium only lets a page send HID
feature reports that the device's report descriptor declares. The headset
declares its control report, but the Nommo Chroma does not, and WebUSB
refuses HID and audio interfaces outright. A local helper works for both
devices and in every browser.

## Development

```
dendrite/
  devices/      one protocol module per device (blackshark.py, nommo.py)
  hidraw.py     feature reports over /dev/hidraw*, no third-party code
  sound.py      PipeWire filter-chain configs and live updates
  panel.py      what the UI may read and change, with validation
  hub.py        shared state, polling and change notifications
  server.py     HTTP API and static files
  web/          the UI: plain ES modules and CSS, no build step
tests/          protocol bytes, validation, the HTTP layer
```

Run the tests with:

```sh
python3 -m unittest discover -s tests
```

They use simulated devices, as does `--demo`, so no hardware is needed.

Protocol sources: [openrazer](https://github.com/openrazer/openrazer)
(Nommo lighting, and BlackShark pull request #2899), and the command
definitions and logs of Razer Synapse 4.

Dendrite is not affiliated with or endorsed by Razer. Razer, BlackShark,
Nommo, Chroma and Synapse are trademarks of Razer Inc.
