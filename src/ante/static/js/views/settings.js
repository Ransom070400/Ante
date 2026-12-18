/** Settings view: Hugging Face connection, language, voice, and runtime status. */

import {
  applyVoice,
  describeError,
  getControls,
  getCurrentVoice,
  getLanguage,
  getStatus,
  listVoices,
  saveBackendConfig,
  saveControls,
  setLanguage,
  untilReady,
} from "../api.js";
import { h } from "../ui.js";

const HF_CONNECTION_MODES = Object.freeze({
  DEPLOYED: "deployed",
  LOCAL: "local",
});

const DEFAULT_HF_HOST = "localhost";
const DEFAULT_HF_PORT = 8765;

const HF_MODE_HINTS = Object.freeze({
  [HF_CONNECTION_MODES.DEPLOYED]: "Uses the hosted Hugging Face backend. No API key required.",
  [HF_CONNECTION_MODES.LOCAL]: "Connects directly to the host and port below.",
});

export async function mountSettingsView({ outlet, signal }) {
  const connectionSection = buildConnectionSection({
    onSaved: () =>
      Promise.all([
        refreshStatus({ statusSection, connectionSection, signal }),
        refreshVoices({ voiceSection, signal }),
      ]),
  });
  const controlsSection = buildControlsSection();
  const languageSection = buildLanguageSection();
  const voiceSection = buildVoiceSection();
  const statusSection = buildStatusSection();

  const view = h(
    "section",
    { class: "view view--settings" },
    h(
      "header",
      { class: "view-header" },
      h("h1", { class: "view-title" }, "Settings"),
      h("p", { class: "view-subtitle" }, "Everyday controls, language, voice, and connection for Reachy Mini.")
    ),
    controlsSection.element,
    languageSection.element,
    voiceSection.element,
    connectionSection.element,
    statusSection.element
  );
  outlet.replaceChildren(view);

  await Promise.all([
    refreshControls({ controlsSection, signal }),
    refreshLanguage({ languageSection, signal }),
    refreshStatus({ statusSection, connectionSection, signal }),
    refreshVoices({ voiceSection, signal }),
  ]);
}

function buildConnectionSection({ onSaved } = {}) {
  const hfModeSelect = h(
    "select",
    { class: "settings-select", name: "hf_mode" },
    h("option", { value: HF_CONNECTION_MODES.DEPLOYED }, "Hosted"),
    h("option", { value: HF_CONNECTION_MODES.LOCAL }, "Local")
  );
  const hfHostInput = h("input", {
    type: "text",
    name: "hf_host",
    autocomplete: "off",
    placeholder: DEFAULT_HF_HOST,
    value: DEFAULT_HF_HOST,
    class: "settings-input",
  });
  const hfPortInput = h("input", {
    type: "number",
    name: "hf_port",
    min: "1",
    max: "65535",
    step: "1",
    inputmode: "numeric",
    value: String(DEFAULT_HF_PORT),
    class: "settings-input",
  });
  const hfLocalFields = h(
    "div",
    { class: "settings-field-row", "data-role": "hf-local-fields" },
    h(
      "label",
      { class: "settings-field" },
      h("span", { class: "settings-label" }, "Host/IP"),
      hfHostInput
    ),
    h(
      "label",
      { class: "settings-field" },
      h("span", { class: "settings-label" }, "Port"),
      hfPortInput
    )
  );
  const hint = h("p", { class: "settings-hint" }, "");
  const status = h("p", { class: "settings-status", role: "status", "aria-live": "polite" });
  const submitButton = h("button", { type: "submit", class: "btn btn--primary" }, "Save connection");

  const form = h(
    "form",
    { class: "settings-form" },
    h(
      "label",
      { class: "settings-field" },
      h("span", { class: "settings-label" }, "Hugging Face connection"),
      hfModeSelect
    ),
    hfLocalFields,
    hint,
    h("div", { class: "settings-actions" }, submitButton),
    status
  );

  const element = h(
    "section",
    { class: "settings-section" },
    h("h2", { class: "settings-section-title" }, "Connection"),
    form
  );

  function syncLocalFields() {
    const isLocal = hfModeSelect.value === HF_CONNECTION_MODES.LOCAL;
    hfLocalFields.style.display = isLocal ? "" : "none";
    hfHostInput.disabled = !isLocal;
    hfPortInput.disabled = !isLocal;
    hfHostInput.required = isLocal;
    hfPortInput.required = isLocal;
    hint.textContent = HF_MODE_HINTS[hfModeSelect.value] || "";
  }

  hfModeSelect.addEventListener("change", syncLocalFields);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitButton.disabled) return;
    submitButton.disabled = true;
    hfModeSelect.disabled = true;
    hfHostInput.disabled = true;
    hfPortInput.disabled = true;
    form.setAttribute("aria-busy", "true");
    status.classList.remove("is-error");
    status.textContent = "Saving…";
    try {
      const payload = { hf_mode: hfModeSelect.value };
      if (hfModeSelect.value === HF_CONNECTION_MODES.LOCAL) {
        payload.hf_host = hfHostInput.value.trim();
        if (hfPortInput.value) {
          payload.hf_port = Number.parseInt(hfPortInput.value, 10);
        }
      }
      const result = await saveBackendConfig(payload);
      status.textContent =
        result?.message || (result?.requires_restart ? "Saved. Restart the app to apply." : "Saved.");
      await onSaved?.();
    } catch (error) {
      status.textContent = `Failed to save: ${describeError(error)}`;
      status.classList.add("is-error");
    } finally {
      submitButton.disabled = false;
      hfModeSelect.disabled = false;
      syncLocalFields();
      form.removeAttribute("aria-busy");
    }
  });

  syncLocalFields();

  return {
    element,
    syncFromStatus(payload) {
      if (Object.values(HF_CONNECTION_MODES).includes(payload?.hf_connection_mode)) {
        hfModeSelect.value = payload.hf_connection_mode;
      }
      if (payload?.hf_direct_host) {
        hfHostInput.value = payload.hf_direct_host;
      }
      if (payload?.hf_direct_port != null) {
        hfPortInput.value = String(payload.hf_direct_port);
      }
      syncLocalFields();
    },
  };
}

