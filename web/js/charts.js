// Courbes et barres. Une seule echelle par graphique: les courbes d'une meme
// plongee s'empilent et partagent un curseur.

import { t } from "./i18n.js";
import { el, minutes } from "./ui.js";

/** Instant designe du doigt, commun a toutes les courbes d'une plongee. */
export class Cursor {
  time = null;
  #watchers = new Set();

  watch(action) {
    this.#watchers.add(action);
  }

  set(time) {
    if (time === this.time) return;
    this.time = time;
    for (const action of this.#watchers) action();
  }
}

const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Graduations rondes entre deux valeurs. */
function ticks(low, high, wanted) {
  const rough = (high - low) / wanted || 1;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((factor) => factor * power).find((value) => value >= rough);
  const found = [];
  for (let index = Math.ceil(low / step - 1e-9); index * step <= high + step * 1e-6; index++) {
    found.push(Number((index * step).toFixed(6)));
  }
  return found;
}

/** Graduations en minutes entieres. */
function minuteTicks(low, high, wanted) {
  const steps = [1, 2, 5, 10, 15, 20, 30, 60, 120];
  const span = (high - low) / 60;
  const step = (steps.find((value) => span / value <= wanted) ?? 240) * 60;
  const found = [];
  for (let time = 0; time <= high; time += step) found.push([time, String(time / 60)]);
  found.at(-1)[1] += " min";
  return found;
}

/** Position du point le plus proche de `time`. */
function nearest(points, time) {
  let low = 0;
  let high = points.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (points[middle][0] < time) low = middle;
    else high = middle;
  }
  return Math.abs(points[low][0] - time) <= Math.abs(points[high][0] - time) ? low : high;
}

const LEFT = 38;
const RIGHT = 12;
const TOP = 10;
const BOTTOM = 20;

/**
 * Une courbe a parcourir du doigt.
 *
 * `points` est une liste de `[temps, valeur]`. Options: `name`, `color` (nom de
 * variable CSS), `format`, `summary` (texte sans curseur), `hint`, `cursor`,
 * `range` (temps), `height`, `invert`, `fill`, `zero` (l'echelle part de 0),
 * `band` ([bas, haut]), `limits` (valeurs en pointilles), `over` (seconde aire
 * `{points, color}` a la meme echelle), `xTicks`, `xFormat`.
 */
