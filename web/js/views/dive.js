// Une plongee: profil a parcourir du doigt, valeurs, courbes et tableaux.

import { Cursor, columns, lineChart, rows, table } from "../charts.js";
import { t } from "../i18n.js";
import { platform } from "../platform/index.js";
import { back, go } from "../router.js";
import { call, loadDive, refresh, state } from "../store.js";
import { button, busy, card, confirm, dialog, el, fail, icon, iconButton, minutes, toast } from "../ui.js";
import { openSheet } from "./sheet.js";

const fixed = (digits, unit) => (value) => `${value.toFixed(digits)} ${unit}`;
const highest = (points) => Math.max(...points.map(([, value]) => value));

/** Note en etoiles; 0 veut dire que le plongeur n'a rien dit. */
export const stars = (rating) => el("span", {
  class: "stars", role: "img", "aria-label": rating ? t("rating_value", { n: rating }) : t("rating_none"),
}, [1, 2, 3, 4, 5].map((rank) => {
  const star = icon("star");
  if (rank <= rating) star.classList.add("on");
  return star;
}));

const SPEED = "thermocline:vitesse";
/** Vitesse de remontee sur le profil: un choix garde d'une plongee a l'autre. */
const speedShown = () => localStorage.getItem(SPEED) === "1";

function speedSwitch(onchange) {
  return el("label", { class: "check" },
    el("input", {
      type: "checkbox", checked: speedShown(),
      onchange: (event) => {
        localStorage.setItem(SPEED, event.target.checked ? "1" : "0");
        onchange();
      },
    }),
    el("span", {}, t("ascent_speed")));
}

function profileChart(dive, cursor, range, options) {
  const { time, depth, temperature } = dive.profile;
  const roof = dive.series.ceiling;
  const hasRoof = roof.some(([, value]) => value > 0);
  const { ascent } = dive.series;
  const speed = {
    points: ascent, color: "--ascent", limit: dive.limits.ascent, unit: "m/min",
    format: (value) => `${Math.max(value, 0).toFixed(1)} m/min`,
  };
  return lineChart(time.map((moment, index) => [moment, depth[index]]), {
    name: t("depth"), color: "--depth", format: fixed(1, "m"), cursor, range,
    summary: t("maximum", { value: fixed(1, "m")(Math.max(...depth)) }),
    invert: true, fill: true, zero: true, band: dive.limits.safety_stop,
    over: hasRoof ? { points: roof, color: "--warn" } : undefined,
    second: () => (speedShown() && ascent.length > 1 ? speed : null),
    details: (moment) => {
      const found = temperature[time.indexOf(moment)];
      return [typeof found === "number" && fixed(1, "°C")(found)];
    },
    ...options,
  });
}

/** La courbe seule, sur tout l'ecran. `turned`: le telephone vient d'etre couche. */
async function fullChart(dive, cursor, range, landscape, { turned = false } = {}) {
  const less = iconButton("minus", t("zoom_out"), () => chart.zoom(1 / 1.7), { disabled: true });
  const chart = profileChart(dive, cursor, range, {
    zoom: true,
    onzoom: (factor) => { less.disabled = factor <= 1.001; },
  });
  platform.fullscreen(turned ? "immersive" : "landscape");
  let leave = () => {};
  const closed = dialog((close) => {
    leave = () => { if (turned && !landscape.matches) close(); };
    landscape.addEventListener("change", leave);
    chart.querySelector("figcaption").append(
      speedSwitch(() => chart.redraw()), less,
      iconButton("add", t("zoom_in"), () => chart.zoom(1.7)),
      iconButton("close", t("close"), () => close()));
    return chart;
  }, { label: t("profile"), full: true });
  await closed;
  landscape.removeEventListener("change", leave);
  platform.fullscreen("");
}

function profileCard(dive, cursor, range, landscape) {
  const { time, temperature } = dive.profile;
  if (!time.length) return null;
  const pair = (values) => time.map((moment, index) => [moment, values[index]]);
  const warmth = pair(temperature).filter(([, value]) => value !== null);
  const roof = dive.series.ceiling;
  const hasRoof = roof.some(([, value]) => value > 0);
  const main = profileChart(dive, cursor, range, {
    height: 250, details: undefined,
    hint: hasRoof && t("ceiling", { value: fixed(1, "m")(highest(roof)) }),
  });
  return card(t("profile"),
    main,
    el("div", { class: "chart-tools" },
      dive.series.ascent.length > 1 && speedSwitch(() => main.redraw()),
      button(t("fullscreen"), () => fullChart(dive, cursor, range, landscape), { symbol: "expand" })),
    warmth.length > 1 && lineChart(warmth, {
      name: t("temperature"), color: "--temp", format: fixed(1, "°C"), cursor, range, height: 105,
      summary: t("minimum", { value: fixed(1, "°C")(Math.min(...warmth.map(([, value]) => value))) }),
    }),
    el("small", { class: "note" }, t("scrub_hint")));
}

