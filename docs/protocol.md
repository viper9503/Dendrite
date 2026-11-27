# Protocol notes

What is known about how the two devices are controlled, for anyone who
wants to add a feature or support a sibling device. "Tested" means the
command was sent to real hardware from Linux and its effect read back:
headset firmware 1.5.0 over the 2.4 GHz dongle, speaker firmware 1.3.

Sources: [openrazer](https://github.com/openrazer/openrazer) (speaker
lighting, and pull request #2899 for the headset), and the device modules
and logs of Razer Synapse 4.

## BlackShark V3 X HyperSpeed

USB `1532:057d` (dongle) and `1532:057c` (cable). Control goes to HID
interface 0 as feature report **0x07**, 64 bytes:

| Byte | Meaning |
|---|---|
| 0 | report id, `07` |
| 1 | status: `00` in a request; in a reply `01` busy, `02` ok, `03` failed, `04` timeout, `05` unsupported |
| 2 | transaction id, echoed in the reply |
| 6 | number of argument bytes |
| 7 | command class |
| 8 | command id; reading is the same id with bit 7 set |
| 9… | arguments |
| 62 | XOR of bytes 3 to 60 |

Send with SET_REPORT, then poll GET_REPORT every 20 to 60 ms until the
reply carries the same transaction id. A setting takes up to about 200 ms
to take effect. While the headset is off, the dongle keeps answering
"busy" with `ff` placeholders.

| What | Class / id (read) | Arguments | Tested |
|---|---|---|---|
| Serial number | `00` / `82` | `00 00`; reply is ASCII | yes |
| Firmware version | `00` / `87` | `00 00`; reply is major, minor, patch | yes |
| Battery | `07` / `80` | `00 00`; reply byte 1 is percent | yes |
| Charging | `07` / `84` | `00 00`; reply byte 1 is 0 or 1 | yes |
| Power saving on/off | `07` / `08` (`88`) | `00 VV` | yes |
| Power saving time | `07` / `03` (`83`) | seconds, two bytes, high first; under 300 is refused | yes |
| Equalizer preset | `18` / `00` (`80`) | `00 01 00 PP`: 0 default, 1 game, 2 music, 3 movie | yes |
| Equalizer bands | `18` / `01` (`81`) | `00 01` then ten gains, -6 to +6 dB as sign and magnitude (`82` is -2) | yes |
| Sidetone level | `18` / `03` (`83`) | `00 03 LL`, 0 to 15 | yes |
| Sidetone on/off | `18` / `04` (`84`) | `00 03 VV` | yes |
| Mic mute state | `18` / `84` | `00 02 00`; read only, set by the button | yes |
| Do not disturb | `18` / `05` (`85`) | `00 VV` | yes |
| Mic noise cancellation | `18` / `0f` (`8f`) | `00 VV` | yes |
| Mute voice prompt | `18` / `10` (`90`) | `01 00 VV`; firmware 1.5 and newer | yes |
| Factory reset | `00` / `0b` | `01 00`; the headset powers off afterwards | no, from Synapse's code |
| Device mode | `00` / `04` (`84`) | `03 00` driver mode, `00 00` normal; Synapse switches to driver mode, Dendrite has not needed to | no |

The headset keeps one curve per preset, and a band write lands on whichever
preset is active. These are the curves Synapse restores on Reset, for bands
31, 63, 125, 250, 500 Hz, 1, 2, 4, 8, 16 kHz:

| Preset | Curve (dB) |
|---|---|
| Default | 0 0 0 0 0 0 0 0 0 0 |
| Game | -1 1 2 2 2 0 0 2 2 1 |
| Music | 1 1 0 -1 -1 -1 0 2 2 2 |
| Movie | 2 2 0 -2 -2 0 2 3 3 2 |

The headset also sends **events** by itself, as input reports starting with
`05`. The layouts below come from Synapse's code, and only the battery one
was seen in its logs; none has been captured on Linux yet. Dendrite
therefore takes any of them as a cue to read the headset again, and does
not rely on their contents.

| Bytes | Meaning |
|---|---|
| `05 31 LL CC` | battery level in percent, charging flag |
| `05 09 SS` | wireless link: `03` connected, `02` disconnected |
| `05 11 MM` | mute button: `01` muted |
| `05 55 LL`, `05 57 LL` | sidetone level changed on the headset |

## Nommo Chroma

USB `1532:0517`. The classic 90-byte Razer report, sent as an unnumbered
feature report (through hidraw, with a leading `00`):

| Byte | Meaning |
|---|---|
| 0 | status, as above |
| 1 | transaction id |
| 5 | data size |
| 6 | command class |
| 7 | command id; reading is the same id with bit 7 set |
| 8… | arguments |
| 88 | XOR of bytes 2 to 87 |

The speakers answer within a millisecond. Linux only exposes HID interface
0, and that is the one that works.

| What | Class / id (read) | Size and arguments | Tested |
|---|---|---|---|
| Serial number | `00` / `82` | size `16` | yes |
| Firmware version | `00` / `81` | size `02`; reply is major, minor | yes |
| Equalizer preset | `08` / `02` (`82`) | size `02`: `01 PP`, 0 default, 1 game, 2 music, 3 movie | yes |
| Bass level | `08` / `07` (`87`) | size `02`: `01 LL`, 0 to 100 | yes |
| Brightness | `0f` / `04` (`84`) | size `03`: `01 LED VV`, 0 to 255 | yes |
| Lighting effect | `0f` / `02` (`82`) | `01 LED` then the effect, below | yes |
| One row of LEDs | `0f` / `03` | size `4d`: `00 00 ROW 00 17` then 24 colors | no, from openrazer and Synapse |

`LED` is `00` (what openrazer sends) or `05` (what Synapse sends); the
speakers accept both. Reading the effect with size `0c` returns it in the
same layout it was written in, colors included.

| Effect | Bytes after `01 LED` |
|---|---|
| Off | `00` |
| Static | `01 00 00 01 RR GG BB` |
| Breathing, random colors | `02` |
| Breathing, one color | `02 01 00 01 RR GG BB` |
| Breathing, two colors | `02 02 00 02 RR GG BB RR GG BB` |
| Spectrum cycling | `03` |
| Wave | `04 DD 28`, direction 1 or 2 |
| Show the custom frame | `08` |

Each speaker's ring has 24 LEDs. In a custom frame, row 0 is the right
speaker and row 1 the left; LED 0 sits at the lower right, 2 and 3 at the
bottom, 8 and 9 on the left side, 14 and 15 at the top, 20 and 21 on the
right side. This is how Synapse draws its Audio Meter and Tidal effects and
everything from Chroma Studio: it switches to effect `08` and streams
frames.

When a knob on the right speaker is turned, the speakers send an input
report `05 0f VV BB`: the volume knob's position and the bass level.
Tested: turning both knobs for 45 seconds produced 499 of these, and `BB`
matched the level read with `08` / `87`. Dendrite listens for them, so the
bass slider follows the knob without asking. Setting the level by command
does not produce a report.

The volume knob additionally sends the usual volume keys to the operating
system on report id `01` (`01 e9` up, `01 ea` down, `01 00` release).

Commands `08` / `85` and `08` / `86` (a device level and a master volume in
Synapse's tables) answer "unsupported" on this model.
