// Petites briques de l'interface. Tout texte passe par des noeuds texte:
// jamais de HTML fabrique avec des donnees.

import { t } from "./i18n.js";

/** `el("p", {class: "note", onclick}, "texte", autre)`; les valeurs vides sont ignorees. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "value") node.value = value;
    else if (name === "style") {
      for (const [key, item] of Object.entries(value)) node.style.setProperty(key, item);
    } else node.setAttribute(name, value === true ? "" : value);
  }
  add(node, children);
  return node;
}

export function add(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child !== undefined && child !== null && child !== false && child !== "") node.append(child);
  }
  return node;
}

const ICONS = {
  dives: "M3 5h18M5 5l3 11c.5 2 2.5 2 4 1s2.5-3 4-4l3-8",
  stats: "M4 20h16M7 16v-5M12 16V5M17 16v-8",
  map: "M9 4 3 6.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5L9 4zM9 4v13.5M15 6.5V20",
  settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 9.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM8 19.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  add: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  back: "M15 5l-7 7 7 7",
  next: "M9 5l7 7-7 7",
  close: "M6 6l12 12M18 6L6 18",
  edit: "M4 20l1-4L16 5l3 3L8 19l-4 1zM14 7l3 3",
  more: "M12 6h.01M12 12h.01M12 18h.01",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.5 4.5",
  pin: "M12 21c4-5 6.5-8 6.5-11a6.5 6.5 0 0 0-13 0c0 3 2.5 6 6.5 11zM12 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  locate: "M12 2v4M12 18v4M2 12h4M18 12h4M12 18a6 6 0 1 0 0-12 6 6 0 0 0 0 12z",
  sync: "M20 11a8 8 0 0 0-14.5-4L3 9.5M3 4v5.5h5.5M4 13a8 8 0 0 0 14.5 4l2.5-2.5M21 20v-5.5h-5.5",
  sync_off: "M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9.5a4.2 4.2 0 0 1 0 8.5H7M4 4l16 17",
  sync_ok: "M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9.5a4.2 4.2 0 0 1 0 8.5H7zM9.5 13.5l2 2 3.5-4",
  sync_error: "M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9.5a4.2 4.2 0 0 1 0 8.5H7zM12 9.5v3.5M12 15.5h.01",
  join: "M4 5c6 0 4 7 9 7h7M4 19c6 0 4-7 9-7M17 9l3 3-3 3",
  split: "M4 12h5c5 0 3-7 9-7h2M9 12c5 0 3 7 9 7h2M17 2l3 3-3 3M17 16l3 3-3 3",
  hide: "M4 4l16 16M9.5 5.5A10 10 0 0 1 12 5c5 0 8.5 4 9.5 7-.4 1.2-1.2 2.5-2.4 3.7M6 7.5C4 9 3 10.7 2.5 12c1 3 4.5 7 9.5 7 1.5 0 2.9-.4 4-.9",
  computer: "M8 3h8l.5 4h-9L8 3zM8 21h8l.5-4h-9L8 21zM7 7h10v10H7zM10 13l2-2 2 1",
  file: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  share: "M12 15V4M8 7.5 12 3.5l4 4M6 11H5v9.5h14V11h-1",
  expand: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  flask: "M10 3h4M11 3v6l-5 9c-.8 1.5 0 3 1.5 3h9c1.5 0 2.3-1.5 1.5-3l-5-9V3M8.5 15h7",
  history: "M12 21a9 9 0 1 0-8.5-6M3 9.5 3.5 15 9 14M12 7.5V12l3 2",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-4 2.5-6 6.5-6s6.5 2 6.5 6M15.5 4.3a3.5 3.5 0 0 1 0 6.4M17.5 14.3c2.5.7 4 2.5 4 5.7",
  medal: "M12 21a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11zM9 10.5 5.5 3h4L12 8l2.5-5h4L15 10.5M12 13.5v4",
  bell: "M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4",
  calendar: "M4 6h16v14H4zM4 10.5h16M8.5 3.5V7M15.5 3.5V7",
  download: "M12 4v11M8 11.5l4 4 4-4M5 20h14",
  select: "M4 6.5 5.5 8 8.5 5M4 16.5 5.5 18l3-3M12 6.5h8M12 16.5h8",
  star: "M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9L3.5 9.7l5.9-.8z",
};

export function icon(name) {
  const space = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(space, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", `icon icon-${name}`);
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(space, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

export const button = (label, onclick, { kind = "", symbol, ...props } = {}) =>
  el("button", { type: "button", class: `button ${kind}`, onclick, ...props },
    symbol && icon(symbol), el("span", {}, label));

export const iconButton = (symbol, label, onclick, props = {}) =>
  el("button", { type: "button", class: "icon-button", title: label, "aria-label": label, onclick, ...props },
    icon(symbol));

export const link = (label, href, kind = "") =>
  el("a", { class: `button ${kind}`, href, target: "_blank", rel: "noopener noreferrer" }, label);

/** Une carte avec un titre et, a cote, une precision facultative. */
export const card = (title, ...children) =>
  el("section", { class: "card" }, title && el("h2", {}, title), children);

// -- messages -------------------------------------------------------------------

