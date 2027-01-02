// Fiche du carnet. Seuls les champs touches sont envoyes: ce qu'un autre
// appareil a change entre-temps n'est pas ecrase.

import { t } from "../i18n.js";
import { back, guard } from "../router.js";
import { call, loadDive, refresh } from "../store.js";
import { button, busy, card, el, fail, field, icon, iconButton, readNumber, toast } from "../ui.js";
import { pickPlace } from "./place.js";

/** Champ qui propose les noms deja saisis. */
function completed(input, names) {
  const list = el("ul", { class: "suggestions", hidden: true });
  const hide = () => { list.hidden = true; };
  const show = () => {
    const typed = input.value.trim().toLocaleLowerCase();
    const found = names.filter((name) => {
      const text = name.toLocaleLowerCase();
      return text.includes(typed) && text !== typed;
    }).slice(0, 5);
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
  return el("div", { class: "completed" }, input, list);
}

function ratingField(start, onchange) {
  let rating = start;
  const text = el("span", { class: "note" });
  const buttons = [1, 2, 3, 4, 5].map((rank) => el("button", {
    type: "button", class: "star", "aria-label": t("rating_value", { n: rank }),
    // Un second appui sur la meme etoile efface la note.
    onclick: () => { rating = rank === rating ? 0 : rank; draw(); onchange(); },
  }, icon("star")));
  function draw() {
    buttons.forEach((node, index) => {
      node.classList.toggle("on", index < rating);
      node.setAttribute("aria-pressed", String(index + 1 === rating));
    });
    text.textContent = rating ? t("rating_value", { n: rating }) : t("rating_none");
  }
  draw();
  return {
    node: el("div", { class: "field", role: "group", "aria-label": t("rating") },
      el("span", { class: "label" }, t("rating")),
      el("div", { class: "rating" }, buttons, text)),
    get value() { return rating; },
  };
}

/** Pression du bloc, avec la case qui la declare inconnue: 0 dans le carnet. */
function pressureField(start, label, unknownLabel, onchange) {
  let known = start > 0 ? String(start) : "";
  const input = el("input", { type: "text", inputmode: "decimal", autocomplete: "off" });
  const box = el("input", { type: "checkbox", checked: !(start > 0), onchange: () => {
    if (box.checked) known = input.value;
    draw();
    if (!box.checked) input.focus();
    onchange();
  } });
  function draw() {
    input.disabled = box.checked;
    input.value = box.checked ? "" : known;
    input.placeholder = box.checked ? t("unknown") : "";
  }
  draw();
  return {
    input, label, node: field(label, input),
    check: el("label", { class: "check" }, box, el("span", {}, unknownLabel)),
    get unknown() { return box.checked; },
  };
}

export async function formView(uid) {
  const dive = await loadDive(uid);
  const names = await call("suggestions");
  const start = dive.form;
  const text = (value, props) => el("input", { type: "text", value, autocomplete: "off", ...props });
  const number = (value) => text(String(value), { inputmode: "decimal" });

  const site = text(start.site, { maxlength: "120" });
  const buddy = text(start.buddy, { maxlength: "200" });
  const order = text(start.dive_number || "", { inputmode: "numeric", placeholder: t("automatic") });
  const training = el("input", { type: "checkbox", checked: start.training });
  const volume = number(start.tank_volume);
  const unknownNote = el("p", { class: "note" }, t("unknown_hint"));
  const showUnknown = () => { unknownNote.hidden = !first.unknown && !last.unknown; };
  const first = pressureField(start.pressure_start, t("pressure_start"), t("start_unknown"), showUnknown);
  const last = pressureField(start.pressure_end, t("pressure_end"), t("end_unknown"), showUnknown);
  showUnknown();
  const notes = el("textarea", { rows: "6", value: start.notes });
  const rating = ratingField(start.rating, () => {});

  const where = el("span", {});
  const placeButton = button("", busy(async () => {
    const name = site.value.trim();
    if (!name) {
      toast(t("site_first"), { tone: "warn" });
      site.focus();
      return;
    }
    if (await pickPlace(name)) await showPosition();
  }));
  let asked = 0;
  async function showPosition() {
    const turn = ++asked;
    const found = site.value.trim() ? await call("position", { site: site.value }) : null;
    if (turn !== asked) return;
    where.textContent = found?.text ?? t("no_position");
    placeButton.lastChild.textContent = t(found ? "move_site" : "place_site");
  }
  let typing = 0;
  site.addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => showPosition().catch(fail), 250);
    if (/\b(fosse|piscine|pool)\b/i.test(site.value) && !training.checked) {
      training.checked = true;
      order.disabled = true;
    }
  });
  order.disabled = training.checked;
  training.addEventListener("change", () => { order.disabled = training.checked; });
  await showPosition();

  function amount(input, label, whole = false) {
    const value = readNumber(input.value);
    if (Number.isNaN(value) || value < 0 || (whole && !Number.isInteger(value))) {
      input.focus();
      throw new Error(t("invalid_number", { label }));
    }
    return value;
  }

  const pressure = (item) => (item.unknown || !item.input.value.trim() ? 0 : amount(item.input, item.label));

  /** Ce que la fiche contient, dans la forme attendue par `save`. */
  const collect = () => ({
    site: site.value.trim(),
    buddy: buddy.value.trim(),
    notes: notes.value.trim(),
    rating: rating.value,
    training: training.checked,
    dive_number: order.value.trim() ? amount(order, t("dive_number"), true) : 0,
    tank_volume: amount(volume, t("tank_volume")),
    pressure_start: pressure(first),
    pressure_end: pressure(last),
  });
  function changes() {
    return Object.fromEntries(
      Object.entries(collect()).filter(([name, value]) =>
        value !== (typeof value === "string" ? start[name].trim() : start[name])));
  }
  function isDirty() {
    try {
      return Object.keys(changes()).length > 0;
    } catch {
      return true; // un nombre mal ecrit est aussi une saisie a ne pas perdre
    }
  }

  const submit = busy(async () => {
    const fields = changes();
    if (Object.keys(fields).length) {
      await call("save", { uid, fields });
      guard(null);
      await refresh();
      toast(t("saved"));
    }
    guard(null);
    await back(`/dive/${encodeURIComponent(uid)}`);
  });

  return {
    isDirty,
    node: el("div", { class: "page" },
      el("header", { class: "bar" },
        iconButton("close", t("close"), () => back(`/dive/${encodeURIComponent(uid)}`)),
        el("div", { class: "titles" }, el("h1", {}, t("edit")),
          el("small", {}, `#${dive.number} · ${dive.date}`)),
        button(t("save"), submit, { kind: "primary" })),
      el("div", { class: "content form" },
        card("",
          field(t("site"), site),
          el("div", { class: "place" }, icon("pin"), where, placeButton),
          field(t("buddy"), buddy),
          rating.node,
          field(t("notes"), notes)),
        card("",
          el("label", { class: "check" }, training,
            el("span", {}, t("training"), el("small", {}, t("training_hint")))),
          field(t("dive_number"), order, t("dive_number_hint"))),
        card(t("tank"),
          el("div", { class: "trio" },
            field(t("tank_volume"), volume),
            first.node, last.node),
          first.check, last.check, unknownNote,
          start.tank_source === "default" && el("p", { class: "note" }, t("tank_default"))))),
    mounted() {
      // Apres la mise en place, pour que les etiquettes visent toujours le champ.
      for (const [input, known] of [[site, names.site], [buddy, names.buddy]]) {
        const spot = el("span");
        input.replaceWith(spot);
        spot.replaceWith(completed(input, known));
      }
    },
    refresh: () => !isDirty(),
  };
}
