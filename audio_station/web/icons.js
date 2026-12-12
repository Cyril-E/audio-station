"use strict";

const icons = {
  wave: '<path d="M3 12h2m2-4v8m5-12v16m5-13v10m4-5h1"/>',
  moon: '<path d="M20.6 14A9 9 0 0 1 10 3.4 9 9 0 1 0 20.6 14Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M10 2h4l.6 2.4 2 .9 2.1-1.2 2.2 3.6-1.8 1.8.3 2.4 2 1.6-1.3 4-2.6-.2-1.6 1.5-.3 2.5H8.4l-.3-2.5-1.6-1.5-2.6.2-1.3-4 2-1.6.3-2.4-1.8-1.8 2.2-3.6 2.1 1.2 2-.9z"/>',
  rooms: '<rect x="3" y="6" width="7" height="15" rx="1.5"/><rect x="14" y="3" width="7" height="15" rx="1.5"/><circle cx="6.5" cy="15.5" r="1.5"/><circle cx="17.5" cy="12.5" r="1.5"/><path d="M6.5 10h.01M17.5 7h.01"/>',
  home: '<path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 21v-7h6v7"/>',
  library: '<path d="M3 5h7l2 3h9v12H3z"/><path d="M7 13h10m-10 3h6"/>',
  podcast: '<circle cx="12" cy="10" r="2"/><path d="M8 15a6 6 0 1 1 8 0m-9 4a10 10 0 1 1 10 0"/><path d="m10 15 1 6h2l1-6z"/>',
  radio: '<path d="m5 7 12-4"/><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M7 11h10m-4 5h4"/><circle cx="8" cy="16" r="1"/>',
  star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2-5.5-2.9-5.5 2.9 1-6.2L3 9.6l6.2-.9z"/>',
  read: '<path d="m5 12 4 4 10-10"/>',
  unread: '<circle cx="12" cy="12" r="4.5"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  settings: '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2.5" fill="var(--icon-fill, currentColor)"/><circle cx="15" cy="17" r="2.5" fill="var(--icon-fill, currentColor)"/>',
  speaker: '<rect x="6" y="2.5" width="12" height="19" rx="2"/><circle cx="12" cy="14.5" r="3.2"/><path d="M12 7h.01"/>',
  disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M8 8a5.7 5.7 0 0 1 4-1.7m4 9.7a5.7 5.7 0 0 1-4 1.7"/>',
  airplay: '<path d="M7 17H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-3m-5-3 5 7H7z"/>',
  cast: '<path d="M3 6V4h18v15H11M3 9a10 10 0 0 1 10 10m-10-5a5 5 0 0 1 5 5m-5 0h.01"/>',
  bluetooth: '<path d="m7 7 10 10-5 5V2l5 5L7 17"/>',
  arrow: '<path d="M5 12h14m-6-6 6 6-6 6"/>',
  chevron: '<path d="m9 5 7 7-7 7"/>',
  play: '<path d="M8 5v14l11-7z" fill="currentColor" stroke-width="1.4"/>',
  pause: '<path d="M9 5v14m6-14v14" stroke-width="3.4"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor"/>',
  previous: '<path d="M6 6v12m13-12L9 12l10 6z" fill="currentColor"/>',
  next: '<path d="M18 6v12M5 6l10 6-10 6z" fill="currentColor"/>',
  shuffle: '<path d="M3 6h3c4 0 5 12 11 12h4m-4-4 4 4-4 4M3 18h3c1.5 0 2.2-1.5 3-3m5-6c1-2 2-3 4-3h3m-4-4 4 4-4 4"/>',
  repeat: '<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h14M7 22l-4-4 4-4m14-3v4a3 3 0 0 1-3 3H4"/>',
  trash: '<path d="M4 7h16M10 4h4m4 3-1 13H7L6 7m4 4v5m4-5v5"/>',
  queue: '<path d="M4 6h16M4 12h16M4 18h10m3 3 4-3-4-3z"/>',
  grip: '<path d="M9 5h.01M15 5h.01M9 12h.01M15 12h.01M9 19h.01M15 19h.01" stroke-width="3"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  volume: '<path d="M3 9h4l5-4v14l-5-4H3zm13 0a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4.5 4.5"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14-5L3 9m0-5v5h5m-4 4a8 8 0 0 0 14 5l3-3m0 5v-5h-5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  note: '<path d="M10 18V6l9-2v12M10 8l9-2"/><ellipse cx="7" cy="18" rx="3" ry="2"/><ellipse cx="16" cy="16" rx="3" ry="2"/>',
  monitor: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/>',
  video: '<rect x="3" y="5" width="18" height="14" rx="4"/><path d="m10 9 5 3-5 3z"/>',
};

const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;

function renderStationIcons(root = document) {
  for (const node of root.querySelectorAll("[data-icon]")) {
    if (Object.hasOwn(icons, node.dataset.icon)) node.innerHTML = icon(node.dataset.icon);
  }
}
