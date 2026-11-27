// One Section per part of the panel ("headset", "speakers", "sound").
//
// It holds the last state the server reported and layers the user's unsent
// edits on top, so a control never jumps back to an older value while its
// change is still on the way to the device.

const SEND_DELAY_MS = 180;

export class Section {
  /**
   * @param {string} name       section name, as used by the API
   * @param {object} options
   * @param {(name: string, changes: object) => Promise<object>} options.send
   * @param {(view: object) => void} options.onChange  called with the state to show
   * @param {(message: string) => void} options.onError
   */
  constructor(name, { send, onChange, onError }) {
    this.name = name;
    this.send = send;
    this.onChange = onChange;
    this.onError = onError;
    this.server = {};
    this.pending = {}; // edited, not sent yet
    this.sending = null; // sent, not answered yet
    this.timer = null;
  }

  /** What the UI should show: server state with local edits on top. */
  get view() {
    return { ...this.server, ...this.sending, ...this.pending };
  }

  /** True while a change to `key` has not been confirmed by the server. */
  isPending(key) {
    return key in this.pending || (this.sending !== null && key in this.sending);
  }

  /** New state from the server (pushed, or the reply to a change). */
  receive(state) {
    this.server = state || {};
    this.onChange(this.view);
  }

  /**
   * The user changed something. Shown at once, sent after a short pause so
   * that dragging a slider does not flood the device.
   */
  set(changes, { immediate = false } = {}) {
    Object.assign(this.pending, changes);
    this.onChange(this.view);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), immediate ? 0 : SEND_DELAY_MS);
  }

  async flush() {
    if (this.sending || !Object.keys(this.pending).length) return;
    this.sending = this.pending;
    this.pending = {};
    try {
      this.server = await this.send(this.name, this.sending);
    } catch (error) {
      if (error.state) this.server = error.state;
      this.onError(error.message);
    } finally {
      this.sending = null;
      this.onChange(this.view);
      this.flush(); // anything edited while we were waiting
    }
  }
}
