// Echange avec GitHub. Le carnet dit quoi demander, cette page l'envoie.
// La cle d'acces ne part que vers api.github.com.

import { platform } from "./platform/index.js";
import { call, emit, refresh, state } from "./store.js";
import { t } from "./i18n.js";
import { toast } from "./ui.js";

const API = "https://api.github.com/";
const AFTER_WRITE = 3000;
const STALE = 10 * 60 * 1000;
const TIMEOUT = 60_000;

/** `off`, `ready`, `running`, `idle`, `offline` ou `error`. */
export const sync = { status: "off", message: "", at: null, steps: 0 };

let running = null;
let again = false;
let timer = 0;

function update(values) {
  Object.assign(sync, values);
  emit("sync");
}

export const readAccess = async () => ({
  repository: await platform.getSecret("repository"),
  key: await platform.getSecret("github_token"),
});

/** Enregistre le depot et la cle; un autre depot repart d'une page blanche. */
export async function saveAccess(repository, key) {
  const before = await readAccess();
  // Un echange encore en vol doit finir avant qu'on change de depot.
  await running;
  if (before.repository && before.repository !== repository) await call("sync_forget");
  await platform.setSecret("repository", repository);
  await platform.setSecret("github_token", key);
  update({ status: repository && key ? "ready" : "off", message: "", at: null });
}

async function send(step, key) {
  if (!step.url.startsWith(API)) throw new Error(step.url);
  try {
    const response = await fetch(step.url, {
      method: step.method,
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(TIMEOUT),
      headers: {
        Authorization: `Bearer ${key}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        ...(step.body && { "Content-Type": "application/json" }),
      },
      body: step.body ? JSON.stringify(step.body) : undefined,
    });
    const text = await response.text();
    let body = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      // Une page d'erreur: le code suffit a l'expliquer.
    }
    return { status: response.status, body };
  } catch (error) {
    console.warn("GitHub", error);
    return { status: 0, body: null };
  }
}

async function exchange() {
  const { repository, key } = await readAccess();
  if (!repository || !key) return update({ status: "off" });
  if (navigator.onLine === false) return update({ status: "offline", message: "" });
  update({ status: "running", steps: 0, message: "" });
  let lost = false;
  try {
    let step = await call("sync_start", { repository });
    while (!step.done) {
      const answer = await send(step, key);
      lost = answer.status === 0;
      step = await call("sync_step", answer);
      update({ steps: sync.steps + 1 });
    }
    update({ status: "idle", message: step.message, at: new Date() });
    if (step.changed) await refresh();
    if (step.conflicts.length) {
      const names = step.conflicts.map(
        (name) => state.dives.find((dive) => dive.uid === name)?.title ?? name);
      toast(t("sync_conflict", { names: names.join(", ") }), { tone: "warn", delay: 15_000 });
    }
  } catch (error) {
    update({ status: lost ? "offline" : "error", message: error.message });
  }
}

/** Trouve le depot du carnet avec la cle seule. */
export async function findRepository(key) {
  await running;
  let step = await call("sync_find");
  while (!step.done) step = await call("sync_step", await send(step, key));
  return step.repository;
}

/** Synchronise; si un echange est en cours, un autre le suivra. */
export function synchronize() {
  clearTimeout(timer);
  if (running) {
    again = true;
    return running;
  }
  running = exchange().finally(() => {
    running = null;
    if (again) {
      again = false;
      soon();
    }
  });
  return running;
}

/** Apres une ecriture: attend un peu, d'autres suivent souvent. */
export function soon() {
  clearTimeout(timer);
  timer = setTimeout(synchronize, AFTER_WRITE);
}

export function describe() {
  switch (sync.status) {
    case "off": return t("sync_off");
    case "ready": return t("sync_ready");
    case "running": return sync.steps > 8 ? t("sync_steps", { n: sync.steps }) : t("sync_running");
    case "offline": return t("sync_offline");
    case "error": return t("sync_error");
    default: return t("sync_idle", {
      time: sync.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    });
  }
}

export function startSync() {
  window.addEventListener("online", synchronize);
  window.addEventListener("offline", () => {
    if (sync.status !== "off" && sync.status !== "running") update({ status: "offline", message: "" });
  });
  document.addEventListener("visibilitychange", () => {
    const old = !sync.at || Date.now() - sync.at > STALE;
    if (!document.hidden && old) synchronize();
  });
  return synchronize();
}
