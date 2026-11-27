// Inline SVG icons, drawn on a 24px grid with a 1.75px stroke.

const stroke = (body, viewBox = "0 0 24 24") =>
  `<svg viewBox="${viewBox}" fill="none" stroke="currentColor" stroke-width="1.75" ` +
  `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

export const icons = {
  // The mark: a cell body with branching dendrites.
  logo: stroke(
    '<path d="M16 28.5V18"/><path d="M16 18 8.5 11"/><path d="M16 18l7.5-7"/>' +
      '<path d="M8.5 11V4.5"/><path d="M8.5 11 3.5 9.5"/>' +
      '<path d="M23.5 11V4.5"/><path d="M23.5 11l5-1.5"/>' +
      '<circle cx="16" cy="18" r="2.6" fill="currentColor" stroke="none"/>',
    "0 0 32 32",
  ),
  headset: stroke(
    '<path d="M4 14.5V12a8 8 0 0 1 16 0v2.5"/>' +
      '<rect x="2.75" y="13.5" width="4.5" height="7" rx="2"/>' +
      '<rect x="16.75" y="13.5" width="4.5" height="7" rx="2"/>' +
      '<path d="M19 20.5c0 1.4-1.6 2-4 2h-1.5"/>',
  ),
  speakers: stroke(
    '<circle cx="6.5" cy="9" r="4"/><circle cx="6.5" cy="9" r="1.2"/>' +
      '<path d="M6.5 13v4.5"/><path d="M3 19.5h7"/>' +
      '<circle cx="17.5" cy="9" r="4"/><circle cx="17.5" cy="9" r="1.2"/>' +
      '<path d="M17.5 13v4.5"/><path d="M14 19.5h7"/>',
  ),
  waveform: stroke(
    '<path d="M3 12h2"/><path d="M7.5 7v10"/><path d="M12 3.5v17"/>' +
      '<path d="M16.5 8v8"/><path d="M19 12h2"/>',
  ),
  sun: stroke(
    '<circle cx="12" cy="12" r="3.75"/>' +
      '<path d="M12 2.75v2M12 19.25v2M2.75 12h2M19.25 12h2M5.5 5.5l1.4 1.4M17.1 17.1l1.4 1.4M5.5 18.5l1.4-1.4M17.1 6.9l1.4-1.4"/>',
  ),
  moon: stroke('<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"/>'),
  bolt: stroke('<path d="M13 2.75 5.5 13.5H11l-1 7.75L17.5 10.5H12l1-7.75Z"/>'),
  mic: stroke(
    '<rect x="9" y="3" width="6" height="11" rx="3"/>' +
      '<path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/>',
  ),
  micOff: stroke(
    '<path d="M9 9V6a3 3 0 0 1 5.6-1.5"/><path d="M15 10.5V11a3 3 0 0 1-4.7 2.5"/>' +
      '<path d="M5.5 11.5a6.5 6.5 0 0 0 10.4 5.2"/><path d="M18.3 13.2c.1-.5.2-1.1.2-1.7"/>' +
      '<path d="M12 18v3"/><path d="M4 4l16 16"/>',
  ),
  reset: stroke('<path d="M4 9a8 8 0 1 1-.9 5.5"/><path d="M4 4v5h5"/>'),
  plug: stroke(
    '<path d="M9 3v5M15 3v5"/><path d="M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0V8Z"/>' +
      '<path d="M12 17v4"/>',
  ),
};
