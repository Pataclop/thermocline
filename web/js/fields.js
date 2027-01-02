// Champs communs a la fiche, a l'ajout d'une plongee et a la modification groupee.

import { t } from "./i18n.js";
import { el, field, readNumber } from "./ui.js";

/** Noms de sites qui annoncent un entrainement. */
export const POOL = /\b(fosse|piscine|pool)\b/i;

export const textInput = (value = "", props = {}) =>
  el("input", { type: "text", value, autocomplete: "off", ...props });

/** Nombre a saisir; rien si la valeur n'est pas connue. */
export const numberInput = (value, props = {}) =>
  textInput(value === null || value === undefined ? "" : String(value), { inputmode: "decimal", ...props });

/**
 * Nombre ecrit dans `input`, au moins `low`. Un champ vide vaut `empty`, ou
 * est une erreur si rien n'est prevu.
 */
export function readAmount(input, label, { whole = false, low = 0, empty } = {}) {
  if (!input.value.trim() && empty !== undefined) return empty;
  const value = readNumber(input.value);
  if (Number.isNaN(value) || value < low || (whole && !Number.isInteger(value))) {
    input.focus();
    throw new Error(t("invalid_number", { label }));
  }
  return value;
}

/** Ajoute sous un champ la liste des noms deja saisis. */
function completed(input, names) {
  const list = el("ul", { class: "suggestions", hidden: true });
  const hide = () => { list.hidden = true; };
  const show = () => {
    const typed = input.value.trim().toLocaleLowerCase();
    const found = names.filter((name) => {
      const text = name.toLocaleLowerCase();
      return text.includes(typed) && text !== typed;
    }).slice(0, 6);
    list.replaceChildren(...found.map((name) => el("li", {}, el("button", {
      type: "button", tabindex: "-1",
      // Avant la perte du focus, qui refermerait la liste.
      onpointerdown: (event) => event.preventDefault(),
      onclick: () => {
        input.value = name;
        hide();
        input.dispatchEvent(new Event("input", { bubbles: true }));
        hide();
      },
    }, name))));
    list.hidden = !found.length;
  };
  input.addEventListener("focus", show);
  input.addEventListener("input", show);
  input.addEventListener("blur", hide);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hide();
  });
  const spot = el("span");
  input.replaceWith(spot);
  spot.replaceWith(el("div", { class: "completed" }, input, list));
}

/** Comme `field`, avec des noms proposes pendant la frappe. */
export function suggestField(label, input, names, hint) {
  const node = field(label, input, hint);
  completed(input, names);
  return node;
}

/** Combinaisons deja saisies, puis les plus courantes. */
export function suits(known) {
  const usual = [
    "Shorty", t("suit_3"), t("suit_5"), t("suit_7"), t("suit_semidry"), t("suit_dry"),
  ];
  const seen = new Set(known.map((name) => name.toLocaleLowerCase()));
  return [...known, ...usual.filter((name) => !seen.has(name.toLocaleLowerCase()))];
}

/** Date et heure d'une plongee, en deux champs. */
export function momentFields(iso) {
  const [date, time] = iso.split("T");
  const day = el("input", { type: "date", value: date, required: true });
  const hour = el("input", { type: "time", value: time.slice(0, 5), required: true });
  return {
    node: el("div", { class: "duo" }, field(t("date"), day), field(t("time"), hour)),
    get value() {
      if (!day.value || !hour.value) {
        (day.value ? hour : day).focus();
        throw new Error(t("date_missing"));
      }
      return `${day.value}T${hour.value}`;
    },
  };
}
