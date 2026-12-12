// Optional browser tests using a local demo station.
const { after, before, test } = require("node:test");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { join } = require("node:path");
const { setTimeout: delay } = require("node:timers/promises");
const playwright = require("playwright");

let browser;
let server;
let origin;

before(async () => {
  server = spawn("python3", ["-u", "-c", [
    "from audio_station.server import Server, DemoStation",
    "with Server(('127.0.0.1', 0), DemoStation('Salon'), None) as server:",
    "    print(server.server_port)",
    "    server.serve_forever()",
  ].join("\n")], { cwd: join(__dirname, ".."), stdio: ["ignore", "pipe", "inherit"] });
  const [port] = await once(server.stdout, "data", { signal: AbortSignal.timeout(10000) });
  origin = "http://127.0.0.1:" + Number(port);
  browser = await playwright[process.env.MAP_BROWSER || "chromium"].launch();
});

after(async () => {
  server?.kill();
  await browser?.close();
});

async function freshPage(t, width = 390, height = 844) {
  const page = await browser.newPage({ viewport: { width, height }, hasTouch: true, colorScheme: "light" });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  t.after(async () => {
    await page.close();
    assert.deepEqual(errors, []);
  });
  return page;
}

test("A slow first snapshot is rendered without overlapping requests", async (t) => {
  const page = await freshPage(t);
  let count = 0;
  await page.route("**/api/state", async (route) => {
    count++;
    await delay(2150);
    await route.continue();
  });
  await page.goto(origin + "/#overview");
  await page.locator('#room-name:text("Salon")').waitFor();
  assert.equal(count, 1);
  assert.equal(await page.locator("#station-view").evaluate((el) => el.scrollTop), 0);
});

test("Navigation, local transport, shortcuts and appearance on a phone", async (t) => {
  const page = await freshPage(t);
  await page.goto(origin);
  await page.locator(".queue-row[aria-current]").waitFor();
  await page.click("#theme-toggle");
  await page.click('[data-spectrum-mode="history"]');
  await page.reload();
  await page.locator("#overview").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-mode"), "dark");
  assert.equal(await page.locator('[aria-pressed="true"][data-spectrum-mode]').getAttribute("data-spectrum-mode"), "history");
  await page.click('[data-route="library"]');
  await page.locator("#mini-player").waitFor();
  assert.equal(await page.title(), "Salon · Bibliothèque");
  const field = await page.locator("#library-search").boundingBox();
  const index = await page.locator('#library [data-command="update"]').boundingBox();
  assert.ok(field.y + field.height <= index.y, "Indexing covers the search field");
  const first = await page.textContent("#mini-title");
  await page.click('#mini-player [data-command="next"]');
  await page.waitForFunction((old) => document.querySelector("#mini-title").textContent !== old, first);
  await page.click(".mini-meta");
  await page.locator("#overview").waitFor();
  assert.equal(await page.isHidden("#mini-player"), true);
  assert.equal(await page.textContent("#now-title"), await page.textContent("#mini-title"));
  await page.locator("#station-view").evaluate((el) => { el.scrollTop = el.scrollHeight; });
  await page.locator("#mini-player").waitFor();
  await page.click(".mini-meta");
  await page.locator("#mini-player").waitFor({ state: "hidden" });
  assert.equal(await page.locator("#station-view").evaluate((el) => el.scrollTop), 0);
  await page.click(".output-link");
  await page.locator("#output h3:focus").waitFor();
  assert.equal(await page.locator('[data-route="settings"]').getAttribute("aria-current"), "page");
  await page.click('.settings-shortcuts [href="#updates"]');
  await page.locator("#update-heading:focus").waitFor();
  await page.click('[data-route="overview"]');
  await page.locator("#overview").waitFor();
  assert.equal(await page.locator("#station-view").evaluate((el) => el.scrollTop), 0);
});

test("The equalizer summary follows the applied preset, including identical presets", async (t) => {
  const page = await freshPage(t);
  const preset = { gains: [0, 0, 0, 1, 3, 4, 4, 3, 1, 0], balance: -6 };
  const presets = ["Voix", "Podcast"].map((name) => ({ name, ...preset }));
  const equalizer = {
    frequencies: [32, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000],
    available: true, limit: 12, gains: Array(10).fill(0), balance: 0,
  };
  const changes = [];
  await page.route("**/api/state", async (route) => {
    const state = await (await route.fetch()).json();
    state.audioProcessing = { equalizer, equalizerPresets: presets };
    await route.fulfill({ json: state });
  });
  await page.route("**/api/player/equalizer", (route) => {
    const body = route.request().postDataJSON();
    changes.push(body);
    Object.assign(equalizer, body);
    return route.fulfill({ json: equalizer });
  });
  await page.goto(origin);
  await page.locator(".equalizer summary").click();
  await page.locator("#equalizer-preset:enabled").selectOption("Podcast");
  await page.locator('#equalizer-status:text("Podcast")').waitFor();
  assert.equal(await page.inputValue("#balance"), "-6");
  await page.locator("#balance").press("ArrowRight");
  await page.locator('#equalizer-status:text("Correction active")').waitFor();
  assert.deepEqual(changes, [preset, { ...preset, balance: -5 }]);
  assert.equal(await page.inputValue("#equalizer-preset"), "");
});

