// Ce que raconte le carnet: souvenirs, caps, annees, binomes, sites et formation.

import { columns, rows, table } from "../charts.js";
import { suggestField, textInput } from "../fields.js";
import { t } from "../i18n.js";
import { back, go, guard } from "../router.js";
import { call, refresh, state } from "../store.js";
import { button, busy, card, el, field, icon, iconButton, toast } from "../ui.js";
import { row } from "./list.js";
import { openYear } from "./sheet.js";

const LEVELS = [
  "Niveau 1", "Niveau 2", "Niveau 3", "Niveau 4", "PE40", "PA20", "PA40",
  "Open Water Diver", "Advanced Open Water", "Rescue Diver", "Divemaster",
];

const page = (title, parent, ...children) => el("div", { class: "page" },
  el("header", { class: "bar" }, iconButton("back", t("back"), () => back(parent)),
    el("div", { class: "titles" }, el("h1", {}, title))),
  el("div", { class: "content form" }, children));

/** Ligne qui mene a une autre page. */
const entry = (address, title, detail, { count, late = false } = {}) => el("li", {},
  el("a", { class: "entry", href: `#${address}` },
    el("span", {}, el("strong", {}, title), detail && el("small", { class: late && "late" }, detail)),
    count !== undefined && el("b", {}, count), icon("next")));

const entries = (list) => el("ul", { class: "entries" }, list);
const diveAddress = (uid) => `/dive/${encodeURIComponent(uid)}`;
const groupAddress = (kind, name) => `/group/${kind}/${encodeURIComponent(name)}`;

/** Les trois portes de l'historique, en haut des statistiques. */
export const shortcuts = () => el("nav", { class: "shortcuts", "aria-label": t("history") },
  [["/history", "history", t("history")], ["/groups", "people", t("groups")], ["/diver", "medal", t("diver")]]
    .map(([address, symbol, label]) => el("a", { class: "button", href: `#${address}` },
      icon(symbol), el("span", {}, label))));

/** Souvenirs du jour et echeances, au-dessus de la liste; rien s'il n'y en a pas. */
export function news() {
  const { memories = [], reminders = [] } = state.history ?? {};
  return [
    ...reminders.map((item) => el("a", { class: `news ${item.late ? "late" : ""}`, href: "#/diver" },
      icon("bell"), el("span", {}, item.text))),
    ...memories.slice(0, 2).map((item) => el("a", { class: "news", href: `#${diveAddress(item.uid)}` },
      icon("history"), el("span", {}, item.text))),
  ];
}

export async function historyView() {
  const data = await call("history");
  const empty = !data.memories.length && !data.milestones.length && !data.years.length;
  return {
    node: page(t("history"), "/stats",
      data.reminders.length > 0 && card(t("reminders"), entries(data.reminders.map((item) =>
        entry("/diver", item.text, "")))),
      data.memories.length > 0 && card(t("memories"), entries(data.memories.map((item) =>
        entry(diveAddress(item.uid), item.text, item.date)))),
      data.years.length > 0 && card(t("years"), el("div", { class: "actions start" },
        data.years.map((year) => button(String(year), () => go(`/year/${year}`), { symbol: "calendar" })))),
      (data.next || data.milestones.length > 0) && card(t("milestones"),
        data.next && el("p", { class: "next" }, data.next),
        entries(data.milestones.map((item) =>
          entry(diveAddress(item.uid), item.title, [item.date, item.site].filter(Boolean).join(" · "))))),
      empty && el("p", { class: "empty" }, t("history_empty"))),
    refresh: () => true,
  };
}

export async function yearView(text) {
  const year = Number(text);
  const data = await call("review", { year });
  const counts = (pairs) => pairs.map(([label, value]) => ({ label, value }));
  return {
    node: page(t("year_title", { year }), "/history",
      card("", table(data.facts),
        button(t("year_image"), busy(() => openYear(year)), { symbol: "share", kind: "primary" })),
      card(t("per_month"), columns(counts(data.months), { name: "", color: "--depth" })),
      data.places.length > 0 && card(t("sites"), rows(counts(data.places), { color: "--depth" })),
      data.people.length > 0 && card(t("buddies"), rows(counts(data.people), { color: "--ascent" }))),
    refresh: () => true,
  };
}

export async function groupsView() {
  const { buddies, sites } = await call("groups");
  const list = (kind, groups) => entries(groups.map((group) =>
    entry(groupAddress(kind, group.name), group.name, `${group.count_text} · ${group.last}`)));
  return {
    node: page(t("groups"), "/stats",
      card(t("buddies"), buddies.length ? list("buddy", buddies) : el("p", { class: "note" }, t("buddies_empty"))),
      card(t("sites"), sites.length ? list("site", sites) : el("p", { class: "note" }, t("sites_empty")))),
    refresh: () => true,
  };
}

export async function groupView(kind, label) {
  const data = await call("group", { kind, label });
  const other = kind === "buddy" ? "site" : "buddy";
  return {
    node: page(data.name, "/groups",
      card("", table(data.facts),
        data.position && el("p", { class: "place" }, icon("pin"), el("span", {}, data.position.text))),
      data.months.length > 0 && card(t("seasons"), table(data.months)),
      data.others.length > 0 && card(t(kind === "buddy" ? "sites" : "buddies"), entries(
        data.others.map(([name, count]) => entry(groupAddress(other, name), name, "", { count })))),
      card(t("nav_dives"), el("ul", { class: "dives" }, data.dives.map((dive) => row(dive, null))))),
    refresh: () => true,
  };
}

export async function diverView() {
  const data = await call("diver");
  const start = data.values;
  const day = (value) => el("input", { type: "date", value });
  const inputs = {
    level: textInput(start.level, { maxlength: "80" }),
    level_date: day(start.level_date),
    ...Object.fromEntries(data.deadlines.map(({ key }) => [key, day(start[key])])),
  };
  const collect = () => Object.fromEntries(
    Object.entries(inputs).map(([name, input]) => [name, input.value.trim()]));
  const isDirty = () => Object.entries(collect()).some(([name, value]) => value !== start[name]);
  const save = button(t("save"), busy(async () => {
    await call("set_diver", { values: collect() });
    Object.assign(start, collect());
    guard(null);
    await refresh();
    toast(t("saved"));
  }), { kind: "primary" });

  const node = page(t("diver"), "/stats",
    card(t("level"),
      suggestField(t("level_name"), inputs.level, LEVELS),
      field(t("level_date"), inputs.level_date)),
    card(t("deadlines"),
      el("p", { class: "note" }, t("deadlines_text")),
      data.deadlines.map(({ key, label, text, late }) => {
        const block = field(label, inputs[key], text);
        if (late) block.classList.add("late");
        return block;
      })),
    card(t("exercises"), data.exercises.length
      ? entries(data.exercises.map((item) =>
        entry(diveAddress(item.uid), item.text, `${item.date} · ${item.title}`)))
      : el("p", { class: "note" }, t("exercises_empty"))));
  node.querySelector(".bar").append(save);
  return { isDirty, node, refresh: () => !isDirty() };
}
