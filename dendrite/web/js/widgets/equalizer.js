// A graphic equalizer drawn as a response curve with one handle per band.
//
// Drag a handle, or sweep across the plot to draw a whole curve in one
// stroke. Double-click a band to reset it to 0 dB. Each band is also a
// keyboard slider: arrows change it, Delete resets it.

import { clamp, h, perFrame } from "../dom.js";

const SVG_NS = "http://www.w3.org/2000/svg";
// The curve is drawn in this coordinate space and stretched to fit.
const WIDTH = 1000;
const HEIGHT = 300;
const PAD_Y = 34;

const formatHz = (hz) => (hz >= 1000 ? `${hz / 1000}k` : String(hz));
const formatDb = (db) => (db > 0 ? `+${db}` : String(db).replace("-", "−"));

function svgNode(name, attributes = {}) {
  const node = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

/**
 * Smooth path through the points that never overshoots them
 * (monotone cubic interpolation, Fritsch-Carlson).
 */
function monotonePath(points) {
  const n = points.length;
  const slopes = [];
  for (let i = 0; i < n - 1; i++) {
    slopes.push((points[i + 1].y - points[i].y) / (points[i + 1].x - points[i].x));
  }
  const tangents = [slopes[0]];
  for (let i = 1; i < n - 1; i++) {
    tangents.push(slopes[i - 1] * slopes[i] <= 0 ? 0 : (slopes[i - 1] + slopes[i]) / 2);
  }
  tangents.push(slopes[n - 2]);
  for (let i = 0; i < n - 1; i++) {
    if (slopes[i] === 0) {
      tangents[i] = tangents[i + 1] = 0;
      continue;
    }
    const a = tangents[i] / slopes[i];
    const b = tangents[i + 1] / slopes[i];
    const length = Math.hypot(a, b);
    if (length > 3) {
      tangents[i] = (3 / length) * a * slopes[i];
      tangents[i + 1] = (3 / length) * b * slopes[i];
    }
  }
  let path = `M${points[0].x},${points[0].y}`;
  for (let i = 0; i < n - 1; i++) {
    const third = (points[i + 1].x - points[i].x) / 3;
    path +=
      `C${points[i].x + third},${points[i].y + tangents[i] * third} ` +
      `${points[i + 1].x - third},${points[i + 1].y - tangents[i + 1] * third} ` +
      `${points[i + 1].x},${points[i + 1].y}`;
  }
  return path;
}

/**
 * @param {object} options
 * @param {string} options.label          accessible name for the group
 * @param {number[]} options.frequencies  band centers in Hz
 * @param {number} options.min            lowest gain in dB
 * @param {number} options.max            highest gain in dB
 * @param {number} [options.step]         gain step in dB
 * @param {(values: number[]) => void} options.onChange
 */
export function equalizer({ label, frequencies, min, max, step = 1, onChange }) {
  const count = frequencies.length;
  let values = new Array(count).fill(0);
  let dragging = false;
  let locked = false;

  // Fraction of the plot height (0 = top) at which a gain sits.
  const position = (db) => (PAD_Y + ((max - db) / (max - min)) * (HEIGHT - 2 * PAD_Y)) / HEIGHT;

  // -- static artwork: grid lines and dB labels ------------------------------
  const art = svgNode("svg", {
    class: "eq-art",
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    preserveAspectRatio: "none",
    "aria-hidden": "true",
  });
  const gridStep = max / 2;
  const scale = [];
  for (let db = max; db >= min; db -= gridStep) {
    const y = position(db) * HEIGHT;
    art.append(
      svgNode("line", { class: db === 0 ? "eq-zero" : "eq-grid", x1: 0, x2: WIDTH, y1: y, y2: y }),
    );
    const mark = h("span.eq-db.mono", {}, formatDb(db));
    mark.style.setProperty("--y", position(db));
    scale.push(mark);
  }
  const area = svgNode("path", { class: "eq-area" });
  const curve = svgNode("path", { class: "eq-curve" });
  art.append(area, curve);

  // -- one slider per band ----------------------------------------------------
  const bands = frequencies.map((hz, index) => {
    const handle = h("span.eq-handle");
    const readout = h("span.eq-value.mono");
    const band = h(
      "div.eq-band",
      {
        role: "slider",
        tabIndex: 0,
        "aria-label": `${formatHz(hz)}Hz`,
        "aria-valuemin": min,
        "aria-valuemax": max,
        "aria-orientation": "vertical",
        onkeydown: (event) => onKey(event, index),
      },
      handle,
      readout,
    );
    return { band, readout };
  });

  const plot = h(
    "div.eq-plot",
    {},
    art,
    scale,
    h(
      "div.eq-bands",
      {
        onpointerdown: (event) => {
          if (event.button !== 0 || locked) return;
          dragging = true;
          event.currentTarget.setPointerCapture(event.pointerId);
          drag(event);
        },
        onpointermove: (event) => dragging && drag(event),
        onpointerup: () => (dragging = false),
        onpointercancel: () => (dragging = false),
        // Handled here rather than on the band: pointer capture sends the
        // clicks of a double-click to this element.
        ondblclick: (event) => change(bandAt(event), 0),
      },
      bands.map(({ band }) => band),
    ),
  );
  const element = h(
    "div.eq",
    { role: "group", "aria-label": label },
    plot,
    h("div.eq-axis.mono", { "aria-hidden": "true" }, frequencies.map((hz) => h("span", {}, formatHz(hz)))),
  );
  element.style.setProperty("--bands", count);

  // -- drawing ---------------------------------------------------------------
  const draw = perFrame(() => {
    const points = values.map((db, index) => ({
      x: ((index + 0.5) / count) * WIDTH,
      y: position(db) * HEIGHT,
    }));
    // Run the curve flat out to both edges of the plot.
    const full = [{ x: 0, y: points[0].y }, ...points, { x: WIDTH, y: points[count - 1].y }];
    const path = monotonePath(full);
    const zero = position(0) * HEIGHT;
    curve.setAttribute("d", path);
    area.setAttribute("d", `${path}L${WIDTH},${zero}L0,${zero}Z`);
    bands.forEach(({ band, readout }, index) => {
      const db = values[index];
      band.style.setProperty("--y", position(db));
      band.setAttribute("aria-valuenow", db);
      band.setAttribute("aria-valuetext", `${formatDb(db)} dB`);
      band.toggleAttribute("data-high", position(db) < 0.3);
      readout.textContent = formatDb(db);
    });
  });

  // -- editing ---------------------------------------------------------------
  function change(index, db) {
    const snapped = clamp(Math.round(db / step) * step, min, max);
    if (locked || snapped === values[index]) return;
    values = values.slice();
    values[index] = snapped;
    draw();
    onChange(values.slice());
  }

  /** Index of the band under the pointer. */
  function bandAt(event) {
    const box = event.currentTarget.getBoundingClientRect();
    return clamp(Math.floor(((event.clientX - box.left) / box.width) * count), 0, count - 1);
  }

  function drag(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const index = bandAt(event);
    const y = ((event.clientY - box.top) / box.height) * HEIGHT;
    const db = max - ((y - PAD_Y) / (HEIGHT - 2 * PAD_Y)) * (max - min);
    bands[index].band.focus({ preventScroll: true });
    change(index, db);
  }

  function onKey(event, index) {
    const current = values[index];
    const moves = {
      ArrowUp: current + step,
      ArrowDown: current - step,
      PageUp: current + 3 * step,
      PageDown: current - 3 * step,
      Home: max,
      End: min,
      Delete: 0,
      Backspace: 0,
    };
    if (event.key in moves) {
      event.preventDefault();
      change(index, moves[event.key]);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const next = clamp(index + (event.key === "ArrowLeft" ? -1 : 1), 0, count - 1);
      bands[next].band.focus();
    }
  }

  draw();
  return {
    element,
    /** Show values from the server. Ignored mid-drag so the handle stays put. */
    set(next) {
      if (dragging || !Array.isArray(next) || next.length !== count) return;
      if (next.every((db, index) => db === values[index])) return;
      values = next.slice();
      draw();
    },
    /** Lock the curve while its values are not known to be current. */
    setDisabled(flag) {
      locked = flag;
      dragging = dragging && !flag;
      element.setAttribute("aria-disabled", String(flag));
    },
  };
}