function logbookCard(dive) {
  const lines = [
    dive.buddy && [t("buddy"), dive.buddy],
    dive.rating > 0 && [t("rating"), stars(dive.rating)],
    dive.position && [t("site"), dive.position.text],
  ].filter(Boolean);
  return card(t("logbook"),
    lines.length > 0 && table(lines),
    dive.notes && el("p", { class: "notes" }, dive.notes),
    !lines.length && !dive.notes && el("p", { class: "note" }, t("logbook_empty")),
    button(t("edit"), () => go(`/edit/${encodeURIComponent(dive.uid)}`), { symbol: "edit" }));
}

function curvesCard(dive, cursor, range) {
  const { series, limits } = dive;
  const chart = (points, options) => points.length > 1 && lineChart(points, {
    cursor, range, summary: t("maximum", { value: options.format(highest(points)) }), ...options,
  });
  const charts = [
    chart(series.ascent, {
      name: t("ascent_rate"), color: "--ascent", format: fixed(1, "m/min"), zero: true,
      limits: [limits.ascent], hint: t("ascent_hint"),
    }),
    chart(series.ppo2, {
      name: t("ppo2"), color: "--ppo2", format: fixed(2, "bar"), zero: true,
      limits: [limits.ppo2_warn, limits.ppo2_max], hint: t("ppo2_hint"),
    }),
    chart(series.pressure, {
      name: t("pressure"), color: "--pressure", format: fixed(0, "bar"), zero: true,
      summary: `${series.pressure[0]?.[1].toFixed(0)} → ${series.pressure.at(-1)?.[1].toFixed(0)} bar`,
    }),
    chart(series.loading, {
      name: t("loading"), color: "--depth", format: fixed(0, "%"), zero: true, hint: t("loading_hint"),
    }),
    // Une plongee courte et peu profonde n'a aucune charge en oxygene a montrer.
    highest(series.cns) > 0 && chart(series.cns, { name: t("cns"), color: "--cns", format: fixed(1, "%"), zero: true }),
    highest(series.otu) > 0 && chart(series.otu, { name: t("otu"), color: "--otu", format: (value) => value.toFixed(0), zero: true }),
  ].filter(Boolean);
  return charts.length > 0 && card(t("curves"), el("div", { class: "charts" }, charts));
}

function saturationCard(dive) {
  const tissues = dive.tissues.map((value, index) => ({
    label: t("compartment", { n: index + 1 }), short: String(index + 1), value,
    text: fixed(0, "%")(value), color: value > 100 ? "--warn" : "--depth",
  }));
  const step = dive.time_at_depth.length > 1 ? dive.time_at_depth[1][0] - dive.time_at_depth[0][0] : 3;
  const layers = dive.time_at_depth.map(([depth, seconds]) => ({
    label: `${depth}–${depth + step} m`, value: seconds, text: minutes(seconds),
  }));
  return [
    layers.length > 0 && card(t("time_at_depth"), rows(layers, { color: "--depth" })),
    tissues.length > 0 && card(t("tissues"), columns(tissues, {
      name: "", color: "--depth", hint: t("tissues_hint"), full: 100,
      summary: t("maximum", { value: fixed(0, "%")(Math.max(...dive.tissues)) }),
    })),
  ];
}

// -- actions ------------------------------------------------------------------------

/** Plongees assez proches dans le temps pour etre la meme. */
function neighbours(dive) {
  const start = (item) => new Date(item.started_at).getTime() / 1000;
  const begin = start(dive);
  return state.dives.filter((other) => {
    const first = start(other) < begin ? other : dive;
    const second = first === dive ? other : dive;
    return other.uid !== dive.uid && start(second) - start(first) - first.duration <= 3660;
  });
}

