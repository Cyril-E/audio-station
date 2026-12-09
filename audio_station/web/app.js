"use strict";

const icons = {
  wave: '<path d="M3 12h2m2-4v8m5-12v16m5-13v10m4-5h1"/>',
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

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const text = (selector, value) => { $(selector).textContent = value; };
const escape = (value = "") => String(value).replace(/[&<>"']/g, (char) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
const timeText = (seconds) => {
  const value = Math.max(0, Math.floor(seconds || 0));
  const minutes = Math.floor(value / 60);
  return `${minutes}:${String(value % 60).padStart(2, "0")}`;
};
const isRemoteSource = (source) => ["airplay", "web", "bluetooth", "ytcast", "sync"].includes(source);
const appearanceKey = "audio-station-appearance";
const appearanceModes = ["system", "light", "dark"];
const appearancePalettes = ["maison", "forest", "ocean", "plum", "sunset"];
const systemAppearance = window.matchMedia?.("(prefers-color-scheme: dark)");

function validateAppearance(value) {
  return appearanceModes.includes(value?.mode) && appearancePalettes.includes(value?.palette);
}

function loadAppearance() {
  try {
    const stored = JSON.parse(localStorage.getItem(appearanceKey));
    if (validateAppearance(stored)) return stored;
  } catch {
    // The system preference also works when browser storage is unavailable.
  }
  return { mode: "system", palette: "maison" };
}

let appearance = loadAppearance();

function readAppearance() {
  return { mode: appearance.mode, palette: appearance.palette };
}

function renderAppearance() {
  const { mode, palette } = appearance;
  const root = document.documentElement;
  root.dataset.mode = mode === "system" ? (systemAppearance?.matches ? "dark" : "light") : mode;
  root.dataset.palette = palette;
  const form = $("#appearance-form");
  form.elements.mode.value = mode;
  form.elements.palette.value = palette;
  $('meta[name="theme-color"]').content = getComputedStyle(root).getPropertyValue("--deep").trim();
}

function setAppearance(value) {
  if (!validateAppearance(value)) return false;
  appearance = { mode: value.mode, palette: value.palette };
  try { localStorage.setItem(appearanceKey, JSON.stringify(appearance)); } catch {}
  renderAppearance();
  return true;
}

const providers = {
  youtube: { name: "YouTube", url: "https://www.youtube.com/", hosts: ["www.youtube.com", "youtube.com", "youtu.be"], icon: "video", tint: "rose", caption: "Vidéos et playlists dans le lecteur officiel." },
  "youtube-music": { name: "YouTube Music", url: "https://music.youtube.com/", hosts: ["music.youtube.com"], icon: "disc", tint: "sand", caption: "Votre bibliothèque et vos playlists après connexion." },
  "apple-music": { name: "Apple Music", url: "https://music.apple.com/fr/browse", hosts: ["music.apple.com"], icon: "note", tint: "lavender", caption: "Lecture avec abonnement et navigateur compatible." },
};
const pages = {
  overview: ["À l’écoute", "Pilotez la musique de votre pièce."],
  "multi-stations": ["Toutes les stations", "Consultez et pilotez la lecture de chaque pièce."],
  library: ["Bibliothèques", "Parcourez vos dossiers et serveurs audio."],
  podcasts: ["Podcasts", "Trouvez une émission et écoutez-la sur la station."],
  radios: ["Radios", "Écoutez des stations en direct sur le Raspberry Pi."],
  services: ["Services", "Ouvrez vos playlists dans les lecteurs officiels."],
  settings: ["Réglages", "Configurez cette station audio."],
};
let state = null;
let activePage = "";
let stationTabName = document.title;
let queueSignature = "";
const queuePageSize = 200;
let queueShown = queuePageSize;
let queueExtra = null;
let queuePageAttempt = null;
let queuePageLoading = false;
let queueDrag = null;
let movingQueue = false;
let artKey = "";
let settingsDirty = false;
let toastTimer;
let requests = 0;
let pending = 0;
let changingBluetooth = false;
let changingYtcast = false;
let ytcastError = "";
let bluetoothError = "";
let bluetoothDevicesReading = false;
let bluetoothDeviceRemoving = false;
let bluetoothDevicesRevision = 0;
let bluetoothDevicesSignature = null;
let libraryVersion = 0;
let podcastVersion = 0;
let library = { path: "", query: "", offset: 0, rows: [], directories: [] };
const importDirectory = "audio-station-imports";
let localUploadBusy = false;
let localLibraryRefresh = "";
let localLibraryRevision = null;
let importFilesRequest = 0;
let importFilesOffset = 0;
let importRemoval = null;
let podcast = { feed: "", data: null, visible: 25 };
let podcastOverviewRequest = 0;
let podcastOverviewRevision = null;
let podcastOverviewPending = false;
let podcastUpdating = false;
let podcastFavoritesSignature = "";
let radioFavorites = [];
let radioResults = [];
const radioPageSize = 30;
let radioVisible = radioPageSize;
let radioSearchRequest = 0;
let radioFavoritesRequest = 0;
let radioPlayRequest = 0;
let radioLoaded = false;
let radioLoading = false;
let radioSaving = false;
let radioPlaying = false;
let networkLibraries = [];
let dlnaLibraries = [];
let discoveredDlna = [];
let networkBusy = false;
let dlnaBusy = false;
let dlnaBatchBusy = false;
let dlnaRequest = 0;
let dlnaBrowse = { source: "", trail: [{ id: "0", name: "Bibliothèque" }], rows: [], nextOffset: null };
let session = null;
let checkingSession = false;
let outputInfo = null;
let airplayOutputDraft = null;
let airplayOutputSignature = "";
let airplayOutputBusy = false;
let airplayOutputError = "";
let matterBusy = false;
let matterChoices = "";
let outputBusy = false;
let releaseInfo = null;
let updateBusy = false;
let restartBusy = false;
let updateRequest = 0;
let lastUpdateCheck = -Infinity;
const updateCheckInterval = 3 * 60 * 1000;
let backupBusy = false;
let mcpBusy = false;
let playerApiRevision = 0;
let smbRevision = 0;
let smbBusy = false;
let smbInfo = null;
let receiveCode = "";
let receiveStatus = "idle";
let receiveOfferId = null;
let shareAvailable = false;
let shareReading = false;
let shareBusy = false;
let shareRevision = 0;
let shareDestination = null;
const editing = new Set();

function toast(message, error = false) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, error ? 6500 : 2800);
}

async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Audio-Station": "1" },
    body: JSON.stringify(data),
  };
  const response = await fetch(path, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    if ((!path.startsWith("/api/auth/") && response.status === 401) ||
        ["setup_required", "account_already_configured"].includes(result.code)) {
      checkSession();
    }
    throw new Error(result.error || "La station ne répond pas.");
  }
  return result;
}

function canUseStation() {
  return Boolean(session?.authenticated);
}

function displayError(selector, message) {
  const node = $(selector);
  node.textContent = message;
  node.hidden = !message;
}

function renderTabTitle() {
  stationTabName = state?.name ?? stationTabName;
  const page = canUseStation() && activePage !== "overview" ? pages[activePage]?.[0] : "";
  const title = page ? `${stationTabName} · ${page}` : stationTabName;
  if (document.title !== title) document.title = title;
}

function applySession(result) {
  const previouslyOpen = canUseStation();
  const previousUsername = session?.username;
  session = result;
  const open = canUseStation();
  multiStation.setAccess(open && result.multiStation);
  $("#auth-screen").hidden = open;
  $$("[data-session-only]").forEach((node) => { node.hidden = !open; });
  $("#account-settings").hidden = Boolean(result.demo);
  $("#auth-retry").hidden = true;
  const login = $("#login-form");
  login.hidden = open || result.setupRequired;
  $("#setup-form").hidden = open || !result.setupRequired;
  $("#remember-session").checked = Boolean(result.remember);
  if (open && !result.demo) {
    const accountName = $("#account-form").elements.username;
    if (!previouslyOpen || previousUsername !== result.username || !accountName.value) {
      accountName.value = result.username;
    }
    login.elements.username.value = result.username;
  }
  displayError("#auth-error", "");
  if (!open) {
    $$("dialog[open]").forEach((dialog) => dialog.close());
    state = null;
    audioTools.render(null);
    renderTabTitle();
    queueShown = queuePageSize;
    queueExtra = null;
    queuePageAttempt = null;
    $("#mcp-token").value = "";
    $("#mcp-token-field").hidden = true;
    resetPlayerApi();
    resetSmbShare();
    $("#player-api-devices").replaceChildren();
    bluetoothDevicesRevision++;
    bluetoothDevicesSignature = null;
    $("#bluetooth-devices").replaceChildren();
    text("#bluetooth-devices-status", "");
    $("#station-peers").replaceChildren();
    shareRevision++;
    renderShareStatus({ status: "idle", available: false });
    displayError("#station-share-sent", "");
    displayError("#share-receive-feedback", "");
    displayError("#share-receive-error", "");
    $("#mini-player").hidden = true;
    settingsDirty = false;
    outputInfo = releaseInfo = null;
    airplayOutputDraft = null;
    airplayOutputError = "";
    $("#matter-pin").value = "";
    updateRequest++;
    updateBusy = false;
    lastUpdateCheck = -Infinity;
    text("#update-status", "");
    renderUpdate();
    renderRestart();
    networkLibraries = dlnaLibraries = discoveredDlna = [];
    libraryVersion++;
    library = { path: "", query: "", offset: 0, rows: [], directories: [] };
    $("#library-search input").value = "";
    importFilesRequest++;
    $("#local-file-manager").open = false;
    $("#local-file-results").replaceChildren();
    localLibraryRefresh = "";
    localLibraryRevision = null;
    podcastVersion++;
    podcastOverviewRequest++;
    podcastOverviewRevision = null;
    podcastFavoritesSignature = "";
    podcast = { feed: "", data: null, visible: 25 };
    $("#podcast-favorite-list").replaceChildren();
    $("#podcast-results").innerHTML = '<p class="empty-message">Recherchez une émission ou ouvrez son flux RSS pour afficher les épisodes.</p>';
    $("#podcast-more").hidden = true;
    resetRadios();
    dlnaRequest++;
    dlnaBrowse = { source: "", trail: [{ id: "0", name: "Bibliothèque" }], rows: [], nextOffset: null };
    $("#network-library-form [name=password]").value = "";
    text("#dlna-discovery-status", "");
    requests++;
    text("#auth-title", result.setupRequired ? "Configurer la station" : "Connexion");
    $("#auth-detail").hidden = !result.setupRequired;
    text("#auth-detail", result.setupRequired ? "Choisissez votre identifiant et un mot de passe d’au moins 8 caractères." : "");
  } else if (!previouslyOpen) {
    activePage = "";
    navigate();
    refresh();
    if (!result.demo && activePage !== "settings") inspectUpdate();
  }
}

async function checkSession() {
  if (checkingSession) return;
  checkingSession = true;
  try {
    applySession(await api("/api/auth/session"));
  } catch (error) {
    if (!canUseStation()) {
      displayError("#auth-error", error.message);
      $("#auth-detail").hidden = false;
      text("#auth-detail", "Impossible d’accéder à la station.");
      $("#auth-retry").hidden = false;
    }
  } finally {
    checkingSession = false;
  }
}

async function submitAuth(form, path, data, errorSelector) {
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  displayError(errorSelector, "");
  try {
    const result = await api(path, data);
    form.reset();
    applySession(result);
    return true;
  } catch (error) {
    displayError(errorSelector, error.message);
    return false;
  } finally {
    button.disabled = false;
  }
}

async function logout() {
  try {
    applySession(await api("/api/auth/logout", {}));
    $("#account-form").reset();
    $("#setup-form").reset();
  } catch (error) {
    toast(error.message, true);
  }
}

function renderOutputs() {
  const select = $("#audio-output");
  $("#outputs-form").hidden = state?.localAudio === false;
  select.disabled = !outputInfo?.available || !outputInfo.outputs.length || outputBusy;
  $("#apply-output").disabled = select.disabled || !select.value ||
    (select.value === outputInfo.current && !state?.airplayOutput?.selected.length);
  $("#refresh-outputs").disabled = outputBusy;
  const mixer = $("#hardware-mixer-form");
  mixer.hidden = !outputInfo?.mixer || select.value !== outputInfo.current;
  for (const field of mixer.elements) field.disabled = outputBusy;
}

function displayHardwareMixer(mixer) {
  const form = $("#hardware-mixer-form");
  $("#hardware-volume-field").hidden = mixer?.volume == null;
  $("#hardware-mute-field").hidden = mixer?.muted == null;
  if (mixer?.volume != null) {
    form.elements.volume.value = String(mixer.volume);
    fill(form.elements.volume);
    text("#hardware-volume-value", `${mixer.volume} %`);
  }
  form.elements.muted.checked = Boolean(mixer?.muted);
}

function displayOutputs(result) {
  outputInfo = result;
  const select = $("#audio-output");
  select.replaceChildren(...(result.outputs.length
    ? result.outputs.map((item) => new Option(item.label, item.id))
    : [new Option("Aucune sortie détectée", "")]));
  if (result.current) select.value = result.current;
  text("#outputs-status", result.error || "");
  text("#hardware-mixer-status", "");
  displayHardwareMixer(result.mixer);
  renderOutputs();
}

async function detectOutputs(device) {
  if (outputBusy) return;
  outputBusy = true;
  renderOutputs();
  text("#outputs-status", device === undefined ? "Détection des sorties…" : "Changement de sortie…");
  try {
    const result = await api("/api/outputs", device === undefined ? undefined : { device });
    if (!canUseStation()) return;
    displayOutputs(result);
    if (device !== undefined) {
      toast("Sortie audio sélectionnée.");
      refresh();
    }
  } catch (error) {
    text("#outputs-status", error.message);
  } finally {
    outputBusy = false;
    renderOutputs();
  }
}

