# razerctl

Linux control for the **Razer Nommo Chroma** (1532:0517) and the
**Razer BlackShark V3 X HyperSpeed** (dongle 1532:057d, USB cable 1532:057c).
No kernel module: it talks to the devices through hidraw.

## Install (CachyOS / Arch)

    bash install.sh

This installs a udev rule (so no root is needed afterwards), copies the
program to `~/.local/share/razerctl`, and adds a `razerctl` command and a
menu entry. Replug the devices once after installing.

Then check it:

    razerctl selftest
    razerctl status

## Use

    razerctl gui                 # control panel
    razerctl gui --tray          # start hidden in the tray (battery tooltip)

Run any action without a value to read the current setting.

| Headset                                   |                                   |
|-------------------------------------------|-----------------------------------|
| `razerctl headset battery`                | battery and charging state        |
| `razerctl headset eq game`                | default, game, music, movie, custom |
| `razerctl headset eq-bands 2 1 0 0 -1 0 1 2 3 2` | custom 10-band curve, -6..+6 dB |
| `razerctl headset sidetone 8`             | 0-15, or `on` / `off`             |
| `razerctl headset mic-nr on`              | microphone noise reduction        |
| `razerctl headset dnd on`                 | do not disturb                    |
| `razerctl headset auto-off 30`            | minutes, or `off`                 |

| Speakers                                  |                                   |
|-------------------------------------------|-----------------------------------|
| `razerctl nommo eq music`                 | default, game, music, movie       |
| `razerctl nommo brightness 60`            | 0-100                             |
| `razerctl nommo light static 00ff88`      |                                   |
| `razerctl nommo light breathing ff0000 0000ff` | zero, one or two colours     |
| `razerctl nommo light spectrum` / `wave right` / `off` |                      |

| PC-side sound (PipeWire)                  |                                   |
|-------------------------------------------|-----------------------------------|
| `razerctl sound sinks`                    | list outputs                      |
| `razerctl sound eq 4 3 1 0 0 0 0 1 2 3 --bass 3 --default` | 10-band EQ, +-12 dB |
| `razerctl sound surround ~/hrir.wav --default` | virtual 7.1 for headphones   |
| `razerctl sound eq off` / `surround off`  |                                   |

Device settings are stored on the devices themselves, so they survive
reboots without razerctl running.

## What replaces what

| Razer Synapse                         | razerctl                               |
|---------------------------------------|----------------------------------------|
| Headset EQ presets and custom EQ      | on the headset, same commands          |
| Sidetone, mic noise reduction, DND    | on the headset, same commands          |
| Power saving, battery                 | on the headset, same commands          |
| Nommo EQ presets                      | on the speakers, same command          |
| Nommo Chroma quick effects, brightness| on the speakers                        |
| 7.1 / THX Spatial Audio               | PipeWire HRIR convolver (`sound surround`) |
| Bass boost, speaker custom EQ         | PipeWire filter chain (`sound eq`)     |

Virtual surround needs a 14-channel HeSuVi impulse response `.wav`; the
HeSuVi project ships many. Software sound features use PipeWire's stock
`filter-chain.service`.

Not covered: Chroma Studio per-LED animations, firmware updates, voice
prompt options, and Synapse's software mic effects (use EasyEffects).

## Notes

- With the headset on its USB cable the dongle reports "not linked";
  razerctl then talks to the cable connection instead.
- The Nommo has no custom EQ bands on the device, only presets.
- `razerctl raw headset CLASS CMD [ARGS]` and
  `razerctl raw nommo CLASS CMD SIZE [ARGS]` send raw commands (hex).

Protocol sources: openrazer (Nommo lighting, BlackShark PR #2899) and the
command bytes Razer Synapse 4 writes to its own log files.
