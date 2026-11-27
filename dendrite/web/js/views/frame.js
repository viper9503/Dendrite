// The frame every page shares: a heading with status chips, and the two
// messages shown instead of the controls when a device is unplugged or
// not answering.

import { h, svg } from "../dom.js";
import { icons } from "../icons.js";

function emptyState(icon) {
  const title = h("div.empty-title");
  const text = h("p");
  const element = h("div.empty", { hidden: true }, svg(icons[icon]), title, text);
  return {
    element,
    show(message) {
      element.hidden = !message;
      title.textContent = message?.title ?? "";
      text.textContent = message?.text ?? "";
    },
  };
}

/**
 * @param {object} options
 * @param {string} options.kicker   small label above the title
 * @param {string} options.title
 * @param {string} options.icon     icon shown in the empty states
 * @param {{title: string, text: string}} options.missing  device not plugged in
 * @param {{title: string, text: string}} [options.asleep] plugged in, not answering
 * @param {string} options.trouble  title used when the server reports a problem
 */
export function pageFrame({ kicker, title, icon, missing, asleep, trouble }) {
  const chips = h("div.page-meta");
  const body = h("div");
  const note = emptyState(icon);
  const element = h(
    "article",
    {},
    h(
      "header.page-head",
      {},
      h("div", {}, h("div.page-kicker", {}, kicker), h("h1.page-title", {}, title)),
      chips,
    ),
    note.element,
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
      // A problem reported by the server (no permission, a failing tool)
      // is shown as it is: it says more than "not connected" would.
      if (ready) note.show(null);
      else if (view.problem) note.show({ title: trouble, text: view.problem });
      else note.show(present ? (asleep ?? missing) : missing);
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
