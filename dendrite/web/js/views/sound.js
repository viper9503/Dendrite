// The PC sound page: processing done on the computer through PipeWire,
// for any output device. This is what Synapse does in software on Windows.

import { card, row, rows, select, slider, toggle } from "../controls.js";
import { h } from "../dom.js";
import { equalizer } from "../widgets/equalizer.js";
import { pageFrame } from "./frame.js";

export function soundPage({ capabilities, section }) {
  const frame = pageFrame({
    kicker: "This computer",
    title: "PC sound",
    icon: "waveform",
    missing: {
      title: "PC sound is unavailable",
      text: "The software equalizer and virtual surround need PipeWire with its pulse tools (pactl).",
    },
    trouble: "PC sound is unavailable",
  });

  // -- software equalizer ------------------------------------------------------
  const eqSwitch = toggle({
    label: "Software equalizer",
    onChange: (enabled) => section.set({ eq_enabled: enabled }, { immediate: true }),
  });
  const eqOutput = select({
    label: "Equalizer output",
    onChange: (sink) => section.set({ eq_sink: sink }, { immediate: true }),
  });
  const eq = equalizer({
    label: "Software equalizer bands",
    ...capabilities.eq,
    onChange: (gains) => section.set({ eq_gains: gains }),
  });
  const bass = slider({
    label: "Bass boost",
    min: 0,
    max: capabilities.eq.bass_max,
    format: (value) => `+${value} dB`,
    onChange: (value) => section.set({ eq_bass: value }),
  });
  const eqCard = card(
    {
      title: "Equalizer",
      note: `Adds an output called “${capabilities.eq.label}” and sends all sound through it.`,
      action: eqSwitch,
    },
    eq,
    rows(
      row({ label: "Bass boost", help: "A low shelf below 110 Hz." }, bass),
      row({ label: "Plays through", help: "The device that receives the equalized sound." }, eqOutput),
    ),
  );

  // -- virtual surround ----------------------------------------------------------
  const surroundSwitch = toggle({
    label: "Virtual surround",
    onChange: (enabled) => section.set({ surround_enabled: enabled }, { immediate: true }),
  });
  const surroundOutput = select({
    label: "Surround output",
    onChange: (sink) => section.set({ surround_sink: sink }, { immediate: true }),
  });
  // Surround needs a head model: how sound from each direction reaches the
  // two ears. Most systems have one built in; a file of your own replaces it.
  const builtIn = capabilities.surround.head_model;
  const ownFile = `the path to a ${capabilities.surround.hrir_channels}-channel HeSuVi .wav file`;
  const hrir = h("input.input.mono", {
    type: "text",
    spellcheck: false,
    placeholder: builtIn ? "Built-in head model" : "/home/you/hrir/atmos.wav",
    "aria-label": "Head model file",
    onchange: () => section.set({ surround_hrir: hrir.value.trim() }, { immediate: true }),
  });
  const surroundCard = card(
    {
      title: "Virtual 7.1 surround",
      note: `Adds a 7.1 output called “${capabilities.surround.label}”. Games and players that send surround sound to it are mixed down for headphones.`,
      action: surroundSwitch,
    },
    rows(
      row({ label: "Plays through", help: "Your headphones." }, surroundOutput),
      row(
        {
          label: builtIn ? "Your own head model (optional)" : "Head model",
          help: builtIn
            ? `Leave this empty to use the built-in one. To change how the virtual room sounds, enter ${ownFile}; the HeSuVi project publishes many.`
            : `This system has no built-in head model. Enter ${ownFile}; the HeSuVi project publishes many.`,
          stacked: true,
        },
        hrir,
      ),
    ),
  );

  frame.body.append(h("div.grid", {}, eqCard, surroundCard));

  // -- state -> screen ------------------------------------------------------------
  function update(view) {
    if (!frame.setAvailability(view)) return;
    eqSwitch.set(view.eq_enabled);
    eqOutput.setOptions(view.sinks);
    eqOutput.set(view.eq_sink);
    eq.set(view.eq_gains);
    bass.set(view.eq_bass);

    surroundSwitch.set(view.surround_enabled);
    surroundOutput.setOptions(view.sinks);
    surroundOutput.set(view.surround_sink);
    if (document.activeElement !== hrir) hrir.value = view.surround_hrir ?? "";
  }

  function status(view) {
    if (view.present === false) return { text: "Unavailable" };
    const active = [view.eq_enabled && "EQ", view.surround_enabled && "surround"].filter(Boolean);
    return active.length
      ? { text: `${active.join(" + ")} on`, tone: "good" }
      : { text: "No processing" };
  }

  return { title: capabilities.title, icon: "waveform", element: frame.element, update, status };
}