async function saveHardwareMixer(event) {
  event.preventDefault();
  if (outputBusy || !outputInfo?.mixer) return;
  const { current, mixer } = outputInfo;
  const fields = event.currentTarget.elements;
  const data = { device: current };
  if (mixer.volume != null && Number(fields.volume.value) !== mixer.volume) data.volume = Number(fields.volume.value);
  if (mixer.muted != null && fields.muted.checked !== mixer.muted) data.muted = fields.muted.checked;
  if (Object.keys(data).length === 1) return;

  outputBusy = true;
  renderOutputs();
  text("#hardware-mixer-status", "Application du réglage…");
  try {
    const result = await api("/api/outputs/mixer", data);
    if (!canUseStation() || outputInfo?.current !== current) return;
    outputInfo.mixer = result;
    displayHardwareMixer(result);
    text("#hardware-mixer-status", "Réglage enregistré pour cette sortie.");
  } catch (error) {
    text("#hardware-mixer-status", error.message);
  } finally {
    outputBusy = false;
    renderOutputs();
  }
}

function renderAirplayOutput() {
  const form = $("#airplay-output-form");
  const output = state?.airplayOutput;
  form.hidden = !output;
  if (!output) return;
  const selected = new Set(output.selected);
  const desired = airplayOutputDraft ?? selected;
  const locked = isRemoteSource(state.source) || !state.mpdAvailable;
  const choices = output.outputs;
  const signature = JSON.stringify([choices, [...desired], airplayOutputBusy, locked]);
  if (signature !== airplayOutputSignature) {
    airplayOutputSignature = signature;
    const focused = document.activeElement?.dataset.airplaySpeaker;
    $("#airplay-output-choices").innerHTML = choices.map((speaker) =>
      `<label class="check-row">
        <input type="checkbox" value="${escape(speaker.id)}" data-airplay-speaker="${escape(speaker.id)}"
          ${desired.has(speaker.id) ? "checked" : ""} ${airplayOutputBusy || locked ? "disabled" : ""}>
        <span><strong>${escape(speaker.name)}</strong>
          ${speaker.needsPin || speaker.hasPassword ? "<small>Enceinte protégée</small>" : ""}
        </span>
      </label>`).join("");
    if (focused) $$("[data-airplay-speaker]").find((input) => input.value === focused)?.focus({ preventScroll: true });
  }
  const status = airplayOutputError || output.error || (output.available
    ? output.starting ? "Recherche des enceintes sur le réseau…"
      : locked ? "La sortie AirPlay 2 est disponible pour le lecteur MAP Station."
      : output.ready ? choices.length ? "Choisissez une ou plusieurs enceintes." : "Aucune enceinte AirPlay 2 détectée."
        : "Lancez la recherche des enceintes sur le réseau."
    : "Installez OwnTone sur la station pour utiliser une sortie AirPlay 2.");
  text("#airplay-output-status", status);
  $("#discover-airplay-output").hidden = !output.available;
  $("#discover-airplay-output").disabled = airplayOutputBusy || output.starting;
  $("#apply-airplay-output").hidden = !output.ready || !choices.length;
  $("#apply-airplay-output").disabled = airplayOutputBusy || locked || !desired.size ||
    (desired.size === selected.size && [...desired].every((id) => selected.has(id)));
  $("#clear-airplay-output").hidden = !selected.size;
  $("#clear-airplay-output").disabled = airplayOutputBusy || locked;
}

async function changeAirplayOutput(action, ids) {
  airplayOutputBusy = true;
  airplayOutputError = "";
  renderAirplayOutput();
  const changed = await change("/api/airplay-output", { action, ids }, "", (error) => {
    airplayOutputError = error.message;
  });
  if (changed && action === "select") airplayOutputDraft = null;
  airplayOutputBusy = false;
  renderAirplayOutput();
}

function renderMatterCasting() {
  const casting = state?.matterCasting;
  $("#matter-output").hidden = !casting?.discoverable;
  $("#matter-radio-controls").hidden = !casting?.connected;
  if (!casting?.discoverable) return;

  const select = $("#matter-destination");
  const previous = select.value;
  const signature = JSON.stringify(casting.devices);
  if (signature !== matterChoices) {
    matterChoices = signature;
    select.innerHTML = casting.devices.map((device) =>
      `<option value="${escape(device.id)}" ${device.codeSupported ? "" : "disabled"}>${escape(device.name)}${device.codeSupported ? "" : " · code indisponible"}</option>`).join("");
    if (casting.devices.some((device) => device.id === previous)) select.value = previous;
  }
  const pending = casting.pending;
  const selected = casting.devices.find((device) => device.id === select.value);
  const connected = casting.connected;
  const busy = matterBusy || !!pending;
  $("#matter-destination-field").hidden = !casting.devices.length;
  select.disabled = !casting.ready || busy || !!casting.title;
  $("#discover-matter").disabled = busy || casting.starting;
  $("#connect-matter").hidden = !casting.available || !casting.devices.length;
  $("#connect-matter").disabled = select.disabled || !selected?.codeSupported || selected?.id === connected?.id;
  $("#cancel-matter").hidden = !["connect", "pin"].includes(pending);
  $("#cancel-matter").disabled = matterBusy;
  $("#matter-pin-form").hidden = pending !== "pin";
  const pin = $("#matter-pin");
  const pinLength = casting.pinLength;
  pin.disabled = matterBusy;
  pin.maxLength = pinLength || 8;
  pin.pattern = pinLength ? `[0-9]{${pinLength}}` : "[0-9]{1,8}";
  $("#matter-pin-form button").disabled = matterBusy;
  const pinLengthHint = pinLength ? ` à ${pinLength} chiffres` : "";
  const status = casting.error || (pending === "pin" ? `Saisissez le code${pinLengthHint} s’il s’affiche sur le récepteur.`
    : pending === "connect" ? "Association Matter en cours…"
    : connected ? `Récepteur associé · ${connected.name}`
    : casting.starting ? "Démarrage du moteur Matter Casting…"
    : !casting.available ? "La détection est disponible. Installez le moteur Matter Casting pour essayer la diffusion."
    : casting.devices.length ? "Choisissez un récepteur et associez-le."
    : "Détectez les récepteurs Matter sur votre réseau.");
  text("#matter-output-status", status);
  if (connected) {
    text("#matter-radio-status", casting.error || (pending === "launch" ? "Envoi de la radio…"
      : casting.title ? `${casting.title} envoyée à ${connected.name}` : `Diffusion Matter disponible vers ${connected.name}`));
  }
  $("#matter-radio-stop").hidden = !casting.title;
  $("#matter-radio-stop").disabled = busy;
}

async function matterAction(action, data = {}) {
  if (matterBusy) return;
  matterBusy = true;
  renderMatterCasting();
  renderRadioControls();
  try {
    if (action === "radio") await change("/api/radios/cast", data);
    else await change("/api/matter-casting", { action, ...data });
  } finally {
    matterBusy = false;
    renderMatterCasting();
    renderRadioControls();
  }
}

function updateInProgress() {
  return ["queued", "installing"].includes(releaseInfo?.status);
}

function renderUpdate() {
  const version = state?.version || releaseInfo?.version;
  const latest = releaseInfo?.latest;
  const updating = updateInProgress();
  const available = Boolean(releaseInfo?.available && latest && latest !== version);
  const versionLabel = $("#app-version");
  versionLabel.textContent = version ? `v${version}` : "";
  versionLabel.hidden = !version;
  const updateLink = $("#room-update");
  const notice = updating ? "Mise à jour en cours" : available ? `v${latest} disponible` : "";
  text("#room-update-label", notice);
  updateLink.setAttribute("aria-label", available && !updating ? `Mise à jour ${notice}` : notice);
  updateLink.hidden = !notice;

  text("#installed-version", version || "—");
  text("#latest-version", latest || "—");
  const button = $("#install-update");
  button.hidden = !available || !releaseInfo.canInstall;
  button.disabled = updateBusy || updating || Boolean(state?.restart?.pending);
  button.textContent = latest ? `Installer v${latest}` : "Installer la mise à jour";
  $("#check-update").disabled = updateBusy || updating;
}

function renderRestart() {
  const { target, busy, pending, error } = state?.restart || {};
  $("#system-settings").hidden = !target;
  $("#restart-station").disabled = restartBusy || Boolean(busy) || updateBusy || updateInProgress();
  text("#restart-status", error || (pending ? "Redémarrage en cours…" : ""));
}

async function restartStation() {
  const target = state?.restart?.target;
  if (!target || $("#restart-station").disabled) return;
  const label = target === "container" ? "le conteneur de cette station" : "cette machine";
  if (!window.confirm(`Redémarrer ${label} ? La lecture sera interrompue.`)) return;
  restartBusy = true;
  renderRestart();
  try {
    const result = await api("/api/restart", {});
    if (canUseStation() && state) state.restart = result;
  } catch (error) {
    toast(error.message, true);
  } finally {
    restartBusy = false;
    renderRestart();
    renderUpdate();
  }
}

async function inspectUpdate(install = false) {
  if (updateBusy || !canUseStation()) return;
  const request = ++updateRequest;
  updateBusy = true;
  renderUpdate();
  renderRestart();
  if (!updateInProgress()) text("#update-status", install ? "Demande d’installation…" : "Vérification sur GitHub…");
  try {
    const result = await api("/api/update", install ? { version: releaseInfo.latest } : undefined);
    if (request !== updateRequest) return;
    releaseInfo = result;
    text("#update-status", releaseInfo.message ||
      (releaseInfo.available ? "Une mise à jour est disponible." : "La station est à jour."));
  } catch (error) {
    if (request === updateRequest && !updateInProgress()) text("#update-status", error.message);
  } finally {
    if (request === updateRequest) {
      updateBusy = false;
      lastUpdateCheck = performance.now();
      renderUpdate();
      renderRestart();
    }
  }
}

function setConnection(available) {
  $("#room-dot").classList.toggle("on", available);
  text("#room-status", available ? (state?.demo ? "Aperçu local" : "Station en ligne") : "Station indisponible");
}

function fill(range) {
  range.style.setProperty("--fill", `${100 * Number(range.value) / Number(range.max || 100)}%`);
}

function renderMiniPlayer(current, playback, locked) {
  const visible = current && !locked && ["playing", "paused"].includes(playback);
  $("#mini-player").hidden = !visible;
  if (!visible) return;

  const title = $("#mini-title");
  const artist = $("#mini-artist");
  const radioSubtitle = { playing: "Radio en direct", paused: "Radio en pause" }[playback];
  const subtitle = current.liveTitle ? current.title : current.source === "radio" ? radioSubtitle : current.artist || "";
  for (const [node, label] of [[title, current.liveTitle || current.title], [artist, subtitle]]) {
    if (node.textContent !== label) {
      node.textContent = label;
      node.title = label;
    }
  }
  artist.hidden = !subtitle;

  const progress = $("#mini-progress");
  progress.hidden = !(current.duration > 0);
  if (!progress.hidden) {
    progress.max = current.duration;
    progress.value = Math.max(0, Math.min(current.duration, state.elapsed || 0));
  }
}

function renderPlayer() {
  const { current, playback, source, volume, mpdAvailable, repeat, shuffle, bluetooth } = state;
  const remote = {
    airplay: {
      icon: "airplay", tag: "AirPlay", title: "Diffusion AirPlay", status: "Diffusion en cours",
      device: "l’appareil Apple",
    },
    web: {
      icon: "monitor", tag: "Navigateur du Pi", title: providers[state.external]?.name || "Service web",
      status: "Service ouvert", device: "le bureau du Pi",
    },
    bluetooth: {
      icon: "bluetooth", tag: "Bluetooth", title: bluetooth?.name || state.bluetoothName || "Récepteur Bluetooth",
      status: bluetooth?.pairing ? "Jumelage ouvert" : "Mode actif", device: "l’appareil connecté",
    },
    sync: {
      icon: "speaker", tag: "Groupe synchronisé", title: "Lecture de groupe",
      status: "Pièce associée", device: "la station maître",
    },
    ytcast: {
      icon: "video", tag: "YouTube Cast", title: state.ytcast?.name || "Récepteur YouTube",
      status: state.ytcast?.ready ? "Prêt à recevoir" : "Démarrage…", device: "l’application YouTube",
    },
  }[source];
  const locked = Boolean(remote);
  const playing = playback === "playing";
  const tag = remote?.tag || { nas: "Bibliothèque réseau", local: "Musique du Pi", podcast: "Podcast", dlna: "Serveur DLNA", radio: "Radio" }[source] || "Lecteur audio";
  const sourceIcon = remote?.icon || { podcast: "podcast", radio: "radio" }[source] || "disc";
  text("#now-source > span:last-child", tag);
  $("#now-source > span:first-child").innerHTML = icon(sourceIcon);
  text("#now-status", remote?.status || { playing: source === "radio" ? "En direct" : "En lecture", paused: "En pause", idle: "" }[playback]);
  text("#now-album", current?.album || "");
  text("#now-title", remote?.title || current?.liveTitle || current?.title || "Rien en lecture");
  const speakers = state.airplayOutput?.outputs.filter((speaker) => state.airplayOutput.selected.includes(speaker.id)) || [];
  $("#now-airplay-output").hidden = locked || state.hostingGroup || !state.airplayOutput?.selected.length;
  text("#now-airplay-output > span:last-child", speakers.map((speaker) => speaker.name).join(", ") || "Sortie AirPlay 2");
  text("#now-artist", remote ? `Pilotez la lecture et le volume depuis ${remote.device}.` :
    current?.liveTitle ? current.title : current ? current.artist || "" : "Choisissez une source audio.");
  $("#close-player").hidden = source !== "web";
  $("#manage-bluetooth").hidden = source !== "bluetooth";
  $("#manage-ytcast").hidden = source !== "ytcast";
  $("#cover > span").innerHTML = icon(sourceIcon);
  const art = ["nas", "local"].includes(current?.source) && current.id !== null
    ? state.demo ? "/assets/demo-cover.jpg" : `/api/art/${current.id}` : "";
  const key = `${current?.path || ""}|${art}`;
  if (artKey !== key) {
    artKey = key;
    const image = $("#artwork");
    image.hidden = !art;
    if (art) image.src = art;
    else image.removeAttribute("src");
  }

  const seek = $("#seek");
  const duration = current?.duration || 0;
  $("#timeline").hidden = source === "radio" || source === "ytcast" || source === "sync";
  seek.disabled = !duration || locked || !mpdAvailable;
  if (!editing.has("seek")) {
    seek.max = String(Math.ceil(duration) || 100);
    seek.value = String(Math.min(duration, state.elapsed || 0));
    fill(seek);
    text("#elapsed", timeText(locked ? 0 : state.elapsed));
  }
  text("#duration", timeText(duration));
  const errors = $("#play-error");
  errors.textContent = state.playerError || (!mpdAvailable && !locked ? "Le moteur du lecteur est indisponible." : "");
  errors.hidden = !errors.textContent;

  const label = playing ? "Mettre en pause" : "Lire";
  for (const toggle of $$('[data-command="toggle"]')) {
    toggle.title = label;
    toggle.setAttribute("aria-label", label);
    toggle.firstElementChild.innerHTML = icon(playing ? "pause" : "play");
  }
  const transport = $$(".transport button, .mini-transport button");
  transport.forEach((button) => { button.disabled = locked || !mpdAvailable || !state.queueLength; });
  $('[data-command="repeat"]').setAttribute("aria-pressed", String(repeat));
  $('[data-command="shuffle"]').setAttribute("aria-pressed", String(shuffle));
  renderMiniPlayer(current, playback, locked);

  const volumeSlider = $("#volume");
  volumeSlider.disabled = volume === null || locked || state.hostingGroup;
  if (!editing.has("volume")) {
    volumeSlider.value = String(volume ?? 0);
    fill(volumeSlider);
    text("#volume-value", volume === null || source === "bluetooth" ? "–" : `${volume} %`);
  }
  const note = $("#volume-note");
  note.hidden = !locked;
  note.textContent = remote ? `Réglez le volume depuis ${remote.device}.` : "";
}

