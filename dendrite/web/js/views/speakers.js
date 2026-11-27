// The speakers page: Chroma lighting with a live preview, and the
// equalizer preset built into the speakers.

import { card, chip, colorPicker, row, rows, segmented, slider } from "../controls.js";
import { h } from "../dom.js";
import { speakerPreview } from "../widgets/speaker-preview.js";
import { pageFrame } from "./frame.js";

const COLOR_COUNT_OPTIONS = [
  { value: 0, label: "Random" },
  { value: 1, label: "One color" },
  { value: 2, label: "Two colors" },
];

export function speakersPage({ capabilities, section }) {
  const frame = pageFrame({
    kicker: "Speakers",
    title: capabilities.model,
    icon: "speakers",
    missing: {
      title: "Speakers not connected",
      text: "Plug the speakers' USB cable into this computer.",
    },
    asleep: {
      title: "Speakers are not answering",
      text: "They are plugged in but did not reply. Unplug the USB cable and plug it back in.",
    },
    trouble: "Cannot talk to the speakers",
  });
  const firmwareChip = chip();
  frame.chips.append(firmwareChip.element);

  const effects = new Map(capabilities.effects.map((effect) => [effect.value, effect]));
  // The two colors the pickers show. Effects use the first one or both.
  let palette = ["#00ff66", "#0066ff"];
  let shown = {};

  const sendLook = (changes) => section.set(changes);
  const colorsFor = (count) => palette.slice(0, count);

  // -- lighting ----------------------------------------------------------------
  const preview = speakerPreview();
  const effectPicker = segmented({
    label: "Lighting effect",
    options: capabilities.effects,
    onChange: (effect) => {
      const { min_colors: least, max_colors: most } = effects.get(effect);
      const count = Math.min(most, Math.max(least, shown.colors?.length ?? 1));
      sendLook({ effect, colors: colorsFor(count) });
    },
  });
  const colorCount = segmented({
    label: "Colors",
    options: COLOR_COUNT_OPTIONS,
    onChange: (count) => sendLook({ colors: colorsFor(count) }),
  });
  const pickers = [0, 1].map((index) =>
    colorPicker({
      label: index === 0 ? "Color" : "Second color",
      onChange: (color) => {
        palette[index] = color;
        sendLook({ colors: colorsFor(Math.max(shown.colors?.length ?? 1, index + 1)) });
      },
    }),
  );
  const direction = segmented({
    label: "Direction",
    options: capabilities.directions,
    onChange: (value) => sendLook({ direction: value }),
  });
  const brightness = slider({
    label: "Brightness",
    min: 0,
    max: 100,
    format: (value) => `${value}%`,
    onChange: (value) => section.set({ brightness: value }),
  });

  const colorCountRow = row({ label: "Colors" }, colorCount);
  const colorRows = [
    row({ label: "Color" }, pickers[0]),
    row({ label: "Second color" }, pickers[1]),
  ];
  const directionRow = row({ label: "Direction" }, direction);
  const lightingCard = card(
    {
      title: "Lighting",
      note: "The rings in both speaker bases. Effects keep playing with Dendrite closed.",
      span: 12,
    },
    h(
      "div.lighting",
      {},
      preview.element,
      rows(
        row({ label: "Effect" }, effectPicker),
        colorCountRow,
        ...colorRows,
        directionRow,
        row({ label: "Brightness" }, brightness),
      ),
    ),
  );

  // -- sound -------------------------------------------------------------------
  const presets = segmented({
    label: "Equalizer preset",
    options: capabilities.eq_presets,
    onChange: (preset) => section.set({ eq_preset: preset }, { immediate: true }),
  });
  const bass = slider({
    label: "Bass",
    min: 0,
    max: capabilities.bass_max,
    onChange: (level) => section.set({ bass: level }),
  });
  const soundCard = card(
    { title: "Sound", span: 12 },
    rows(
      row(
        {
          label: "Equalizer preset",
          help: "Tuning built into the speakers. For a custom curve, use the equalizer under PC sound.",
        },
        presets,
      ),
      row(
        {
          label: "Bass",
          help: "The same level the bass knob on the right speaker turns. Move either one and the other follows.",
        },
        bass,
      ),
    ),
  );

  frame.body.append(h("div.grid", {}, lightingCard, soundCard));

  // -- state -> screen ------------------------------------------------------------
  function update(view) {
    if (!frame.setAvailability(view)) return;
    shown = view;
    firmwareChip.set(view.firmware && `Firmware ${view.firmware}`);

    const colors = view.colors ?? [];
    colors.forEach((color, index) => (palette[index] = color));
    const effect = effects.get(view.effect) ?? { min_colors: 0, max_colors: 0 };
    const adjustable = effect.max_colors > effect.min_colors;

    effectPicker.set(view.effect);
    colorCount.set(colors.length);
    colorCountRow.setHidden(!adjustable);
    colorRows.forEach((colorRow, index) => {
      colorRow.setHidden(index >= Math.min(colors.length, effect.max_colors));
      pickers[index].set(palette[index]);
    });
    direction.set(view.direction);
    directionRow.setHidden(!effect.directional);
    brightness.set(view.brightness);
    presets.set(view.eq_preset);
    bass.set(view.bass);

    preview.set({
      effect: view.effect,
      colors: colors.slice(0, effect.max_colors),
      brightness: view.brightness,
      direction: view.direction,
    });
  }

  function status(view) {
    if (view.present === false) return { text: "Not connected" };
    if (view.online === false) return { text: "Not answering", tone: "warn" };
    return { text: "Connected", tone: "good" };
  }

  return { title: capabilities.title, icon: "speakers", element: frame.element, update, status };
}
