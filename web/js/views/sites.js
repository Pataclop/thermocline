// Carte de tous les sites places.

import { countDives, t } from "../i18n.js";
import { SlippyMap } from "../map.js";
import { call } from "../store.js";
import { el } from "../ui.js";
import { go } from "../router.js";

export async function sitesView() {
  const sites = await call("sites");
  const map = new SlippyMap();
  map.setPins(sites.map((spot) => ({
    lat: spot.lat, lon: spot.lon, count: spot.dives,
    label: `${spot.site} — ${countDives(spot.dives)}`,
    onclick: () => go(`/group/site/${encodeURIComponent(spot.site)}`),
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
