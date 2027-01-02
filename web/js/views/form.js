// Fiche du carnet. Seuls les champs touches sont envoyes: ce qu'un autre
// appareil a change entre-temps n'est pas ecrase.

import {
  POOL, momentFields, numberInput, readAmount, suggestField, suits, textInput,
} from "../fields.js";
import { t } from "../i18n.js";
import { back, guard } from "../router.js";
import { call, loadDive, refresh } from "../store.js";
import { button, busy, card, el, fail, field, icon, iconButton, toast } from "../ui.js";
import { pickPlace } from "./place.js";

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

/**
 * Pression du bloc, avec la case qui la declare inconnue: 0 dans le carnet.
 * `usual` est proposee a celui qui la connait finalement.
 */
function pressureField(start, usual, label, unknownLabel, onchange) {
  let known = start > 0 ? String(start) : String(usual || "");
  const input = el("input", { type: "text", inputmode: "decimal", autocomplete: "off" });
  const box = el("input", { type: "checkbox", checked: !(start > 0), onchange: () => {
    if (box.checked) known = input.value;
    draw();
    if (!box.checked) input.select();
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

/** Mesures d'une plongee faite sans ordinateur: les seules qu'on puisse corriger. */
function measures(start) {
  const moment = momentFields(start.started_at);
  const shown = {
    max_depth: start.max_depth ? String(Number(start.max_depth.toFixed(1))) : "",
    duration: start.duration ? String(Number((start.duration / 60).toFixed(1))) : "",
    temp_min: start.temp_min === null ? "" : String(Number(start.temp_min.toFixed(1))),
  };
  const depth = numberInput(shown.max_depth);
  const duration = numberInput(shown.duration);
  const cold = numberInput(shown.temp_min);
  // Une valeur arrondie a l'affichage, mais pas touchee, n'est pas un changement.
  const read = (name, input, action) => (input.value.trim() === shown[name] ? start[name] : action());
  return {
    node: card(t("measures"), moment.node, el("div", { class: "trio" },
      field(t("max_depth"), depth), field(t("duration"), duration), field(t("water_temperature"), cold))),
    collect: () => ({
      started_at: moment.value,
      max_depth: read("max_depth", depth, () => readAmount(depth, t("max_depth"), { empty: 0 })),
      duration: read("duration", duration, () =>
        Math.round(readAmount(duration, t("duration"), { empty: 0 }) * 60)),
      temp_min: read("temp_min", cold, () =>
        readAmount(cold, t("water_temperature"), { empty: -10, low: -4 })) ?? -10,
    }),
  };
}

export async function formView(uid) {
  const dive = await loadDive(uid);
  const names = await call("suggestions");
  // Un nombre negatif dit au carnet qu'une valeur n'est pas connue.
  const start = {
    ...dive.form, visibility: dive.form.visibility ?? -1, weight: dive.form.weight ?? -1,
    temp_min: dive.form.temp_min ?? -10,
  };
  const measured = dive.manual ? measures(dive.form) : null;

  const site = textInput(start.site, { maxlength: "120" });
  const buddy = textInput(start.buddy, { maxlength: "200" });
  const order = textInput(start.dive_number || "", { inputmode: "numeric", placeholder: t("automatic") });
  const training = el("input", { type: "checkbox", checked: start.training });
  const volume = numberInput(start.tank_volume);
  const visibility = numberInput(dive.form.visibility);
  const weight = numberInput(dive.form.weight);
  const suit = textInput(start.suit, { maxlength: "80" });
  const drift = el("select", {}, [
    ["", t("drift_unset")], ["none", t("drift_none")], ["light", t("drift_light")],
    ["medium", t("drift_medium")], ["strong", t("drift_strong")],
  ].map(([value, label]) => el("option", { value, selected: value === start.drift }, label)));
  const species = el("textarea", { rows: "2", value: start.species, placeholder: t("species_example") });
  const exercises = el("textarea", { rows: "2", value: start.exercises, placeholder: t("exercises_example") });
  const unknownNote = el("p", { class: "note" },
    t(start.tank_source === "default" ? "tank_default" : "unknown_hint"));
  const showUnknown = () => { unknownNote.hidden = !first.unknown && !last.unknown; };
  const first = pressureField(
    start.pressure_start, dive.usual[0], t("pressure_start"), t("start_unknown"), showUnknown);
  const last = pressureField(
    start.pressure_end, dive.usual[1], t("pressure_end"), t("end_unknown"), showUnknown);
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
    if (POOL.test(site.value) && !training.checked) {
      training.checked = true;
      order.disabled = true;
    }
  });
  order.disabled = training.checked;
  training.addEventListener("change", () => { order.disabled = training.checked; });
  await showPosition();

  const pressure = (item) => (item.unknown ? 0 : readAmount(item.input, item.label, { empty: 0 }));

  /** Ce que la fiche contient, dans la forme attendue par `save`. */
  const collect = () => ({
    site: site.value.trim(),
    buddy: buddy.value.trim(),
    notes: notes.value.trim(),
    rating: rating.value,
    training: training.checked,
    dive_number: readAmount(order, t("dive_number"), { whole: true, empty: 0 }),
    tank_volume: readAmount(volume, t("tank_volume")),
    pressure_start: pressure(first),
    pressure_end: pressure(last),
    visibility: readAmount(visibility, t("visibility"), { empty: -1 }),
    weight: readAmount(weight, t("weight"), { empty: -1 }),
    suit: suit.value.trim(),
    drift: drift.value,
    species: species.value.trim(),
    exercises: exercises.value.trim(),
    ...measured?.collect(),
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
        measured?.node,
        card("",
          suggestField(t("site"), site, names.site),
          el("div", { class: "place" }, icon("pin"), where, placeButton),
          suggestField(t("buddy"), buddy, names.buddy),
          rating.node,
          field(t("notes"), notes)),
        card(t("conditions"),
          el("div", { class: "duo" }, field(t("visibility"), visibility), field(t("weight"), weight)),
          dive.weight_hint && el("p", { class: "note" }, dive.weight_hint),
          suggestField(t("suit"), suit, suits(names.suit)),
          field(t("drift"), drift),
          field(t("species"), species),
          field(t("exercises"), exercises)),
        card("",
          el("label", { class: "check" }, training,
            el("span", {}, t("training"), el("small", {}, t("training_hint")))),
          field(t("dive_number"), order, t("dive_number_hint"))),
        card(t("tank"),
          el("div", { class: "trio" },
            field(t("tank_volume"), volume),
            first.node, last.node),
          first.check, last.check, unknownNote))),
    refresh: () => !isDirty(),
  };
}
