// Liste des plongees, toujours presente a gauche sur un grand ecran.

import { countDives, t } from "../i18n.js";
import { go } from "../router.js";
import { on, state } from "../store.js";
import { describe, sync, synchronize } from "../sync.js";
import { button, el, icon, iconButton, toast } from "../ui.js";

const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

function matches(dive, words) {
  const text = plain([
    dive.title, dive.buddy, dive.notes, dive.date, dive.short_date, dive.started_at,
    `#${dive.number}`, dive.gas,
  ].join(" "));
  return words.every((word) => text.includes(word));
}

const row = (dive, selected) => el("li", {},
  el("a", {
    class: "dive", href: `#/dive/${encodeURIComponent(dive.uid)}`,
    "aria-current": dive.uid === selected && "page",
  },
    el("span", { class: "number" }, dive.number),
    el("span", { class: "what" },
      el("strong", {}, dive.title),
      el("small", {}, `${dive.short_date} · ${dive.time}`,
        dive.training && el("em", {}, t("training_tag")),
        dive.demo && el("em", {}, t("demo_tag")))),
    el("span", { class: "figures" },
      el("strong", {}, `${dive.max_depth.toFixed(1)} m`),
      el("small", {}, dive.duration_text))));

/** Bouton qui montre l'etat de la synchronisation et la lance. */
export function syncButton() {
  const node = el("button", {
    type: "button", class: "icon-button",
    onclick: async () => {
      if (sync.status === "off") return go("/sync");
      await synchronize();
      toast(sync.message || describe(), { tone: sync.status === "error" ? "warn" : "" });
    },
  });
  const draw = () => {
    const symbol = {
      off: "sync_off", ready: "sync", running: "sync", idle: "sync_ok", offline: "sync_off",
      error: "sync_error",
    }[sync.status];
    node.replaceChildren(icon(symbol));
    node.dataset.status = sync.status;
    node.title = [describe(), sync.message].filter(Boolean).join(" — ");
    node.setAttribute("aria-label", node.title);
  };
  draw();
  on("sync", draw);
  return node;
}

export function listPane() {
  const search = el("input", {
    type: "search", placeholder: t("search"), "aria-label": t("search_label"),
    autocomplete: "off", enterkeyhint: "search", oninput: () => draw(),
  });
  const count = el("small", {});
  const body = el("div", { class: "list-body" });
  let selected = null;

  function draw() {
    count.textContent = countDives(state.dives.filter((dive) => !dive.training).length);
    if (!state.dives.length) {
      body.replaceChildren(el("div", { class: "empty" }, icon("dives"),
        el("h2", {}, t("list_empty")), el("p", {}, t("list_empty_text")),
        button(t("add_dives"), () => go("/import"), { kind: "primary", symbol: "add" }),
        sync.status === "off" && button(t("sync_setup"), () => go("/sync"), { symbol: "sync" })));
      return;
    }
    const words = plain(search.value).split(/\s+/).filter(Boolean);
    const found = words.length ? state.dives.filter((dive) => matches(dive, words)) : state.dives;
    if (!found.length) return body.replaceChildren(el("p", { class: "empty" }, t("search_none")));
    const years = new Map();
    for (const dive of found) {
      const year = dive.started_at.slice(0, 4);
      if (!years.has(year)) years.set(year, []);
      years.get(year).push(dive);
    }
    body.replaceChildren(...[...years].flatMap(([year, dives]) => [
      el("h2", { class: "year" }, year),
      el("ul", { class: "dives" }, dives.map((dive) => row(dive, selected))),
    ]));
  }

  const node = el("section", { class: "pane list-pane" },
    el("header", { class: "bar" },
      el("div", { class: "titles" }, el("h1", {}, t("nav_dives")), count),
      syncButton(),
      iconButton("add", t("add_dives"), () => go("/import"))),
    el("div", { class: "search" }, icon("search"), search),
    body);
  return {
    node,
    draw,
    select(uid) {
      if (uid === selected) return;
      selected = uid;
      for (const link of body.querySelectorAll(".dive")) {
        const current = uid !== null && link.hash === `#/dive/${encodeURIComponent(uid)}`;
        if (current) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      }
    },
  };
}
