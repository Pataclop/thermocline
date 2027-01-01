// Reglages, plongees masquees et mise en route de la synchronisation.

import { t } from "../i18n.js";
import { platform } from "../platform/index.js";
import { back, go, guard } from "../router.js";
import { call, emit, loadSettings, on, refresh, state } from "../store.js";
import { describe, findRepository, readAccess, saveAccess, sync, synchronize } from "../sync.js";
import {
  button, busy, card, confirm, el, fail, field, icon, iconButton, link, readNumber, segmented, toast,
} from "../ui.js";

const SOURCE = "https://github.com/Pataclop/thermocline";
const REPOSITORY = "thermocline-carnet";
const SIGN_UP = "https://github.com/signup";
const NEW_REPOSITORY = `https://github.com/new?name=${REPOSITORY}&visibility=private`;
const STEP = "thermocline:etape";

/** GitHub refuse deux cles du meme nom: l'heure les distingue. */
function newKey() {
  const device = navigator.userAgent.match(/iPhone|iPad|Android|Mac|Windows|Linux(?!.*Android)/)?.[0] ?? "";
  const now = new Date();
  const two = (value) => String(value).padStart(2, "0");
  const name = `Thermocline ${device} ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} `
    + `${two(now.getHours())}h${two(now.getMinutes())}`;
  return `https://github.com/settings/personal-access-tokens/new?${new URLSearchParams({
    name, expires_in: "none", contents: "write",
  })}`;
}

const header = (title, parent) => el("header", { class: "bar" },
  parent && iconButton("back", t("back"), () => back(parent)),
  el("div", { class: "titles" }, el("h1", {}, title)));

async function store(values) {
  await call("set_settings", { values });
  await loadSettings();
  // Langue, theme et seuils changent presque tous les textes: on redessine tout.
  emit("settings");
  await refresh();
}

function numberField(name, label, min, max) {
  const input = el("input", {
    type: "text", inputmode: "decimal", value: String(state.settings[name]), autocomplete: "off",
    onchange: async () => {
      const value = readNumber(input.value);
      if (Number.isNaN(value) || value < min || value > max) {
        input.value = String(state.settings[name]);
        return toast(t("out_of_range", { label, min, max }), { tone: "warn" });
      }
      try {
        state.settings = await call("set_settings", { values: { [name]: value } });
        input.value = String(state.settings[name]);
        await refresh();
        toast(t("saved"), { delay: 1500 });
      } catch (error) {
        fail(error);
      }
    },
  });
  return field(label, input);
}

function syncCard() {
  const line = el("p", { class: "sync-line" });
  const detail = el("p", { class: "note" });
  const actions = el("div", { class: "actions start" });
  const draw = () => {
    line.textContent = describe();
    line.dataset.status = sync.status;
    detail.textContent = sync.message;
    const off = sync.status === "off";
    actions.replaceChildren(...[
      !off && button(t("sync_now"), () => synchronize(), {
        symbol: "sync", kind: "primary", disabled: sync.status === "running",
      }),
      button(t("sync_setup"), () => go("/sync"), { kind: off ? "primary" : "", symbol: off && "sync" }),
    ].filter(Boolean));
  };
  draw();
  const node = card(t("sync"), line, detail, actions);
  on("sync", draw);
  return node;
}

/** Sur iPhone et iPad, la marche a suivre pour installer l'application. */
function installCard() {
  if (!platform.needsInstall()) return null;
  const node = card(t("install"), el("p", {}, t("install_text")),
    el("ol", {}, ["install_share", "install_add", "install_open"].map((key) => el("li", {}, t(key)))));
  node.classList.add("install");
  return node;
}

