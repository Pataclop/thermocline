// Arrivee des plongees: ordinateur, fichier CSV ou demonstration.

import { t } from "../i18n.js";
import { platform } from "../platform/index.js";
import { back, go } from "../router.js";
import { call, emit, refresh, state } from "../store.js";
import { button, busy, card, dialog, el, fail, iconButton, toast } from "../ui.js";

/** Le cable est-il branche? Seule l'application Android le sait. */
const cable = { present: false };
window.addEventListener("thermocline:cable", (event) => { cable.present = event.detail; });

/** Montre le bilan d'un import, avec les lignes refusees s'il y en a. */
async function report(result) {
  await refresh();
  if (!result.errors.length) return toast(result.message);
  await dialog((close) => [
    el("h2", {}, result.message),
    el("p", {}, t("import_errors")),
    el("ul", { class: "errors" }, result.errors.map((line) => el("li", {}, line))),
    el("div", { class: "actions" }, button(t("close"), () => close(), { kind: "primary" })),
  ], { label: t("import_errors") });
}

/** Lit l'ordinateur, derriere une boite qui montre l'avancement. */
export async function readComputer(full, method) {
  const step = el("p", { class: "step", role: "status" }, t("reading_wait"));
  let stopped = false;
  const stop = () => {
    if (!platform.cancelRead) return;
    stopped = true;
    platform.cancelRead();
  };
  // Le choix du cable doit partir de l'appui lui-meme: pas d'attente avant.
  const reading = platform.readComputer(full, (text) => { step.textContent = text; }, method);
  let finish;
  const closed = dialog((close) => {
    finish = close;
    return [
      el("h2", {}, t("reading")),
      el("div", { class: "spinner" }),
      step,
      el("p", { class: "note" }, t("reading_keep")),
      platform.cancelRead && el("div", { class: "actions" }, button(t("cancel"), stop)),
    ];
  }, { label: t("reading"), onback: stop });
  let result = null;
  let problem = null;
  try {
    result = await reading;
  } catch (error) {
    problem = error;
  }
  finish();
  await closed;
  if (stopped && problem) return toast(t("cancelled"));
  if (problem) return fail(problem);
  if (!result) return;
  await report(result);
  emit("written");
  await go("/", { replace: true });
}

/** Les tableurs francais enregistrent souvent en Windows-1252. */
async function readText(file) {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

function computerCard() {
  const problem = platform.cableProblem();
  if (problem) return card(t("computer"), el("p", {}, problem));
  const [first, second] = platform.cableMethods();
  return card(t("computer"),
    el("p", {}, cable.present ? `${t("cable_plugged")}. ` : "", t("computer_text")),
    el("div", { class: "actions start" },
      button(t("read_new"), busy(() => readComputer(false, first)), { kind: "primary", symbol: "computer" }),
      button(t("read_all"), busy(() => readComputer(true, first)))),
    second && button(t("read_other"), busy(() => readComputer(false, second)), { kind: "quiet" }));
}

export async function importView() {
  const file = el("input", {
    type: "file", accept: ".csv,text/csv,text/comma-separated-values,text/plain", hidden: true,
    onchange: async () => {
      const [chosen] = file.files;
      file.value = "";
      if (!chosen) return;
      try {
        await report(await call("import_csv", { text: await readText(chosen) }));
      } catch (error) {
        fail(error);
      }
    },
  });
  const demos = state.dives.some((dive) => dive.demo);
  return {
    node: el("div", { class: "page" },
      el("header", { class: "bar" }, iconButton("back", t("back"), () => back()),
        el("div", { class: "titles" }, el("h1", {}, t("add_dives")))),
      el("div", { class: "content form" },
        computerCard(),
        card(t("by_hand"), el("p", {}, t("by_hand_text")),
          button(t("by_hand_add"), () => go("/add"), { symbol: "edit" })),
        card(t("csv"), el("p", {}, t("csv_text")), file,
          button(t("csv_choose"), () => file.click(), { symbol: "file" })),
        card(t("demo"), el("p", {}, t("demo_text")), el("div", { class: "actions start" },
          button(t("demo_add"), busy(async () => report(await call("demo"))), { symbol: "flask" }),
          demos && button(t("demo_clear"), busy(async () => {
            const { message } = await call("clear_demo");
            await refresh();
            toast(message);
          })))))),
    refresh: () => true,
  };
}
