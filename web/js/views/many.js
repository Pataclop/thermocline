// Choix de plusieurs plongees, puis les memes valeurs pour toutes.

import { numberInput, readAmount, suggestField, suits, textInput } from "../fields.js";
import { countDives, t } from "../i18n.js";
import { call, refresh } from "../store.js";
import { button, busy, dialog, el, field, iconButton, segmented, toast } from "../ui.js";

/** Un champ et la case qui demande de l'appliquer. `read` rend les valeurs a enregistrer. */
function option(label, body, read, onchange) {
  const box = el("input", { type: "checkbox", onchange: () => {
    if (body) body.hidden = !box.checked;
    if (box.checked) body?.querySelector('input[type="text"]')?.focus();
    onchange();
  } });
  if (body) body.hidden = true;
  return {
    node: el("div", { class: "option" }, el("label", { class: "check" }, box, el("span", {}, label)), body),
    get wanted() { return box.checked; },
    read,
  };
}

/** Demande les valeurs; vrai si elles ont ete enregistrees. */
async function editMany(uids) {
  const names = await call("suggestions");
  const count = countDives(uids.length);
  return dialog((close) => {
    const apply = button(t("many_apply"), busy(async () => {
      const fields = Object.assign({}, ...options.filter((item) => item.wanted).map((item) => item.read()));
      const { message } = await call("save_many", { uids, fields });
      await refresh();
      toast(message);
      close(true);
    }), { kind: "primary", disabled: true });
    const check = () => { apply.disabled = !options.some((item) => item.wanted); };

    const words = (name, label, known) => {
      const input = textInput("", { maxlength: "200" });
      const body = suggestField(label, input, known, t("many_empty"));
      return option(label, body, () => ({ [name]: input.value.trim() }), check);
    };
    const number = (name, label, rule, hint) => {
      const input = numberInput();
      return option(label, field(label, input, hint), () => ({ [name]: readAmount(input, label, rule) }), check);
    };
    let training = true;
    const kind = segmented(t("many_kind"), [["yes", t("training")], ["no", t("many_dive")]], "yes",
      (value) => { training = value === "yes"; });
    const options = [
      words("buddy", t("buddy"), names.buddy),
      words("site", t("site"), names.site),
      words("suit", t("suit"), suits(names.suit)),
      number("weight", t("weight"), { empty: -1 }, t("many_empty")),
      number("visibility", t("visibility"), { empty: -1 }, t("many_empty")),
      number("tank_volume", t("tank_volume"), { low: 1 }),
      option(t("many_unknown"), null, () => ({ pressure_start: 0, pressure_end: 0 }), check),
      option(t("many_kind"), kind, () => ({ training }), check),
    ];
    return [
      el("h2", {}, t("many_title", { count })),
      el("p", { class: "note" }, t("many_text")),
      el("div", { class: "options" }, options.map((item) => item.node)),
      el("div", { class: "actions" }, button(t("cancel"), () => close(false)), apply),
    ];
  }, { label: t("many_title", { count }) });
}

/** Ouvre la liste a cocher; `first` est deja choisie. */
export async function openMany(dives, first) {
  const chosen = new Set(first ? [first] : []);
  await dialog((close) => {
    const count = el("small", { role: "status" });
    const edit = button(t("many_edit"), busy(async () => {
      if (await editMany([...chosen])) close();
    }), { kind: "primary" });
    const all = button("", () => {
      const full = chosen.size === dives.length;
      for (const box of boxes) {
        box.checked = !full;
        mark(box);
      }
      draw();
    });
    function mark(box) {
      if (box.checked) chosen.add(box.value);
      else chosen.delete(box.value);
    }
    function draw() {
      count.textContent = chosen.size ? countDives(chosen.size) : t("many_none");
      edit.disabled = !chosen.size;
      all.lastChild.textContent = t(chosen.size === dives.length ? "many_clear" : "many_all");
    }
    const boxes = dives.map((dive) => el("input", {
      type: "checkbox", value: dive.uid, checked: chosen.has(dive.uid),
      onchange: (event) => { mark(event.target); draw(); },
    }));
    draw();
    return el("div", { class: "picker" },
      el("header", { class: "bar" },
        iconButton("close", t("close"), () => close()),
        el("div", { class: "titles" }, el("h1", {}, t("many_select")), count),
        edit),
      el("div", { class: "picker-list" },
        el("div", { class: "picker-all" }, all),
        el("ul", { class: "dives" }, dives.map((dive, index) => el("li", {},
          el("label", { class: "dive" }, boxes[index],
            el("span", { class: "what" },
              el("strong", {}, dive.title),
              el("small", {}, `${dive.short_date} · ${dive.time}`,
                dive.training && el("em", {}, t("training_tag")))),
            el("span", { class: "figures" },
              el("strong", {}, dive.depth_text), el("small", {}, dive.duration_text))))))));
  }, { label: t("many_select"), full: true });
}
