// Liste des plongees, toujours presente a gauche sur un grand ecran.

import { countDives, t } from "../i18n.js";
import { go } from "../router.js";
import { on, state } from "../store.js";
import { describe, sync, synchronize } from "../sync.js";
import { button, el, icon, iconButton, toast } from "../ui.js";
import { DOWNLOAD } from "../updates.js";
import { news } from "./history.js";
import { openMany } from "./many.js";

const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

function matches(dive, words) {
  const text = plain([
    dive.title, dive.buddy, dive.notes, dive.date, dive.short_date, dive.started_at,
    `#${dive.number}`, dive.gas,
  ].join(" "));
  return words.every((word) => text.includes(word));
}

/** Une plongee, avec le lien vers sa page. */
export const row = (dive, selected) => el("li", {},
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
      el("strong", {}, dive.depth_text),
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
  const select = iconButton("select", t("many_select"), () => openMany(shown));
  let selected = null;
  /** Plongees affichees, apres la recherche. */
  let shown = [];
  // Un appui long choisit la plongee, comme dans les listes du telephone.
  body.addEventListener("contextmenu", (event) => {
    const link = event.target.closest(".dive");
    if (!link || event.pointerType === "mouse") return;
    event.preventDefault();
    openMany(shown, decodeURIComponent(link.hash.slice("#/dive/".length)));
  });

  function draw() {
    count.textContent = countDives(state.dives.filter((dive) => !dive.training).length);
    select.hidden = !state.dives.length;
    if (!state.dives.length) {
      body.replaceChildren(el("div", { class: "empty" }, icon("dives"),
        el("h2", {}, t("list_empty")), el("p", {}, t("list_empty_text")),
        button(t("add_dives"), () => go("/import"), { kind: "primary", symbol: "add" }),
        sync.status === "off" && button(t("sync_setup"), () => go("/sync"), { symbol: "sync" })));
      return;
    }
    const words = plain(search.value).split(/\s+/).filter(Boolean);
    const found = words.length ? state.dives.filter((dive) => matches(dive, words)) : state.dives;
    shown = found;
    select.disabled = !found.length;
    if (!found.length) return body.replaceChildren(el("p", { class: "empty" }, t("search_none")));
    const years = new Map();
    for (const dive of found) {
      const year = dive.started_at.slice(0, 4);
      if (!years.has(year)) years.set(year, []);
      years.get(year).push(dive);
    }
    const update = state.update && el("a", {
      class: "news", href: DOWNLOAD, target: "_blank", rel: "noopener noreferrer",
    }, icon("download"), el("span", {}, t("new_version", { version: state.update })));
    const top = words.length ? [] : [update, ...news()].filter(Boolean);
    const parts = [...years].flatMap(([year, dives]) => [
      el("h2", { class: "year" }, year),
      el("ul", { class: "dives" }, dives.map((dive) => row(dive, selected))),
    ]);
    if (top.length) parts.unshift(el("div", { class: "news-list" }, top));
    body.replaceChildren(...parts);
  }

  const node = el("section", { class: "pane list-pane" },
    el("header", { class: "bar" },
      el("div", { class: "titles" }, el("h1", {}, t("nav_dives")), count),
      select,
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
