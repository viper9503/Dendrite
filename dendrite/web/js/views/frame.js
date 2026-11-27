// The frame every page shares: a heading with status chips, and the two
// messages shown instead of the controls when a device is unplugged or
// not answering.

import { h, svg } from "../dom.js";
import { icons } from "../icons.js";

function emptyState(icon, { title, text }) {
  return h("div.empty", { hidden: true }, svg(icons[icon]), h("div.empty-title", {}, title), h("p", {}, text));
}

/**
 * @param {object} options
 * @param {string} options.kicker   small label above the title
 * @param {string} options.title
 * @param {string} options.icon     icon shown in the empty states
 * @param {{title: string, text: string}} options.missing  device not plugged in
 * @param {{title: string, text: string}} [options.asleep] plugged in, not answering
 */
export function pageFrame({ kicker, title, icon, missing, asleep }) {
  const chips = h("div.page-meta");
  const body = h("div");
  const missingNote = emptyState("plug", missing);
  const asleepNote = emptyState(icon, asleep ?? missing);
  const element = h(
    "article",
    {},
    h(
      "header.page-head",
      {},
      h("div", {}, h("div.page-kicker", {}, kicker), h("h1.page-title", {}, title)),
      chips,
    ),
    missingNote,
    asleepNote,
    body,
  );

  return {
    element,
    chips,
    body,
    /** Show the controls or the right message; returns true when usable. */
    setAvailability(view) {
      const present = view.present !== false;
      const ready = present && view.online !== false;
      missingNote.hidden = present;
      asleepNote.hidden = !present || ready;
      body.hidden = !ready;
      chips.hidden = !ready;
      return ready;
    },
  };
}

/** A read-only tile for the strip at the top of a device page. */
export function tile(label, icon) {
  const value = h("div.tile-value");
  const note = h("div.tile-note");
  const extra = h("div");
  const heading = h("div.tile-label", {}, svg(icons[icon]), label);
  const element = h("div.tile", {}, heading, value, extra, note);
  return {
    element,
    value,
    note,
    extra,
    setIcon: (name) => heading.firstElementChild.replaceWith(svg(icons[name])),
  };
}
