// Loaded as a classic script in <head> so the theme is set before first
// paint. The choice is "system" until the user picks light or dark.

(() => {
  const KEY = "dendrite.theme";
  const system = matchMedia("(prefers-color-scheme: light)");

  const saved = () => {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null; // storage can be unavailable; fall back to the system
    }
  };
  const resolved = () => saved() ?? (system.matches ? "light" : "dark");
  const apply = () => (document.documentElement.dataset.theme = resolved());

  apply();
  system.addEventListener("change", apply);

  window.dendriteTheme = {
    get current() {
      return resolved();
    },
    toggle() {
      const next = resolved() === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(KEY, next);
      } catch {
        // not remembered, but still applied for this session
      }
      document.documentElement.dataset.theme = next;
      return next;
    },
  };
})();
