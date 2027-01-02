// Demarrage, mise en page et choix de la vue.

import { t } from "./i18n.js";
import { platform } from "./platform/index.js";
import { go, guard, path, startRouter } from "./router.js";
import { loadSettings, on, refresh, state } from "./store.js";
import { soon, startSync, sync } from "./sync.js";
import { button, el, fail, icon, toast } from "./ui.js";
import { watchVersion } from "./updates.js";
import { addView } from "./views/add.js";
import { diveView } from "./views/dive.js";
import { formView } from "./views/form.js";
import { diverView, groupView, groupsView, historyView, yearView } from "./views/history.js";
import { importView, readComputer } from "./views/importer.js";
import { listPane } from "./views/list.js";
import { hiddenView, settingsView, syncView, welcomeView } from "./views/settings.js";
import { sitesView } from "./views/sites.js";
import { statsView } from "./views/stats.js";

const app = document.getElementById("app");
const wide = matchMedia("(min-width: 860px)");

/** Adresse -> vue, rubrique du menu, et si la liste reste a cote. */
const ROUTES = [
  [/^\/dive\/(.+)$/, diveView, "/", true],
  [/^\/edit\/(.+)$/, formView, "/", true],
  [/^\/import$/, importView, "/", true],
  [/^\/add$/, addView, "/", true],
  [/^\/stats$/, statsView, "/stats"],
  [/^\/history$/, historyView, "/stats"],
  [/^\/year\/(\d{4})$/, yearView, "/stats"],
  [/^\/groups$/, groupsView, "/stats"],
  [/^\/group\/(buddy|site)\/(.+)$/, groupView, "/stats"],
  [/^\/diver$/, diverView, "/stats"],
  [/^\/map$/, sitesView, "/map"],
  [/^\/settings$/, settingsView, "/settings"],
  [/^\/hidden$/, hiddenView, "/settings"],
  [/^\/sync$/, syncView, "/settings"],
  [/^\/welcome$/, welcomeView, ""],
];

let list = null;
let main = null;
let menu = null;
let view = null;
let turn = 0;

/** A droite de la liste, sur un grand ecran, quand rien n'est choisi. */
async function homeView() {
  const [latest] = state.dives;
  if (wide.matches && latest) return { ...(await diveView(latest.uid)), uid: latest.uid };
  return { node: el("p", { class: "empty" }, state.dives.length ? t("pick_dive") : ""), refresh: () => true };
}

async function render(address, { keepScroll = false } = {}) {
  const mine = ++turn;
  const [pattern, build, section, beside] =
    ROUTES.find(([route]) => route.test(address)) ?? [/^/, homeView, "/", true];
  const values = address.match(pattern).slice(1).map(decodeURIComponent);
  let next;
  try {
    next = await build(...values);
  } catch (error) {
    if (mine !== turn) return;
    fail(error);
    if (address !== "/") return go("/", { replace: true });
    next = { node: el("p", { class: "empty" }, error.message), refresh: () => true };
  }
  if (mine !== turn) return;
  const scroll = main.scrollTop;
  view = next;
  guard(view.isDirty ?? null);
  app.dataset.beside = String(Boolean(beside));
  app.dataset.home = String(build === homeView);
  app.dataset.menu = String(![formView, addView, welcomeView].includes(build));
  for (const entry of menu.children) {
    if (entry.hash === `#${section}`) entry.setAttribute("aria-current", "page");
    else entry.removeAttribute("aria-current");
  }
  main.replaceChildren(view.node);
  view.mounted?.();
  main.scrollTop = keepScroll ? scroll : 0;
  list.select(values[0] ?? view.uid ?? null);
}

/** Le carnet a change: la vue se redessine, sauf si elle contient une saisie. */
async function redraw() {
  list?.draw();
  if (view?.refresh()) await render(path(), { keepScroll: true });
}

function layout() {
  const entry = (address, symbol, label) => el("a", { href: `#${address}` }, icon(symbol), el("span", {}, label));
  menu = el("nav", { class: "menu-bar", "aria-label": "Thermocline" },
    entry("/", "dives", t("nav_dives")),
    entry("/stats", "stats", t("nav_stats")),
    entry("/map", "map", t("nav_map")),
    entry("/settings", "settings", t("nav_settings")));
  list = listPane();
  list.draw();
  main = el("main", { class: "pane main-pane" });
  app.replaceChildren(menu, list.node, main);
}

/** Ecran d'attente ou d'erreur, avant que le carnet soit ouvert. */
function splash(text, ...actions) {
  app.replaceChildren(el("div", { class: "splash" },
    el("img", { src: "icons/icon-192.png", alt: "", width: "96", height: "96" }),
    !actions.length && el("div", { class: "spinner" }),
    el("p", { role: "status" }, text), actions));
}

/** Hors de l'application Android, garde la page pour l'ouvrir sans reseau. */
async function keepOffline() {
  if (platform.name !== "browser" || !navigator.serviceWorker) return;
  const registration = await navigator.serviceWorker.register("sw.js", { updateViaCache: "none" });
  const updating = Boolean(navigator.serviceWorker.controller);
  const offer = (worker) => toast(t("update_ready"), {
    action: t("reload"), delay: 0, onaction: () => worker.postMessage("update"),
  });
  if (registration.waiting && updating) offer(registration.waiting);
  registration.addEventListener("updatefound", () => {
    const worker = registration.installing;
    worker.addEventListener("statechange", () => {
      if (worker.state === "installed" && updating) offer(worker);
    });
  });
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (updating) location.reload();
  });
}

async function start() {
  splash(t("loading_start"));
  await platform.start({
    progress: (text) => splash(text),
    onBusyElsewhere: (take) =>
      splash(t("busy_elsewhere"), button(t("use_here"), take, { kind: "primary" })),
  });
  await loadSettings();
  await refresh();
  layout();
  on("changed", () => redraw().catch(fail));
  on("settings", () => {
    layout();
    render(path(), { keepScroll: true });
  });
  on("written", soon);
  on("update", () => list.draw());
  watchVersion();
  wide.addEventListener("change", () => {
    if (path() === "/") render("/");
  });
  const synced = startSync();
  if (sync.status === "off" && !state.dives.length) {
    // Le reglage se lit vite; seul un carnet neuf montre l'accueil.
    await synced;
    if (sync.status === "off" && !state.dives.length && path() === "/") {
      history.replaceState({ depth: 0 }, "", "#/welcome");
    }
  }
  await startRouter(render);
  if (platform.isVolatile()) toast(t("volatile"), { tone: "warn", delay: 0 });
  window.addEventListener("thermocline:cable", ({ detail }) => {
    if (detail) toast(t("cable_plugged"), { action: t("read_new"), onaction: () => readComputer(false), delay: 12_000 });
  });
  // Sans lui, l'application marche quand meme, mais seulement en ligne.
  keepOffline().catch((error) => console.warn("Service worker", error));
}

window.addEventListener("thermocline:stolen", () => {
  splash(t("stolen"), button(t("use_here"), () => location.reload(), { kind: "primary" }));
});

start().catch((error) => {
  console.error(error);
  const reason = navigator.onLine === false || error instanceof TypeError ? t("loading_failed") : error.message;
  splash(reason, button(t("retry"), () => location.reload(), { kind: "primary" }));
});