function visibleQueue() {
  const { queue, queueVersion } = state;
  return queueExtra && queueExtra.version === queueVersion ? queueExtra.rows : queue;
}

async function loadMoreQueue(expand = false) {
  if (!state?.mpdAvailable || !state.queueVersion || queuePageLoading) return;
  const { queueLength, queueVersion } = state;
  const rows = visibleQueue();
  if (expand && rows.length >= queueShown) queueShown = rows.length + queuePageSize;
  const count = Math.min(queueLength, queueShown) - rows.length;
  if (count <= 0) return;
  queuePageLoading = true;
  queuePageAttempt = queueVersion;
  $("#queue-more").disabled = true;
  try {
    const page = await api(`/api/player/queue?offset=${rows.length}&count=${count}`);
    if (page.queueVersion === queueVersion && state?.queueVersion === queueVersion) {
      queueExtra = { version: queueVersion, rows: [...rows, ...page.queue] };
    }
  } catch (error) {
    if (expand) toast(error.message, true);
  } finally {
    queuePageLoading = false;
    if (state) renderQueue();
  }
}

function renderQueue() {
  const { queueLength, queueVersion, current, demo, source } = state;
  const queue = visibleQueue();
  if (activePage === "overview" && !queuePageLoading && queuePageAttempt !== queueVersion &&
      queue.length < Math.min(queueShown, queueLength)) loadMoreQueue();
  if (queuePageLoading && queueExtra && queueExtra.version !== queueVersion) return;
  const locked = isRemoteSource(source);
  const canReorder = queue.length > 1 && state.mpdAvailable;
  const signature = JSON.stringify([queueVersion ?? queue, queue.length, current?.id, locked, demo, state.mpdAvailable]);
  if (signature !== queueSignature && !queueDrag) {
    queueSignature = signature;
    const focusedHandle = document.activeElement?.dataset.moveId;
    $("#queue").innerHTML = queue.map((item, index) => {
      const playing = item.id === current?.id;
      const description = item.source === "radio" ? "Radio" : item.artist ||
        { podcast: "Podcast", dlna: "Serveur DLNA", local: "Bibliothèque locale" }[item.source] || "Bibliothèque NAS";
      const cover = demo && index === 0 && item.source === "nas" ? '<img src="/assets/demo-cover.jpg" alt="">' :
        icon({ podcast: "podcast", radio: "radio" }[item.source] || "note");
      const handle = canReorder ? `<button type="button" class="icon-button queue-handle" data-move-id="${item.id}"
        aria-label="Déplacer ${escape(item.title)}" aria-describedby="queue-reorder-hint" aria-keyshortcuts="ArrowUp ArrowDown"
        title="Déplacer le titre">${icon("grip")}</button>` : "";
      return `<li class="queue-row${playing ? " current" : ""}" data-queue-id="${item.id}">${handle}
        <button type="button" class="queue-play" data-play-id="${item.id}" aria-label="Lire ${escape(item.title)}"${locked || !state.mpdAvailable ? " disabled" : ""}>
          <span class="queue-art preview-${index % 4}">${cover}</span>
          <span class="queue-info"><strong>${escape(item.title)}</strong><small>${escape(description)}</small></span>
          <span class="queue-duration">${item.duration ? timeText(item.duration) : ""}</span>
        </button>
        <button type="button" class="icon-button queue-remove" data-remove-id="${item.id}" aria-label="Retirer ${escape(item.title)}" title="Retirer de la file">${icon("close")}</button>
      </li>`;
    }).join("");
    if (focusedHandle !== undefined) $(`[data-move-id="${focusedHandle}"]`)?.focus({ preventScroll: true });
  }
  $("#queue").hidden = !queue.length;
  $("#queue-reorder-hint").hidden = !canReorder;
  $("#queue-empty").hidden = Boolean(queue.length);
  $("#clear-queue").disabled = !queueLength || !state.mpdAvailable;
  text("#queue-count", queueLength ? `${queueLength} titre${queueLength > 1 ? "s" : ""}` : "Aucun titre");
  $("#queue-note").hidden = queueLength <= queue.length;
  text("#queue-note", `${queue.length} titres affichés sur ${queueLength}.`);
  $("#queue-more").hidden = queueLength <= queue.length;
  $("#queue-more").disabled = queuePageLoading || !state.mpdAvailable;
}

async function moveQueue(id, target, after) {
  if (movingQueue || queuePageLoading || !state?.mpdAvailable || id === target) return;
  movingQueue = true;
  try {
    await player("move-id", { id, target, after }, "Ordre de la file mis à jour.");
  } finally {
    movingQueue = false;
  }
}

function queueDragPosition() {
  const drag = queueDrag;
  if (!drag) return;
  const list = $("#queue");
  const { x, y } = drag;
  const bounds = list.getBoundingClientRect();
  const inside = x >= bounds.left && x <= bounds.right && y >= bounds.top && y <= bounds.bottom;
  const rowAt = (offset) => document.elementFromPoint(x, y + offset)?.closest("[data-queue-id]");
  const row = inside ? rowAt(0) || rowAt(4) || rowAt(-4) : null;
  drag.target?.removeAttribute("data-queue-drop");
  drag.target = row && row !== drag.row ? row : null;
  if (drag.target) {
    const { top, height } = row.getBoundingClientRect();
    drag.after = y >= top + height / 2;
    row.dataset.queueDrop = drag.after ? "after" : "before";
  }
  if (!inside) return;
  const top = Math.max(bounds.top, 0);
  const bottom = Math.min(bounds.bottom, window.innerHeight);
  const step = y < top + 23 ? -7 : y > bottom - 23 ? 7 : 0;
  if (step) {
    const previous = list.scrollTop;
    list.scrollTop += step;
    if (list.scrollTop !== previous) drag.frame = requestAnimationFrame(queueDragPosition);
  }
}

function finishQueueDrag(event, drop = false) {
  const drag = queueDrag;
  if (!drag || drag.pointer !== event.pointerId) return;
  cancelAnimationFrame(drag.frame);
  queueDrag = null;
  drag.row.classList.remove("dragging");
  drag.target?.removeAttribute("data-queue-drop");
  if (state) renderQueue();
  if (drop && drag.target) {
    moveQueue(Number(drag.row.dataset.queueId), Number(drag.target.dataset.queueId), drag.after);
  }
}

function renderBluetooth() {
  const bluetooth = state?.bluetooth || {};
  const { available, active, pairing } = bluetooth;
  const name = bluetooth.name || state?.bluetoothName;
  const label = name ? `« ${name} »` : "la station";
  const blocked = !active && isRemoteSource(state?.source);
  let description = "Vérification du récepteur…";
  if (state) {
    description = "Le récepteur Bluetooth est indisponible sur cette station.";
    if (pairing) {
      description = `La station est visible pendant la fenêtre de jumelage de deux minutes. Dans Réglages > Bluetooth sur l’iPhone, sélectionnez ${label}. Sur un autre appareil, ouvrez ses réglages Bluetooth.`;
    } else if (active) {
      description = `Reconnectez-vous à ${label} dans les réglages Bluetooth de votre appareil, ou lancez le jumelage pour un nouvel appareil.`;
    } else if (available && blocked) {
      description = state.source === "airplay"
        ? "Déconnectez la station dans AirPlay pour activer le Bluetooth."
        : "Terminez la diffusion en cours pour activer le Bluetooth.";
    } else if (available) {
      description = `Ouvrez le jumelage pour un nouvel appareil ou activez le Bluetooth pour reconnecter un appareil à ${label}.`;
    }
  }
  const detail = $("#bluetooth-detail");
  if (detail.textContent !== description) detail.textContent = description;
  text("#bluetooth-card-status", !state ? "Vérification…" : pairing ? "Jumelage ouvert" :
    active ? "Mode actif" : !available ? "Indisponible" : blocked ? "Diffusion en cours" : "Récepteur audio");
  $("#bluetooth-card").classList.toggle("is-active", Boolean(active));
  const shortcut = $("#pair-bluetooth");
  shortcut.hidden = !available;
  shortcut.disabled = changingBluetooth || !available || blocked || pairing;
  $("#bluetooth-devices-panel").hidden = !available || state?.demo === true;
  const dialog = $("#bluetooth-dialog");
  for (const action of ["enable", "disable", "pair"]) {
    const button = dialog.querySelector(`[data-bluetooth="${action}"]`);
    button.hidden = (action === "enable" && Boolean(active)) || (action === "disable" && !active);
    button.disabled = changingBluetooth || (action !== "disable" && (!available || blocked)) ||
      (action === "pair" && pairing);
  }
  const error = $("#bluetooth-error");
  const message = bluetoothError || bluetooth.error || "";
  if (error.textContent !== message) error.textContent = message;
  error.hidden = !message;
  const locked = isRemoteSource(state?.source);
  $$("#library [data-mode=play], #podcasts [data-mode=play]").forEach((button) => { button.disabled = locked; });
}

function displayBluetoothDevices(devices) {
  const signature = JSON.stringify(devices);
  if (signature === bluetoothDevicesSignature) return;
  bluetoothDevicesSignature = signature;
  const list = $("#bluetooth-devices");
  const focusedAddress = list.contains(document.activeElement) ? document.activeElement.dataset.address : null;
  list.replaceChildren(...devices.map(({ name, address, connected }) => {
    const row = document.createElement("li");
    const info = document.createElement("div");
    const label = document.createElement("strong");
    label.textContent = name;
    const detail = document.createElement("small");
    detail.textContent = `${connected ? "Connecté" : "Déconnecté"} · ${address}`;
    info.append(label, detail);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary";
    button.textContent = "Oublier";
    button.dataset.address = address;
    button.setAttribute("aria-label", `Oublier ${name} (${address})`);
    button.disabled = bluetoothDeviceRemoving;
    button.addEventListener("click", () => {
      if (window.confirm(`Oublier « ${name} » ? Vous devrez le jumeler à nouveau.`)) loadBluetoothDevices(address);
    });
    row.append(info, button);
    return row;
  }));
  if (focusedAddress && !bluetoothDeviceRemoving) {
    const buttons = $$("#bluetooth-devices button");
    const focus = buttons.find((button) => button.dataset.address === focusedAddress) ||
      buttons[0] || $("#bluetooth-dialog [data-dismiss]");
    focus.focus();
  }
}

async function loadBluetoothDevices(address) {
  const dialog = $("#bluetooth-dialog");
  if (!dialog.open || !canUseStation() || $("#bluetooth-devices-panel").hidden) return;
  const removing = address !== undefined;
  if (bluetoothDeviceRemoving || (!removing && bluetoothDevicesReading)) return;
  const request = ++bluetoothDevicesRevision;
  if (removing) {
    bluetoothDeviceRemoving = true;
    $$("#bluetooth-devices button").forEach((button) => { button.disabled = true; });
  } else {
    bluetoothDevicesReading = true;
  }
  try {
    const { devices } = await api("/api/bluetooth/devices", removing ? { address } : undefined);
    if (request !== bluetoothDevicesRevision || !canUseStation()) return;
    displayBluetoothDevices(devices);
    const status = $("#bluetooth-devices-status");
    const message = devices.length ? "" : "Aucun appareil jumelé.";
    if (status.textContent !== message) status.textContent = message;
  } catch (error) {
    if (request === bluetoothDevicesRevision && canUseStation()) text("#bluetooth-devices-status", error.message);
  } finally {
    if (removing) {
      bluetoothDeviceRemoving = false;
      $$("#bluetooth-devices button").forEach((button) => { button.disabled = false; });
      if (dialog.open && !dialog.contains(document.activeElement)) {
        ($("#bluetooth-devices button") || dialog.querySelector("[data-dismiss]")).focus();
      }
    } else {
      bluetoothDevicesReading = false;
    }
  }
}

