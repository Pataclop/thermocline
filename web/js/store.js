// Ce que toutes les vues partagent: le carnet lu, et l'annonce de ses changements.

import { platform } from "./platform/index.js";
import { setLanguage } from "./i18n.js";

export const state = { info: null, settings: null, dives: [], history: null, update: "" };

const bus = new EventTarget();
const cache = new Map();

export const on = (name, action) => bus.addEventListener(name, (event) => action(event.detail));
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));

/** Commandes dont le resultat interesse les autres appareils. */
const SHARED = new Set([
  "save", "save_many", "add_dive", "set_diver", "hide", "restore", "join", "separate", "set_position", "import_csv",
]);

export async function call(name, params) {
  const result = await platform.call(name, params);
  if (SHARED.has(name)) {
    cache.clear();
    emit("written");
  }
  return result;
}

/** Relit la liste, puis previent les vues. */
export async function refresh() {
  cache.clear();
  [state.dives, state.history] = await Promise.all([call("dives"), call("history")]);
  emit("changed");
}

export async function loadDive(uid) {
  if (!cache.has(uid)) cache.set(uid, await call("dive", { uid }));
  return cache.get(uid);
}

export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme === "light" ? "light" : "dark";
  const colour = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  document.querySelector('meta[name="theme-color"]').content = colour;
  try {
    localStorage.setItem("thermocline:theme", theme);
  } catch {
    // Seulement un confort au prochain demarrage.
  }
}

/** Relit langue et reglages; a refaire quand ils changent. */
export async function loadSettings() {
  state.info = await call("info");
  state.settings = await call("settings");
  setLanguage(state.info.language);
  applyTheme(state.settings.theme);
}
