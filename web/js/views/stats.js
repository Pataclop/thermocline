// Statistiques de tout le carnet.

import { columns, lineChart, rows, table } from "../charts.js";
import { language, t } from "../i18n.js";
import { call } from "../store.js";
import { card, el, hours } from "../ui.js";
import { shortcuts } from "./history.js";

/** Graduations du temps en debuts de mois ou d'annee. */
function dateTicks(low, high, wanted) {
  const months = (high - low) / 2_629_800_000;
  const step = [1, 2, 3, 6, 12, 24, 60, 120].find((value) => months / value <= wanted) ?? 240;
  const start = new Date(low);
  const found = [];
  for (let month = Math.ceil((start.getMonth() + 1) / step) * step; ; month += step) {
    const moment = new Date(start.getFullYear(), month, 1);
    if (moment.getTime() > high) return found;
    found.push([moment.getTime(), moment.toLocaleDateString(language(),
      step >= 12 ? { year: "numeric" } : { month: "short", year: "2-digit" })]);
  }
}

const ranges = (pairs, unit, text) => {
  const step = pairs.length > 1 ? pairs[1][0] - pairs[0][0] : 10;
  return pairs.map(([start, value]) => ({ label: `${start}–${start + step} ${unit}`, value, text: text?.(value) }));
};

export async function statsView() {
  const data = await call("overview");
  const tile = (label, value) => el("div", { class: "tile" }, el("span", {}, label), el("strong", {}, value));
  const counts = (pairs) => pairs.map(([label, value]) => ({ label: String(label) || t("no_site"), value }));
  const growth = data.cumulative.map(([moment, value]) => [new Date(moment).getTime(), value]);
  const gas = data.sac.map(([moment, value]) => [new Date(moment).getTime(), value]);
  const months = counts(data.per_month);
  return {
    node: el("div", { class: "page" },
      el("header", { class: "bar" }, el("div", { class: "titles" }, el("h1", {}, t("nav_stats")))),
      el("div", { class: "content" }, shortcuts(), data.total
        ? [
          el("div", { class: "tiles-row" },
            tile(t("stat_total"), String(data.total)),
            tile(t("stat_time"), data.time),
            tile(t("stat_max"), `${data.max_depth.toFixed(1)} m`),
            tile(t("stat_avg"), `${data.avg_depth.toFixed(1)} m`),
            tile(t("stat_duration"), data.avg_duration_text)),
          el("div", { class: "pair" },
            months.length > 0 && card(t("per_month"), columns(months, { name: "", color: "--depth" })),
            growth.length > 1 && card(t("cumulative"), lineChart(growth, {
              name: t("nav_dives"), color: "--ascent", format: (value) => value.toFixed(0),
              summary: String(data.total), zero: true, height: 160, xTicks: dateTicks,
              xFormat: (moment) => new Date(moment).toLocaleDateString(language()),
            })),
            gas.length > 1 && card(t("consumption"), lineChart(gas, {
              name: t("consumption_name"), color: "--pressure", format: (value) => `${value.toFixed(1)} L/min`,
              summary: t("average", {
                value: `${(gas.reduce((sum, [, value]) => sum + value, 0) / gas.length).toFixed(1)} L/min`,
              }),
              height: 160, xTicks: dateTicks, hint: t("consumption_hint"),
              xFormat: (moment) => new Date(moment).toLocaleDateString(language()),
            })),
            data.per_year.length > 1 && card(t("per_year"), rows(counts(data.per_year), { color: "--depth" })),
            card(t("depth_buckets"), rows(ranges(data.depth_buckets, "m"), { color: "--depth" })),
            card(t("duration_buckets"), rows(ranges(data.duration_buckets, "min"), { color: "--depth" })),
            data.depth_histogram.length > 0 && card(t("depth_histogram"),
              rows(ranges(data.depth_histogram, "m", hours), { color: "--depth" })),
            data.per_site.length > 0 && card(t("per_site"), rows(counts(data.per_site), { color: "--depth" }))),
          card(t("records"), table(data.records)),
        ]
        : el("p", { class: "empty" }, t("stats_empty")))),
    refresh: () => true,
  };
}