function renderYtcast() {
  const { available, active, ready, name, error } = state?.ytcast || {};
  let label = "Vérification…";
  let detail = "Vérification du récepteur…";
  if (state) {
    label = "Installation requise";
    detail = "Installez ytcast-open sur le Pi pour recevoir le son de YouTube ou YouTube Music.";
    if (active && ready) {
      label = "Prêt à recevoir";
      detail = `Sur le même réseau, ouvrez YouTube ou YouTube Music, touchez l’icône Cast et sélectionnez « ${name} ».`;
    } else if (active) {
      label = "Démarrage…";
      detail = "Connexion du récepteur YouTube en cours.";
    } else if (available) {
      label = "Récepteur expérimental";
      detail = "Activez le récepteur pour réserver la sortie audio à YouTube ou YouTube Music. Avec une lecture en cours, la file de la station reste en pause.";
    }
  }
  if ($("#ytcast-detail").textContent !== detail) text("#ytcast-detail", detail);
  text("#ytcast-card-status", label);
  $("#ytcast-card").classList.toggle("is-active", Boolean(active));
  $("#ytcast-install").hidden = !state || available || active;
  const enable = $('[data-ytcast="enable"]');
  enable.hidden = Boolean(active);
  enable.disabled = changingYtcast || !available || !state?.mpdAvailable || isRemoteSource(state?.source);
  const disable = $('[data-ytcast="disable"]');
  disable.hidden = !active;
  disable.disabled = changingYtcast;
  const message = ytcastError || error || "";
  if ($("#ytcast-error").textContent !== message) text("#ytcast-error", message);
  $("#ytcast-error").hidden = !message;
}

function render() {
  setConnection(true);
  text("#room-name", state.name);
  renderTabTitle();
  renderUpdate();
  renderRestart();
  const bluetooth = state.bluetooth?.active;
  const ytcast = state.ytcast?.active;
  const airplayName = state.airplayName ?? state.name;
  const airplayAdvertisedName = state.airplayAdvertisedName || airplayName;
  const localAudio = state.localAudio !== false;
  text("#airplay-card-status", !localAudio ? "Sortie locale requise" :
    !state.airplayEnabled ? "Désactivé" : bluetooth ? "Suspendu pendant le Bluetooth" :
    ytcast ? "Suspendu pendant YouTube Cast" :
    state.airplayAvailable ? "Prêt à recevoir" : "Récepteur indisponible");
  text("#library-card-status", state.indexing ? "Indexation en cours" :
    state.libraryCount ? `${state.libraryCount} titre${state.libraryCount > 1 ? "s" : ""} indexé${state.libraryCount > 1 ? "s" : ""}` : "Bibliothèque audio");
  text("#airplay-detail", !localAudio ? "La réception AirPlay nécessite une sortie audio locale."
    : !state.airplayEnabled
    ? "Activez le récepteur dans les réglages de la station."
    : bluetooth ? "Quittez le mode Bluetooth pour écouter avec AirPlay."
    : ytcast ? "Quittez YouTube Cast pour écouter avec AirPlay."
    : state.demo ? `Le récepteur porte le nom « ${airplayAdvertisedName} » dans cette démonstration.`
    : `Sur le même réseau, ouvrez le Centre de contrôle de votre iPhone, touchez l’icône AirPlay de la lecture et sélectionnez « ${airplayAdvertisedName} ».`);
  text("#scan-label", state.indexing ? "Indexation…" : "Indexer la bibliothèque");
  $$('[data-command="update"]').forEach((button) => { button.disabled = state.indexing || !state.mpdAvailable; });
  const speakerNames = state.airplayOutput?.outputs.filter((speaker) =>
    state.airplayOutput.selected.includes(speaker.id)).map((speaker) => speaker.name);
  text("#setting-output", state.airplayOutput?.selected.length ? speakerNames.join(", ") || "AirPlay 2" : state.device);
  text("#setting-music", state.musicDirectory);
  text("#setting-engine", state.mpdAvailable ? "Disponible" : "Indisponible");
  $("#settings-form").elements.airplayEnabled.disabled = !localAudio;
  if (!settingsDirty) {
    const fields = $("#settings-form").elements;
    fields.name.value = state.name;
    fields.airplayName.value = airplayName;
    fields.bluetoothName.value = state.bluetoothName ?? state.name;
    fields.airplayEnabled.checked = state.airplayEnabled;
  }
  text("#service-status", bluetooth ? "Quittez le mode Bluetooth pour ouvrir un service sur le Pi." :
    ytcast ? "Quittez YouTube Cast pour ouvrir un service sur le Pi." :
    state.external ? `${providers[state.external]?.name} est ouvert sur le Pi.` :
    state.desktop ? "Chromium est disponible sur le Pi. Utilisez son bureau pour vous connecter et piloter la lecture." :
    "La lecture sur le Pi nécessite une session Raspberry Pi OS avec bureau et Chromium.");
  $$(".launch-pi").forEach((button) => { button.disabled = !state.desktop || bluetooth || ytcast; });
  $("#close-service").hidden = !state.external;
  renderPlayer();
  audioTools.render(state, activePage === "overview");
  renderQueue();
  renderBluetooth();
  renderYtcast();
  renderAirplayOutput();
  renderMatterCasting();
  renderOutputs();
  renderDlnaFolderActions();
  renderLocalUpload();
  if (activePage === "radios") renderRadioControls();
  if (activePage === "podcasts" && state.podcastRevision !== podcastOverviewRevision) refreshPodcastOverview();
}

async function refresh() {
  if (pending || !canUseStation()) return;
  const request = ++requests;
  try {
    const updated = await api("/api/state");
    if (request !== requests) return;
    state = updated;
    render();
  } catch {
    if (request === requests) setConnection(false);
  }
}

async function change(path, payload, message, onError = (error) => toast(error.message, true)) {
  const request = ++requests;
  pending++;
  try {
    const updated = await api(path, payload);
    if (request === requests) {
      state = updated;
      render();
    }
    if (message) toast(typeof message === "function" ? message(updated) : message);
    return true;
  } catch (error) {
    onError(error);
    return false;
  } finally {
    pending--;
  }
}
const player = (action, value, message) => change("/api/player", { action, value }, message);

async function requestAudioTools(path, data) {
  if (data === undefined) return api(path);
  // Invalidate older player snapshots before saving a correction.
  requests++;
  pending++;
  try {
    return await api(path, data);
  } finally {
    pending--;
  }
}

async function changeBluetooth(action) {
  if (changingBluetooth) return;
  changingBluetooth = true;
  bluetoothError = "";
  renderBluetooth();
  const dialog = $("#bluetooth-dialog");
  const changed = await change("/api/bluetooth", { action }, "", (error) => {
    if (dialog.open) bluetoothError = error.message;
    else toast(error.message, true);
  });
  changingBluetooth = false;
  renderBluetooth();
  if (changed && dialog.open) {
    const next = { enable: "pair", disable: "enable", pair: "disable" }[action];
    dialog.querySelector(`[data-bluetooth="${next}"]`).focus();
  }
}

async function changeYtcast(action) {
  const dialog = $("#ytcast-dialog");
  changingYtcast = true;
  ytcastError = "";
  renderYtcast();
  const changed = await change("/api/ytcast", { action }, "", (error) => {
    if (dialog.open) ytcastError = error.message;
    else toast(error.message, true);
  });
  changingYtcast = false;
  renderYtcast();
  if (changed && dialog.open) dialog.querySelector(`[data-ytcast="${action === "enable" ? "disable" : "enable"}"]`).focus();
}

function resultRow(item, attrs, summary, iconName = "note", extraControls = "", playLabel = "Écouter") {
  const title = escape(item.title);
  return `<div class="result-row">
    <span class="result-icon" data-icon="">${icon(iconName)}</span>
    <span class="result-copy"><strong>${title}</strong><small>${escape(summary)}</small></span>
    <span class="result-duration">${item.duration ? timeText(item.duration) : ""}</span>
    <button class="icon-button" type="button" ${attrs} data-mode="add" title="Ajouter" aria-label="Ajouter ${title}">${icon("plus")}</button>
    <button class="icon-button" type="button" ${attrs} data-mode="play" title="${playLabel}" aria-label="${playLabel} — ${title}"${isRemoteSource(state?.source) ? " disabled" : ""}>${icon("play")}</button>
    ${extraControls}
  </div>`;
}

function renderLibrary() {
  const parts = library.path ? library.path.split("/") : [];
  const crumbs = ['<button class="text-button" type="button" data-folder="">Bibliothèque</button>'];
  parts.forEach((part, index) => {
    const path = parts.slice(0, index + 1).join("/");
    crumbs.push(icon("chevron"), `<button class="text-button" type="button" data-folder="${escape(path)}">${escape(library.names?.[path] || part)}</button>`);
  });
  if (library.query) crumbs.push(icon("chevron"), `<span>Résultats pour « ${escape(library.query)} »</span>`);
  $("#library-path").innerHTML = crumbs.join("");
  const rows = library.directories.map((path) => `<button class="result-row" type="button" data-folder="${escape(path)}">
    <span class="result-icon" data-icon="">${icon("library")}</span><span class="result-copy"><strong>${escape(library.names?.[path] || path.split("/").at(-1))}</strong></span>${icon("chevron")}</button>`);
  rows.push(...library.rows.map((item) => resultRow(item, `data-track="${escape(item.path)}"`,
    [item.artist, item.album].filter(Boolean).join(" · "))));
  $("#library-results").innerHTML = rows.join("") || `<p class="empty-message">${library.query || library.path
    ? "Aucun titre trouvé." : "Aucun titre indexé."}</p>`;
  $("#library-more").hidden = !library.more;
}

async function loadLibrary({ path = library.path, query = library.query, append = false } = {}) {
  const version = ++libraryVersion;
  const offset = append ? library.offset + 100 : 0;
  if (!append) {
    $("#library-results").innerHTML = '<p class="empty-message">Chargement de la bibliothèque…</p>';
    $("#library-more").hidden = true;
  }
  try {
    const data = await api(`/api/library?${new URLSearchParams({ path, q: query, offset })}`);
    if (version !== libraryVersion) return;
    library = { path, query, offset, rows: append ? [...library.rows, ...data.tracks] : data.tracks,
      directories: data.directories, names: data.directoryNames, more: data.more };
    renderLibrary();
  } catch (error) {
    if (version === libraryVersion) $("#library-results").innerHTML = `<p class="empty-message">${escape(error.message)}</p>`;
  }
}

function renderLocalUpload() {
  $("#local-upload").hidden = !state?.localUploadAvailable;
  $("#local-upload-unavailable").hidden = !state || state.demo || state.localUploadAvailable;
  $("#local-file-manager").hidden = !state?.localUploadAvailable;
  $("#choose-local-files").disabled = localUploadBusy;
  if (state?.libraryRevision && state.libraryRevision !== localLibraryRevision) {
    if (localLibraryRevision && !localLibraryRefresh) localLibraryRefresh = "index";
    localLibraryRevision = state.libraryRevision;
  }
  if (localLibraryRefresh && state?.mpdAvailable && !state.indexing) {
    const showImports = localLibraryRefresh === "upload" && !library.query && !library.path;
    localLibraryRefresh = "";
    if (activePage === "library" && !dlnaBrowse.source) {
      loadLibrary(showImports ? { path: importDirectory } : {});
      if ($("#local-file-manager").open) loadImportFiles();
    }
  }
}

function sendLocalFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const transfer = new XMLHttpRequest();
    transfer.open("POST", `/api/library/upload?${new URLSearchParams({ name: file.name })}`);
    transfer.setRequestHeader("Content-Type", "application/octet-stream");
    transfer.setRequestHeader("X-Audio-Station", "1");
    transfer.responseType = "json";
    transfer.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    });
    transfer.addEventListener("load", () => {
      if (transfer.status === 201) { resolve(); return; }
      const authError = transfer.status === 401;
      if (authError) checkSession();
      reject(Object.assign(new Error(transfer.response?.error || "La station a refusé le fichier."), { authError }));
    });
    transfer.addEventListener("error", () => reject(new Error("La connexion au Pi a été interrompue.")));
    transfer.send(file);
  });
}

async function uploadLocalFiles(files) {
  if (!files.length || localUploadBusy || !state?.localUploadAvailable || !canUseStation()) return;
  const progress = $("#local-upload-progress");
  const errors = $("#local-upload-errors");
  errors.replaceChildren();
  errors.hidden = true;
  progress.max = files.length;
  progress.value = 0;
  progress.hidden = false;
  localUploadBusy = true;
  $("#local-upload-result").hidden = false;
  renderLocalUpload();
  let added = 0;
  try {
    for (const [index, file] of files.entries()) {
      text("#local-upload-status", `Dépôt ${index + 1}/${files.length} · ${file.name}`);
      try {
        await sendLocalFile(file, (ratio) => { progress.value = index + ratio; });
        added++;
      } catch (error) {
        const item = document.createElement("li");
        item.textContent = `${file.name} — ${error.message}`;
        errors.append(item);
        errors.hidden = false;
        if (error.authError) break;
      }
      progress.value = index + 1;
    }
  } finally {
    localUploadBusy = false;
    progress.hidden = true;
    text("#local-upload-status", added ? `${added} fichier${added > 1 ? "s déposés" : " déposé"} sur le Pi.` : "Aucun fichier déposé.");
    renderLocalUpload();
    if (added) {
      localLibraryRefresh = "upload";
      if ($("#local-file-manager").open) loadImportFiles();
      refresh();
    }
  }
}

async function loadImportFiles(append = false) {
  if (!canUseStation()) return;
  const request = ++importFilesRequest;
  const offset = append ? importFilesOffset : 0;
  const list = $("#local-file-results");
  const more = $("#local-files-more");
  more.disabled = true;
  if (!append) {
    list.innerHTML = '<p class="empty-message">Chargement des fichiers…</p>';
    more.hidden = true;
  }
  try {
    const result = await api(`/api/library/imports?offset=${offset}`);
    if (request !== importFilesRequest) return;
    const rows = result.files.map(({name, revision}) => `<div class="result-row">
      <span class="result-icon">${icon("note")}</span>
      <span class="result-copy"><strong>${escape(name)}</strong></span>
      <button class="icon-button remove-import" type="button" data-remove-import="${escape(name)}" data-revision="${escape(revision)}"
        title="Supprimer du Pi" aria-label="Supprimer ${escape(name)} du Pi">${icon("trash")}</button>
    </div>`).join("");
    if (append) list.insertAdjacentHTML("beforeend", rows);
    else list.innerHTML = rows || '<p class="empty-message">Aucun fichier déposé.</p>';
    importFilesOffset = offset + result.files.length;
    more.hidden = !result.more;
  } catch (error) {
    if (request !== importFilesRequest) return;
    if (append) toast(error.message, true);
    else list.innerHTML = `<p class="empty-message">${escape(error.message)}</p>`;
  } finally {
    if (request === importFilesRequest) more.disabled = false;
  }
}

