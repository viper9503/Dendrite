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
 */
export function watchState(onState, onLink) {
  const stream = new EventSource("/api/events");
  stream.addEventListener("state", (event) => onState(JSON.parse(event.data)));
  stream.addEventListener("open", () => onLink(true));
  stream.addEventListener("error", () => onLink(false));
  return () => stream.close();
}
