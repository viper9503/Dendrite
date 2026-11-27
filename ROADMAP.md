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
are really showing, and a command line for every setting.

## What could come next

Roughly in the order that makes sense to build.

1. **A background service.** Most of the ideas below need Dendrite to keep
   running after its window is closed. A small systemd user service would
   make these possible:
   - a tray icon with the headset's battery, and a low-battery notification
   - headset updates driven by its own events (battery, mute button, link,
     sidetone wheel). The speakers' knob already works this way; for the
     headset the panel still asks once a second, because its event formats
     have not been captured yet
   - animated lighting drawn on the PC, including Synapse's Audio Meter and
     Tidal effects, and lighting that reacts to the music
   - lights off when the screen sleeps or locks
   - sending sound to the headset when it powers on, and back to the
     speakers when it turns off
2. **Per-LED lighting.** Each speaker ring has 24 LEDs that can be set one
   by one. A ring you can paint on, a different color per speaker,
   gradients.
3. **Profiles.** Named setups (equalizer curves, lighting) to switch
   between in one click, or automatically per game or application.
4. **Microphone processing on the PC.** Noise suppression and a mic
   equalizer through PipeWire, in the same way as the software equalizer.
5. **A native window.** The panel is a web page, so today it opens in a
   browser. A small GTK or Qt shell around the same page would make it a
   regular desktop window with no browser shortcuts or menus.
6. **A hosted page for the headset.** The headset can be driven straight
   from a web page through WebHID, with nothing to install, on any
   operating system. The speakers cannot (see the README).
7. **An optional login for the local server**, for shared computers.
8. **Packages**: AUR, Flatpak.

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
- **Headset events.** The panel listens for the headset's own reports and
  re-reads it when one arrives, but none has been seen on Linux yet, so the
  once-a-second check is what actually keeps the mute state current.
- **Other firmware.** Tested with headset firmware 1.5.0 and speaker
  firmware 1.3. The mute announcement needs headset firmware 1.5 or newer.
- **Python versions.** Developed on Python 3.14. Older versions down to 3.9
  were checked for syntax only.

Protocol details for anyone who wants to pick one of these up are in
[docs/protocol.md](docs/protocol.md).