function confirmImportRemoval(name, revision) {
  importRemoval = { name, revision };
  text("#remove-import-name", name);
  displayError("#remove-import-error", "");
  $("#remove-import-dialog").showModal();
}

async function removeImport(form) {
  const dialog = $("#remove-import-dialog");
  const buttons = form.querySelectorAll("button");
  const submit = form.querySelector("[type=submit]");
  if (!importRemoval || submit.disabled || !canUseStation()) return;
  buttons.forEach((button) => { button.disabled = true; });
  displayError("#remove-import-error", "");
  try {
    await api("/api/library/imports", importRemoval);
    if (!canUseStation()) return;
    dialog.close();
    $("#local-file-manager summary").focus();
    toast("Fichier supprimé du Pi.");
    localLibraryRefresh = "delete";
    refresh();
  } catch (error) {
    if (dialog.open) displayError("#remove-import-error", error.message);
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
    if ($("#local-file-manager").open) loadImportFiles();
  }
}

function serviceRow(item, actions, iconName) {
  return `<div class="result-row">
    <span class="result-icon" data-icon="">${icon(iconName)}</span>
    <span class="result-copy"><strong>${escape(item.name)}</strong><small>${escape(item.address)}</small></span>
    ${actions}
  </div>`;
}

function renderNetworkLibraries() {
  const statuses = { pending: "Connexion en cours", ready: "Disponible", error: "Indisponible", removing: "Retrait en cours" };
  $("#network-libraries").innerHTML = networkLibraries.map((item) => {
    const id = escape(item.id);
    const open = item.status === "ready"
      ? `<a href="#library" class="icon-button" data-open-network="${id}" title="Ouvrir le partage" aria-label="Ouvrir ${escape(item.name)}">${icon("arrow")}</a>` : "";
    const retry = item.status === "error"
      ? `<button type="button" class="icon-button" data-retry-network="${id}" title="Retenter la connexion" aria-label="Retenter ${escape(item.name)}">${icon("refresh")}</button>` : "";
    const remove = `<button type="button" class="icon-button" data-remove-network="${id}" title="Retirer le partage" aria-label="Retirer ${escape(item.name)}"${item.status === "removing" ? " disabled" : ""}>${icon("close")}</button>`;
    const status = item.error || statuses[item.status];
    return serviceRow({ ...item, address: [item.address, status].filter(Boolean).join(" · ") }, open + retry + remove, "library");
  }).join("");
}

async function requestNetwork(payload) {
  if (networkBusy) return false;
  networkBusy = true;
  const submit = $("#network-library-form button[type=submit]");
  submit.disabled = true;
  try {
    const result = await api("/api/network-libraries", payload);
    if (!canUseStation()) return false;
    networkLibraries = result;
    renderNetworkLibraries();
    displayError("#network-library-error", "");
    return true;
  } catch (error) {
    displayError("#network-library-error", error.message);
    return false;
  } finally {
    networkBusy = false;
    submit.disabled = false;
  }
}

function renderDlnaLibraries() {
  $("#saved-dlna").innerHTML = dlnaLibraries.map((item) => {
    const id = escape(item.id);
    return serviceRow(item, `<a href="#library" class="icon-button" data-open-dlna="${id}" title="Ouvrir le serveur" aria-label="Ouvrir ${escape(item.name)}">${icon("arrow")}</a>
      <button type="button" class="icon-button" data-remove-dlna="${id}" title="Retirer le serveur" aria-label="Retirer ${escape(item.name)}">${icon("close")}</button>`, "monitor");
  }).join("");
  const unseen = discoveredDlna.filter((candidate) =>
    !dlnaLibraries.some((saved) => saved.id === candidate.id && saved.address === candidate.address));
  $("#discovered-dlna").innerHTML = unseen.map((item) => {
    const saved = dlnaLibraries.some((server) => server.id === item.id);
    const label = saved ? "Actualiser" : "Ajouter";
    return serviceRow(item,
      `<button type="button" class="icon-button" data-add-dlna="${escape(item.id)}" title="${label} ce serveur" aria-label="${label} ${escape(item.name)}">${icon(saved ? "refresh" : "plus")}</button>`, "monitor");
  }).join("");
  const select = $("#library-source");
  select.replaceChildren(new Option("Musique du Pi et partages NAS", ""), ...dlnaLibraries.map((item) => new Option(item.name, item.id)));
  if (dlnaBrowse.source && !dlnaLibraries.some((item) => item.id === dlnaBrowse.source)) {
    dlnaBrowse.source = "";
    dlnaRequest++;
    renderDlnaFolderActions();
  }
  select.value = dlnaBrowse.source;
}

async function requestDlna(payload) {
  if (dlnaBusy) return;
  dlnaBusy = true;
  $("#discover-dlna").disabled = true;
  if (payload?.action === "discover") text("#dlna-discovery-status", "Recherche sur le réseau local…");
  try {
    const result = await api("/api/dlna", payload);
    if (!canUseStation()) return;
    if (payload?.action === "discover") {
      discoveredDlna = result;
      text("#dlna-discovery-status", result.length ? `${result.length} serveur${result.length > 1 ? "s" : ""} détecté${result.length > 1 ? "s" : ""}.` : "Aucun serveur DLNA détecté.");
    } else {
      dlnaLibraries = result;
      if (payload?.action === "add") {
        discoveredDlna = discoveredDlna.filter((item) => item.id !== payload.id);
        toast("Serveur ajouté à la bibliothèque.");
      }
    }
    renderDlnaLibraries();
  } catch (error) {
    text("#dlna-discovery-status", error.message);
  } finally {
    dlnaBusy = false;
    $("#discover-dlna").disabled = false;
  }
}

function renderDlnaFolderActions() {
  const { source, ready, rows, nextOffset } = dlnaBrowse;
  const visible = Boolean(source && ready && (rows.length || nextOffset !== null));
  $("#dlna-folder-actions").hidden = !visible;
  $("#dlna-folder-status").hidden = !visible || !dlnaBatchBusy;
  for (const button of $$("[data-dlna-batch]")) {
    button.disabled = !visible || dlnaBatchBusy || !state?.mpdAvailable ||
      (button.dataset.dlnaBatch === "play" && isRemoteSource(state?.source));
  }
}

async function changeDlnaFolder(immediate) {
  const { source, trail, ready } = dlnaBrowse;
  if (!source || !ready || dlnaBatchBusy) return;
  dlnaBatchBusy = true;
  renderDlnaFolderActions();
  try {
    await change("/api/dlna/folder", { source, id: trail.at(-1).id, immediate }, ({ added }) => {
      const count = added === 1 ? "1 titre" : `${added} titres`;
      if (immediate) return `Lecture du dossier lancée (${count}).`;
      return `${count} ajouté${added === 1 ? "" : "s"} à la file d’attente.`;
    });
  } finally {
    dlnaBatchBusy = false;
    renderDlnaFolderActions();
  }
}

async function loadDlna(trail = dlnaBrowse.trail, append = false) {
  const source = dlnaBrowse.source;
  if (!source || (append && dlnaBrowse.nextOffset === null)) return;
  const request = ++dlnaRequest;
  const id = trail.at(-1).id;
  $("#dlna-more").hidden = true;
  if (!append) {
    dlnaBrowse.ready = false;
    renderDlnaFolderActions();
    $("#dlna-results").innerHTML = '<p class="empty-message">Chargement du serveur…</p>';
  }
  try {
    const data = await api(`/api/dlna/browse?${new URLSearchParams({ source, id, offset: append ? dlnaBrowse.nextOffset : 0 })}`);
    if (request !== dlnaRequest || !canUseStation()) return;
    const folders = data.directories.map((item) => `<button class="result-row" type="button" data-dlna-folder="${escape(item.id)}" data-dlna-label="${escape(item.name)}">
      <span class="result-icon" data-icon="">${icon("library")}</span><span class="result-copy"><strong>${escape(item.name)}</strong></span>${icon("chevron")}</button>`);
    const tracks = data.tracks.map((item) => resultRow(item, `data-dlna-track="${escape(item.id)}"`, [item.artist, item.album].filter(Boolean).join(" · ")));
    dlnaBrowse = { source, trail, ready: true, rows: append ? [...dlnaBrowse.rows, ...folders, ...tracks] : [...folders, ...tracks],
      nextOffset: data.more ? data.nextOffset : null };
    $("#dlna-path").innerHTML = trail.map((item, index) =>
      `<button class="text-button" type="button" data-dlna-crumb="${index}">${escape(item.name)}</button>`).join(icon("chevron"));
    $("#dlna-results").innerHTML = dlnaBrowse.rows.join("") || '<p class="empty-message">Aucun fichier audio dans ce dossier.</p>';
    $("#dlna-more").hidden = dlnaBrowse.nextOffset === null;
    renderDlnaFolderActions();
  } catch (error) {
    if (request !== dlnaRequest) return;
    if (append) {
      $("#dlna-more").hidden = false;
      toast(error.message, true);
    } else {
      $("#dlna-results").innerHTML = `<p class="empty-message">${escape(error.message)}</p>`;
    }
  }
}

function openLibrary(source) {
  dlnaRequest++;
  $("#mpd-library").hidden = Boolean(source);
  $("#dlna-library").hidden = !source;
  $("#library-source").value = source;
  if (source) {
    const server = dlnaLibraries.find((item) => item.id === source);
    dlnaBrowse = { source, trail: [{ id: "0", name: server?.name || "Bibliothèque" }], rows: [], nextOffset: null };
    $("#dlna-path").replaceChildren();
    loadDlna();
  } else {
    dlnaBrowse.source = "";
    renderDlnaFolderActions();
    loadLibrary();
  }
}

function loadingPodcast() {
  $("#podcast-results").innerHTML = '<p class="empty-message">Chargement des podcasts…</p>';
  $("#podcast-more").hidden = true;
}

function applyPodcastOverview(result, feed) {
  podcastOverviewRevision = result.revision;
  const signature = JSON.stringify(result.favorites);
  if (signature !== podcastFavoritesSignature) {
    podcastFavoritesSignature = signature;
    $("#podcast-favorite-list").innerHTML = result.favorites.map((show) =>
      `<button type="button" class="result-row" data-feed="${escape(show.feed)}">
        <span class="result-icon" data-icon="">${icon("podcast")}</span>
        <span class="result-copy"><strong>${escape(show.title)}</strong><small>${escape(show.artist)}</small></span>
        <span class="podcast-unread-count">${show.unread ? `${show.unread} non lu${show.unread > 1 ? "s" : ""}` : "Tout est lu"}</span>
        ${icon("chevron")}</button>`).join("") ||
      '<p class="empty-message">Ajoutez aux favoris les podcasts que vous souhaitez suivre.</p>';
  }
  const previous = podcast.data;
  if (podcast.feed !== feed || !previous) return;
  const resume = result.resume || {};
  const episodes = previous.episodes.map((episode) => {
    if (!Object.hasOwn(resume, episode.statusKey) && !Object.hasOwn(previous.resume || {}, episode.statusKey)) return episode;
    const resumeAt = resume[episode.statusKey] || 0;
    return resumeAt === episode.resumeAt ? episode : { ...episode, resumeAt };
  });
  podcast.data = { ...previous, favorite: result.favorite, read: result.read, resume, episodes };
  if (previous.favorite !== result.favorite || previous.read.join() !== result.read.join() ||
      episodes.some((episode, index) => episode !== previous.episodes[index])) renderPodcast();
}

async function refreshPodcastOverview() {
  if (!canUseStation() || podcastOverviewPending || podcastUpdating) return;
  podcastOverviewPending = true;
  const request = ++podcastOverviewRequest;
  const feed = podcast.feed;
  try {
    const result = await api(`/api/podcasts/favorites?${new URLSearchParams({ url: feed })}`);
    if (request === podcastOverviewRequest && canUseStation()) applyPodcastOverview(result, feed);
  } catch (error) {
    if (request === podcastOverviewRequest && !podcastFavoritesSignature && canUseStation()) {
      $("#podcast-favorite-list").textContent = error.message;
    }
  } finally {
    podcastOverviewPending = false;
  }
}

async function changePodcastOverview(path, payload) {
  if (!podcast.data || podcastUpdating) return;
  const feed = podcast.feed;
  podcastUpdating = true;
  podcastOverviewRequest++;
  $("#podcast-results").setAttribute("aria-busy", "true");
  try {
    const result = await api(`/api/podcasts/${path}`, { feed, ...payload });
    if (canUseStation()) applyPodcastOverview(result, feed);
  } catch (error) {
    toast(error.message, true);
  } finally {
    $("#podcast-results").setAttribute("aria-busy", "false");
    podcastUpdating = false;
  }
}

async function findPodcasts(query, country) {
  const version = ++podcastVersion;
  podcast = { feed: "", data: null, visible: 25 };
  loadingPodcast();
  try {
    const shows = await api(`/api/podcasts/search?${new URLSearchParams({ q: query, country })}`);
    if (version !== podcastVersion) return;
    $("#podcast-results").innerHTML = shows.map((show) => `<button type="button" class="result-row" data-feed="${escape(show.feed)}">
      <span class="result-icon" data-icon="">${icon("podcast")}</span>
      <span class="result-copy"><strong>${escape(show.title)}</strong><small>${escape(show.artist)}</small></span>
      ${icon("chevron")}</button>`).join("") || '<p class="empty-message">Aucun podcast public trouvé.</p>';
  } catch (error) {
    if (version === podcastVersion) $("#podcast-results").innerHTML = `<p class="empty-message">${escape(error.message)}</p>`;
  }
}

