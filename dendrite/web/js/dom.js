// Tiny DOM helpers. No framework: views build their elements once and then
// update them in place when state changes.

/**
 * Create an element.
 *
 *   h("button.button.primary", { type: "button", onclick: save }, "Save")
 *
 * `spec` is a tag name followed by optional .classes. Props that exist on
 * the element are assigned as properties, everything else (aria-*, data-*,
 * ...) becomes an attribute. Null and undefined props are skipped, as are
 * null, undefined and false children, so both can be written conditionally.
 */
export function h(spec, props = {}, ...children) {
  const [tag, ...classes] = spec.split(".");
  const element = document.createElement(tag || "div");
  if (classes.length) element.className = classes.join(" ");
  for (const [key, value] of Object.entries(props)) {
    if (value == null) continue;
    if (key.startsWith("on")) {
      element.addEventListener(key.slice(2), value);
    } else if (key in element) {
      element[key] = value;
    } else if (value !== false) {
      element.setAttribute(key, value === true ? "" : value);
    }
  }
  element.append(...children.flat().filter((c) => c != null && c !== false));
  return element;
}

/** Turn a static SVG string from icons.js into an element. */
export function svg(markup) {
  const template = document.createElement("template");
  template.innerHTML = markup.trim();
  return template.content.firstElementChild;
}

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/** Run `fn` at most once per animation frame, with the latest arguments. */
export function perFrame(fn) {
  let queued = null;
  return (...args) => {
    if (queued === null) {
      requestAnimationFrame(() => {
        const latest = queued;
        queued = null;
        fn(...latest);
      });
    }
    queued = args;
  };
}