export async function settingsView() {
  const { settings } = state;
  return {
    node: el("div", { class: "page" }, header(t("nav_settings")),
      el("div", { class: "content form" },
        installCard(),
        syncCard(),
        card(t("appearance"),
          segmented(t("theme"), [["dark", t("theme_dark")], ["light", t("theme_light")]],
            settings.theme, (theme) => store({ theme }).catch(fail)),
          segmented(t("language"), [["auto", t("language_auto")], ["fr", "Français"], ["en", "English"]],
            settings.language, (language) => store({ language }).catch(fail))),
        card(t("data"), el("div", { class: "menu" },
          button(t("add_dives"), () => go("/import"), { symbol: "add" }),
          button(t("hidden"), () => go("/hidden"), { symbol: "hide" }))),
        card(t("tank_defaults"), el("p", { class: "note" }, t("tank_defaults_text")),
          el("div", { class: "trio" },
            numberField("tank_volume", t("tank_volume"), 1, 50),
            numberField("pressure_start", t("pressure_start"), 0, 350),
            numberField("pressure_end", t("pressure_end"), 0, 350))),
        card(t("limits"), el("p", { class: "note" }, t("limits_warning")),
          el("div", { class: "trio" },
            numberField("ascent_limit", t("ascent_limit"), 1, 30),
            numberField("ppo2_warn", t("ppo2_warn"), 1, 2),
            numberField("ppo2_max", t("ppo2_max"), 1, 2),
            numberField("gradient_factor", t("gradient_factor"), 10, 100),
            numberField("timeout", t("timeout"), 0.5, 30))),
        el("p", { class: "about" }, "Thermocline · ", t("about", { version: state.info.version }), " · ",
          el("a", { href: SOURCE, target: "_blank", rel: "noopener" }, t("source"))))),
    refresh: () => false,
  };
}

export async function hiddenView() {
  const dives = await call("hidden");
  return {
    node: el("div", { class: "page" }, header(t("hidden"), "/settings"),
      el("div", { class: "content" },
        el("p", { class: "note" }, t("hidden_text")),
        dives.length
          ? el("ul", { class: "hidden-dives" }, dives.map((dive) => el("li", {},
            el("span", {}, el("strong", {}, dive.site || dive.date),
              el("small", {}, [
                dive.site && dive.date, dive.max_depth && `${dive.max_depth.toFixed(1)} m`, dive.duration_text,
              ].filter(Boolean).join(" · "))),
            button(t("restore"), busy(async () => {
              await call("restore", { serial: dive.serial, fingerprint: dive.fingerprint });
              await refresh();
              toast(t("restored"));
            })))))
          : el("p", { class: "empty" }, t("hidden_empty")))),
    refresh: () => true,
  };
}

/** Un texte ou `[mots]` designe un bouton de GitHub, dessine comme la-bas. */
const guide = (text) => text.split(/[[\]]/).map((part, index) => (index % 2 ? el("kbd", {}, part) : part));

const choice = (symbol, title, text, action) => el("button", {
  type: "button", class: "choice", onclick: busy(action),
}, icon(symbol), el("span", {}, el("strong", {}, title), el("small", {}, text)), icon("next"));

