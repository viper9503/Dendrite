// Entry point: builds the rail and the pages, then keeps them in step with
// the server.

import { applyChanges, loadPanel, watchState } from "./api.js";
import { h, svg } from "./dom.js";
import { icons } from "./icons.js";
import { Section } from "./section.js";
import { headsetPage } from "./views/headset.js";
import { soundPage } from "./views/sound.js";
import { speakersPage } from "./views/speakers.js";

// Section name -> page factory. A page is
//   { title, icon, element, update(view), status(view) -> { text, tone } }
const PAGE_FACTORIES = {
  headset: headsetPage,
  speakers: speakersPage,
  sound: soundPage,
};

const TOAST_MS = 6000;

function toast(message, tone = "bad") {
  const note = h("div.toast", { "data-tone": tone }, message);
  document.getElementById("toasts").append(note);
  setTimeout(() => note.remove(), TOAST_MS);
}

function setUpThemeToggle() {
  const button = document.getElementById("theme-toggle");
  const paint = (theme) =>
    button.replaceChildren(svg(theme === "dark" ? icons.sun : icons.moon));
  paint(window.dendriteTheme.current);
  button.addEventListener("click", () => paint(window.dendriteTheme.toggle()));
}

/**
 * Moving pictures are for someone looking at them. While the window is in
 * the background the page says so, and the stylesheets hold their
 * animations still (see the lighting preview in widgets.css).
 */
function restInBackground() {
  const update = () =>
    document.documentElement.toggleAttribute(
      "data-resting",
      document.hidden || !document.hasFocus(),
    );
  for (const type of ["focus", "blur"]) addEventListener(type, update);
  document.addEventListener("visibilitychange", update);
  update();
}

/**
 * In its own window (see launcher.py) the panel should behave like an app:
 * the shortcuts that would open browser windows or tabs do nothing. In a
 * normal tab the browser keeps them, and this handler never sees them.
 */
function actLikeAnApp() {
  if (!new URLSearchParams(location.search).has("app")) return;
  const browserShortcuts = new Set(["n", "t", "o"]);
  addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && browserShortcuts.has(event.key.toLowerCase())) {
      event.preventDefault();
    }
  });
}

async function start() {
  document.getElementById("brand").prepend(svg(icons.logo));
  setUpThemeToggle();
  restInBackground();
  actLikeAnApp();

  const main = document.getElementById("main");
  let panel;
  try {
    panel = await loadPanel();
  } catch {
    main.append(h("div.banner", {}, "Could not reach Dendrite. Start it with “dendrite gui”."));
    return;
  }
  document.getElementById("version").textContent = `v${panel.version}`;

  const offline = h(
    "div.banner",
    { hidden: true },
    "Dendrite has stopped, so changes will not reach your devices. Run “dendrite gui” again.",
  );
  main.append(offline);

  // -- pages -----------------------------------------------------------------
  const nav = document.getElementById("nav");
  nav.append(h("div.nav-label", {}, "Control"));
  const pages = new Map();
  for (const [name, capabilities] of Object.entries(panel.capabilities)) {
    const factory = PAGE_FACTORIES[name];
    if (!factory) continue;

    const dot = h("span.dot");
    const statusText = h("span");
    const section = new Section(name, {
      send: applyChanges,
      onError: toast,
      onChange: (view) => {
        page.update(view);
        const { text, tone } = page.status(view);
        statusText.textContent = text;
        dot.dataset.tone = tone ?? "";
      },
    });
    const page = factory({ capabilities, section });
    // A button, not a link: links make the browser show their address in
    // a corner of the window on hover, which an app should not do.
    const link = h(
      "button.nav-item",
      { type: "button", onclick: () => (location.hash = name) },
      h("span.nav-icon", {}, svg(icons[page.icon])),
      h("span", {}, h("div.nav-title", {}, page.title), h("div.nav-status", {}, dot, statusText)),
    );
    page.element.hidden = true;
    nav.append(link);
    main.append(page.element);
    pages.set(name, { page, link, section });
    section.receive(panel.state[name]);
  }

  // -- live updates -----------------------------------------------------------
  const focusOn = watchState(
    (state) => {
      for (const [name, { section }] of pages) section.receive(state[name]);
    },
    (connected) => (offline.hidden = connected),
  );

  // -- routing: the URL fragment names the page ---------------------------------
  const firstPresent = () =>
    [...pages.keys()].find((name) => pages.get(name).section.view.present !== false);
  const show = () => {
    const wanted = location.hash.slice(1);
    const active = pages.has(wanted) ? wanted : (firstPresent() ?? pages.keys().next().value);
    for (const [name, { page, link }] of pages) {
      page.element.hidden = name !== active;
      if (name === active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    document.title = `${pages.get(active).page.title} · Dendrite`;
    // Only the page being looked at is worth following closely.
    focusOn(document.hidden ? null : active);
  };
  addEventListener("hashchange", show);
  document.addEventListener("visibilitychange", show);
  show();
}

start();