function buildControlsSection() {
  const field = (label, control) =>
    h("label", { class: "settings-field" }, h("span", { class: "settings-label" }, label), control);
  const input = (attrs) => h("input", { class: "settings-input", ...attrs });

  const volume = input({ type: "range", name: "volume", min: "0", max: "100", step: "5" });
  const volumeLabel = h("span", { class: "settings-label" }, "Volume");
  const sleep = input({ type: "number", name: "sleep_after_minutes", min: "0", max: "1440", step: "1", required: "required" });
  const quiet = h("input", { type: "checkbox", name: "quiet" });
  const quietStart = input({ type: "time", name: "quiet_start", required: "required", value: "22:00" });
  const quietEnd = input({ type: "time", name: "quiet_end", required: "required", value: "07:00" });
  const quietFields = h("div", { class: "settings-field-row" }, field("From", quietStart), field("Until", quietEnd));
  const zoneHint = h("p", { class: "settings-hint" });
  const status = h("p", { class: "settings-status", role: "status", "aria-live": "polite" });
  const submitButton = h("button", { type: "submit", class: "btn btn--primary" }, "Save controls");
  const fields = h(
    "fieldset",
    { class: "settings-form settings-fieldset", disabled: "disabled" },
    h("label", { class: "settings-field" }, volumeLabel, volume),
    field("Go to sleep after this many minutes without a conversation (0 = never)", sleep),
    h("label", { class: "settings-check" }, quiet, "Quiet hours: don't greet anyone or pass on messages"),
    quietFields,
    h("p", { class: "settings-hint" }, "Reminders are still said out loud during quiet hours."),
    zoneHint,
    h("div", { class: "settings-actions" }, submitButton)
  );
  const form = h("form", { class: "settings-form" }, fields, status);
  const element = h(
    "section",
    { class: "settings-section" },
    h("h2", { class: "settings-section-title" }, "Everyday controls"),
    form
  );

  let savedVolume = null;
  const showVolume = () => (volumeLabel.textContent = `Volume: ${volume.value}%`);
  const syncQuiet = () => {
    quietFields.hidden = !quiet.checked;
    quietStart.disabled = quietEnd.disabled = !quiet.checked;
  };
  volume.addEventListener("input", showVolume);
  quiet.addEventListener("change", syncQuiet);

  function render(controls) {
    savedVolume = controls.volume;
    volume.disabled = savedVolume == null;
    if (savedVolume == null) {
      volumeLabel.textContent = "Volume: unavailable right now";
    } else {
      volume.value = String(savedVolume);
      showVolume();
    }
    sleep.value = String(controls.sleep_after_minutes);
    quiet.checked = Boolean(controls.quiet_hours);
    if (controls.quiet_hours) [quietStart.value, quietEnd.value] = controls.quiet_hours.split("-");
    syncQuiet();
    zoneHint.textContent = controls.timezone ? `Reachy's clock is set to ${controls.timezone}.` : "";
    fields.disabled = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const changes = {
      sleep_after_minutes: Number(sleep.value),
      quiet_hours: quiet.checked ? `${quietStart.value}-${quietEnd.value}` : "off",
      timezone: browserTimezone(),
    };
    // Reachy plays a sound whenever the volume is set, so leave it alone unless it changed.
    if (!volume.disabled && Number(volume.value) !== savedVolume) changes.volume = Number(volume.value);
    fields.disabled = true;
    status.classList.remove("is-error");
    status.textContent = "Saving…";
    try {
      render(await saveControls(changes));
      status.textContent = "Saved.";
    } catch (error) {
      status.textContent = `Failed to save: ${describeError(error)}`;
      status.classList.add("is-error");
      fields.disabled = false;
    }
  });

  return {
    element,
    render,
    renderUnavailable(error) {
      status.textContent = describeError(error);
      status.classList.add("is-error");
    },
  };
}

function browserTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

function buildLanguageSection() {
  const select = h(
    "select",
    { class: "settings-select", name: "language", disabled: "disabled" },
    h("option", { value: "" }, "Loading languages…")
  );
  const status = h("p", { class: "settings-status", role: "status", "aria-live": "polite" });
  const submitButton = h(
    "button",
    { type: "submit", class: "btn btn--primary", disabled: "disabled" },
    "Save language"
  );
  const form = h(
    "form",
    { class: "settings-form" },
    h(
      "label",
      { class: "settings-field" },
      h("span", { class: "settings-label" }, "Reachy listens and speaks in"),
      select
    ),
    h("p", { class: "settings-hint" }, "Saving starts a fresh conversation in the new language."),
    h("div", { class: "settings-actions" }, submitButton),
    status
  );

  const element = h(
    "section",
    { class: "settings-section" },
    h("h2", { class: "settings-section-title" }, "Language"),
    form
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitButton.disabled) return;
    submitButton.disabled = true;
    select.disabled = true;
    form.setAttribute("aria-busy", "true");
    status.classList.remove("is-error");
    status.textContent = "Saving…";
    try {
      const result = await setLanguage(select.value);
      status.textContent = result.message;
    } catch (error) {
      status.textContent = `Failed to save: ${describeError(error)}`;
      status.classList.add("is-error");
    } finally {
      submitButton.disabled = false;
      select.disabled = false;
      form.removeAttribute("aria-busy");
    }
  });

  return {
    element,
    setOptions({ languages, current }) {
      select.replaceChildren(
        ...Object.entries(languages).map(([code, name]) => h("option", { value: code }, name))
      );
      select.value = current;
      select.disabled = false;
      submitButton.disabled = false;
    },
    renderUnavailable(error) {
      select.replaceChildren(h("option", { value: "" }, "Languages unavailable"));
      status.textContent = describeError(error);
      status.classList.add("is-error");
    },
  };
}

function buildVoiceSection() {
  const select = h(
    "select",
    { class: "settings-select", name: "voice", disabled: "disabled" },
    h("option", { value: "" }, "Loading voices…")
  );
  const status = h("p", { class: "settings-status", role: "status", "aria-live": "polite" });
  const submitButton = h(
    "button",
    { type: "submit", class: "btn btn--primary", disabled: "disabled" },
    "Apply voice"
  );
  const form = h(
    "form",
    { class: "settings-form" },
    h("label", { class: "settings-field" }, h("span", { class: "settings-label" }, "Voice"), select),
    h("div", { class: "settings-actions" }, submitButton),
    status
  );

  const element = h(
    "section",
    { class: "settings-section" },
    h("h2", { class: "settings-section-title" }, "Voice"),
    form
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitButton.disabled || !select.value) return;
    submitButton.disabled = true;
    select.disabled = true;
    form.setAttribute("aria-busy", "true");
    status.classList.remove("is-error");
    status.textContent = "Applying…";
    try {
      const result = await applyVoice(select.value);
      status.textContent = result?.status || "Voice applied.";
    } catch (error) {
      status.textContent = `Failed to apply: ${describeError(error)}`;
      status.classList.add("is-error");
    } finally {
      submitButton.disabled = !select.value;
      select.disabled = !select.value;
      form.removeAttribute("aria-busy");
    }
  });

  return {
    element,
    setOptions(voices, current) {
      select.replaceChildren();
      if (!voices.length) {
        select.appendChild(h("option", { value: "" }, "No voices available"));
        select.disabled = true;
        submitButton.disabled = true;
        status.textContent = "Voices are unavailable right now.";
        return;
      }
      for (const v of voices) {
        const opt = h("option", { value: v }, v);
        if (v === current) opt.selected = true;
        select.appendChild(opt);
      }
      select.disabled = false;
      submitButton.disabled = false;
      status.textContent = "";
    },
  };
}