test("Each page fits small screens with and without a master", async (t) => {
  const page = await freshPage(t);
  await page.route("**/api/radios/search?*", (route) => route.fulfill({ json: [] }));
  for (const width of [320, 390, 768, 1280]) {
    await page.setViewportSize({ width, height: 720 });
    await page.goto(origin + "/#overview");
    await page.locator(".queue-row").first().waitFor();
    if (width === 1280) {
      const bottom = await page.locator("#audio-tools").evaluate((el) => el.getBoundingClientRect().bottom);
      assert.ok(bottom <= 720, "Audio controls outside the wall display");
    }
    for (const route of ["overview", "multi-stations", "library", "radios", "podcasts", "services", "settings"]) {
      await page.click('[data-route="' + route + '"]');
      await page.locator("#" + route).waitFor();
      const fits = await page.locator("#station-view").evaluate((el) => el.scrollWidth <= el.clientWidth);
      assert.ok(fits, route + " at " + width);
    }
  }
  await page.route("**/api/auth/session", (route) => route.fulfill({
    json: { authenticated: true, multiStation: false, demo: true },
  }));
  await page.reload();
  await page.locator("#settings").waitFor();
  assert.equal(await page.isHidden('[data-route="multi-stations"]'), true);
  await page.goto(origin + "/#multi-stations");
  await page.locator("#overview").waitFor();
});

test("An embedded station follows the host theme without changing the app preference", async (t) => {
  const page = await freshPage(t, 1238, 720);
  await page.route(origin + "/dashboard", (route) => route.fulfill({
    contentType: "text/html",
    body: '<html data-theme="dark"><iframe width="1220" height="600" src="/embed/stations/"></iframe></html>',
  }));
  await page.goto(origin + "/dashboard");
  const frame = page.frameLocator("iframe");
  await frame.locator(".multi-card").first().waitFor();
  assert.equal(await frame.locator(".navigation").count(), 0);
  assert.equal(await frame.locator("html").getAttribute("data-mode"), "dark");
  await page.evaluate(() => { document.documentElement.dataset.theme = "light"; });
  await frame.locator('html[data-mode="light"]').waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("audio-station-appearance")), null);
});

test("Three room controls fit the dashboard and recover from a failed group refresh", async (t) => {
  const page = await freshPage(t, 1238, 720);
  const rooms = ["Salon", "Cuisine", "Chambre"].map((name, i) => ({
    id: ["local", "room1", "room2"][i], name, origin: "http://station.invalid", connected: true, volume: 15,
  }));
  let offline = false;
  let active = false;
  await page.route("**/api/multi-station", (route) => route.fulfill({ json: { stations: rooms } }));
  await page.route("**/api/multi-station/*", (route) => {
    const id = route.request().url().split("/").pop();
    if (id === "group") {
      if (offline) return route.fulfill({ status: 503, json: { error: "Indisponible" } });
      return route.fulfill({ json: {
        rooms, available: true, active, playback: active ? "playing" : "idle",
        track: active ? { title: "FIP", source: "radio" } : null,
      } });
    }
    return route.fulfill({ json: { player: {
      name: rooms.find((room) => room.id === id).name, playback: "paused", source: "nas",
      queueLength: 2, volume: 10, controllable: true, syncAvailable: true,
      current: { title: "Après l’orage", artist: "Les Heures Vertes" },
    } } });
  });
  await page.goto(origin + "/embed/stations/");
  await page.locator(".multi-card .multi-volume input:enabled").nth(2).waitFor();
  const bottom = await page.locator(".multi-controls").last().evaluate((el) => el.getBoundingClientRect().bottom);
  assert.ok(bottom <= 510, "Room volumes are below the dashboard viewport");
  const checks = page.locator(".multi-group-room input[type=checkbox]");
  await checks.nth(0).check();
  await checks.nth(1).check();
  assert.ok(await page.isEnabled("#multi-group-start"));
  offline = true;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#multi-group-error").waitFor();
  assert.ok(await page.isDisabled("#multi-group-start"));
  offline = false;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#multi-group-start:enabled").waitFor();
  assert.ok(await page.isHidden("#multi-group-error"));
  active = true;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#multi-group-toggle:enabled").waitFor();
  assert.ok(await page.isDisabled("#multi-station-add"));
  assert.equal(await page.locator(".multi-card .multi-controls:visible").count(), 0);
  assert.equal(await page.locator(".multi-group-room input[type=range]:enabled").count(), 3);
  assert.deepEqual(await page.locator(".multi-track h3").allTextContents(), ["FIP", "FIP", "FIP"]);
  offline = true;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#multi-group-error").waitFor();
  assert.ok(await page.isDisabled("#multi-group-toggle"));
  assert.ok(await page.isEnabled("#multi-group-stop"));
  active = offline = false;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await page.locator("#multi-group-start:enabled").waitFor();
  assert.ok(await page.isEnabled("#multi-station-add"));
  assert.equal(await page.locator(".multi-card .multi-controls:visible").count(), 3);
});