export function lineChart(points, options) {
  const {
    name, color, format, summary = "", hint, cursor = new Cursor(), height = 130,
    invert = false, fill = false, zero = false, band, limits = [], over,
    xTicks = minuteTicks, xFormat = minutes,
  } = options;
  points = points.filter(([, value]) => value !== null && value !== undefined);
  const range = options.range ?? [points[0][0], points.at(-1)[0]];
  const value = el("output", {}, summary);
  const canvas = el("canvas", {
    tabindex: "0", role: "img", "aria-label": [name, summary].filter(Boolean).join(", "),
    style: { height: `${height}px` },
  });
  const node = el("figure", { class: "chart" },
    el("figcaption", {}, el("i", { class: "swatch", style: { background: `var(${color})` } }),
      el("span", {}, name), value),
    canvas,
    hint && el("small", {}, hint));

  const values = points.map(([, item]) => item);
  let low = Math.min(...values, ...limits);
  let high = Math.max(...values, ...limits, ...(over?.points.map(([, item]) => item) ?? []));
  if (zero) low = Math.min(low, 0);
  const margin = (high - low || 1) * 0.08;
  if (!zero || low < 0) low -= margin;
  high += margin;

  let width = 0;
  let pending = false;

  const xOf = (time) => LEFT + (time - range[0]) / (range[1] - range[0] || 1) * (width - LEFT - RIGHT);
  const yOf = (item) => {
    const ratio = (item - low) / (high - low);
    return TOP + (invert ? ratio : 1 - ratio) * (height - TOP - BOTTOM);
  };

  function trace(pen, list, close) {
    pen.beginPath();
    list.forEach(([time, item], index) => pen[index ? "lineTo" : "moveTo"](xOf(time), yOf(item)));
    if (close) {
      const base = yOf(Math.max(low, 0));
      pen.lineTo(xOf(list.at(-1)[0]), base);
      pen.lineTo(xOf(list[0][0]), base);
      pen.closePath();
      pen.fill();
    } else pen.stroke();
  }

  function draw() {
    pending = false;
    width = canvas.clientWidth;
    if (!width) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    pen.font = "11px system-ui, sans-serif";
    pen.textBaseline = "middle";

    if (band) {
      pen.fillStyle = colour("--safety");
      pen.fillRect(LEFT, yOf(band[0]), width - LEFT - RIGHT, yOf(band[1]) - yOf(band[0]));
    }
    pen.lineWidth = 1;
    pen.textAlign = "right";
    for (const tick of ticks(low, high, Math.max(2, Math.round(height / 38)))) {
      if (zero && tick < 0 && Math.min(...values) >= 0) continue;
      const y = Math.round(yOf(tick)) + 0.5;
      pen.strokeStyle = colour("--grid");
      pen.beginPath();
      pen.moveTo(LEFT, y);
      pen.lineTo(width - RIGHT, y);
      pen.stroke();
      pen.fillStyle = colour("--muted");
      pen.fillText(String(tick), LEFT - 7, y);
    }
    pen.textAlign = "center";
    for (const [time, label] of xTicks(...range, Math.max(2, Math.floor(width / 60)))) {
      pen.fillText(label, Math.min(xOf(time), width - RIGHT - pen.measureText(label).width / 2 + 8), height - 8);
    }

    if (over) {
      pen.fillStyle = colour(over.color);
      pen.globalAlpha = 0.35;
      trace(pen, over.points, true);
      pen.globalAlpha = 1;
    }
    if (fill) {
      pen.fillStyle = colour(color);
      pen.globalAlpha = 0.2;
      trace(pen, points, true);
      pen.globalAlpha = 1;
    }
    pen.strokeStyle = colour("--warn");
    pen.setLineDash([5, 4]);
    for (const limit of limits) {
      pen.beginPath();
      pen.moveTo(LEFT, yOf(limit));
      pen.lineTo(width - RIGHT, yOf(limit));
      pen.stroke();
    }
    pen.setLineDash([]);
    pen.strokeStyle = colour(color);
    pen.lineWidth = 2;
    pen.lineJoin = "round";
    trace(pen, points);

    if (cursor.time === null) {
      value.textContent = summary;
      return;
    }
    const [time, item] = points[nearest(points, cursor.time)];
    value.textContent = `${format(item)} · ${xFormat(time)}`;
    pen.strokeStyle = colour("--muted");
    pen.lineWidth = 1;
    pen.beginPath();
    pen.moveTo(xOf(time), TOP);
    pen.lineTo(xOf(time), height - BOTTOM);
    pen.stroke();
    pen.beginPath();
    pen.arc(xOf(time), yOf(item), 5, 0, Math.PI * 2);
    pen.fillStyle = colour(color);
    pen.fill();
    pen.lineWidth = 2;
    pen.strokeStyle = colour("--panel");
    pen.stroke();
  }

  function redraw() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(draw);
  }

  function point(event) {
    const x = event.clientX - canvas.getBoundingClientRect().left;
    const ratio = Math.min(Math.max((x - LEFT) / (width - LEFT - RIGHT), 0), 1);
    const time = range[0] + ratio * (range[1] - range[0]);
    cursor.set(points[nearest(points, time)][0]);
  }

  canvas.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse") canvas.setPointerCapture(event.pointerId);
    point(event);
  });
  canvas.addEventListener("pointermove", point);
  canvas.addEventListener("pointerleave", (event) => {
    // Au doigt, la valeur lue reste affichee; a la souris, on revient au resume.
    if (event.pointerType === "mouse") cursor.set(null);
  });
  canvas.addEventListener("keydown", (event) => {
    const way = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (way) {
      const from = cursor.time === null ? 0 : nearest(points, cursor.time);
      const to = Math.min(Math.max(from + way * (event.shiftKey ? 12 : 1), 0), points.length - 1);
      cursor.set(points[to][0]);
      event.preventDefault();
    } else if (event.key === "Escape") cursor.set(null);
  });
  cursor.watch(redraw);
  new ResizeObserver(redraw).observe(canvas);
  return node;
}

/**
 * Barres verticales; `items`: `{label, value, text}`. La valeur de la barre
 * touchee ou survolee s'affiche dans le titre. `full` fixe le haut de l'echelle.
 */
export function columns(items, { name, color, hint, summary = "", full }) {
  const highest = full ?? Math.max(...items.map((item) => item.value), 1);
  const output = el("output", {}, summary);
  const show = (text) => () => { output.textContent = text; };
  const every = Math.ceil(items.length / 12);
  const plot = el("div", { class: "columns" }, items.map((item, index) => {
    const text = t("pair", { label: item.label, value: item.text ?? item.value });
    const select = show(text);
    return el("div", {
      class: "column", tabindex: "0", role: "img", "aria-label": text,
      onpointerenter: select, onfocus: select, onclick: select,
    },
      el("div", { class: "slot" }, el("div", {
        class: "fill",
        style: { height: `${Math.min(item.value / highest, 1) * 100}%`, background: `var(${item.color ?? color})` },
      })),
      el("span", {}, index % every === 0 ? item.short ?? item.label : ""));
  }));
  plot.addEventListener("pointerleave", show(summary));
  // Les mois les plus recents sont a droite.
  requestAnimationFrame(() => { plot.scrollLeft = plot.scrollWidth; });
  return el("figure", { class: "chart" },
    el("figcaption", {}, el("span", {}, name), output), plot, hint && el("small", {}, hint));
}

/** Barres horizontales, chacune avec sa valeur. */
export function rows(items, { name, color, hint }) {
  const highest = Math.max(...items.map((item) => item.value), 1);
  return el("figure", { class: "chart" },
    name && el("figcaption", {}, el("span", {}, name)),
    el("div", { class: "rows" }, items.map((item) => [
      el("span", {}, item.label),
      el("div", { class: "track" }, el("div", {
        class: "fill", style: { width: `${item.value / highest * 100}%`, background: `var(${color})` },
      })),
      el("b", {}, item.text ?? String(item.value)),
    ])),
    hint && el("small", {}, hint));
}

/** Tableau a deux colonnes; une ligne `— titre —` ouvre une partie. */
export const table = (lines) =>
  el("dl", { class: "table" }, lines.map(([label, value]) => [el("dt", {}, label), el("dd", {}, value)]));
