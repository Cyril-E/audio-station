"use strict";

function setupMultiStation({ api, icon }) {
  const endpoint = "/api/multi-station";
  const get = (id) => document.getElementById(id);
  const navigation = document.querySelector('[data-route="multi-stations"]');
  const grid = get("multi-station-grid");
  const template = get("multi-station-card");
  const toggle = get("multi-station-toggle");
  const retry = get("multi-station-retry");
  const dialog = get("multi-station-dialog");
  const form = get("multi-station-form");
  const address = form.elements.address;
  const token = form.elements.token;
  const discovery = get("multi-station-discovery");
  const scan = get("multi-station-scan");
  const discovered = get("multi-station-discovered");
  const remove = get("multi-station-remove");
  const peerSettings = get("multi-station-peer-settings");
  const labels = {
    playing: "En lecture", paused: "En pause", idle: "À l’arrêt", external: "Lecture externe",
    offline: "Hors ligne", pairing: "Accès à renouveler", unavailable: "Indisponible",
  };
  const sources = {
    local: "Musique du Pi", nas: "NAS", dlna: "DLNA", radio: "Radio", podcast: "Podcast",
    airplay: "AirPlay", bluetooth: "Bluetooth", web: "Service web", ytcast: "YouTube Cast",
  };
  let enabled = false;
  let active = false;
  let cards = [];
  let listRequest = 0;
  let scanRequest = 0;
  let editing = null;
  let busy = false;

  function message(node, value) {
    node.textContent = value;
    node.hidden = !value;
  }

  function setAccess(allowed) {
    enabled = Boolean(allowed);
    navigation.hidden = !enabled;
    document.documentElement.classList.toggle("multi-station-enabled", enabled);
    get("multi-station-open").hidden = !enabled;
    toggle.textContent = enabled ? "Désactiver" : "Activer";
    toggle.setAttribute("aria-pressed", String(enabled));
    if (!enabled) {
      setActive(false);
      message(get("multi-station-settings-error"), "");
    }
  }

  function setVolume(card, value) {
    card.volume.value = value ?? 0;
    card.volume.style.setProperty("--fill", `${card.volume.value}%`);
    card.volumeValue.textContent = value == null ? "—" : `${value} %`;
  }

  function renderPlayer(card) {
    const { player, state, error } = card.result ?? {};
    const current = player?.current;
    const name = player?.name || card.station.name;
    const status = player?.playback || state;
    const external = status === "external";
    const hasQueue = player?.queueLength > 0;
    card.room.textContent = name;
    card.status.textContent = labels[status] || "Connexion…";
    card.status.dataset.state = status || "";
    card.title.textContent = current?.liveTitle || current?.title ||
      (external ? "Diffusion en cours" : player ? "Aucun titre sélectionné" : "Lecture");
    message(card.source, Object.hasOwn(sources, player?.source) ? sources[player.source] : "");
    message(card.artist, current?.artist || (current?.liveTitle ? current.title : "") || "");
    message(card.error, card.errorText || error || "");
    card.open.setAttribute("aria-label", `Ouvrir la station ${name}`);
    const canControl = Boolean(player?.controllable && !card.sending);
    for (const button of card.controls) {
      const command = button.dataset.multiCommand;
      button.disabled = !canControl || (command === "stop" ? status === "idle" : !hasQueue);
    }
    const playCommand = player?.playback === "playing" ? "pause" : "play";
    if (card.play.dataset.multiCommand !== playCommand) {
      card.play.dataset.multiCommand = playCommand;
      card.play.firstElementChild.innerHTML = icon(playCommand);
      const label = playCommand === "pause" ? "Mettre en pause" : "Lire";
      card.play.title = label;
      card.play.setAttribute("aria-label", label);
    }
    const volume = Number.isInteger(player?.volume) ? player.volume : null;
    card.volume.disabled = !canControl || volume === null;
    card.volume.setAttribute("aria-label", `Volume de ${name}`);
    if (!card.adjusting) setVolume(card, volume);
  }

  async function readPlayer(card) {
    if (card.reading || card.sending) return;
    card.reading = true;
    const revision = card.revision;
    try {
      const result = await api(`${endpoint}/${card.station.id}`);
      if (card.revision === revision) {
        card.result = result;
      }
    } catch (error) {
      if (card.revision === revision) card.result = { state: "unavailable", error: error.message };
    } finally {
      card.reading = false;
      if (card.revision === revision) renderPlayer(card);
    }
  }

  async function send(card, command, value) {
    if (card.sending) return;
    card.sending = true;
    card.revision++;
    card.errorText = "";
    renderPlayer(card);
    try {
      card.result = await api(`${endpoint}/${card.station.id}`, { command, value });
    } catch (error) {
      card.errorText = error.message;
    } finally {
      card.sending = false;
      renderPlayer(card);
      if (card.errorText) readPlayer(card);
    }
  }

  function createCard(station) {
    const node = template.content.firstElementChild.cloneNode(true);
    const select = (name) => node.querySelector(`[data-${name}]`);
    for (const target of node.querySelectorAll("[data-icon]")) target.innerHTML = icon(target.dataset.icon);
    const local = station.id === "local";
    select("master").hidden = !local;
    const open = select("open");
    open.href = local ? "#overview" : `${station.origin}/`;
    if (!local) {
      open.target = "_blank";
      open.rel = "noopener";
    }
    const edit = select("edit");
    edit.hidden = local;
    edit.addEventListener("click", () => openDialog(station));
    const card = {
      station, node, open, room: select("room"), status: select("status"), title: select("title"),
      source: select("source"), artist: select("artist"), error: select("error"),
      volume: node.querySelector('input[type="range"]'), volumeValue: select("volume-value"),
      play: node.querySelector(".multi-play"), controls: node.querySelectorAll("[data-multi-command]"),
      revision: 0,
    };
    for (const button of card.controls) {
      button.addEventListener("click", () => send(card, button.dataset.multiCommand));
    }
    card.volume.addEventListener("input", () => {
      card.adjusting = true;
      setVolume(card, Number(card.volume.value));
    });
    card.volume.addEventListener("change", () => {
      card.adjusting = false;
      send(card, "volume", Number(card.volume.value));
    });
    card.volume.addEventListener("blur", () => {
      card.adjusting = false;
      renderPlayer(card);
    });
    renderPlayer(card);
    return card;
  }

  function poll() {
    if (active && !document.hidden) cards.forEach(readPlayer);
  }

  function showStations(stations) {
    cards = stations.map(createCard);
    grid.replaceChildren(...cards.map((card) => card.node));
    poll();
  }

  async function loadStations() {
    const request = ++listRequest;
    const feedback = get("multi-station-feedback");
    retry.hidden = true;
    message(feedback, "Chargement des stations…");
    try {
      const result = await api(endpoint);
      if (request !== listRequest) return;
      showStations(result.stations);
      message(feedback, "");
    } catch (error) {
      if (request !== listRequest) return;
      message(feedback, error.message);
      retry.hidden = false;
    }
  }

  function setActive(next) {
    if (active === next) return;
    active = next;
    if (active) {
      loadStations();
    } else {
      ++listRequest;
      cards = [];
      grid.replaceChildren();
      if (dialog.open) dialog.close();
    }
  }

  function updatePeerSettingsLink() {
    peerSettings.hidden = true;
    const value = address.value.trim();
    if (!value) return;
    const explicit = value.includes("://");
    try {
      const url = new URL(explicit ? value : `http://${value}`);
      if (url.protocol !== "http:" || url.username || url.password) return;
      if (!explicit && !/:\d+$/.test(value.split("/")[0])) url.port = "8080";
      peerSettings.href = `${url.origin}/#settings`;
      peerSettings.hidden = false;
    } catch {
      peerSettings.removeAttribute("href");
    }
  }

  async function detectStations() {
    const request = ++scanRequest;
    const feedback = get("multi-station-scan-feedback");
    scan.disabled = true;
    discovered.replaceChildren();
    message(feedback, "Recherche sur le réseau…");
    try {
      const stations = await api("/api/stations");
      if (request !== scanRequest) return;
      const origins = new Set(cards.map(({ station }) => station.origin));
      const available = stations.filter((station) => !origins.has(`http://${station.address}:${station.port}`) &&
        !origins.has(`http://${station.hostname}:${station.port}`));
      for (const station of available) {
        const row = document.createElement("li");
        const button = document.createElement("button");
        button.className = "button secondary";
        button.type = "button";
        button.textContent = station.name;
        const origin = `http://${station.hostname || station.address}:${station.port}`;
        button.title = origin;
        button.addEventListener("click", () => {
          address.value = origin;
          updatePeerSettingsLink();
          token.focus();
        });
        row.append(button);
        discovered.append(row);
      }
      message(feedback, available.length ? "" : "Aucune autre station détectée. Saisissez son adresse pour l’ajouter.");
    } catch (error) {
      if (request === scanRequest) message(feedback, error.message);
    } finally {
      if (request === scanRequest) scan.disabled = false;
    }
  }

  function openDialog(station = null) {
    editing = station;
    form.reset();
    address.value = station?.origin || "";
    get("multi-station-dialog-title").textContent = station ? `Modifier ${station.name}` : "Ajouter une station";
    discovery.hidden = Boolean(station);
    remove.hidden = !station;
    message(get("multi-station-form-error"), "");
    updatePeerSettingsLink();
    dialog.showModal();
    if (!station) detectStations();
  }

  async function changeAssociation(data) {
    if (busy) return;
    busy = true;
    const buttons = form.querySelectorAll("button");
    buttons.forEach((button) => { button.disabled = true; });
    message(get("multi-station-form-error"), "");
    const edited = editing;
    try {
      const result = await api(endpoint, data);
      dialog.close();
      if (active) {
        ++listRequest;
        message(get("multi-station-feedback"), "");
        retry.hidden = true;
        showStations(result.stations);
        const focus = edited && data.action !== "remove"
          ? cards.find((card) => card.station.id === edited.id)?.node.querySelector("[data-edit]") : get("multi-station-add");
        focus?.focus();
      }
    } catch (error) {
      message(get("multi-station-form-error"), error.message);
    } finally {
      busy = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    const feedback = get("multi-station-settings-error");
    message(feedback, "");
    try {
      const result = await api(endpoint, { action: "enable", enabled: !enabled });
      setAccess(result.enabled);
    } catch (error) {
      message(feedback, error.message);
    } finally {
      toggle.disabled = false;
    }
  });
  get("multi-station-add").addEventListener("click", () => openDialog());
  retry.addEventListener("click", loadStations);
  scan.addEventListener("click", detectStations);
  address.addEventListener("input", updatePeerSettingsLink);
  remove.addEventListener("click", () => changeAssociation({ action: "remove", id: editing.id }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    changeAssociation({ action: "save", id: editing?.id, address: address.value, token: token.value });
  });
  dialog.addEventListener("cancel", (event) => { if (busy) event.preventDefault(); });
  dialog.addEventListener("close", () => {
    ++scanRequest;
    form.reset();
    editing = null;
  });
  document.addEventListener("visibilitychange", poll);
  setInterval(poll, 4500);
  return { setAccess, setActive, enabled: () => enabled };
}
