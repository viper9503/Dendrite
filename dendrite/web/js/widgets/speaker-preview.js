// A drawing of the two speakers whose base rings play the chosen lighting
// effect, so a change can be judged before looking at the desk.
//
// The animation itself is all CSS (widgets.css); this file only sets the
// effect name and the color, brightness and direction variables.

import { h } from "../dom.js";

function speaker(side) {
  return h(
    `div.speaker.speaker-${side}`,
    {},
    h("div.speaker-face", {}, h("div.speaker-cone")),
    h("div.speaker-stem"),
    h("div.speaker-base", {}, h("div.ring.ring-glow"), h("div.speaker-disc"), h("div.ring")),
  );
}

export function speakerPreview() {
  const element = h(
    "div.stage",
    { role: "img", "aria-label": "Preview of the speaker lighting" },
    speaker("left"),
    speaker("right"),
  );

  return {
    element,
    /**
     * @param {object} look
     * @param {string} look.effect       "off" | "static" | "breathing" | "spectrum" | "wave" ...
     * @param {string[]} [look.colors]   "#rrggbb" values the effect uses
     * @param {number} [look.brightness] 0-100
     * @param {string} [look.direction]  "left" | "right", for moving effects
     */
    set({ effect, colors = [], brightness = 100, direction = "left" }) {
      element.dataset.effect = effect ?? "off";
      element.dataset.colors = String(colors.length);
      element.dataset.direction = direction;
      element.style.setProperty("--c1", colors[0] ?? "#00ff66");
      element.style.setProperty("--c2", colors[1] ?? colors[0] ?? "#00ff66");
      // Keep a faint ring visible at low brightness so the picture still reads.
      element.style.setProperty("--level", 0.12 + 0.88 * (brightness / 100));
    },
  };
}