async function join(dive) {
  const found = neighbours(dive);
  if (!found.length) return toast(t("join_none"));
  const other = await dialog((close) => [
    el("h2", {}, t("join")),
    el("p", {}, t("join_text")),
    el("div", { class: "menu" }, found.map((item) => button(
      `#${item.number} · ${item.title} · ${item.time} · ${item.depth_text}`,
      () => close(item.uid)))),
    el("div", { class: "actions" }, button(t("cancel"), () => close())),
  ], { label: t("join") });
  if (!other) return;
  const uid = await call("join", { uids: [dive.uid, other] });
  await go(`/dive/${encodeURIComponent(uid)}`, { replace: true });
  await refresh();
  toast(t("joined"));
}

async function separate(dive) {
  await call("separate", { uid: dive.uid });
  await refresh();
  toast(t("separated"));
}

async function hide(dive) {
  if (!(await confirm(t("hide_title"), t("hide_text"), t("hide_confirm")))) return;
  await call("hide", { uid: dive.uid });
  await go("/", { replace: true });
  await refresh();
  toast(t("hidden_done"));
}

async function actions(dive) {
  const chosen = await dialog((close) => [
    el("h2", {}, dive.title),
    el("div", { class: "menu" },
      button(t("sheet"), () => close("sheet"), { symbol: "share" }),
      button(t("edit"), () => close("edit"), { symbol: "edit" }),
      button(t("join"), () => close("join"), { symbol: "join" }),
      dive.parts > 1 && button(t("separate"), () => close("separate"), { symbol: "split" }),
      button(t("hide"), () => close("hide"), { symbol: "hide", kind: "danger" })),
    el("div", { class: "actions" }, button(t("cancel"), () => close())),
  ], { label: t("more") });
  if (chosen === "sheet") openSheet(dive).catch(fail);
  else if (chosen === "edit") await go(`/edit/${encodeURIComponent(dive.uid)}`);
  else if (chosen) await { join, separate, hide }[chosen](dive);
}

export async function diveView(uid) {
  const dive = await loadDive(uid);
  const cursor = new Cursor();
  const { time } = dive.profile;
  const range = [0, Math.max(time.at(-1) ?? 0, 60)];
  // Un telephone couche montre la courbe seule; une tablette a la place de tout montrer.
  const landscape = matchMedia("(orientation: landscape) and (max-height: 520px)");
  let seen = false;
  const turn = () => {
    // Pas encore affichee, la vue attend; remplacee, elle cesse d'ecouter.
    if (!node.isConnected) return seen && landscape.removeEventListener("change", turn);
    seen = true;
    if (landscape.matches && time.length && !document.querySelector("dialog[open]")) {
      fullChart(dive, cursor, range, landscape, { turned: true }).catch(fail);
    }
  };
  landscape.addEventListener("change", turn);
  // Sans ordinateur, presque rien n'est mesure: on ne montre pas les cases vides.
  const tiles = dive.manual ? dive.cards.filter((item) => item.value !== "-") : dive.cards;
  const node = el("div", { class: "page" },
      el("header", { class: "bar" },
        iconButton("back", t("back"), () => back(), { class: "icon-button only-narrow" }),
        el("div", { class: "titles" },
          el("h1", {}, `#${dive.number} · ${dive.title}`),
          el("small", {}, [dive.date, dive.subtitle].join(" · "))),
        iconButton("share", t("sheet"), busy(() => openSheet(dive))),
        iconButton("edit", t("edit"), () => go(`/edit/${encodeURIComponent(uid)}`)),
        iconButton("more", t("more"), busy(() => actions(dive)))),
      el("div", { class: "content" },
        (dive.training || dive.demo || dive.parts > 1) && el("p", { class: "tags" },
          dive.training && el("em", {}, t("training_tag")),
          dive.demo && el("em", {}, t("demo_tag")),
          dive.parts > 1 && el("em", {}, t("parts_tag", { n: dive.parts }))),
        profileCard(dive, cursor, range, landscape),
        el("div", { class: "tiles-row" }, tiles.map((item) => el("div", { class: `tile ${item.tone}` },
          el("span", {}, item.label), el("strong", {}, item.value), el("small", {}, item.hint)))),
        logbookCard(dive),
        curvesCard(dive, cursor, range),
        el("div", { class: "pair" }, saturationCard(dive)),
        card(t("details"), dive.tables.map((part) => el("details", {},
          el("summary", {}, part.title), table(part.rows))))));
  return { node, refresh: () => true };
}
