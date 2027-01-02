// Ajout d'une plongee faite sans ordinateur. Le reste se remplit dans sa fiche.

import { POOL, momentFields, numberInput, readAmount, suggestField, textInput } from "../fields.js";
import { t } from "../i18n.js";
import { back, go, guard } from "../router.js";
import { call, refresh } from "../store.js";
import { button, busy, card, el, field, iconButton, segmented } from "../ui.js";

/** L'heure locale, sous la forme `2026-07-14T10:30`. */
function now() {
  const moment = new Date();
  moment.setMinutes(moment.getMinutes() - moment.getTimezoneOffset());
  return moment.toISOString().slice(0, 16);
}

export async function addView() {
  const names = await call("suggestions");
  const moment = momentFields(now());
  const depth = numberInput();
  const duration = numberInput();
  const cold = numberInput();
  const site = textInput("", { maxlength: "120" });
  const buddy = textInput("", { maxlength: "200" });
  const training = el("input", { type: "checkbox" });
  let salinity = "salt";
  site.addEventListener("input", () => { if (POOL.test(site.value)) training.checked = true; });

  const isDirty = () => [depth, duration, cold, site, buddy].some((input) => input.value.trim());
  const submit = busy(async () => {
    const uid = await call("add_dive", {
      started_at: moment.value,
      max_depth: readAmount(depth, t("max_depth"), { empty: 0 }),
      duration: Math.round(readAmount(duration, t("duration"), { empty: 0 }) * 60),
      temp_min: readAmount(cold, t("water_temperature"), { empty: null, low: -4 }),
      salinity, site: site.value.trim(), buddy: buddy.value.trim(), training: training.checked,
    });
    guard(null);
    await refresh();
    guard(null);
    // La fiche s'ouvre par-dessus la plongee: la refermer y ramene.
    const address = encodeURIComponent(uid);
    await go(`/dive/${address}`, { replace: true });
    await go(`/edit/${address}`);
  });

  return {
    isDirty,
    node: el("div", { class: "page" },
      el("header", { class: "bar" },
        iconButton("close", t("close"), () => back("/import")),
        el("div", { class: "titles" }, el("h1", {}, t("add_title"))),
        button(t("add"), submit, { kind: "primary" })),
      el("div", { class: "content form" },
        card("",
          moment.node,
          el("div", { class: "trio" },
            field(t("max_depth"), depth), field(t("duration"), duration),
            field(t("water_temperature"), cold)),
          el("p", { class: "note" }, t("add_hint"))),
        card("",
          suggestField(t("site"), site, names.site),
          suggestField(t("buddy"), buddy, names.buddy),
          segmented(t("water"), [["salt", t("water_salt")], ["fresh", t("water_fresh")]],
            salinity, (value) => { salinity = value; }),
          el("label", { class: "check" }, training,
            el("span", {}, t("training"), el("small", {}, t("training_hint"))))))),
    refresh: () => false,
  };
}
