"use strict";

function initAudioTools(request, isRemoteSource) {
  const panel = document.querySelector("#audio-tools");
  const canvas = panel.querySelector("canvas");
  const chart = panel.querySelector(".spectrum-chart");
  const context = canvas.getContext("2d");
  const notice = panel.querySelector(".spectrum-message");
  const scale = panel.querySelector(".spectrum-scale");
  const frequencies = panel.querySelector(".spectrum-frequencies");
  const modes = [...panel.querySelectorAll("[data-spectrum-mode]")];
  const equalizer = panel.querySelector("#equalizer-controls");
  const bandControls = equalizer.querySelector(".equalizer-bands");
  const fieldset = equalizer.querySelector("fieldset");
  const balance = equalizer.querySelector("#balance");
  const balanceValue = equalizer.querySelector("#balance-value");
  const center = equalizer.querySelector("#center-balance");
  const reset = equalizer.querySelector("#equalizer-reset");
  const feedback = equalizer.querySelector(".equalizer-feedback");
  const presetSelect = equalizer.querySelector("#equalizer-preset");
  const savePreset = equalizer.querySelector("#save-equalizer-preset");
  const presetDialog = document.querySelector("#equalizer-preset-dialog");
  const presetForm = presetDialog.querySelector("form");
  const presetName = presetForm.elements.name;
  const presetSubmit = presetForm.querySelector('button[type="submit"]');
  const presetError = presetForm.querySelector(".inline-error");
  const eqStatus = panel.querySelector("#equalizer-status");
  const interval = 150;
  const rows = 60;
  const applyDelay = 350;
  const history = [];
  let state = null;
  let onOverview = false;
  let visible = !("IntersectionObserver" in window);
  let sampling = false;
  let cycle = 0;
  let timer;
  const modeKey = "map-station-spectrum-mode";
  let mode = "bars";
  try {
    if (localStorage.getItem(modeKey) === "history") mode = "history";
  } catch {}
  modes.forEach((item) => item.setAttribute("aria-pressed", item.dataset.spectrumMode === mode));
  let axis = "";
  let applied = null;
  let sliders = [];
  let applyTimer;
  let applying = false;
  let pendingSettings = null;
  let presets = [];
  let settingsToSave;

  function spectrumMessage(text) {
    if (notice.textContent !== text) notice.textContent = text;
    notice.hidden = !text;
  }

  function label(text) {
    const node = document.createElement("span");
    node.textContent = text;
    return node;
  }

  function drawAxes(spectrum) {
    const key = `${mode}:${spectrum.low}:${spectrum.high}:${spectrum.floor}`;
    if (key === axis) return;
    axis = key;
    scale.replaceChildren(...(mode === "bars"
      ? ["0 dBFS", "−28", "−56", "−84"] : ["−9 s", "−6 s", "−3 s", "0 s"]).map(label));
    const ticks = [[spectrum.low, String(spectrum.low)], [100, "100"], [300, "300"],
      [1000, "1 k"], [3000, "3 k"], [10000, "10 k"], [spectrum.high, "18 kHz"]];
    frequencies.replaceChildren(...ticks.map(([hz, text]) => {
      const node = label(text);
      node.style.left = `${100 * Math.log(hz / spectrum.low) / Math.log(spectrum.high / spectrum.low)}%`;
      return node;
    }));
    canvas.setAttribute("aria-label", mode === "bars" ? "Spectre des fréquences en dBFS" :
      "Spectrogramme des neuf dernières secondes. Les fréquences aiguës sont à droite.");
  }

  function draw() {
    const { width, height } = canvas;
    context.clearRect(0, 0, width, height);
    if (!history.length) return;
    const { floor } = state.audioProcessing.spectrum;
    const level = (value) => (value - floor) / -floor;
    const step = width / history.at(-1).length;
    context.fillStyle = getComputedStyle(panel).getPropertyValue("--progress-fill").trim();
    if (mode === "bars") {
      for (const [index, value] of history.at(-1).entries()) {
        const size = height * level(value);
        context.fillRect(index * step + 1, height - size, step - 2, size);
      }
    } else {
      const rowHeight = height / rows;
      history.forEach((levels, row) => {
        const y = height - (history.length - row) * rowHeight;
        levels.forEach((value, index) => {
          context.globalAlpha = level(value) ** 1.4;
          context.fillRect(index * step, y, step, rowHeight + 0.3);
        });
      });
      context.globalAlpha = 1;
    }
  }

  async function sample(currentCycle) {
    try {
      const { levels } = await request("/api/player/spectrum");
      if (currentCycle !== cycle) return;
      if (levels) {
        history.push(levels);
        if (history.length > rows) history.shift();
        spectrumMessage("");
      } else {
        history.length = 0;
        spectrumMessage("En attente du signal audio…");
      }
    } catch {
      if (currentCycle !== cycle) return;
      history.length = 0;
      spectrumMessage("Signal audio momentanément indisponible.");
    }
    draw();
    timer = setTimeout(() => sample(currentCycle), interval);
  }

  function syncSampling() {
    const remote = isRemoteSource(state?.source);
    const spectrum = state?.audioProcessing?.spectrum;
    const active = Boolean(spectrum?.available && !remote && state.playback === "playing");
    const wanted = active && onOverview && visible && !document.hidden;
    if (sampling !== wanted) {
      sampling = wanted;
      cycle++;
      clearTimeout(timer);
      history.length = 0;
      draw();
      if (wanted) {
        spectrumMessage("En attente du signal audio…");
        sample(cycle);
      }
    }
    if (!wanted) {
      spectrumMessage(remote ? "Analyse disponible avec le lecteur intégré." :
        !spectrum?.available ? "Analyse audio indisponible." :
        state.playback === "paused" ? "Lecture en pause." :
        active ? "En attente du signal audio…" : "Lancez un titre pour afficher le spectre.");
    }
  }

  function updateGain(input) {
    const value = Number(input.value);
    const display = value > 0 ? `+${value}` : String(value).replace("-", "−");
    input.nextElementSibling.value = display;
    input.setAttribute("aria-valuetext", `${display} dB`);
  }

  function setGains(gains) {
    sliders.forEach((input, index) => {
      input.value = gains[index];
      updateGain(input);
    });
  }

  function updateBalance() {
    const value = Number(balance.value);
    const side = value < 0 ? "Gauche" : "Droite";
    balanceValue.value = value === 0 ? "Centrée" : `${side} ${Math.abs(value)} %`;
    balance.setAttribute("aria-valuetext", balanceValue.value);
  }

  function setBalance(value) {
    balance.value = value;
    updateBalance();
  }

  function currentSettings() {
    return { gains: sliders.map((input) => Number(input.value)), balance: Number(balance.value) };
  }

  function sameGains(gains, previous) {
    return gains.length === previous.length && gains.every((gain, index) => gain === previous[index]);
  }

  function sameSettings(first, second) {
    return first.balance === second.balance && sameGains(first.gains, second.gains);
  }

  function renderPresets(items) {
    if (items.length !== presets.length || items.some((item, index) => item.name !== presets[index].name)) {
      const current = presetSelect.value;
      const placeholder = new Option(items.length ? "Réglage personnalisé" : "Aucun préréglage", "");
      placeholder.disabled = true;
      presetSelect.replaceChildren(placeholder, ...items.map(({ name }) => new Option(name, name)));
      presetSelect.value = current;
    }
    presets = items;
    presetSelect.disabled = presets.length === 0;
  }

  function renderControls() {
    const settings = currentSettings();
    fieldset.disabled = !state?.audioProcessing?.equalizer?.available || isRemoteSource(state?.source);
    reset.disabled = settings.gains.every((gain) => gain === 0);
    center.disabled = settings.balance === 0;
    const matches = presets.filter((item) => sameSettings(item, settings));
    presetSelect.value = matches.find((item) => item.name === presetSelect.value)?.name ?? matches[0]?.name ?? "";
    // The summary always describes what the station has applied, even while a change is pending.
    if (!state?.audioProcessing?.equalizer?.available || !applied) {
      eqStatus.textContent = "Indisponible";
    } else {
      const name = sameSettings(settings, applied) ? presetSelect.value :
        presets.find((item) => sameSettings(item, applied))?.name;
      const corrected = applied.balance || applied.gains.some((gain) => gain !== 0);
      eqStatus.textContent = name || (corrected ? "Correction active" : "À plat");
    }
  }

  function showFeedback(message, error = false) {
    if (feedback.textContent !== message) feedback.textContent = message;
    feedback.classList.toggle("error", error);
    feedback.hidden = !message;
  }

  function renderEqualizer(settings) {
    if (!settings) {
      renderControls();
      return;
    }
    if (!sliders.length) {
      sliders = settings.frequencies.map((hz) => {
        const band = document.createElement("label");
        const input = document.createElement("input");
        input.type = "range";
        input.min = -settings.limit;
        input.max = settings.limit;
        input.step = 1;
        input.setAttribute("aria-label", `Gain à ${hz} Hz`);
        band.className = "equalizer-band";
        band.append(label(hz < 1000 ? String(hz) : `${hz / 1000} k`), input, document.createElement("output"));
        bandControls.append(band);
        return input;
      });
    }
    if (!applying) {
      const current = currentSettings();
      const next = { gains: settings.gains, balance: settings.balance ?? 0 };
      if (!applied || (!pendingSettings && sameSettings(current, applied))) {
        setGains(next.gains);
        setBalance(next.balance);
      }
      applied = next;
    }
    if (settings.error) showFeedback(settings.error, true);
    renderControls();
  }

  function cancelApply() {
    clearTimeout(applyTimer);
    applyTimer = null;
    pendingSettings = null;
  }

  function scheduleApply() {
    cancelApply();
    pendingSettings = currentSettings();
    renderControls();
    if (!applying) showFeedback("");
    applyTimer = setTimeout(() => {
      applyTimer = null;
      applySettings();
    }, applyDelay);
  }

  async function applySettings() {
    if (applying || applyTimer || !pendingSettings || !applied) return;
    const settings = pendingSettings;
    pendingSettings = null;
    if (sameSettings(settings, applied)) return;
    applying = true;
    showFeedback("Application…");
    try {
      if (fieldset.disabled) throw new Error("Le réglage est disponible avec le lecteur intégré.");
      const result = await request("/api/player/equalizer", settings);
      if (state?.audioProcessing) {
        state.audioProcessing.equalizer = result;
        applied = { gains: result.gains, balance: result.balance ?? 0 };
        showFeedback(sameSettings(currentSettings(), applied) ? "Correction appliquée." : "");
      }
    } catch (error) {
      if (applied && sameSettings(currentSettings(), settings)) {
        setGains(applied.gains);
        setBalance(applied.balance);
      }
      showFeedback(error.message, true);
    } finally {
      applying = false;
      renderEqualizer(state?.audioProcessing?.equalizer);
      applySettings();
    }
  }

  modes.forEach((button) => button.addEventListener("click", () => {
    mode = button.dataset.spectrumMode;
    try { localStorage.setItem(modeKey, mode); } catch {}
    modes.forEach((item) => item.setAttribute("aria-pressed", item === button));
    if (state?.audioProcessing?.spectrum) drawAxes(state.audioProcessing.spectrum);
    draw();
  }));
  function sliderChanged(event) {
    if (event.target === balance) updateBalance();
    else if (sliders.includes(event.target)) updateGain(event.target);
    else return;
    scheduleApply();
  }

  equalizer.addEventListener("input", sliderChanged);
  equalizer.addEventListener("change", sliderChanged);
  presetSelect.addEventListener("change", () => {
    const preset = presets.find((item) => item.name === presetSelect.value);
    if (!preset) return;
    setGains(preset.gains);
    setBalance(preset.balance);
    scheduleApply();
  });
  savePreset.addEventListener("click", () => {
    settingsToSave = currentSettings();
    presetForm.reset();
    presetError.hidden = true;
    presetDialog.showModal();
  });
  presetForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (presetSubmit.disabled) return;
    savePreset.disabled = true;
    presetSubmit.disabled = true;
    presetError.hidden = true;
    try {
      const result = await request("/api/player/equalizer/presets", { ...settingsToSave, name: presetName.value });
      if (state?.audioProcessing) {
        state.audioProcessing.equalizerPresets = result.presets;
        renderPresets(result.presets);
        presetSelect.value = result.presets[result.presets.length - 1].name;
        renderControls();
        showFeedback("Préréglage enregistré.");
      }
      presetDialog.close();
    } catch (error) {
      if (presetDialog.open) {
        presetError.textContent = error.message;
        presetError.hidden = false;
        presetName.focus();
      } else {
        showFeedback(error.message, true);
      }
    } finally {
      savePreset.disabled = false;
      presetSubmit.disabled = false;
    }
  });
  reset.addEventListener("click", () => {
    setGains(sliders.map(() => 0));
    scheduleApply();
  });
  center.addEventListener("click", () => {
    setBalance(0);
    scheduleApply();
  });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      syncSampling();
    }).observe(chart);
  }
  document.addEventListener("visibilitychange", syncSampling);
  return {
    render(snapshot, overview = false) {
      state = snapshot;
      onOverview = overview;
      if (!snapshot) {
        cancelApply();
        applied = null;
        showFeedback("");
      }
      const processing = state?.audioProcessing;
      renderPresets(processing?.equalizerPresets ?? []);
      if (processing?.spectrum) drawAxes(processing.spectrum);
      renderEqualizer(processing?.equalizer);
      syncSampling();
    },
  };
}