function renderPodcast() {
  const { data, visible } = podcast;
  if (!data) return;
  const marked = new Set(data.read);
  const unread = data.episodes.some((episode) => !marked.has(episode.statusKey));
  const focused = document.activeElement;
  const focusKey = focused?.dataset.podcastRead;
  const focusEpisode = focused?.dataset.episode;
  const focusMode = focused?.dataset.mode;
  const focusFavorite = focused?.hasAttribute("data-podcast-favorite");
  const focusAll = focused?.hasAttribute("data-podcast-all");
  const rows = data.episodes.slice(0, visible).map((episode) => {
    const date = new Date(episode.date);
    const isRead = marked.has(episode.statusKey);
    const status = isRead ? "Lu" : "Non lu";
    const dateLabel = Number.isNaN(date.valueOf()) ? "" :
      new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" }).format(date);
    const label = isRead ? "Marquer comme non lu" : "Marquer comme lu";
    const readButton = data.favorite ? `<button class="icon-button podcast-read-toggle" type="button"
      data-podcast-read="${escape(episode.key)}" data-podcast-mark="${isRead ? "unread" : "read"}"
      title="${label}" aria-label="${label} — ${escape(episode.title)}">${icon(isRead ? "read" : "unread")}</button>` : "";
    const resume = episode.resumeAt >= 1 ? `Reprendre à ${timeText(episode.resumeAt)}` : "";
    const summary = [data.favorite ? status : "", dateLabel, resume].filter(Boolean).join(" · ");
    return resultRow(episode, `data-episode="${escape(episode.key)}"`, summary, "podcast", readButton, resume || "Écouter");
  });
  const favoriteLabel = data.favorite ? "Retirer des favoris" : "Ajouter aux favoris";
  $("#podcast-results").innerHTML = `<div class="list-head podcast-head">
    <div><h3>${escape(data.title)}</h3><p>${escape(data.artist)}</p></div>
    <div class="podcast-actions">
      <button type="button" class="button secondary" data-podcast-favorite="${data.favorite ? "remove" : "add"}">${icon("star")}${favoriteLabel}</button>
      ${data.favorite && data.episodes.length ? `<button type="button" class="button secondary" data-podcast-all${unread ? "" : " disabled"}>${icon("read")}Tout marquer comme lu</button>` : ""}
    </div>
  </div>` +
    (rows.join("") || '<p class="empty-message">Aucun épisode audio trouvé dans ce flux.</p>');
  $("#podcast-more").hidden = visible >= data.episodes.length;
  let nextFocus;
  if (focusKey) nextFocus = $$("[data-podcast-read]").find((button) => button.dataset.podcastRead === focusKey);
  else if (focusEpisode) nextFocus = $$("[data-episode]").find((button) =>
    button.dataset.episode === focusEpisode && button.dataset.mode === focusMode);
  else if (focusFavorite || focusAll) nextFocus = $(focusAll && unread ? "[data-podcast-all]" : "[data-podcast-favorite]");
  nextFocus?.focus({ preventScroll: true });
}

async function loadPodcast(feed) {
  const version = ++podcastVersion;
  podcastOverviewRequest++;
  podcast = { feed: "", data: null, visible: 25 };
  loadingPodcast();
  try {
    const data = await api(`/api/podcasts/feed?${new URLSearchParams({ url: feed })}`);
    if (version !== podcastVersion) return;
    podcast = { feed: data.feed, data, visible: 25 };
    applyPodcastOverview(data, data.feed);
    renderPodcast();
  } catch (error) {
    if (version === podcastVersion) $("#podcast-results").innerHTML = `<p class="empty-message">${escape(error.message)}</p>`;
  }
}

function renderRadioControls() {
  const canPlay = state?.mpdAvailable && !isRemoteSource(state.source) && !radioPlaying;
  $$("[data-radio-play]").forEach((button) => { button.disabled = !canPlay; });
  const casting = state?.matterCasting;
  $$("[data-matter-radio]").forEach((button) => {
    button.hidden = !casting?.connected;
    button.disabled = matterBusy || !!casting?.pending;
  });
  $$("[data-radio-favorite], #radio-custom button[type=submit]").forEach((button) => { button.disabled = radioSaving; });
}

function renderRadios() {
  const favorites = new Set(radioFavorites.map((station) => station.id));
  const focused = document.activeElement;
  const focusId = focused?.dataset.radioFavorite;
  const focusList = focused?.closest("#radio-favorite-list, #radio-results");
  const row = (station) => {
    const id = escape(station.id);
    const name = escape(station.name);
    const favorite = favorites.has(station.id);
    const label = favorite ? "Retirer " + name + " des favoris" : "Ajouter " + name + " aux favoris";
    const bitrate = station.bitrate > 0 ? station.bitrate + " kbit/s" : "";
    const detail = [station.country || station.countryCode, station.codec, bitrate].filter(Boolean).join(" · ");
    return `<div class="result-row">
      <span class="result-icon">${icon("radio")}</span>
      <span class="result-copy"><strong>${name}</strong><small>${escape(detail)}</small></span>
      <button class="icon-button radio-favorite" type="button" data-radio-favorite="${id}" aria-pressed="${favorite}"
        title="${label}" aria-label="${label}">${icon("star")}</button>
      <button class="icon-button" type="button" data-matter-radio="${id}" title="Diffuser avec Matter Casting (bêta)"
        aria-label="Diffuser ${name} avec Matter Casting" hidden>${icon("cast")}</button>
      <button class="icon-button" type="button" data-radio-play="${id}" title="Écouter" aria-label="Écouter ${name}">${icon("play")}</button>
    </div>`;
  };
  $("#radio-favorite-list").innerHTML = radioFavorites.map(row).join("");
  $("#radio-results").innerHTML = radioResults.slice(0, radioVisible).map(row).join("");
  $("#radio-more").hidden = radioVisible >= radioResults.length;
  renderRadioControls();
  if (focusId && focusList) {
    const next = [...focusList.querySelectorAll("[data-radio-favorite]")].find((button) => button.dataset.radioFavorite === focusId);
    (next || $("#radio-search input")).focus({ preventScroll: true });
  }
}

function resetRadios() {
  radioSearchRequest++;
  radioFavoritesRequest++;
  radioPlayRequest++;
  radioFavorites = radioResults = [];
  radioVisible = radioPageSize;
  radioLoaded = radioLoading = radioSaving = radioPlaying = false;
  $("#radio-search").reset();
  $("#radio-custom").reset();
  $("#radio-custom").closest("details").open = false;
  $("#radio-results").removeAttribute("aria-busy");
  displayError("#radio-favorites-status", "Aucune radio en favori.");
  displayError("#radio-search-status", "");
  renderRadios();
}

async function loadRadioFavorites() {
  if (radioSaving) return;
  const request = ++radioFavoritesRequest;
  try {
    const favorites = await api("/api/radios");
    if (request !== radioFavoritesRequest || !canUseStation()) return;
    radioFavorites = favorites;
    displayError("#radio-favorites-status", favorites.length ? "" : "Aucune radio en favori.");
    renderRadios();
  } catch (error) {
    if (request === radioFavoritesRequest && canUseStation()) displayError("#radio-favorites-status", error.message);
  }
}

async function searchRadios() {
  const { query, country } = $("#radio-search").elements;
  const request = ++radioSearchRequest;
  radioLoading = true;
  radioResults = [];
  radioVisible = radioPageSize;
  $("#radio-results").setAttribute("aria-busy", "true");
  renderRadios();
  displayError("#radio-search-status", "Recherche des radios…");
  try {
    const params = new URLSearchParams({ q: query.value.trim(), country: country.value });
    const results = await api("/api/radios/search?" + params);
    if (request !== radioSearchRequest || !canUseStation()) return;
    radioResults = results;
    radioLoaded = true;
    displayError("#radio-search-status", results.length === 1 ? "1 radio trouvée." :
      results.length ? `${results.length} radios trouvées.` : "Aucune radio trouvée.");
    renderRadios();
  } catch (error) {
    if (request === radioSearchRequest && canUseStation()) displayError("#radio-search-status", error.message);
  } finally {
    if (request === radioSearchRequest) {
      radioLoading = false;
      $("#radio-results").removeAttribute("aria-busy");
    }
  }
}

async function saveRadioFavorite(data) {
  if (radioSaving || !canUseStation()) return false;
  const request = ++radioFavoritesRequest;
  radioSaving = true;
  renderRadioControls();
  try {
    const favorites = await api("/api/radios", data);
    if (request !== radioFavoritesRequest || !canUseStation()) return false;
    radioFavorites = favorites;
    displayError("#radio-favorites-status", favorites.length ? "" : "Aucune radio en favori.");
    renderRadios();
    toast(data.action === "remove" ? "Radio retirée des favoris." : "Radio ajoutée aux favoris.");
    return true;
  } catch (error) {
    if (request === radioFavoritesRequest && canUseStation()) toast(error.message, true);
    return false;
  } finally {
    if (request === radioFavoritesRequest) {
      radioSaving = false;
      renderRadioControls();
    }
  }
}

async function playRadio(id) {
  if (radioPlaying || !canUseStation()) return;
  const request = ++radioPlayRequest;
  radioPlaying = true;
  renderRadioControls();
  try {
    await change("/api/radios/play", { id });
  } finally {
    if (request === radioPlayRequest) {
      radioPlaying = false;
      renderRadioControls();
    }
  }
}

function buildServices() {
  $("#service-grid").innerHTML = Object.entries(providers).map(([id, service]) => `<form class="service-card panel" data-provider="${id}">
    <span class="source-icon ${service.tint}" data-icon="">${icon(service.icon)}</span>
    <h2>${service.name}</h2><p>${service.caption}</p>
    <label for="${id}-url">Lien de playlist ou de titre</label>
    <input type="url" name="url" id="${id}-url" maxlength="2048" placeholder="${id === "youtube" ? "https://www.youtube.com/…" : `${service.url.split("/").slice(0, 3).join("/")}/…`}">
    <div class="service-buttons"><button class="button primary launch-pi" type="submit" disabled>Ouvrir sur le Pi</button>
      <button class="button secondary" type="button" data-open-here>Ouvrir ici ${icon("arrow")}</button></div>
  </form>`).join("");
}

async function refreshRestoredSettings(importedAppearance) {
  if (importedAppearance) setAppearance(importedAppearance);
  settingsDirty = false;
  await Promise.all([refresh(), detectOutputs(), requestNetwork(), requestDlna()]);
}

async function transferSettings(form) {
  if (backupBusy) return;
  const file = form?.elements.backup.files[0];
  if (form && !file) return;
  backupBusy = true;
  $("#export-settings").disabled = true;
  $("#restore-settings-form button").disabled = true;
  displayError("#backup-error", "");
  try {
    if (!file) {
      const backup = await api("/api/settings/backup");
      backup.appearance = readAppearance();
      const url = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2)], { type: "application/json" }));
      const link = Object.assign(document.createElement("a"), {
        href: url, download: `audio-station-reglages-${new Date().toISOString().slice(0, 10)}.json`,
      });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return;
    }
    if (file.size > 1024 * 1024) throw new Error("Le fichier dépasse 1 Mio.");
    let backup;
    try { backup = JSON.parse(await file.text()); } catch { throw new Error("Le fichier JSON est illisible."); }
    if (!backup || typeof backup !== "object" || Array.isArray(backup) ||
        ("appearance" in backup && !validateAppearance(backup.appearance))) {
      throw new Error("Le fichier de sauvegarde est invalide.");
    }
    const result = await api("/api/settings/restore", backup);
    form.reset();
    await refreshRestoredSettings(backup.appearance);
    if (result.warnings.length) displayError("#backup-error", result.warnings.join(" "));
    toast("Réglages restaurés.");
  } catch (error) {
    displayError("#backup-error", error.message);
  } finally {
    backupBusy = false;
    $("#export-settings").disabled = false;
    $("#restore-settings-form button").disabled = false;
  }
}

