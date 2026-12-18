/** Bootstrap: wire the shell header to the hash router and mount views on demand. */

import { ROUTES } from "./constants.js";
import { createRouter } from "./router.js";
import {
  hidePersonalityBadge,
  mountPersonalityBadge,
  showPersonalityBadge,
} from "./personality-badge.js";
import { getControls, getStatus, saveControls, untilReady } from "./api.js";
import { $ } from "./ui.js";
import { mountHomeView } from "./views/home.js";
import { mountTalkView } from "./views/talk.js";
import { mountPeopleView } from "./views/people.js";
import { mountSettingsView } from "./views/settings.js";
import { mountToolsView } from "./views/tools.js";

const SETTINGS_RETURN_KEY = "settings-return-route";

/** Survives reloads while on /settings (sessionStorage may be unavailable when embedded). */
function readSettingsReturn() {
  try {
    const route = sessionStorage.getItem(SETTINGS_RETURN_KEY) || "";
    return [ROUTES.TALK, ROUTES.PERSONALITIES, ROUTES.PEOPLE, ROUTES.TOOLS].includes(route.split("?")[0])
      ? route
      : ROUTES.TALK;
  } catch {
    return ROUTES.TALK;
  }
}

function storeSettingsReturn(route) {
  try {
    sessionStorage.setItem(SETTINGS_RETURN_KEY, route);
  } catch {
    // in-memory fallback is enough
  }
}

/** Honor the desktop app's ?theme=dark|light, overriding prefers-color-scheme. */
function applyEmbeddedTheme() {
  const theme = new URLSearchParams(window.location.search).get("theme");
  if (theme !== "dark" && theme !== "light") return;
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
}

/** Say where the thinking really happens. */
async function showBackendLabel() {
  const label = $('[data-component="backend-label"]');
  if (!label) return;
  try {
    const { hf_connection_mode: mode } = await untilReady(getStatus, new AbortController().signal);
    label.textContent = mode === "local" ? "Thinking on 0G" : "Thinking on Hugging Face";
  } catch {
    // The settings page reports connection problems.
  }
}

/** The robot's own clock runs on UTC, so reminders need the time zone of whoever opens the app first. */
async function shareTimezone() {
  try {
    const { timezone } = await untilReady(getControls, new AbortController().signal);
    if (!timezone) await saveControls({ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
  } catch (error) {
    console.warn("Could not set the robot's time zone", error);
  }
}

function boot() {
  applyEmbeddedTheme();

  const outlet = $("#view-outlet");
  if (!outlet) {
    console.error("#view-outlet missing from index.html");
    return;
  }

  const router = createRouter(
    {
      [ROUTES.TALK]: (ctx) => mountTalkView(ctx),
      [ROUTES.PERSONALITIES]: (ctx) => mountHomeView({ ...ctx, navigate: router.navigate }),
      [ROUTES.PEOPLE]: (ctx) => mountPeopleView(ctx),
      [ROUTES.SETTINGS]: (ctx) => mountSettingsView(ctx),
      [ROUTES.TOOLS]: (ctx) => mountToolsView(ctx),
    },
    { fallback: ROUTES.TALK, outlet, onRouteChange: syncHeaderForRoute }
  );

  // Settings is an overlay: closing it returns to where it was opened
  let settingsReturn = readSettingsReturn();
  const tools = $('[data-action="open-tools"]');
  if (tools) {
    tools.addEventListener("click", (event) => {
      event.preventDefault();
      router.navigate(ROUTES.TOOLS);
    });
  }
  const people = $('[data-action="open-people"]');
  if (people) people.addEventListener("click", () => router.navigate(ROUTES.PEOPLE));
  const gear = $('[data-action="open-settings"]');
  if (gear) {
    gear.addEventListener("click", () => {
      const route = router.currentRoute() || ROUTES.TALK;
      if (route.split("?")[0] === ROUTES.SETTINGS) {
        router.navigate(settingsReturn);
      } else {
        settingsReturn = route;
        storeSettingsReturn(settingsReturn);
        router.navigate(ROUTES.SETTINGS);
      }
    });
  }

  const brand = $('[data-action="go-home"]');
  if (brand) {
    brand.addEventListener("click", (event) => {
      event.preventDefault();
      router.navigate(ROUTES.TALK);
    });
  }

  const personalityBadge = $('[data-action="open-personalities"]');
  if (personalityBadge) {
    personalityBadge.addEventListener("click", () => router.navigate(ROUTES.PERSONALITIES));
  }

  const back = $('[data-action="go-back"]');
  if (back) {
    back.addEventListener("click", () => {
      const route = router.currentRoute() || ROUTES.TALK;
      const routeName = route.split("?")[0];
      if (routeName === ROUTES.SETTINGS) {
        router.navigate(settingsReturn);
      } else if (
        routeName === ROUTES.TOOLS &&
        new URLSearchParams(route.split("?")[1] || "").get("from") === "personalities"
      ) {
        router.navigate(ROUTES.PERSONALITIES);
      } else {
        router.navigate(ROUTES.TALK);
      }
    });
  }

  mountPersonalityBadge(document);

  function syncHeaderForRoute(route = router.currentRoute() || ROUTES.TALK) {
    const routeName = route.split("?")[0];
    if (tools) {
      const onTools = routeName === ROUTES.TOOLS;
      tools.classList.toggle("is-active", onTools);
      if (onTools) tools.setAttribute("aria-current", "page");
      else tools.removeAttribute("aria-current");
    }
    if (people) {
      const onPeople = routeName === ROUTES.PEOPLE;
      people.classList.toggle("is-active", onPeople);
      if (onPeople) people.setAttribute("aria-current", "page");
      else people.removeAttribute("aria-current");
    }
    if (gear) {
      const onSettings = routeName === ROUTES.SETTINGS;
      gear.classList.toggle("is-active", onSettings);
      gear.setAttribute("aria-label", onSettings ? "Close settings" : "Open settings");
    }
    if (back) {
      back.hidden = routeName === ROUTES.TALK;
      let backLabel = "Back to conversation";
      if (routeName === ROUTES.SETTINGS) {
        const returnName = settingsReturn.split("?")[0];
        if (returnName === ROUTES.PERSONALITIES) backLabel = "Back to personalities";
        if (returnName === ROUTES.PEOPLE) backLabel = "Back to people";
        if (returnName === ROUTES.TOOLS) backLabel = "Back to tools";
      } else if (
        routeName === ROUTES.TOOLS &&
        new URLSearchParams(route.split("?")[1] || "").get("from") === "personalities"
      ) {
        backLabel = "Back to personalities";
      }
      back.setAttribute("aria-label", backLabel);
    }
    if (routeName === ROUTES.TALK) showPersonalityBadge();
    else hidePersonalityBadge();
  }
  router.start();
  void showBackendLabel();
  void shareTimezone();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot, { once: true });
} else {
  boot();
}
