# Roadmap and notes

Where Dendrite stands, what is still missing compared to Razer Synapse,
what could come next, and what has not been verified yet.

## Compared to Synapse

Everything Synapse stores **on the devices** is covered.

| Synapse | Dendrite |
|---|---|
| Headset: equalizer presets and band sliders, reset | Done |
| Headset: mic monitoring, noise cancellation, audio prompts | Done |
| Headset: wireless power saving, do not disturb, battery | Done |
| Speakers: equalizer presets, brightness | Done |
| Speakers: static, breathing, spectrum cycling, wave | Done, using the speakers' built-in effects |
| 7.1 surround (a separate Windows app with an activation code) | Done, as a switch under PC sound |
| Bass boost, custom speaker EQ | Done, under PC sound |
| Volume and microphone level sliders | Not planned: your desktop already has them, and Synapse only mirrors the Windows sliders |
| Speakers: Audio Meter and Tidal effects, Chroma Studio | Missing, see below |
| Speakers: lights off when the display sleeps | Missing, see below |
| Headset: factory reset | Missing: the command is known from Synapse's code but has never been tried |
| Firmware updates | Out of scope: Razer ships a separate Windows updater |

Dendrite also does a few things Synapse does not: a bass control for the
speakers (Synapse leaves that to the knob), a readout of what the speakers
are really showing, a tray icon with the headset's battery and low-battery
warnings, sound that moves to the headset when it is switched on, and a
command line for every setting.

## What could come next

Roughly in the order that makes sense to build.

1. **More for the tray icon to do.** `dendrite tray` already keeps running
   in the background. That makes these possible:
   - headset updates driven by its own events (battery, mute button, link,
     sidetone wheel). The speakers' knob already works this way; for the
     headset the panel still asks once a second, because its event formats
     have not been captured yet
   - animated lighting drawn on the PC, including Synapse's Audio Meter and
     Tidal effects, and lighting that reacts to the music
   - lights off when the screen sleeps or locks
2. **Per-LED lighting.** Each speaker ring has 24 LEDs that can be set one
   by one. A ring you can paint on, a different color per speaker,
   gradients.
3. **Profiles.** Named setups (equalizer curves, lighting) to switch
   between in one click, or automatically per game or application.
4. **Microphone processing on the PC.** Noise suppression and a mic
   equalizer through PipeWire, in the same way as the software equalizer.
5. **A hosted page for the headset.** The headset can be driven straight
   from a web page through WebHID, with nothing to install, on any
   operating system. The speakers cannot (see the README).
6. **An optional login for the local server**, for shared computers.
7. **Packages.** The AUR recipe in `packaging/aur` is not published to the
   AUR yet. A Flatpak would cover other distributions.

## Not verified yet

Things that work as far as they could be tested, with the limits of that
testing.

- **Wave direction.** "Left" and "Right" are the two values the speakers
  accept. Which way the light actually travels has not been checked by eye,
  so the labels and the preview may be mirrored.
- **USB cable.** The headset was tested over its 2.4 GHz dongle. The wired
  connection uses the same commands but has not been exercised.
- **Surround by ear.** The built-in surround was measured (a tone on each
  7.1 channel lands on the correct ear, at a sensible level) but not tuned
  by listening.
- **Lighting after a power cut.** Effects are written to the speakers'
  memory. Whether they survive unplugging has not been confirmed.
- **The Default equalizer preset.** On the test headset it reads -2 dB on
  the two highest bands, where Synapse's factory table says flat. Reset
  writes Synapse's flat curve.
- **The native window.** Runs on KDE Plasma (Wayland, NVIDIA), where its
  cost was measured too: about half a percent of a processor core with the
  panel open, 7 to 11% while a lighting effect is playing in front, and
  nothing once it is behind another window. Other desktops and graphics
  drivers have not been tried.
- **The AUR package.** The recipe builds, and namcap has only warnings
  about the optional dependencies. The package itself has not been
  installed system-wide yet, and it is not published.
- **Low-battery warnings on a real low battery.** The logic is tested, and
  the tray icon runs on KDE Plasma; the headset has not been run down to
  20% to see the warning arrive.
- **Power saving with the tray running.** The tray asks the headset for its
  battery once a minute. Whether that counts as activity and keeps the
  headset from switching itself off has not been checked.
- **Following the headset's power button.** Moving the default output was
  tested on real outputs with the headset's state simulated, and the "are
  you on?" question was tested on the headset. The two together, with
  someone actually pressing the power button, have not been watched.
- **Headset events.** The panel listens for the headset's own reports and
  re-reads it when one arrives, but none has been seen on Linux yet, so the
  once-a-second check is what actually keeps the mute state current.
- **Other firmware.** Tested with headset firmware 1.5.0 and speaker
  firmware 1.3. The mute announcement needs headset firmware 1.5 or newer.
- **Python versions.** Developed on Python 3.14. Older versions down to 3.9
  were checked for syntax only.

Protocol details for anyone who wants to pick one of these up are in
[docs/protocol.md](docs/protocol.md).
