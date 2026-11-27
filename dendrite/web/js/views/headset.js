// The headset page: battery and link status, equalizer, microphone and
// power settings. Everything here is stored on the headset itself.

import { card, chip, row, rows, segmented, select, slider, toggle } from "../controls.js";
import { h, svg } from "../dom.js";
import { icons } from "../icons.js";
import { equalizer } from "../widgets/equalizer.js";
import { pageFrame, tile } from "./frame.js";

const LOW_BATTERY = 20;
const MID_BATTERY = 50;

const sameCurve = (a, b) => a?.length === b?.length && a.every((gain, i) => gain === b[i]);

export function headsetPage({ capabilities, section }) {
  const frame = pageFrame({
    kicker: "Headset",
    title: capabilities.model,
    icon: "headset",
    missing: {
      title: "Headset not connected",
      text: "Plug in the wireless dongle, or connect the headset with its USB cable.",
    },
    asleep: {
      title: "Headset is off",
      text: "The dongle is connected but the headset is not answering. Turn it on and it will show up here.",
    },
    trouble: "Cannot talk to the headset",
  });

  // -- heading chips and status tiles ------------------------------------------
  const linkChip = chip();
  const firmwareChip = chip();
  frame.chips.append(linkChip.element, firmwareChip.element);

  const battery = tile("Battery", "bolt");
  const gauge = h("div.gauge");
  battery.extra.append(gauge);
  const mic = tile("Microphone", "mic");
  const profile = tile("Sound profile", "waveform");

  // -- equalizer ---------------------------------------------------------------
  // The headset keeps one curve per preset, and dragging the curve rewrites
  // the selected preset. "Reset" puts that preset's factory curve back.
  const { factory } = capabilities.eq;
  let shownPreset = null;

  const presets = segmented({
    label: "Equalizer preset",
    options: capabilities.eq.presets,
    onChange: (preset) => section.set({ eq_preset: preset }, { immediate: true }),
  });
  const eq = equalizer({
    label: "Equalizer bands",
    ...capabilities.eq,
    onChange: (bands) => section.set({ eq_bands: bands }),
  });
  const resetLabel = h("span");
  const reset = h(
    "button.button.quiet",
    {
      type: "button",
      onclick: () => section.set({ eq_bands: factory[shownPreset] }, { immediate: true }),
    },
    svg(icons.reset),
    resetLabel,
  );
  const eqHint = h("span");
  const eqCard = card(
    {
      title: "Equalizer",
      note: "Each preset keeps its own curve on the headset. Drag the curve to reshape the selected one; double-click a band to zero it.",
      action: presets,
    },
    eq,
    h("div.card-foot", {}, eqHint, reset),
  );

  // -- microphone --------------------------------------------------------------
  const sidetone = slider({
    label: "Mic monitoring",
    min: 0,
    max: capabilities.sidetone_max,
    format: (level) => (level ? String(level) : "Off"),
    onChange: (level) => section.set({ sidetone: level }),
  });
  const noiseSwitch = toggle({
    label: "Noise cancellation",
    onChange: (enabled) => section.set({ mic_noise_cancellation: enabled }, { immediate: true }),
  });
  const promptSwitch = toggle({
    label: "Announce mute",
    onChange: (enabled) => section.set({ mic_mute_prompt: enabled }, { immediate: true }),
  });
  const promptRow = row(
    { label: "Announce mute", help: "A voice says when the mute button switches the microphone off or on." },
    promptSwitch,
  );
  const micCard = card(
    { title: "Microphone", span: 6 },
    rows(
      row(
        {
          label: "Mic monitoring",
          help: "Hear your own voice in the headset (sidetone). While this is on, the headset will not power itself off.",
          stacked: true,
        },
        sidetone,
      ),
      row(
        { label: "Noise cancellation", help: "Filters background noise out of what the microphone sends." },
        noiseSwitch,
      ),
      promptRow,
    ),
  );

  // -- power and calls -----------------------------------------------------------
  const powerSaving = select({
    label: "Wireless power saving",
    onChange: (value) =>
      section.set(
        value === "off"
          ? { auto_off_enabled: false }
          : { auto_off_minutes: Number(value), auto_off_enabled: true },
        { immediate: true },
      ),
  });
  const powerOptions = (current) => {
    // A time set outside the panel may not be one of the usual choices.
    const minutes = new Set(capabilities.auto_off_minutes);
    if (current) minutes.add(current);
    return [
      { value: "off", label: "Never" },
      ...[...minutes]
        .sort((a, b) => a - b)
        .map((value) => ({ value: String(value), label: `After ${value} minutes` })),
    ];
  };
  const dndSwitch = toggle({
    label: "Do not disturb",
    onChange: (enabled) => section.set({ dnd: enabled }, { immediate: true }),
  });
  const powerCard = card(
    { title: "Power and calls", span: 6 },
    rows(
      row(
        {
          label: "Wireless power saving",
          help: "Turns the headset off after this long without activity while on battery.",
        },
        powerSaving,
      ),
      row(
        {
          label: "Do not disturb",
          help: "Blocks phone calls coming in over Bluetooth while you are using the 2.4 GHz dongle.",
        },
        dndSwitch,
      ),
    ),
  );

  frame.body.append(
    h("div.tiles", {}, battery.element, mic.element, profile.element),
    h("div.grid", {}, eqCard, micCard, powerCard),
  );

  // -- state -> screen ------------------------------------------------------------
  function update(view) {
    if (!frame.setAvailability(view)) return;

    linkChip.set(view.connection === "usb" ? "USB cable" : "2.4 GHz wireless", "good");
    firmwareChip.set(view.firmware && `Firmware ${view.firmware}`);

    const level = view.battery ?? 0;
    battery.value.replaceChildren(String(level), h("small", {}, "%"));
    battery.note.textContent = view.charging ? "Charging" : "On battery";
    gauge.style.setProperty("--level", `${level}%`);
    gauge.dataset.tone = level <= LOW_BATTERY ? "bad" : level <= MID_BATTERY ? "warn" : "good";

    mic.setIcon(view.mic_muted ? "micOff" : "mic");
    mic.value.textContent = view.mic_muted ? "Muted" : "Live";
    mic.note.textContent = view.mic_muted
      ? "Unmute with the button on the headset."
      : "Mute with the button on the headset.";

    shownPreset = view.eq_preset in factory ? view.eq_preset : null;
    const preset = capabilities.eq.presets.find((option) => option.value === shownPreset);
    const edited = shownPreset !== null && !sameCurve(view.eq_bands, factory[shownPreset]);
    profile.value.textContent = preset?.label ?? "Custom";
    profile.note.textContent =
      edited && !section.isPending("eq_preset") ? "Equalizer preset, edited" : "Equalizer preset";

    // Right after a preset is picked the curve on screen still belongs to
    // the previous one. Editing it then would write the old curve into the
    // new preset, so the plot stays locked until the headset has answered.
    const switching = section.isPending("eq_preset");
    presets.set(shownPreset);
    eq.set(view.eq_bands);
    eq.setDisabled(switching);
    eqHint.textContent = edited && !switching ? `${preset.label} has been edited.` : "";
    resetLabel.textContent = `Reset ${preset?.label ?? "preset"}`;
    reset.disabled = !edited || switching;

    sidetone.set(view.sidetone);
    noiseSwitch.set(view.mic_noise_cancellation);
    // Older firmware has no voice prompt setting; the value is then null.
    promptRow.setHidden(view.mic_mute_prompt == null);
    promptSwitch.set(view.mic_mute_prompt);

    powerSaving.setOptions(powerOptions(view.auto_off_minutes));
    powerSaving.set(view.auto_off_enabled ? String(view.auto_off_minutes) : "off");
    dndSwitch.set(view.dnd);
  }

  function status(view) {
    if (view.present === false) return { text: "Not connected" };
    if (view.online === false) return { text: "Headset off", tone: "warn" };
    const charging = view.charging ? " · charging" : "";
    return { text: `${view.battery ?? "—"}%${charging}`, tone: "good" };
  }

  return { title: capabilities.title, icon: "headset", element: frame.element, update, status };
}
