// La fiche d'une plongee en image: choix du design, puis partage ou enregistrement.

import { t } from "../i18n.js";
import { platform } from "../platform/index.js";
import { paint, widths } from "../sheet.js";
import { call } from "../store.js";
import { button, busy, dialog, el, fail, field, iconButton, toast } from "../ui.js";

const OVERPASS = "https://overpass-api.de/api/interpreter";

/** Alentours du site chez OpenStreetMap; une seule fois, le carnet les garde. */
async function download({ lat, lon, query }) {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(OVERPASS, {
        method: "POST", body: new URLSearchParams({ data: query }), signal: AbortSignal.timeout(90_000),
      });
      if (!response.ok) throw new Error(String(response.status));
      await call("save_zone", { lat, lon, content: await response.text() });
      return;
    } catch (error) {
      console.warn("Carte", error);
      // Le serveur est partage et souvent occupe: on insiste un peu.
      if (attempt === 3) throw new Error(t("sheet_map_failed"));
      await new Promise((resolve) => setTimeout(resolve, 4000));
    }
  }
}

/** Boutons qui enregistrent ou partagent l'image rendue par `picture`. */
function delivery(name, picture) {
  const deliver = (action) => busy(async () => {
    if (!picture()) return;
    const done = await platform[action](name, picture());
    if (done) toast(done);
  });
  const buttons = [
    button(t("save_image"), deliver("saveImage"), { symbol: "file" }),
    button(t("share"), deliver("shareImage"), { symbol: "share", kind: "primary" }),
  ];
  return {
    node: el("div", { class: "actions" }, buttons),
    set ready(value) { for (const item of buttons) item.disabled = !value; },
  };
}

/** Le bilan d'une annee, en image. */
export async function openYear(year) {
  const title = t("year_title", { year });
  let image = null;
  const stage = el("div", { class: "sheet-stage" }, el("div", { class: "spinner" }));
  const tools = delivery(`bilan-${year}.png`, () => image);
  tools.ready = false;
  const closed = dialog((close) => el("div", { class: "picker" },
    el("header", { class: "bar" }, iconButton("close", t("close"), () => close()),
      el("div", { class: "titles" }, el("h1", {}, title))),
    stage,
    el("div", { class: "picker-tools" }, tools.node)), { label: title, full: true });
  try {
    image = paint(await call("draw_year", { year, widths: await widths() }));
    image.setAttribute("role", "img");
    image.setAttribute("aria-label", title);
    stage.replaceChildren(image);
    tools.ready = true;
  } catch (error) {
    stage.replaceChildren();
    fail(error);
  }
  await closed;
}

export async function openSheet(dive) {
  const [designs, settings] = await Promise.all([call("designs"), call("settings")]);
  const look = {
    design: designs.some(([name]) => name === settings.print_design) ? settings.print_design : designs[0][0],
    speed: settings.print_speed,
    map: settings.print_map,
  };
  const name = `plongee-${dive.number}-${dive.started_at.slice(0, 10)}.png`.replace(/[^\w.-]/g, "_");
  let image = null;
  let turn = 0;
  let refused = false;

  const stage = el("div", { class: "sheet-stage", "aria-busy": "true" });
  const note = el("p", { class: "note", role: "status" });
  const spinner = el("div", { class: "spinner" });
  const tools = delivery(name, () => image);

  async function draw() {
    const mine = ++turn;
    tools.ready = false;
    note.textContent = "";
    stage.append(spinner);
    try {
      if (look.map) await platform.prepareMaps?.();
      const ask = async () => call("draw_sheet", { uid: dive.uid, ...look, widths: await widths() });
      const show = (sheet) => {
        image = paint(sheet);
        image.setAttribute("role", "img");
        image.setAttribute("aria-label", t("sheet"));
        stage.replaceChildren(image);
      };
      let sheet = await ask();
      if (mine !== turn) return;
      show(sheet);
      if (sheet.zone && !refused) {
        stage.append(spinner);
        note.textContent = t("sheet_map_loading");
        try {
          await download(sheet.zone);
          sheet = await ask();
        } catch (error) {
          refused = true;
          fail(error);
        }
        if (mine !== turn) return;
        show(sheet);
      }
      note.textContent = look.map && !sheet.placed ? t("sheet_unplaced") : "";
      tools.ready = true;
    } catch (error) {
      if (mine === turn) fail(error);
    } finally {
      if (mine === turn) spinner.remove();
    }
  }

  function change(key, value) {
    look[key] = value;
    refused = false;
    call("set_settings", { values: { [`print_${key}`]: value } }).catch(fail);
    draw();
  }
  const check = (key, label) => el("label", { class: "check" },
    el("input", { type: "checkbox", checked: look[key], onchange: (event) => change(key, event.target.checked) }),
    el("span", {}, label));
  const style = el("select", { onchange: (event) => change("design", event.target.value) },
    designs.map(([key, title]) => el("option", { value: key, selected: key === look.design }, title)));

  const closed = dialog((close) => el("div", { class: "picker" },
    el("header", { class: "bar" },
      iconButton("close", t("close"), () => close()),
      el("div", { class: "titles" }, el("h1", {}, t("sheet")), el("small", {}, dive.title))),
    stage,
    el("div", { class: "picker-tools" },
      note,
      field(t("sheet_design"), style),
      el("div", { class: "sheet-checks" }, check("speed", t("ascent_speed")), check("map", t("sheet_map"))),
      tools.node)), { label: t("sheet"), full: true });
  draw();
  await closed;
  turn++;
}
