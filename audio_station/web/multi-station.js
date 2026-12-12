"use strict";

function setupMultiStation({ api, icon, fullStationPath = "" }) {
  const endpoint = "/api/multi-station";
  const get = (id) => document.getElementById(id);
  const navigation = document.querySelector('[data-route="multi-stations"]');
  const grid = get("multi-station-grid");
  const template = get("multi-station-card");
  const toggle = get("multi-station-toggle");
  const openMultiStation = get("multi-station-open");
  const settingsError = get("multi-station-settings-error");
  const retry = get("multi-station-retry");
  const addStation = get("multi-station-add");
  const dialog = get("multi-station-dialog");
  const form = get("multi-station-form");
  const address = form.elements.address;
  const token = form.elements.token;
  const discovery = get("multi-station-discovery");
  const scan = get("multi-station-scan");
  const discovered = get("multi-station-discovered");
  const remove = get("multi-station-remove");
  const peerSettings = get("multi-station-peer-settings");
  const groupEndpoint = `${endpoint}/group`;
  const groupBody = get("multi-group-body");
  const groupRooms = get("multi-group-rooms");
  const groupTemplate = get("multi-group-room");
  const groupStart = get("multi-group-start");
  const groupToggle = get("multi-group-toggle");
  const groupStop = get("multi-group-stop");
  const labels = {
    playing: "En lecture", paused: "En pause", idle: "À l’arrêt", external: "Lecture externe",
    offline: "Hors ligne", pairing: "Accès à renouveler", unavailable: "Indisponible",
  };
  const sources = {
    local: "Musique du Pi", nas: "NAS", dlna: "DLNA", radio: "Radio", podcast: "Podcast",
    airplay: "AirPlay", bluetooth: "Bluetooth", web: "Service web", ytcast: "YouTube Cast", sync: "Groupe synchronisé",
  };
  const selectedRooms = new Set();
  const roomControls = new Map();
  let group = null;
  let groupError = "";
  let groupReadError = "";
  let groupBusy = "";
  let groupReading = false;
  let groupRevision = 0;
  let enabled = false;
  let active = false;
  let cards = [];
  let listRequest = 0;
  let scanRequest = 0;
  let editing = null;
  let busy = false;

  function message(node, value) {
    if (node.textContent !== value) node.textContent = value;
    node.hidden = !value;
  }

  function setAccess(allowed) {
    enabled = Boolean(allowed);
    if (navigation) navigation.hidden = !enabled;
    document.documentElement.classList.toggle("multi-station-enabled", enabled);
    if (openMultiStation) openMultiStation.hidden = !enabled;
    if (toggle) {
      toggle.textContent = enabled ? "Désactiver" : "Activer";
      toggle.setAttribute("aria-pressed", String(enabled));
    }
    if (!enabled) {
      setActive(false);
      selectedRooms.clear();
      if (settingsError) message(settingsError, "");
    }
  }

  function setVolume(card, value) {
    card.volume.value = value ?? 0;
    card.volume.style.setProperty("--fill", `${card.volume.value}%`);
    card.volumeValue.textContent = value == null ? "—" : `${value} %`;
  }

  function roomAvailable(room) {
    const result = cards.find((card) => card.station.id === room.id)?.result;
    const player = result?.player;
    return Boolean((player?.syncAvailable ?? room.connected) && !result?.state &&
      player?.playback !== "external" && !player?.receivingGroup);
  }

  function makeRoomControls(id) {
    const node = groupTemplate.content.firstElementChild.cloneNode(true);
    const check = node.querySelector('input[type="checkbox"]');
    const level = node.querySelector("[data-level]");
    const controls = {
      node, check, level, volume: level.querySelector("input"),
      volumeValue: level.querySelector("[data-volume-value]"),
    };
    check.addEventListener("change", () => {
      if (check.checked) selectedRooms.add(id);
      else selectedRooms.delete(id);
      renderGroup();
    });
    controls.volume.addEventListener("input", () => {
      controls.adjusting = true;
      setVolume(controls, Number(controls.volume.value));
    });
    controls.volume.addEventListener("change", () => {
      controls.adjusting = false;
      controls.requested = Number(controls.volume.value);
      changeGroup({ action: "volume", id, value: controls.requested }).finally(() => {
        controls.requested = null;
        if (active) renderGroup();
      });
    });
    controls.volume.addEventListener("blur", () => { controls.adjusting = false; });
    return controls;
  }

  function renderGroupRooms(rooms, availableRooms, running, pending) {
    const ids = new Set(rooms.map((room) => room.id));
    for (const [id, controls] of roomControls) {
      if (ids.has(id)) continue;
      controls.node.remove();
      roomControls.delete(id);
    }
    for (const room of rooms) {
      if (!roomControls.has(room.id)) {
        const controls = makeRoomControls(room.id);
        roomControls.set(room.id, controls);
        groupRooms.append(controls.node);
      }
      const controls = roomControls.get(room.id);
      const { node, check, level, volume, adjusting, requested } = controls;
      const available = availableRooms.has(room.id);
      const connected = room.connected;
      const selected = selectedRooms.has(room.id);
      node.querySelector("[data-name]").textContent = room.name;
      message(node.querySelector("[data-status]"), running ? connected ? "" : "Déconnectée" : available ? "" : "Indisponible");
      check.checked = !running && selected;
      check.hidden = running;
      check.disabled = pending || (!available && !selected);
      level.hidden = !running;
      volume.setAttribute("aria-label", `Volume de ${room.name} dans le groupe`);
      volume.disabled = !running || !connected || pending || !Number.isInteger(room.volume);
      if (!adjusting) setVolume(controls, requested ?? room.volume);
    }
  }

  function renderGroup() {
    const rooms = group?.rooms ?? [];
    const running = Boolean(group?.active);
    const pending = Boolean(groupBusy || groupReadError);
    // The master cannot change its room list until the group has stopped.
    addStation.disabled = running || Boolean(groupBusy);
    addStation.title = running ? "Arrêtez le groupe pour modifier la liste des stations." : "";
    const local = cards.find((card) => card.station.id === "local");
    const player = local?.result?.player;
    const track = group?.track ?? player?.current;
    const canPlay = player?.queueLength > 0 && player.playback !== "external";
    const chosen = rooms.filter((room) => selectedRooms.has(room.id));
    const availableRooms = new Set(rooms.filter(roomAvailable).map((room) => room.id));
    const hasOfflineSelection = chosen.some((room) => !availableRooms.has(room.id));
    const starting = groupBusy === "start";
    let state = "Vérification de la disponibilité…";
    if (groupReadError) state = "État du groupe à vérifier.";
    else if (running) state = `${labels[group.playback] || "À l’arrêt"} · ${rooms.length} pièces`;
    else if (group?.available) state = "";
    else if (group || groupError) state = "La lecture synchronisée est indisponible.";
    message(get("multi-group-status"), state);
    message(get("multi-group-error"), groupReadError || groupError || group?.error || "");
    groupBody.hidden = !group?.available && !running;
    get("multi-group-transport").hidden = !running;
    if (groupBody.hidden) return;
    get("multi-group-setup-actions").hidden = running;
    get("multi-group-source-links").hidden = running;
    get("multi-group-room-title").textContent = running ? "Volume par pièce" : "Pièces à synchroniser";
    get("multi-group-source-name").textContent = local ? `File d’attente · ${player?.name || local.station.name}` : "File d’attente de la station maître";
    get("multi-group-track").textContent = track?.liveTitle || track?.title || (canPlay ? "File d’attente prête" : "Aucun titre prêt à diffuser");
    message(get("multi-group-artist"), track?.artist || "");
    groupStart.disabled = pending || !canPlay || chosen.length < 2 || hasOfflineSelection;
    groupStart.lastElementChild.textContent = starting ? "Connexion des pièces…" : "Lire en groupe";
    const hint = !canPlay ? "Choisissez une musique ou une radio sur la station maître."
      : availableRooms.size < 2 ? "Deux pièces compatibles et joignables sont nécessaires."
        : hasOfflineSelection ? "Décochez les pièces sélectionnées qui sont indisponibles."
          : chosen.length < 2 ? "Cochez au moins deux pièces." : "";
    message(get("multi-group-hint"), hint);
    const action = group?.playback === "playing" ? "pause" : "play";
    if (groupToggle.dataset.action !== action) {
      groupToggle.dataset.action = action;
      groupToggle.firstElementChild.innerHTML = icon(action);
      groupToggle.lastElementChild.textContent = action === "pause" ? "Mettre en pause" : "Reprendre";
    }
    groupToggle.disabled = pending || (action === "play" && !canPlay);
    groupStop.disabled = Boolean(groupBusy);
    renderGroupRooms(rooms, availableRooms, running, pending);
  }

  function updateGroup(result) {
    groupReadError = "";
    group = result;
    if (result.active) {
      selectedRooms.clear();
      for (const room of result.rooms) selectedRooms.add(room.id);
    }
    renderGroup();
    cards.forEach(renderPlayer);
  }

  // A stalled read must not block all subsequent polls. Never interrupt a command.
  async function read(path) {
    try {
      return await api(path, undefined, AbortSignal.timeout?.(12000));
    } catch (error) {
      if (error.name === "TimeoutError") throw new Error("La station met trop de temps à répondre.");
      throw error;
    }
  }

  async function readGroup() {
    if (groupReading || groupBusy) return;
    groupReading = true;
    const revision = groupRevision;
    try {
      const result = await read(groupEndpoint);
      if (active && revision === groupRevision) {
        updateGroup(result);
      }
    } catch {
      if (active && revision === groupRevision) {
        groupReadError = "Impossible d’actualiser le groupe. Nouvel essai automatique.";
        renderGroup();
      }
    } finally {
      groupReading = false;
    }
  }

  async function changeGroup(command) {
    if (groupBusy || !active || (groupReadError && command.action !== "stop")) return;
    groupBusy = command.action;
    groupError = "";
    const revision = ++groupRevision;
    const focused = document.activeElement;
    renderGroup();
    cards.forEach(renderPlayer);
    try {
      const result = await api(groupEndpoint, command);
      if (active && revision === groupRevision) updateGroup(result);
    } catch (error) {
      if (active && revision === groupRevision) groupError = error.message;
    } finally {
      groupBusy = "";
      if (active) {
        renderGroup();
        cards.forEach(renderPlayer);
        if (focused === groupStart && group?.active) groupToggle.focus();
        if (!groupError && command.action === "stop") {
          if (focused === groupStop && !groupStart.disabled) groupStart.focus();
          poll();
        }
        if (command.action === "volume" && document.activeElement === document.body && focused?.type === "range"
            && focused.isConnected && !focused.disabled) focused.focus();
      }
    }
  }

  function groupPlayer(id) {
    const room = group?.active && group.rooms.find((entry) => entry.id === id);
    if (room) return room.connected
      ? { label: "Dans le groupe", state: group.playback }
      : { label: "Groupe déconnecté", state: "offline" };
    if (group?.active && id === "local") return { label: "Source du groupe", state: group.playback };
    if (groupBusy === "start" && (id === "local" || selectedRooms.has(id))) return { label: "Connexion au groupe…" };
    return null;
  }

  function renderPlayer(card) {
    const { player, state, error } = card.result ?? {};
    const grouped = groupPlayer(card.station.id);
    const synchronized = Boolean(group?.active && grouped);
    const name = player?.name || card.station.name;
    const status = grouped?.state || player?.playback || state;
    const current = synchronized ? group.track : player?.current;
    const source = synchronized ? current?.source : player?.source;
    const external = status === "external";
    const hasQueue = player?.queueLength > 0;
    card.room.textContent = name;
    card.status.textContent = grouped?.label || labels[status] || "Connexion…";
    card.status.dataset.state = status || "";
    card.title.textContent = current?.liveTitle || current?.title ||
      (external ? "Diffusion en cours" : player ? "Aucun titre sélectionné" : "Lecture");
    message(card.source, Object.hasOwn(sources, source) ? sources[source] : "");
    card.track.hidden = synchronized && status === "offline";
    card.transport.hidden = synchronized;
    message(card.artist, current?.artist || (current?.liveTitle ? current.title : "") || "");
    message(card.error, card.errorText || error || "");
    card.open.setAttribute("aria-label", `Ouvrir la station ${name}`);
    const canControl = Boolean(player?.controllable && !card.sending && !grouped && !player.receivingGroup);
    card.edit.disabled = addStation.disabled;
    card.edit.title = addStation.title;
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
      const result = await read(`${endpoint}/${card.station.id}`);
      if (card.revision === revision) {
        card.result = result;
      }
    } catch (error) {
      if (card.revision === revision) card.result = { state: "unavailable", error: error.message };
    } finally {
      card.reading = false;
      if (card.revision === revision) {
        renderPlayer(card);
        if (!group?.active || card.station.id === "local") renderGroup();
      }
    }
  }

  async function send(card, command, value) {
    if (card.sending || groupPlayer(card.station.id) || card.result?.player?.receivingGroup) return;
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
      if (card.station.id === "local") renderGroup();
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
    open.href = local ? `${fullStationPath}#overview` : `${station.origin}/`;
    if (!local || fullStationPath) {
      open.target = "_blank";
      open.rel = "noopener";
    }
    const edit = select("edit");
    edit.hidden = local;
    edit.addEventListener("click", () => openDialog(station));
    const card = {
      station, node, open, edit, room: select("room"), status: select("status"), title: select("title"),
      source: select("source"), artist: select("artist"), error: select("error"),
      track: node.querySelector(".multi-track"), transport: node.querySelector(".multi-controls"),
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
    if (active && !document.hidden) {
      cards.forEach(readPlayer);
      readGroup();
    }
  }

  function showStations(stations) {
    cards = stations.map(createCard);
    message(get("multi-count"), stations.length === 1 ? "1 pièce" : String(stations.length) + " pièces");
    grid.replaceChildren(...cards.map((card) => card.node));
    poll();
  }

  async function loadStations() {
    const request = ++listRequest;
    const feedback = get("multi-station-feedback");
    retry.hidden = true;
    message(feedback, "Chargement des stations…");
    try {
      const result = await read(endpoint);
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
      ++groupRevision;
      group = null;
      groupReadError = "";
      groupError = "";
      groupRooms.replaceChildren();
      roomControls.clear();
      cards = [];
      get("multi-count").hidden = true;
      grid.replaceChildren();
      renderGroup();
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
          ? cards.find((card) => card.station.id === edited.id)?.node.querySelector("[data-edit]") : addStation;
        focus?.focus();
      }
    } catch (error) {
      message(get("multi-station-form-error"), error.message);
    } finally {
      busy = false;
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  if (fullStationPath) {
    for (const link of get("multi-group-source-links").querySelectorAll("a[href]")) {
      link.href = `${fullStationPath}${link.hash}`;
      link.target = "_blank";
      link.rel = "noopener";
    }
  }

  toggle?.addEventListener("click", async () => {
    toggle.disabled = true;
    message(settingsError, "");
    try {
      const result = await api(endpoint, { action: "enable", enabled: !enabled });
      setAccess(result.enabled);
    } catch (error) {
      message(settingsError, error.message);
    } finally {
      toggle.disabled = false;
    }
  });
  addStation.addEventListener("click", () => openDialog());
  groupStart.addEventListener("click", () => {
    const ids = group.rooms.filter((room) => selectedRooms.has(room.id)).map((room) => room.id);
    changeGroup({ action: "start", ids });
  });
  groupToggle.addEventListener("click", () => changeGroup({ action: groupToggle.dataset.action }));
  groupStop.addEventListener("click", () => changeGroup({ action: "stop" }));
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
