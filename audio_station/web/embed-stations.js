"use strict";

const get = (id) => document.getElementById(id);
const login = get("embed-login");
const retry = get("embed-auth-retry");
const logout = get("embed-logout");
let checkingSession = false;

function showMessage(node, text) {
  node.textContent = text;
  node.hidden = !text;
}

async function api(path, data, signal) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Audio-Station": "1" },
    body: JSON.stringify(data),
  };
  const response = await fetch(`.${path}`, { ...options, signal });
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    if ((!path.startsWith("/api/auth/") && response.status === 401) || result?.code === "setup_required") checkSession();
    throw new Error(result?.error || "Impossible d’accéder à la station.");
  }
  return result;
}

const stations = setupMultiStation({ api, icon, fullStationPath: "./open" });

function showSession(session) {
  const authenticated = Boolean(session.authenticated);
  const available = authenticated && Boolean(session.multiStation);
  get("embed-auth").hidden = authenticated;
  get("embed-player").hidden = !authenticated;
  get("embed-master-disabled").hidden = available;
  get("multi-stations").hidden = !available;
  logout.hidden = Boolean(session.demo);
  login.hidden = authenticated || Boolean(session.setupRequired);
  get("embed-setup").hidden = !session.setupRequired;
  showMessage(get("embed-auth-status"), session.setupRequired ? "Créez d’abord le compte de cette station." : "");
  showMessage(get("embed-auth-error"), "");
  showMessage(get("embed-player-error"), "");
  retry.hidden = true;
  if (!authenticated && session.username && !login.elements.username.value) {
    login.elements.username.value = session.username;
  }
  stations.setAccess(available);
  stations.setActive(available);
}

async function checkSession() {
  if (checkingSession) return;
  checkingSession = true;
  retry.disabled = true;
  try {
    showSession(await api("/api/auth/session"));
  } catch (error) {
    showMessage(get("embed-auth-status"), "");
    showMessage(get("embed-auth-error"), error.message);
    retry.hidden = false;
  } finally {
    retry.disabled = false;
    checkingSession = false;
  }
}

login.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = login.querySelector('button[type="submit"]');
  if (button.disabled) return;
  const { username, password, remember } = login.elements;
  button.disabled = true;
  showMessage(get("embed-auth-error"), "");
  try {
    let session = await api("/api/auth/login", { username: username.value, password: password.value });
    let notice = "";
    if (remember.checked) {
      try {
        session = await api("/api/auth/remember", { enabled: true });
      } catch {
        notice = "Impossible de mémoriser la connexion sur cet écran.";
      }
    }
    showSession(session);
    showMessage(get("embed-player-error"), notice);
  } catch (error) {
    showMessage(get("embed-auth-error"), error.message);
  } finally {
    password.value = "";
    button.disabled = false;
  }
});

logout.addEventListener("click", async () => {
  logout.disabled = true;
  try {
    showSession(await api("/api/auth/logout", {}));
  } catch (error) {
    showMessage(get("embed-player-error"), error.message);
  } finally {
    logout.disabled = false;
  }
});

retry.addEventListener("click", checkSession);
const associationDialog = get("multi-station-dialog");
associationDialog.querySelector("[data-dismiss]").addEventListener("click", () => associationDialog.close());
const appearance = window.matchMedia?.("(prefers-color-scheme: dark)");
// Dashboard Maison selects a theme per display independently of the OS.
let dashboardRoot;
if (window.parent !== window) {
  try {
    dashboardRoot = window.parent.document.documentElement;
  } catch {
    // Use the system theme if the parent document is inaccessible.
  }
}
function updateAppearance() {
  const theme = dashboardRoot?.dataset.theme;
  document.documentElement.dataset.mode = ["light", "dark"].includes(theme) ? theme :
    appearance?.matches ? "dark" : "light";
}
if (dashboardRoot) {
  const observer = new MutationObserver(updateAppearance);
  window.addEventListener("pageshow", () => {
    observer.observe(dashboardRoot, { attributes: true, attributeFilter: ["data-theme"] });
    updateAppearance();
  });
  window.addEventListener("pagehide", () => observer.disconnect());
}
appearance?.addEventListener?.("change", updateAppearance);
updateAppearance();
renderStationIcons();
checkSession();
