// Annonce une nouvelle version de l'application Android. La page web, elle,
// se met a jour toute seule.

import { platform } from "./platform/index.js";
import { call, emit, state } from "./store.js";

const LATEST = "https://api.github.com/repos/Pataclop/thermocline/releases/latest";
export const DOWNLOAD = "https://github.com/Pataclop/thermocline/releases/latest";
const SEEN = "thermocline:version";

/** Derniere version publiee, demandee au plus une fois par jour; sans la cle d'acces. */
async function latest() {
  const today = new Date().toDateString();
  const seen = JSON.parse(localStorage.getItem(SEEN) ?? "{}");
  if (seen.day === today) return seen.version;
  const response = await fetch(LATEST, {
    cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer",
    signal: AbortSignal.timeout(15_000), headers: { Accept: "application/vnd.github+json" },
  });
  const version = response.ok ? String((await response.json()).tag_name).replace(/^v/, "") : seen.version ?? "";
  localStorage.setItem(SEEN, JSON.stringify({ day: today, version }));
  return version;
}

async function check() {
  try {
    const version = await latest();
    const found = version && await call("is_newer", { version }) ? version : "";
    if (found === state.update) return;
    state.update = found;
    emit("update");
  } catch (error) {
    console.info("Version", error); // sans reseau: une autre fois
  }
}

export function watchVersion() {
  if (platform.name !== "android") return;
  check();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") check();
  });
}