/** Mise en route pas a pas; l'etape survit au passage par GitHub. */
export async function syncView() {
  const access = await readAccess();
  const plainText = { autocapitalize: "off", spellcheck: "false" };
  const repository = el("input", {
    type: "text", value: access.repository, placeholder: `compte/${REPOSITORY}`, autocomplete: "off", ...plainText,
  });
  const key = el("input", {
    type: "password", placeholder: "github_pat_…", autocomplete: "new-password", ...plainText,
  });
  const isDirty = () => key.value.trim() !== "";

  const connect = async () => {
    const typed = repository.value.trim().replace(/^https:\/\/github\.com\//, "").replace(/(\.git)?\/?$/, "");
    const secret = key.value.replace(/\s/g, "");
    if (typed && !/^[\w.-]+\/[\w.-]+$/.test(typed)) throw new Error(t("repository_bad"));
    if (!/^[\x21-\x7e]+$/.test(secret)) throw new Error(t("key_bad"));
    await saveAccess(typed || await findRepository(secret), secret);
    key.value = "";
    await synchronize();
    if (sync.status === "error") throw new Error(sync.message || describe());
    localStorage.removeItem(STEP);
    toast(sync.message || describe());
    guard(null);
    await go("/", { replace: true });
  };
  const paste = busy(async () => {
    const copied = await platform.pasteKey();
    if (!/^(github_pat|gh[a-z])_\w{20,}$/.test(copied)) {
      content.querySelector("details").open = true;
      key.focus();
      throw new Error(t("paste_empty"));
    }
    key.value = copied;
    await connect();
  });
  const disconnect = busy(async () => {
    if (!(await confirm(t("disconnect"), t("disconnect_text"), t("disconnect")))) return;
    await saveAccess("", "");
    await call("sync_forget");
    guard(null);
    toast(t("disconnected"));
    await back("/settings");
  });

  const content = el("div", { class: "content form" });
  const show = (stage) => {
    localStorage.setItem(STEP, stage);
    content.replaceChildren(...[STAGES[stage]()].flat(Infinity).filter(Boolean));
    content.parentElement?.parentElement?.scrollTo?.(0, 0);
  };
  const next = (stage, label) => button(label ?? t("step_done"), () => show(stage), { symbol: "next" });
  const page = (number, total, title, before, ...parts) => [
    el("p", { class: "note" }, t("step_count", { number, total })),
    card(title, parts),
    button(t("step_back"), () => show(before), { kind: "quiet" }),
  ];
  const list = (name) => el("ol", { class: "guide" },
    t(name).split("|").map((line) => el("li", {}, guide(line))));
  const keyPage = (number, total, before) => page(number, total, t("step_key"), before,
    list("step_key_list"),
    link(t("step_key_link"), newKey(), "primary"),
    button(t("step_paste"), paste, { kind: "primary", symbol: "sync" }),
    el("details", {}, el("summary", {}, t("step_by_hand")),
      field(t("access_key"), key, t("access_key_hint")),
      field(t("repository"), repository, t("repository_hint")),
      button(t("connect"), busy(connect))));
  const STAGES = {
    done: () => [
      card(describe(), el("p", {}, t("sync_linked", { repository: access.repository })),
        el("p", { class: "note" }, t("sync_linked_text"))),
      button(t("sync_new_key"), () => show("other")),
      button(t("disconnect"), disconnect, { kind: "danger" }),
    ],
    start: () => [
      el("p", {}, t("sync_intro")),
      choice("add", t("step_first"), t("step_first_text"), async () => show("account")),
      choice("sync", t("step_other"), t("step_other_text"), async () => show("other")),
    ],
    account: () => page(1, 3, t("step_account"), "start", el("p", {}, t("step_account_text")),
      link(t("step_account_link"), SIGN_UP, "primary"), next("repository", t("step_account_done"))),
    repository: () => page(2, 3, t("step_repository"), "account", list("step_repository_list"),
      link(t("step_repository_link"), NEW_REPOSITORY, "primary"), next("key")),
    key: () => keyPage(3, 3, "repository"),
    other: () => keyPage(1, 1, access.key ? "done" : "start"),
  };
  const kept = localStorage.getItem(STEP);
  show(access.key ? "done" : kept in STAGES && kept !== "done" ? kept : "start");
  return {
    isDirty,
    node: el("div", { class: "page" }, header(t("sync"), "/settings"), content),
    refresh: () => false,
  };
}

/** Premier demarrage: trois facons de remplir le carnet. */
export async function welcomeView() {
  return {
    node: el("div", { class: "page welcome" }, el("div", { class: "content" },
      el("img", { src: "icons/icon-192.png", alt: "", width: "96", height: "96" }),
      el("h1", {}, t("welcome")),
      el("p", {}, t("welcome_text")),
      installCard(),
      choice("sync", t("welcome_sync"), t("welcome_sync_text"), () => go("/sync")),
      choice("computer", t("welcome_import"), t("welcome_import_text"), () => go("/import")),
      choice("flask", t("welcome_demo"), t("welcome_demo_text"), async () => {
        await call("demo");
        await refresh();
        await go("/", { replace: true });
      }),
      button(t("welcome_skip"), () => go("/", { replace: true }), { kind: "quiet" }))),
    refresh: () => false,
  };
}
