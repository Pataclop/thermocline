// Navigation par l'historique: le bouton retour d'Android et celui du
// navigateur ferment une boite, puis remontent d'un ecran.

import { t } from "./i18n.js";
import { closeDialogs, confirm } from "./ui.js";

let render = async () => {};
let current = "/";
let dirty = null;

export const path = () => location.hash.replace(/^#/, "") || "/";

/** La vue affichee peut demander qu'on ne la quitte pas sans prevenir. */
export const guard = (isDirty) => { dirty = isDirty; };

const mayLeave = async () =>
  !dirty?.() || confirm(t("leave_title"), t("leave_text"), t("leave"), { no: t("stay") });

async function show() {
  dirty = null;
  current = path();
  await render(current);
}

export async function go(target, { replace = false } = {}) {
  if (target === current && !replace) return;
  if (!(await mayLeave())) return;
  const depth = history.state?.depth ?? 0;
  if (replace) history.replaceState({ depth }, "", `#${target}`);
  else history.pushState({ depth: depth + 1 }, "", `#${target}`);
  await show();
}

/** Revient en arriere, ou va a `parent` si la page a ete ouverte ici. */
export async function back(parent = "/") {
  if (!(await mayLeave())) return;
  dirty = null;
  if (history.state?.depth) history.back();
  else await go(parent, { replace: true });
}

export function startRouter(action) {
  render = action;
  window.addEventListener("popstate", async (event) => {
    if (closeDialogs(event.state)) return;
    if (path() === current) return;
    if (dirty?.()) {
      // L'adresse a deja change: on la remet, puis on demande.
      history.pushState({ depth: (event.state?.depth ?? 0) + 1 }, "", `#${current}`);
      if (await mayLeave()) {
        dirty = null;
        history.back();
      }
      return;
    }
    await show();
  });
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.('a[href^="#/"]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    go(link.getAttribute("href").slice(1));
  });
  return show();
}