function buildStatusSection() {
  const list = h(
    "dl",
    { class: "settings-status-grid" },
    statusRow("Backend", "Loading…")
  );
  // Ante's backend is a local server the user starts by hand, so a disconnected
  // backend is a routine state with a known fix rather than an error to report.
  const remedy = h(
    "div",
    { class: "settings-remedy", hidden: "hidden" },
    h("p", { class: "settings-hint" }, "Start the 0G speech backend in a terminal, then this reconnects on its own."),
    h("pre", { class: "settings-command" }, h("code", null, "ante-0g-server")),
    h(
      "p",
      { class: "settings-hint" },
      "If it is already running, the usual cause is an unfunded 0G sub-account: each provider needs a locked reserve plus spendable headroom."
    ),
    h("pre", { class: "settings-command" }, h("code", null, "0g-compute-cli get-account"))
  );
  const element = h(
    "section",
    { class: "settings-section" },
    h("h2", { class: "settings-section-title" }, "Current state"),
    list,
    remedy
  );

  return {
    element,
    render(payload) {
      // Only a local backend is the user's to start.
      remedy.hidden = payload.backend_connected || payload.hf_connection_mode !== HF_CONNECTION_MODES.LOCAL;
      list.replaceChildren();
      list.appendChild(statusRow("HF connection", formatHfMode(payload.hf_connection_mode)));
      if (payload.hf_connection_mode === HF_CONNECTION_MODES.LOCAL) {
        list.appendChild(statusRow("HF target", formatHfTarget(payload)));
      }
      list.appendChild(
        statusRow(
          "Configuration",
          payload.has_hf_connection ? "Ready" : "Missing",
          payload.has_hf_connection ? "ok" : "warn"
        )
      );
      const backendState = payload.backend_connected
        ? "connected"
        : payload.backend_connection_state || "not_started";
      const backendLabels = {
        connected: "Connected",
        connecting: "Connecting…",
        disconnected: "Disconnected",
        not_started: "Not started",
        restart_required: "Restart required",
        waiting_for_config: "Waiting for configuration",
      };
      list.appendChild(
        statusRow(
          "Backend",
          backendLabels[backendState] || "Unavailable",
          backendState === "connected" ? "ok" : backendState === "not_started" ? undefined : "warn"
        )
      );
      if (payload.backend_error) {
        list.appendChild(statusRow("Backend error", payload.backend_error, "warn"));
      }
      if (payload.requires_restart) {
        list.appendChild(statusRow("Restart", "Required to apply changes", "warn"));
      }
    },
    renderUnavailable(error) {
      remedy.hidden = true;
      list.replaceChildren(statusRow("Backend", `Unavailable: ${describeError(error)}`, "warn"));
    },
  };
}

function statusRow(label, value, tone) {
  return h(
    "div",
    { class: ["settings-status-row", tone && `is-${tone}`] },
    h("dt", { class: "settings-status-label" }, label),
    h("dd", { class: "settings-status-value" }, value)
  );
}

function formatHfMode(mode) {
  if (mode === HF_CONNECTION_MODES.LOCAL) return "Local";
  if (mode === HF_CONNECTION_MODES.DEPLOYED) return "Hosted";
  return "-";
}

function formatHfTarget(payload) {
  const host = payload?.hf_direct_host;
  const port = payload?.hf_direct_port;
  if (!host) return "-";
  return `${host}:${port || DEFAULT_HF_PORT}`;
}

async function refreshStatus({ statusSection, connectionSection, signal }) {
  try {
    const payload = await untilReady(getStatus, signal);
    if (signal.aborted) return;
    statusSection.render(payload);
    connectionSection.syncFromStatus(payload);
  } catch (error) {
    if (signal.aborted) return;
    statusSection.renderUnavailable(error);
  }
}

async function refreshControls({ controlsSection, signal }) {
  try {
    const controls = await untilReady(getControls, signal);
    if (!signal.aborted) controlsSection.render(controls);
  } catch (error) {
    if (!signal.aborted) controlsSection.renderUnavailable(error);
  }
}

async function refreshLanguage({ languageSection, signal }) {
  try {
    const payload = await untilReady(getLanguage, signal);
    if (!signal.aborted) languageSection.setOptions(payload);
  } catch (error) {
    if (!signal.aborted) languageSection.renderUnavailable(error);
  }
}

async function refreshVoices({ voiceSection, signal }) {
  let voices = [];
  let current = "";
  try {
    voices = await untilReady(listVoices, signal);
  } catch {
    voices = [];
  }
  if (signal.aborted) return;
  try {
    const data = await getCurrentVoice();
    current = data?.voice || "";
  } catch {
    current = "";
  }
  if (signal.aborted) return;
  voiceSection.setOptions(voices, current);
}
