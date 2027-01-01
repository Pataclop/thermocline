// Choix de la position d'un site, en plein ecran par-dessus la fiche.

import { t } from "../i18n.js";
import { SlippyMap, parsePosition } from "../map.js";
import { call } from "../store.js";
import { button, busy, dialog, el, field, iconButton, toast } from "../ui.js";

const locate = () => new Promise((resolve, reject) => {
  if (!navigator.geolocation) return reject(new Error(t("position_failed")));
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => resolve([coords.latitude, coords.longitude]),
    () => reject(new Error(t("position_failed"))),
    { enableHighAccuracy: true, timeout: 20_000, maximumAge: 60_000 });
});

/** Ouvre la carte; rend la position enregistree, ou rien. */
export async function pickPlace(site) {
  const known = await call("position", { site });
  const sites = known ? [] : await call("sites");
  return dialog((close) => {
    const coordinates = el("input", {
      type: "text", autocomplete: "off", inputmode: "text", placeholder: "43.2110, 5.3870",
    });
    const map = new SlippyMap({ onpick: (lat, lon) => choose(lat, lon) });
    const save = button(t("save"), busy(async () => {
      const spot = parsePosition(coordinates.value);
      if (!spot) return toast(t("coordinates_bad"), { tone: "warn" });
      close(await call("set_position", { site, lat: spot[0], lon: spot[1] }));
    }), { kind: "primary" });
    save.disabled = !known;

    function choose(lat, lon, { move = false } = {}) {
      coordinates.value = `${lat}, ${lon}`;
      map.setPins([{ lat, lon, label: site }]);
      if (move) map.go(lat, lon, 14);
      save.disabled = false;
    }
    coordinates.addEventListener("input", () => {
      const spot = parsePosition(coordinates.value);
      save.disabled = !spot;
      if (!spot) return;
      map.setPins([{ lat: spot[0], lon: spot[1], label: site }]);
      map.go(...spot, 12);
    });

    if (known) choose(known.lat, known.lon, { move: true });
    // Sans position connue, on ouvre la carte la ou l'on plonge d'habitude.
    else if (sites.length) map.go(sites.at(-1).lat, sites.at(-1).lon, 9);
    return el("div", { class: "picker" },
      el("header", { class: "bar" },
        iconButton("close", t("close"), () => close()),
        el("div", { class: "titles" }, el("h1", {}, site), el("small", {}, t("place_hint"))),
        save),
      map.node,
      el("div", { class: "picker-tools" },
        field(t("coordinates"), coordinates),
        button(t("my_position"), busy(async () => {
          const [lat, lon] = await locate();
          choose(Number(lat.toFixed(4)), Number(lon.toFixed(4)), { move: true });
        }), { symbol: "locate" })));
  }, { label: t("place_site"), full: true });
}