async function scanStations() {
  const button = $("#scan-stations");
  const status = $("#station-discovery-status");
  button.disabled = true;
  status.hidden = false;
  status.textContent = "Recherche sur le réseau…";
  $("#station-peers").replaceChildren();
  try {
    const peers = await api("/api/stations");
    if (!canUseStation()) return;
    for (const peer of peers) {
      const { name, address, port, version } = peer;
      const row = document.createElement("li");
      const info = row.appendChild(document.createElement("div"));
      const link = info.appendChild(document.createElement("a"));
      const detail = info.appendChild(document.createElement("span"));
      link.href = `http://${address}:${port}/`;
      link.textContent = name;
      detail.textContent = [`${address}:${port}`, version ? `v${version}` : ""].filter(Boolean).join(" · ");
      if (peer.sharing === true) {
        const share = row.appendChild(document.createElement("button"));
        share.type = "button";
        share.className = "button secondary station-share-button";
        share.textContent = "Partager les réglages";
        share.setAttribute("aria-label", `Partager les réglages avec ${name}`);
        share.hidden = !shareAvailable;
        share.addEventListener("click", () => openShareDialog(peer));
      }
      $("#station-peers").append(row);
    }
    status.textContent = peers.length ? "" : "Aucune autre station détectée.";
    status.hidden = Boolean(peers.length);
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function renderShareStatus(result) {
  if ("available" in result) {
    shareAvailable = result.available;
    $("#station-share-receiver").hidden = !shareAvailable;
    $$(".station-share-button").forEach((button) => { button.hidden = !shareAvailable; });
  }
  const waiting = result.status === "waiting";
  const incoming = result.status === "pending" ? result.incoming : null;
  const focusIncoming = incoming && receiveStatus === "waiting" && $("#share-waiting").contains(document.activeElement);
  receiveStatus = result.status;
  receiveOfferId = incoming?.offerId || null;
  if (!waiting || !shareAvailable) receiveCode = "";
  $("#share-receive").hidden = waiting || Boolean(incoming);
  $("#share-waiting").hidden = !waiting;
  $("#share-code-field").hidden = !receiveCode;
  if ($("#share-code").value !== receiveCode) $("#share-code").value = receiveCode;
  text("#share-waiting-help", receiveCode ? "Saisissez ce code sur la station qui envoie ses réglages."
    : "Le code s’affiche dans le navigateur qui l’a créé. Annulez-le pour en créer un autre ici.");
  text("#share-expiry", waiting && Number.isFinite(result.expiresIn) ? `Valable encore ${timeText(result.expiresIn)}.` : "");
  $("#share-incoming").hidden = !incoming;
  const source = incoming ? `Réglages reçus de « ${incoming.sourceName} ».` : "";
  if ($("#share-incoming-source").textContent !== source) text("#share-incoming-source", source);
  const entries = incoming ? [
    incoming.shareCount > 0 && (incoming.shareCount === 1 ? "1 partage réseau" : `${incoming.shareCount} partages réseau`),
    incoming.dlnaCount > 0 && (incoming.dlnaCount === 1 ? "1 serveur DLNA" : `${incoming.dlnaCount} serveurs DLNA`),
    incoming.includeIdentity && "Identité de la station",
    incoming.includeOutput && "Sortie audio",
    incoming.includeAppearance && "Apparence de ce navigateur",
  ].filter(Boolean) : [];
  const contents = $("#share-incoming-contents");
  if ([...contents.children].map((item) => item.textContent).join("\n") !== entries.join("\n")) {
    contents.replaceChildren(...entries.map((entry) => Object.assign(document.createElement("li"), { textContent: entry })));
  }
  contents.hidden = !entries.length;
  if (focusIncoming && !shareBusy) $("#share-accept").focus({ preventScroll: true });
}

async function refreshShareStatus() {
  if (!canUseStation() || session.demo || activePage !== "settings" || shareBusy || shareReading) return;
  shareReading = true;
  const revision = shareRevision;
  try {
    const result = await api("/api/settings/share");
    if (revision === shareRevision && canUseStation() && activePage === "settings") renderShareStatus(result);
  } catch {
    // The next check can recover from a connection interruption.
  } finally {
    shareReading = false;
  }
}

function setShareBusy(value) {
  shareBusy = value;
  for (const button of $$("#station-share-receiver button, #share-send-form button")) button.disabled = value;
  $("#share-send-form fieldset").disabled = value;
  $("#share-send-form [name=code]").disabled = value;
}

async function changeShareReception(action) {
  if (!canUseStation() || !shareAvailable || shareBusy) return;
  const offerId = receiveOfferId;
  setShareBusy(true);
  shareRevision++;
  displayError("#share-receive-error", "");
  displayError("#share-receive-feedback", "");
  try {
    const result = await api("/api/settings/share", offerId ? { action, offerId } : { action });
    if (!canUseStation()) return;
    if (action === "accept") {
      renderShareStatus({ status: "idle" });
      await refreshRestoredSettings(result.appearance);
      displayError("#share-receive-feedback", ["Réglages appliqués.", ...result.warnings].join(" "));
    } else {
      const refused = action === "cancel" && receiveStatus === "pending";
      receiveCode = result.code || "";
      renderShareStatus(result);
      if (receiveCode) {
        $("#share-code").focus();
        $("#share-code").select();
      }
      if (refused) displayError("#share-receive-feedback", "Réglages refusés.");
    }
  } catch (error) {
    if (canUseStation()) displayError("#share-receive-error", error.message);
  } finally {
    setShareBusy(false);
    refreshShareStatus();
  }
}

async function copyShareCode() {
  if (!receiveCode) return;
  try {
    await navigator.clipboard.writeText(receiveCode);
    toast("Code de réception copié.");
  } catch {
    $("#share-code").focus();
    $("#share-code").select();
    toast("Code sélectionné. Copiez-le depuis le champ.");
  }
}

function openShareDialog(peer) {
  if (shareBusy || !shareAvailable) return;
  shareDestination = peer;
  text("#share-target", `Vers « ${peer.name} »`);
  displayError("#station-share-sent", "");
  displayError("#share-send-error", "");
  $("#station-share-dialog").showModal();
  $("#share-send-form [name=code]").focus();
}

async function sendSettings(form) {
  if (!canUseStation() || shareBusy || !shareDestination) return;
  const { code, includeIdentity, includeOutput, includeAppearance } = form.elements;
  const destination = shareDestination;
  setShareBusy(true);
  displayError("#share-send-error", "");
  try {
    const result = await api("/api/settings/share", {
      action: "send", target: destination.id, code: code.value.trim(), includeIdentity: includeIdentity.checked,
      includeOutput: includeOutput.checked, appearance: includeAppearance.checked ? readAppearance() : null,
    });
    if (canUseStation() && result.sent) {
      $("#station-share-dialog").close();
      const confirmation = `Réglages envoyés à « ${destination.name} ». En attente d’acceptation.`;
      displayError("#station-share-sent", result.warning ? `${confirmation} ${result.warning}` : confirmation);
    }
  } catch (error) {
    if (canUseStation()) displayError("#share-send-error", error.message);
  } finally {
    setShareBusy(false);
  }
}

async function configureMcp(action) {
  if (mcpBusy) return;
  mcpBusy = true;
  $("#mcp-rotate").disabled = $("#mcp-disable").disabled = true;
  try {
    const result = await api("/api/mcp", action ? { action } : undefined);
    if (!canUseStation()) return;
    $("#mcp-settings").hidden = !result.available;
    $("#mcp-address").value = `${location.origin}/mcp`;
    text("#mcp-state", result.enabled ? "Accès MCP activé." : "Accès MCP désactivé.");
    text("#mcp-rotate", result.enabled ? "Régénérer le jeton" : "Créer un jeton");
    $("#mcp-disable").hidden = !result.enabled;
    if (action) {
      $("#mcp-token").value = result.token || "";
      $("#mcp-token-field").hidden = !result.token;
      if (result.token) $("#mcp-token").select();
    }
  } catch (error) {
    if (action) toast(error.message, true);
  } finally {
    mcpBusy = false;
    $("#mcp-rotate").disabled = $("#mcp-disable").disabled = false;
  }
}

function resetPlayerApi() {
  playerApiRevision++;
  $("#player-api-controls").disabled = false;
  $("#player-api-token").value = "";
  $("#player-api-token-field").hidden = true;
  displayError("#player-api-feedback", "");
  displayError("#player-api-error", "");
}

function resetSmbShare() {
  smbRevision++;
  smbBusy = false;
  smbInfo = null;
  $("#smb-password").value = "";
  $("#smb-password-field").hidden = true;
  displayError("#smb-error", "");
}

function renderSmbShare() {
  $("#smb-settings").hidden = !smbInfo?.available;
  if (!smbInfo?.available) return;
  const { enabled, status, message, passwordReady, canEnable, share, username } = smbInfo;
  const working = smbBusy || status === "queued" || status === "working";
  $("#smb-connection").hidden = !enabled;
  $("#smb-address").value = `smb://${location.hostname}/${share}`;
  $("#smb-user").value = username;
  const enable = $("#smb-enable");
  enable.textContent = enabled ? "Générer un nouveau mot de passe" : "Activer le partage SMB";
  enable.disabled = working || !canEnable;
  const show = $("#smb-show-password");
  show.hidden = !passwordReady;
  show.disabled = working;
  const disable = $("#smb-disable");
  disable.hidden = !enabled;
  disable.disabled = working;
  text("#smb-status", message || (enabled ? "Partage SMB actif." : "Partage SMB désactivé."));
}

async function configureSmbShare(action) {
  if (!canUseStation() || smbBusy) return;
  const revision = smbRevision;
  smbBusy = true;
  if (action) displayError("#smb-error", "");
  renderSmbShare();
  try {
    const { password, ...status } = await api("/api/settings/import-share", action ? { action } : undefined);
    if (revision !== smbRevision) return;
    smbInfo = status;
    if (password || action === "disable" || action === "enable") {
      $("#smb-password").value = password || "";
      $("#smb-password-field").hidden = !password;
      if (password) $("#smb-password").select();
    }
  } catch (error) {
    if (action && revision === smbRevision) displayError("#smb-error", error.message);
  } finally {
    if (revision === smbRevision) {
      smbBusy = false;
      renderSmbShare();
    }
  }
}

async function configurePlayerApi(change) {
  const controls = $("#player-api-controls");
  if (!canUseStation() || controls.disabled) return;
  const revision = playerApiRevision;
  controls.disabled = true;
  displayError("#player-api-error", "");
  try {
    const result = await api("/api/settings/player-api", change);
    if (revision !== playerApiRevision) return;
    $("#player-api-settings").hidden = !result.available;
    $("#player-api-address").value = `${location.origin}/api/v1/player`;
    $("#player-api-devices").replaceChildren(...result.devices.map(({id, name}) => {
      const row = document.createElement("li");
      const label = document.createElement("strong");
      label.textContent = name;
      const revoke = document.createElement("button");
      revoke.type = "button";
      revoke.className = "button secondary";
      revoke.textContent = "Révoquer";
      revoke.setAttribute("aria-label", `Révoquer le jeton de ${name}`);
      revoke.addEventListener("click", () => configurePlayerApi({ action: "revoke", id }));
      row.append(label, revoke);
      return row;
    }));
    const token = $("#player-api-token");
    token.value = result.token || "";
    $("#player-api-token-field").hidden = !result.token;
    if (result.token) {
      $("#player-api-form").reset();
      displayError("#player-api-feedback", "Jeton créé. Copiez-le avant de quitter les réglages.");
    } else if (change) {
      displayError("#player-api-feedback", "Jeton révoqué.");
    }
  } catch (error) {
    if (revision === playerApiRevision && change) displayError("#player-api-error", error.message);
  } finally {
    if (revision === playerApiRevision) controls.disabled = false;
  }
}

function navigate() {
  const hash = location.hash.slice(1) || "overview";
  if (hash === "main") return;
  const updatesLink = hash === "updates";
  const available = Object.hasOwn(pages, hash) && (hash !== "multi-stations" || multiStation.enabled());
  const page = updatesLink ? "settings" : available ? hash : "overview";
  if (activePage === page) {
    if (updatesLink) $("#update-heading").focus();
    return;
  }
  activePage = page;
  multiStation.setActive(page === "multi-stations");
  audioTools.render(state, page === "overview");
  $$("[data-page]").forEach((node) => { node.hidden = node.id !== page; });
  $$("[data-route]").forEach((node) => {
    if (node.dataset.route === page) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  });
  text("#page-title", pages[page][0]);
  text("#page-subtitle", pages[page][1]);
  renderTabTitle();
  if (page === "library") {
    requestDlna();
    openLibrary(dlnaBrowse.source);
  }
  if (page === "podcasts") refreshPodcastOverview();
  if (page === "radios") {
    loadRadioFavorites();
    if (!radioLoaded && !radioLoading) searchRadios();
  }
  if (page === "settings") {
    detectOutputs();
    inspectUpdate();
    requestNetwork();
    requestDlna();
    configureMcp();
    configurePlayerApi();
    configureSmbShare();
    refreshShareStatus();
    $("#backup-settings").hidden = $("#station-discovery-settings").hidden = Boolean(session?.demo);
    if (updatesLink) $("#update-heading").focus();
  } else {
    $("#mcp-token").value = "";
    $("#mcp-token-field").hidden = true;
    resetPlayerApi();
    resetSmbShare();
  }
}

document.addEventListener("click", (event) => {
  const target = event.target.closest("button, a");
  if (!target || target.disabled) return;
  const data = target.dataset;
  if ("logout" in data) logout();
  if ("dismiss" in data) target.closest("dialog").close();
  if (data.dialog) {
    if (data.dialog === "bluetooth") {
      bluetoothError = "";
      renderBluetooth();
    }
    if (data.dialog === "ytcast") {
      ytcastError = "";
      renderYtcast();
    }
    $(`#${data.dialog}-dialog`).showModal();
    if (data.dialog === "bluetooth") loadBluetoothDevices();
  }
  if (data.bluetooth) changeBluetooth(data.bluetooth);
  if (data.ytcast) changeYtcast(data.ytcast);
  if (data.command) {
    const action = data.command;
    const value = ["repeat", "shuffle"].includes(action) ? !state?.[action] : undefined;
    const message = { update: "Indexation lancée.", clear: "File vidée." }[action];
    player(action, value, message);
    if (action === "update" && activePage === "library") setTimeout(() => loadLibrary(), 1000);
  }
  if ("playId" in data) player("play-id", Number(data.playId));
  if ("removeId" in data) player("remove-id", Number(data.removeId));
  if ("removeImport" in data) confirmImportRemoval(data.removeImport, data.revision);
  if ("folder" in data) {
    $("#library-search input").value = "";
    loadLibrary({ path: data.folder, query: "" });
  }
  if ("track" in data) player(`${data.mode}-track`, data.track, data.mode === "add" ? "Titre ajouté à la file." : "");
  if (data.openNetwork) {
    library.path = data.openNetwork;
    library.query = "";
    $("#library-search input").value = "";
    dlnaBrowse.source = "";
  }
  if (data.retryNetwork) requestNetwork({ action: "retry", id: data.retryNetwork });
  if (data.removeNetwork) requestNetwork({ action: "remove", id: data.removeNetwork });
  if (data.openDlna) dlnaBrowse.source = data.openDlna;
  if (data.addDlna) requestDlna({ action: "add", id: data.addDlna });
  if (data.removeDlna) requestDlna({ action: "remove", id: data.removeDlna });
  if ("dlnaFolder" in data) loadDlna([...dlnaBrowse.trail, { id: data.dlnaFolder, name: data.dlnaLabel }]);
  if ("dlnaCrumb" in data) loadDlna(dlnaBrowse.trail.slice(0, Number(data.dlnaCrumb) + 1));
  if (data.dlnaBatch) changeDlnaFolder(data.dlnaBatch === "play");
  if ("dlnaTrack" in data) change("/api/dlna/play",
    { source: dlnaBrowse.source, id: data.dlnaTrack, immediate: data.mode === "play" },
    data.mode === "add" ? "Titre ajouté à la file." : "");
  if (data.feed) loadPodcast(data.feed);
  if (data.podcastFavorite) changePodcastOverview("favorites", { enabled: data.podcastFavorite === "add" });
  if ("podcastAll" in data) changePodcastOverview("status", { read: true });
  if (data.podcastRead) changePodcastOverview("status", { key: data.podcastRead, read: data.podcastMark === "read" });
  if (data.radioPlay) playRadio(data.radioPlay);
  if (data.matterRadio) matterAction("radio", { id: data.matterRadio, target: state?.matterCasting?.connected?.id });
  if (data.radioFavorite) {
    const id = data.radioFavorite;
    saveRadioFavorite({ action: radioFavorites.some((station) => station.id === id) ? "remove" : "add", id });
  }
  if (data.episode) change("/api/podcasts/play", { feed: podcast.feed, key: data.episode, immediate: data.mode === "play" },
    data.mode === "add" ? "Épisode ajouté à la file." : "");
  if ("externalClose" in data) change("/api/external", { provider: "close" });
  if ("openHere" in data) {
    const form = target.closest("form");
    const service = providers[form.dataset.provider];
    try {
      const url = new URL(form.elements.url.value || service.url);
      if (url.protocol !== "https:" || url.username || url.password || !service.hosts.includes(url.host)) throw new Error();
      window.open(url.href, "_blank", "noopener");
    } catch {
      toast("Collez un lien HTTPS du service sélectionné.", true);
    }
  }
});

$("#library-search").addEventListener("submit", (event) => {
  event.preventDefault();
  loadLibrary({ query: event.currentTarget.elements.query.value.trim() });
});
$("#queue").addEventListener("pointerdown", (event) => {
  const handle = event.target.closest("[data-move-id]");
  if (!handle || event.button !== 0 || queueDrag || movingQueue || queuePageLoading) return;
  handle.setPointerCapture(event.pointerId);
  const row = handle.closest("[data-queue-id]");
  row.classList.add("dragging");
  queueDrag = { row, pointer: event.pointerId, frame: 0 };
});
$("#queue").addEventListener("pointermove", (event) => {
  if (!queueDrag || queueDrag.pointer !== event.pointerId) return;
  cancelAnimationFrame(queueDrag.frame);
  queueDrag.x = event.clientX;
  queueDrag.y = event.clientY;
  queueDragPosition();
});
$("#queue").addEventListener("pointerup", (event) => finishQueueDrag(event, true));
$("#queue").addEventListener("pointercancel", (event) => finishQueueDrag(event));
$("#queue").addEventListener("lostpointercapture", (event) => finishQueueDrag(event));
$("#queue").addEventListener("keydown", (event) => {
  const handle = event.target.closest("[data-move-id]");
  if (!handle || !["ArrowUp", "ArrowDown"].includes(event.key) || !state) return;
  event.preventDefault();
  const id = Number(handle.dataset.moveId);
  const queue = visibleQueue();
  const index = queue.findIndex((item) => item.id === id);
  const after = event.key === "ArrowDown";
  const target = queue[index + (after ? 1 : -1)];
  if (index >= 0 && target) moveQueue(id, target.id, after);
});
$("#queue-more").addEventListener("click", () => loadMoreQueue(true));
$("#library-more").addEventListener("click", () => loadLibrary({ append: true }));
$("#local-file-manager").addEventListener("toggle", (event) => {
  if (event.currentTarget.open) loadImportFiles();
});
$("#local-files-more").addEventListener("click", () => loadImportFiles(true));
$("#remove-import-form").addEventListener("submit", (event) => {
  event.preventDefault();
  removeImport(event.currentTarget);
});
$("#remove-import-dialog").addEventListener("cancel", (event) => {
  if (event.currentTarget.querySelector("[type=submit]").disabled) event.preventDefault();
});
$("#remove-import-dialog").addEventListener("close", () => { importRemoval = null; });
$("#choose-local-files").addEventListener("click", () => $("#local-files").click());
$("#local-files").addEventListener("change", (event) => {
  const files = [...event.currentTarget.files];
  event.currentTarget.value = "";
  uploadLocalFiles(files);
});
const uploadArea = $("#local-upload");
uploadArea.addEventListener("dragover", (event) => {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = localUploadBusy ? "none" : "copy";
  uploadArea.classList.toggle("is-over", !localUploadBusy);
});
uploadArea.addEventListener("dragleave", (event) => {
  if (!uploadArea.contains(event.relatedTarget)) uploadArea.classList.remove("is-over");
});
uploadArea.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadArea.classList.remove("is-over");
  uploadLocalFiles([...event.dataTransfer.files]);
});
$("#library-source").addEventListener("change", (event) => openLibrary(event.target.value));
$("#dlna-more").addEventListener("click", () => loadDlna(dlnaBrowse.trail, true));
$("#discover-dlna").addEventListener("click", () => requestDlna({ action: "discover" }));
$("#network-library-form [name=address]").addEventListener("input", (event) => {
  $("#smb-credentials").hidden = /^nfs:\/\/|^[^/]+:\//i.test(event.target.value) &&
    !/^smb:\/\//i.test(event.target.value);
});
$("#network-library-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const { name, address, username, password } = form.elements;
  const request = { action: "add", name: name.value.trim(), address: address.value.trim() };
  if (!$("#smb-credentials").hidden) {
    request.username = username.value;
    request.password = password.value;
  }
  if (await requestNetwork(request)) {
    form.reset();
    $("#smb-credentials").hidden = false;
    $("#smb-credentials").open = false;
  } else {
    password.value = "";
  }
});
$("#remember-session").addEventListener("change", async (event) => {
  const checkbox = event.currentTarget;
  checkbox.disabled = true;
  try {
    applySession(await api("/api/auth/remember", { enabled: checkbox.checked }));
    toast(checkbox.checked ? "Connexion mémorisée sur cet appareil." : "Connexion mémorisée désactivée.");
  } catch (error) {
    checkbox.checked = Boolean(session?.remember);
    toast(error.message, true);
  } finally {
    checkbox.disabled = false;
  }
});
$("#auth-retry").addEventListener("click", checkSession);
$("#login-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  submitAuth(form, "/api/auth/login", { username: form.elements.username.value, password: form.elements.password.value }, "#auth-error");
});
$("#setup-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = form.elements;
  if (fields.newPassword.value !== fields.confirmation.value) {
    displayError("#auth-error", "Les deux mots de passe doivent être identiques.");
    return;
  }
  submitAuth(form, "/api/auth/setup", { username: fields.username.value, password: fields.newPassword.value }, "#auth-error");
});
$("#account-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = form.elements;
  if (fields.newPassword.value !== fields.confirmation.value) {
    displayError("#password-error", "Les deux mots de passe doivent être identiques.");
    return;
  }
  const changeAccount = { username: fields.username.value, currentPassword: fields.currentPassword.value };
  if (fields.newPassword.value) changeAccount.newPassword = fields.newPassword.value;
  if (await submitAuth(form, "/api/auth/account", changeAccount, "#password-error")) {
    toast("Compte mis à jour.");
  }
});
$("#refresh-outputs").addEventListener("click", () => detectOutputs());
$("#audio-output").addEventListener("change", renderOutputs);
$("#outputs-form").addEventListener("submit", (event) => {
  event.preventDefault();
  detectOutputs($("#audio-output").value);
});
$("#hardware-volume").addEventListener("input", (event) => {
  fill(event.currentTarget);
  text("#hardware-volume-value", `${event.currentTarget.value} %`);
});
$("#hardware-mixer-form").addEventListener("submit", saveHardwareMixer);
$("#discover-airplay-output").addEventListener("click", () => changeAirplayOutput("discover"));
$("#discover-matter").addEventListener("click", () => matterAction("discover"));
$("#matter-destination").addEventListener("change", renderMatterCasting);
$("#connect-matter").addEventListener("click", () => matterAction("connect", { id: $("#matter-destination").value }));
$("#cancel-matter").addEventListener("click", () => matterAction("cancel"));
$("#matter-radio-stop").addEventListener("click", () => matterAction("stop", { id: state?.matterCasting?.connected?.id }));
$("#matter-pin-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const field = $("#matter-pin");
  const pin = field.value;
  field.value = "";
  matterAction("pin", { pin });
});
$("#clear-airplay-output").addEventListener("click", () => changeAirplayOutput("select", []));
$("#airplay-output-choices").addEventListener("change", () => {
  airplayOutputDraft = new Set($$("[data-airplay-speaker]:checked").map((input) => input.value));
  renderAirplayOutput();
});
$("#airplay-output-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (airplayOutputDraft?.size) changeAirplayOutput("select", [...airplayOutputDraft]);
});
$("#check-update").addEventListener("click", () => inspectUpdate());
$("#install-update").addEventListener("click", () => inspectUpdate(true));
$("#restart-station").addEventListener("click", restartStation);
$("#podcast-search").addEventListener("submit", (event) => {
  event.preventDefault();
  const fields = event.currentTarget.elements;
  findPodcasts(fields.query.value, fields.country.value);
});
$("#radio-search").addEventListener("submit", (event) => {
  event.preventDefault();
  searchRadios();
});
$("#radio-search [name=country]").addEventListener("change", searchRadios);
$("#radio-more").addEventListener("click", () => {
  const firstAdded = radioVisible;
  radioVisible += radioPageSize;
  renderRadios();
  $$("#radio-results [data-radio-favorite]")[firstAdded]?.focus({ preventScroll: true });
});
$("#radio-custom").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const { name, url } = form.elements;
  if (await saveRadioFavorite({ action: "custom", name: name.value.trim(), url: url.value.trim() })) {
    form.reset();
    form.closest("details").open = false;
    form.closest("details").querySelector("summary").focus();
  }
});
$("#podcast-url").addEventListener("submit", (event) => {
  event.preventDefault();
  loadPodcast(event.currentTarget.elements.url.value.trim());
});
$("#podcast-more").addEventListener("click", () => {
  podcast.visible += 25;
  renderPodcast();
});
$("#settings-form").addEventListener("input", () => { settingsDirty = true; });
$("#export-settings").addEventListener("click", () => transferSettings());
$("#restore-settings-form").addEventListener("submit", (event) => {
  event.preventDefault();
  transferSettings(event.currentTarget);
});
$("#scan-stations").addEventListener("click", scanStations);
$("#share-receive").addEventListener("click", () => changeShareReception("receive"));
$("#share-copy").addEventListener("click", copyShareCode);
$("#share-cancel").addEventListener("click", () => changeShareReception("cancel"));
$("#share-refuse").addEventListener("click", () => changeShareReception("cancel"));
$("#share-accept").addEventListener("click", () => changeShareReception("accept"));
$("#share-send-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendSettings(event.currentTarget);
});
$("#station-share-dialog").addEventListener("cancel", (event) => { if (shareBusy) event.preventDefault(); });
$("#station-share-dialog").addEventListener("close", () => {
  $("#share-send-form").reset();
  shareDestination = null;
});
$("#mcp-rotate").addEventListener("click", () => configureMcp("rotate"));
$("#mcp-disable").addEventListener("click", () => configureMcp("disable"));
$("#smb-enable").addEventListener("click", () => configureSmbShare("enable"));
$("#smb-show-password").addEventListener("click", () => configureSmbShare("password"));
$("#smb-disable").addEventListener("click", () => configureSmbShare("disable"));
$("#player-api-form").addEventListener("submit", (event) => {
  event.preventDefault();
  configurePlayerApi({ action: "create", name: event.currentTarget.elements.name.value });
});
$("#settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = event.currentTarget.elements;
  const settings = {
    name: fields.name.value,
    airplayName: fields.airplayName.value,
    bluetoothName: fields.bluetoothName.value,
    airplayEnabled: fields.airplayEnabled.checked,
  };
  if (await change("/api/settings", settings, "Réglages enregistrés.")) {
    settingsDirty = false;
    if (state) render();
  }
});
$("#service-grid").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  change("/api/external", { provider: form.dataset.provider, url: form.elements.url.value }, "Ouvert sur le Pi.");
});
for (const id of ["seek", "volume"]) {
  const range = $(`#${id}`);
  range.addEventListener("input", () => {
    editing.add(id);
    fill(range);
    text(id === "seek" ? "#elapsed" : "#volume-value", id === "seek" ? timeText(range.value) : `${range.value} %`);
  });
  range.addEventListener("change", async () => {
    await player(id, Number(range.value));
    editing.delete(id);
    if (state) renderPlayer();
  });
  range.addEventListener("blur", () => editing.delete(id));
}
$("#artwork").addEventListener("error", (event) => { event.currentTarget.hidden = true; });
$("#appearance-form").addEventListener("change", (event) => {
  const { mode, palette } = event.currentTarget.elements;
  setAppearance({ mode: mode.value, palette: palette.value });
});
systemAppearance?.addEventListener("change", () => { if (appearance.mode === "system") renderAppearance(); });
window.addEventListener("storage", (event) => {
  if (event.key === appearanceKey || event.key === null) {
    appearance = loadAppearance();
    renderAppearance();
  }
});
const multiStation = setupMultiStation({ api, icon });
window.addEventListener("hashchange", () => { if (canUseStation()) navigate(); });
$$("[data-icon]").forEach((node) => { if (icons[node.dataset.icon]) node.innerHTML = icon(node.dataset.icon); });
renderAppearance();
buildServices();
const audioTools = initAudioTools(requestAudioTools, isRemoteSource);
checkSession();
setInterval(refresh, 1800);
setInterval(loadBluetoothDevices, 3000);
setInterval(() => {
  if (canUseStation() && (updateInProgress() || !session.demo && performance.now() - lastUpdateCheck >= updateCheckInterval)) {
    inspectUpdate();
  }
}, 3000);
setInterval(refreshShareStatus, 3000);
setInterval(() => {
  if (activePage === "settings" && ["queued", "working"].includes(smbInfo?.status)) configureSmbShare();
}, 3000);
setInterval(() => {
  if (canUseStation() && activePage === "settings" && networkLibraries.some((item) =>
    ["pending", "removing"].includes(item.status))) requestNetwork();
}, 3500);