const toasts = el("div", { class: "toasts", role: "status", "aria-live": "polite" });

export function toast(text, { tone = "", action, onaction, delay = 4500 } = {}) {
  if (!toasts.isConnected) document.body.append(toasts);
  // Le meme message remplace le precedent au lieu de s'empiler.
  for (const old of [...toasts.children]) if (old.firstChild.textContent === text) old.remove();
  const node = el("div", { class: `toast ${tone}` }, el("span", {}, text));
  const close = () => node.remove();
  if (action) {
    node.append(el("button", { type: "button", onclick: () => { close(); onaction(); } }, action));
  }
  node.append(iconButton("close", t("close"), close));
  while (toasts.children.length > 2) toasts.firstChild.remove();
  // Une boite de dialogue passe devant tout: le message doit y entrer.
  (document.querySelector("dialog[open]:last-of-type") ?? document.body).append(toasts);
  toasts.append(node);
  if (delay) setTimeout(close, tone === "warn" ? delay * 2 : delay);
  return close;
}

export const fail = (error) => {
  console.warn(error);
  toast(error.message || String(error), { tone: "warn" });
};

/** Lance une action depuis un bouton, desactive tant qu'elle dure. */
export const busy = (action) => async (event) => {
  const target = event.currentTarget;
  target.disabled = true;
  try {
    await action(event);
  } catch (error) {
    fail(error);
  } finally {
    target.disabled = false;
  }
};

// -- boites de dialogue -------------------------------------------------------------
// Chaque boite ajoute une etape a l'historique: le bouton retour la referme.

const open = [];

/**
 * Ouvre une boite; `build(close)` rend son contenu. La promesse donne la valeur
 * passee a `close`, ou rien si on l'a refermee. Avec `onback`, le retour ne
 * referme pas la boite, il appelle cette fonction.
 */
export function dialog(build, { label, full = false, onback } = {}) {
  return new Promise((resolve) => {
    const box = el("dialog", { class: full ? "full" : "", "aria-label": label });
    let result;
    let closing = false;
    const entry = {
      onback: () => (closing || !onback ? false : (onback(), true)),
      finish: () => {
        closing = true;
        if (box.contains(toasts)) document.body.append(toasts);
        if (box.open) box.close();
        box.remove();
        resolve(result);
      },
    };
    const close = (value) => {
      if (closing) return;
      closing = true;
      result = value;
      history.back();
    };
    const dismiss = () => (onback ? onback() : close());
    box.addEventListener("cancel", (event) => {
      event.preventDefault();
      dismiss();
    });
    box.addEventListener("close", () => {
      // Certains navigateurs referment quand meme au deuxieme appui.
      if (!closing && onback) box.showModal();
      else close();
    });
    box.addEventListener("click", (event) => {
      if (event.target === box && !full) dismiss();
    });
    open.push(entry);
    history.pushState({ ...history.state, dialog: open.length }, "");
    document.body.append(box);
    add(box, [build(close)]);
    box.showModal();
  });
}

/** A appeler a chaque retour; vrai si une boite l'a pris pour elle. */
export function closeDialogs(state) {
  const wanted = state?.dialog ?? 0;
  if (open.length <= wanted) return false;
  if (open.at(-1).onback()) {
    history.pushState({ ...history.state, dialog: open.length }, "");
    return true;
  }
  while (open.length > wanted) open.pop().finish();
  return true;
}

export const confirm = (title, text, yes, { no = t("cancel"), kind = "danger" } = {}) =>
  dialog((close) => [
    el("h2", {}, title),
    el("p", {}, text),
    el("div", { class: "actions" },
      button(no, () => close(false)),
      button(yes, () => close(true), { kind })),
  ], { label: title });

// -- formulaires ------------------------------------------------------------------------

let serial = 0;

/** Etiquette, champ et precision, relies pour les lecteurs d'ecran. */
export function field(label, input, hint) {
  input.id ||= `champ-${++serial}`;
  const note = hint && el("small", { id: `${input.id}-aide` }, hint);
  if (note) input.setAttribute("aria-describedby", note.id);
  return el("div", { class: "field" }, el("label", { for: input.id }, label), input, note);
}

/** Choix entre quelques valeurs, affichees cote a cote. */
export function segmented(label, options, value, onchange) {
  const name = `choix-${++serial}`;
  return el("fieldset", { class: "segmented" }, el("legend", {}, label),
    el("div", {}, options.map(([key, text]) => el("label", {},
      el("input", {
        type: "radio", name, value: key, checked: key === value,
        onchange: () => onchange(key),
      }),
      el("span", {}, text)))));
}

/** Nombre saisi au clavier, virgule ou point; NaN si ce n'en est pas un. */
export const readNumber = (text) =>
  (/^-?\d+([.,]\d+)?$/.test(text.trim()) ? Number(text.trim().replace(",", ".")) : NaN);

export const minutes = (seconds) => {
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};

/** Duree longue, a la minute: `1 h 05` ou `12 min`. */
export const hours = (seconds) => {
  const whole = Math.round(seconds / 60);
  return whole < 60 ? `${whole} min` : `${Math.floor(whole / 60)} h ${String(whole % 60).padStart(2, "0")}`;
};
