// Carte de tous les sites places.

import { countDives, t } from "../i18n.js";
import { SlippyMap } from "../map.js";
import { call, state } from "../store.js";
import { dialog, el } from "../ui.js";
import { go } from "../router.js";

const plain = (site) => site.trim().replace(/\s+/g, " ").toLocaleLowerCase();

/** Plongees faites sur un site; appuyer sur l'une d'elles l'ouvre. */
async function openSite(spot) {
  const dives = state.dives.filter((dive) => plain(dive.site) === plain(spot.site));
  const uid = await dialog((close) => [
    el("h2", {}, spot.site),
    el("p", { class: "note" }, `${countDives(spot.dives)} · ${spot.text}`),
    el("div", { class: "menu" }, dives.map((dive) => el("button", {
      type: "button", class: "button", onclick: () => close(dive.uid),
    }, `#${dive.number} · ${dive.short_date} · ${dive.max_depth.toFixed(1)} m`))),
    el("div", { class: "actions" }, el("button", { type: "button", class: "button", onclick: () => close() }, t("close"))),
  ], { label: spot.site });
  if (uid) await go(`/dive/${encodeURIComponent(uid)}`);
}

export async function sitesView() {
  const sites = await call("sites");
  const map = new SlippyMap();
  map.setPins(sites.map((spot) => ({
    lat: spot.lat, lon: spot.lon, count: spot.dives,
    label: `${spot.site} — ${countDives(spot.dives)}`, onclick: () => openSite(spot),
  })));
  map.fit(sites.map((spot) => [spot.lat, spot.lon]));
  return {
    node: el("div", { class: "page whole" },
      el("header", { class: "bar" }, el("div", { class: "titles" }, el("h1", {}, t("nav_map")))),
      map.node,
      !sites.length && el("p", { class: "map-empty" }, t("map_empty"))),
    refresh: () => true,
  };
}
