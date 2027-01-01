// Le carnet en Python tourne dans la page, par Pyodide. Le dossier de donnees
// est virtuel: il est recopie dans IndexedDB apres chaque commande qui ecrit.

import { t } from "../i18n.js";
import { loadFiles, saveFiles } from "./storage.js";
import { cableMethods, chooseCable } from "./cable.js";

export const PYODIDE = "314.0.8";
const CDN = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE}/full/`;
const HOME = "/carnet";
const PREFIX = "thermocline:";
const LOCK = "thermocline-carnet";

const READ_ONLY = new Set([
  "info", "dives", "dive", "hidden", "suggestions", "position", "sites",
  "overview", "settings", "sync_start", "designs", "draw_sheet",
]);

let python = null;
let bridge = null;
let owner = true;
let volatile = false;
let current = null;
let queue = Promise.resolve();

// -- un seul onglet a la fois -------------------------------------------------
// Chaque onglet a sa propre copie du carnet en memoire: deux onglets
// s'effaceraient l'un l'autre.

function holdLock(options) {
  return new Promise((resolve, reject) => {
    navigator.locks.request(LOCK, options, (lock) => {
      if (!lock) return resolve(false);
      resolve(true);
      return new Promise(() => {}); // garde jusqu'a la fermeture de l'onglet
    }).catch((error) => {
      // Un autre onglet a pris la main: celui-ci ne doit plus rien ecrire.
      if (owner && python) {
        owner = false;
        window.dispatchEvent(new Event("thermocline:stolen"));
      }
      reject(error);
    });
  });
}

/** Attend d'etre le seul onglet; `ask(prendre)` propose de prendre la main. */
async function becomeOwner(ask) {
  if (!navigator.locks || (await holdLock({ ifAvailable: true }))) return;
  const waiting = new AbortController();
  await Promise.race([
    holdLock({ signal: waiting.signal }).catch((error) => {
      if (error.name !== "AbortError") throw error;
      return new Promise(() => {});
    }),
    new Promise((resolve, reject) => ask(() => {
      waiting.abort();
      holdLock({ steal: true }).then(resolve, reject);
    })),
  ]);
}

// -- demarrage ------------------------------------------------------------------

async function start({ progress, onBusyElsewhere }) {
  await becomeOwner(onBusyElsewhere);
  let files;
  try {
    files = await loadFiles();
  } catch (error) {
    console.warn("IndexedDB", error);
    volatile = true;
  }
  progress(t("loading_python"));
  const core = fetch(new URL("../../core.zip", import.meta.url));
  const glue = fetch(new URL("../../py/browser.py", import.meta.url));
  const { loadPyodide } = await import(`${CDN}pyodide.mjs`);
  const runtime = await loadPyodide({
    indexURL: CDN,
    env: {
      THERMOCLINE_HOME: HOME,
      THERMOCLINE_LANG: navigator.language || "en",
      TZ: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    },
  });
  progress(t("loading_logbook"));
  const responses = await Promise.all([core, glue]);
  if (responses.some((response) => !response.ok)) throw new Error(t("loading_failed"));
  runtime.unpackArchive(await responses[0].arrayBuffer(), "zip", { extractDir: "/core" });
  const { FS } = runtime;
  FS.mkdirTree(HOME);
  // Une base vide evite de chercher celle d'une ancienne version du programme.
  FS.writeFile(`${HOME}/dives.sqlite`, new Uint8Array());
  for (const [path, content] of Object.entries(files ?? {})) {
    const target = `${HOME}/${path}`;
    FS.mkdirTree(target.slice(0, target.lastIndexOf("/")));
    FS.writeFile(target, content);
  }
  runtime.runPython("import sys; sys.path.insert(0, '/core')");
  bridge = runtime.globals.get("dict")();
  runtime.runPython(await responses[1].text(), { globals: bridge, filename: "browser.py" });
  python = runtime;
}

// -- commandes --------------------------------------------------------------------

/** Execute les commandes une par une, dans l'ordre d'arrivee. */
function enqueue(action) {
  const result = queue.then(action);
  queue = result.catch(() => {});
  return result;
}

async function persist() {
  if (volatile || !owner) return;
  const files = bridge.get("snapshot")();
  await saveFiles(files);
  navigator.storage?.persist?.().catch(() => {});
}

function answer(text) {
  const reply = JSON.parse(text);
  if ("error" in reply) throw new Error(reply.error);
  return reply.ok;
}

function checkOwner() {
  if (!owner) throw new Error(t("stolen"));
}

function call(name, params = {}) {
  return enqueue(async () => {
    checkOwner();
    // Laisse la page se redessiner avant un calcul qui la bloque un instant.
    await new Promise((resolve) => setTimeout(resolve));
    const result = answer(bridge.get("mobile").call(name, JSON.stringify(params)));
    if (!READ_ONLY.has(name) && !(name === "sync_step" && !result.done)) await persist();
    return result;
  });
}

// -- cable --------------------------------------------------------------------------

/** iPhone ou iPad; un iPad recent se presente comme un Mac. */
const isApple = () => /iPad|iPhone|iPod/.test(navigator.userAgent)
  || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

/** Vrai s'il reste a poser l'application sur l'ecran d'accueil. */
const needsInstall = () => isApple()
  && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches;

/** Pourquoi le cable est impossible ici, ou rien s'il est utilisable. */
function cableProblem() {
  if (isApple()) return t("cable_apple");
  if (!cableMethods().length) return t("cable_no_api");
  if (!("Suspending" in WebAssembly)) return t("cable_no_jspi");
  return "";
}

/** A appeler depuis un appui: le navigateur demande alors quel cable utiliser. */
async function readComputer(full, progress, method) {
  const link = await chooseCable(method);
  if (!link) return null;
  current = link;
  let awake = null;
  try {
    awake = await navigator.wakeLock?.request("screen").catch(() => null);
    return await enqueue(async () => {
      checkOwner();
      const text = await bridge.get("read_computer").callPromising(link, full, progress);
      const result = answer(text);
      await persist();
      return result;
    });
  } finally {
    current = null;
    awake?.release().catch(() => {});
    await link.close().catch(() => {});
  }
}

// -- image et plein ecran ------------------------------------------------------------

/** `landscape` couche aussi l'ecran, la ou le navigateur le permet. */
function fullscreen(mode) {
  const quiet = () => {}; // l'iPhone refuse: la boite occupe deja toute la page
  if (!mode) {
    if (document.fullscreenElement) document.exitFullscreen().catch(quiet);
  } else if (mode === "landscape") {
    document.documentElement.requestFullscreen?.()
      .then(() => screen.orientation?.lock?.("landscape")).catch(quiet);
  }
}

const toFile = (name, canvas) => new Promise((resolve, reject) => canvas.toBlob(
  (blob) => (blob ? resolve(new File([blob], name, { type: "image/png" })) : reject(new Error(name))), "image/png"));

async function saveImage(name, canvas) {
  const address = URL.createObjectURL(await toFile(name, canvas));
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}

async function shareImage(name, canvas) {
  const files = [await toFile(name, canvas)];
  if (!navigator.canShare?.({ files })) return saveImage(name, canvas);
  try {
    await navigator.share({ files });
  } catch (error) {
    if (error.name !== "AbortError") throw error;
  }
}

/** Shapely ne sert qu'aux cartes: il n'est charge qu'a la premiere fiche. */
function prepareMaps() {
  return python.loadPackage("shapely").catch((error) => console.warn("Shapely", error));
}

export default {
  name: "browser",
  start,
  call,
  needsInstall,
  cableProblem,
  cableMethods,
  readComputer,
  cancelRead: () => current?.cancel(),
  fullscreen,
  shareImage,
  saveImage,
  prepareMaps,
  // Le navigateur demande l'accord, et peut refuser: le champ reste la pour coller.
  pasteKey: async () => (await navigator.clipboard?.readText?.().catch(() => ""))?.trim() ?? "",
  isVolatile: () => volatile,
  getSecret: async (name) => localStorage.getItem(PREFIX + name) || "",
  setSecret: async (name, value) => {
    if (value) localStorage.setItem(PREFIX + name, value);
    else localStorage.removeItem(PREFIX + name);
  },
};
