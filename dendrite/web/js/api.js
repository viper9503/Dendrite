// Talks to the local Dendrite server (see dendrite/server.py).

export class ApiError extends Error {
  /** `state` is the section's real state after the failed change, if known. */
  constructor(message, state) {
    super(message);
    this.state = state;
  }
}

/** Version, capabilities and the current state, in one request. */
export async function loadPanel() {
  const reply = await fetch("/api/panel");
  if (!reply.ok) throw new ApiError(`Server answered ${reply.status}`);
  return reply.json();
}

/** Apply `changes` to a section and resolve with its new state. */
export async function applyChanges(section, changes) {
  let reply;
  try {
    reply = await fetch(`/api/${section}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(changes),
    });
  } catch {
    throw new ApiError("Dendrite is not running any more.");
  }
  const body = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    throw new ApiError(body.error || `Server answered ${reply.status}`, body.state);
  }
  return body.state;
}

/**
 * Follow state changes pushed by the server.
 * `onState(state)` gets the whole state; `onLink(connected)` reports whether
 * the stream is up. The browser reconnects by itself.
 *
 * Returns a function to call with the section that is on screen (or null
 * when the page is hidden). The server checks that section's knobs and
 * buttons several times a second, and the others only now and then.
 */
export function watchState(onState, onLink) {
  let stream = null;
  let watching;
  return function focusOn(section) {
    if (stream && section === watching) return;
    watching = section;
    stream?.close();
    stream = new EventSource(`/api/events?focus=${encodeURIComponent(section ?? "")}`);
    stream.addEventListener("state", (event) => onState(JSON.parse(event.data)));
    stream.addEventListener("open", () => onLink(true));
    stream.addEventListener("error", () => onLink(false));
  };
}
