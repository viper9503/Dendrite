// Form controls and layout pieces. Every control is a plain object:
//
//   { element, set(value), setDisabled(flag) }
//
// set() only changes what is shown; it never fires the change callback, so
// views can push server state into controls without causing a feedback loop.

import { h } from "./dom.js";

/** An on/off switch. */
export function toggle({ label, onChange }) {
  const element = h("button.switch", {
    type: "button",
    role: "switch",
    "aria-label": label,
    "aria-checked": "false",
    onclick: () => {
      const next = element.getAttribute("aria-checked") !== "true";
      element.setAttribute("aria-checked", String(next));
      onChange(next);
    },
  });
  return {
    element,
    set: (value) => element.setAttribute("aria-checked", String(Boolean(value))),
    setDisabled: (flag) => (element.disabled = flag),
  };
}

/** A horizontal slider with a value readout. */
export function slider({ label, min, max, step = 1, format = String, onChange }) {
  const input = h("input", { type: "range", min, max, step, "aria-label": label });
  const readout = h("span.slider-value.mono");
  const paint = () => {
    const share = (input.value - min) / (max - min);
    input.style.setProperty("--fill", `${share * 100}%`);
    readout.textContent = format(Number(input.value));
  };
  input.addEventListener("input", () => {
    paint();
    onChange(Number(input.value));
  });
  paint();
  return {
    element: h("div.slider", {}, input, readout),
    set: (value) => {
      if (value == null || Number(input.value) === value) return;
      input.value = value;
      paint();
    },
    setDisabled: (flag) => (input.disabled = flag),
  };
}

/** A row of mutually exclusive buttons. `options` is [{ value, label }]. */
export function segmented({ label, options, onChange }) {
  const buttons = new Map();
  const select = (value) => {
    for (const [key, button] of buttons) {
      const active = key === value;
      button.setAttribute("aria-checked", String(active));
      button.tabIndex = active || (value == null && key === options[0].value) ? 0 : -1;
    }
  };
  const element = h("div.segmented", { role: "radiogroup", "aria-label": label });
  for (const option of options) {
    const button = h(
      "button",
      {
        type: "button",
        role: "radio",
        title: option.hint,
        onclick: () => {
          select(option.value);
          onChange(option.value);
        },
      },
      option.label,
    );
    buttons.set(option.value, button);
    element.append(button);
  }
  // Arrow keys move through the group, as in a native radio group.
  element.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const list = [...buttons.values()];
    const next = list[(list.indexOf(document.activeElement) + step + list.length) % list.length];
    next.focus();
    next.click();
  });
  select(null);
  return {
    element,
    set: select,
    setDisabled: (flag) => buttons.forEach((button) => (button.disabled = flag)),
  };
}

/** A native drop-down. `options` is [{ value, label }] and can be replaced. */
export function select({ label, options = [], onChange }) {
  const element = h("select.select", {
    "aria-label": label,
    onchange: () => onChange(element.value),
  });
  let shown = "";
  const setOptions = (list) => {
    const signature = JSON.stringify(list);
    if (signature === shown) return;
    shown = signature;
    const current = element.value;
    element.replaceChildren(
      ...list.map((option) => h("option", { value: option.value }, option.label)),
    );
    element.value = current;
  };
  setOptions(options);
  return {
    element,
    setOptions,
    set: (value) => {
      if (value != null) element.value = value;
    },
    setDisabled: (flag) => (element.disabled = flag),
  };
}

const PALETTE = [
  { color: "#ff3b30", name: "Red" },
  { color: "#ff9500", name: "Orange" },
  { color: "#ffd60a", name: "Yellow" },
  { color: "#34c759", name: "Green" },
  { color: "#00e5c8", name: "Teal" },
  { color: "#0a84ff", name: "Blue" },
  { color: "#5e5ce6", name: "Indigo" },
  { color: "#bf5af2", name: "Purple" },
  { color: "#ff2d92", name: "Pink" },
  { color: "#ffffff", name: "White" },
];

/** Preset swatches plus the browser's own color picker. Values are "#rrggbb". */
export function colorPicker({ label, onChange }) {
  const swatches = PALETTE.map(({ color, name }) => {
    const button = h("button.swatch", {
      type: "button",
      role: "radio",
      title: name,
      "aria-label": name,
      "data-color": color,
      onclick: () => choose(color),
    });
    button.style.setProperty("--swatch", color);
    return button;
  });
  const native = h("input", {
    type: "color",
    "aria-label": `${label}: custom color`,
    oninput: () => choose(native.value),
  });
  const show = (color) => {
    if (!color) return;
    const normal = color.toLowerCase();
    swatches.forEach((button) =>
      button.setAttribute("aria-checked", String(button.dataset.color === normal)),
    );
    native.value = normal;
  };
  const choose = (color) => {
    show(color);
    onChange(color.toLowerCase());
  };
  const element = h(
    "div.swatches",
    { role: "radiogroup", "aria-label": label },
    swatches,
    h("span.swatch.swatch-custom", { title: "Custom color" }, native),
  );
  return {
    element,
    set: show,
    setDisabled: (flag) => {
      swatches.forEach((button) => (button.disabled = flag));
      native.disabled = flag;
    },
  };
}

/** A labeled setting: text on the left, control(s) on the right. */
export function row({ label, help, stacked = false }, ...controls) {
  const element = h(
    stacked ? "div.row.stacked" : "div.row",
    {},
    h("div", {}, h("div.row-label", {}, label), help && h("div.row-help", {}, help)),
    h("div.row-control", {}, controls.map((control) => control.element ?? control)),
  );
  return {
    element,
    setDisabled: (flag) => element.setAttribute("aria-disabled", String(flag)),
    setHidden: (flag) => (element.hidden = flag),
  };
}

/** A titled card. `span` is its width on the 12-column grid. */
export function card({ title, note, span = 12, action }, ...body) {
  return h(
    `section.card.span-${span}`,
    {},
    h(
      "header.card-head",
      {},
      h("div", {}, h("h2.card-title", {}, title), note && h("p.card-note", {}, note)),
      action?.element ?? action,
    ),
    body.map((item) => item?.element ?? item),
  );
}

export function rows(...items) {
  return h("div.rows", {}, items.map((item) => item.element ?? item));
}

/** A small status pill. tone: "good" | "warn" | "bad" | undefined. */
export function chip() {
  const element = h("span.chip");
  return {
    element,
    set: (text, tone) => {
      element.hidden = !text;
      element.textContent = text ?? "";
      if (tone) element.dataset.tone = tone;
      else delete element.dataset.tone;
    },
  };
}
