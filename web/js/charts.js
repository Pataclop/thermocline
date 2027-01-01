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
  for (let time = Math.ceil(low / step) * step; time <= high; time += step) found.push([time, String(time / 60)]);
  if (found.length) found.at(-1)[1] += " min";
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
const MARGIN = 12;
/** Place de l'axe de droite, quand une seconde courbe en demande un. */
const SECOND = 40;
/** Part du graphique laissee a la seconde courbe, en bas. */
const SHARE = 0.42;
/** Plus petite duree visible en agrandissant (s). */
const CLOSEST = 60;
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
 *
 * `second` rend, ou non, une courbe qui monte du bas avec son axe a droite:
 * `{points, color, limit, unit, format}`. `zoom` occupe tout le cadre et s'agrandit a
 * deux doigts, a la molette ou par `node.zoom(facteur)`; `onzoom` recoit
 * l'agrandissement. `node.redraw()` redessine apres un changement de `second`.
 */
export function lineChart(points, options) {
  const {
    name, color, format, summary = "", hint, cursor = new Cursor(),
    invert = false, fill = false, zero = false, band, limits = [], over,
    xTicks = minuteTicks, xFormat = minutes, second = () => null, zoom = false, onzoom = () => {},
  } = options;
  let height = options.height ?? 130;
  let right = MARGIN;
  points = points.filter(([, value]) => value !== null && value !== undefined);
  const whole = options.range ?? [points[0][0], points.at(-1)[0]];
  /** Instants affiches: tout, ou une partie une fois agrandi. */
  let range = whole;
  const value = el("output", {}, summary);
  const canvas = el("canvas", {
    tabindex: "0", role: "img", "aria-label": [name, summary].filter(Boolean).join(", "),
    style: zoom ? {} : { height: `${height}px` },
  });
  const node = el("figure", { class: zoom ? "chart zoom" : "chart" },
    el("figcaption", {}, el("i", { class: "swatch", style: { background: `var(${color})` } }),
      el("span", {}, name), value),
    canvas,
    hint && el("small", {}, hint));

  const values = points.map(([, item]) => item);
  let low = 0;
  let high = 1;

  /** Echelle verticale: celle de tout le graphique, ou de la partie agrandie. */
  function scale(other) {
    const close = range !== whole;
    const inside = (list) => (close ? list.filter(([time]) => time >= range[0] && time <= range[1]) : list)
      .map(([, item]) => item);
    let shown = inside(points);
    if (!shown.length) shown = [points[nearest(points, (range[0] + range[1]) / 2)][1]];
    low = Math.min(...shown, ...limits);
    high = Math.max(...shown, ...limits, ...inside(over?.points ?? []));
    if (zero && !close) low = Math.min(low, 0);
    // Une portion presque plate ne doit pas transformer le bruit en montagnes.
    const least = close ? 2 : 0;
    if (high - low < least) high = low + least;
    const margin = (high - low || 1) * 0.08;
    const floor = Math.min(...values) >= 0 && zero ? 0 : -Infinity;
    if (!zero || low < 0 || close) low = Math.max(low - margin, floor);
    high += margin;
    // La seconde courbe monte du bas: la premiere lui laisse un peu de place.
    if (other) high += (high - low) * 0.24;
  }

  let width = 0;
  let pending = false;

  const xOf = (time) => LEFT + (time - range[0]) / (range[1] - range[0] || 1) * (width - LEFT - right);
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
    if (zoom) height = canvas.clientHeight;
    if (!width || !height) return;
    const other = second();
    right = other ? SECOND : MARGIN;
    scale(other);
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    pen.font = "11px system-ui, sans-serif";
    pen.textBaseline = "middle";

    const inPlot = (action) => {
      pen.save();
      pen.beginPath();
      pen.rect(LEFT, TOP - 2, width - LEFT - right, height - TOP - BOTTOM + 4);
      pen.clip();
      action();
      pen.restore();
    };
    if (band) inPlot(() => {
      pen.fillStyle = colour("--safety");
      pen.fillRect(LEFT, yOf(band[0]), width - LEFT - right, yOf(band[1]) - yOf(band[0]));
    });
    pen.lineWidth = 1;
    pen.textAlign = "right";
    for (const tick of ticks(low, high, Math.max(2, Math.round(height / 38)))) {
      if (zero && tick < 0 && Math.min(...values) >= 0) continue;
      // Pas de graduation plus profonde que la courbe, dans la place de l'autre.
      if (other && tick > high - (high - low) * 0.19) continue;
      const y = Math.round(yOf(tick)) + 0.5;
      pen.strokeStyle = colour("--grid");
      pen.beginPath();
      pen.moveTo(LEFT, y);
      pen.lineTo(width - right, y);
      pen.stroke();
      pen.fillStyle = colour("--muted");
      pen.fillText(String(tick), LEFT - 7, y);
    }
    pen.textAlign = "center";
    for (const [time, label] of xTicks(...range, Math.max(2, Math.floor(width / 60)))) {
      pen.fillText(label, Math.min(xOf(time), width - right - pen.measureText(label).width / 2 + 8), height - 8);
    }

    pen.save();
    pen.beginPath();
    pen.rect(LEFT, 0, width - LEFT - right, height - BOTTOM + 1);
    pen.clip();
    if (other) drawSecond(pen, other);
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
      pen.lineTo(width - right, yOf(limit));
      pen.stroke();
    }
    pen.setLineDash([]);
    pen.strokeStyle = colour(color);
    pen.lineWidth = 2;
    pen.lineJoin = "round";
    trace(pen, points);
    pen.restore();
    if (other) drawSecondAxis(pen, other);

    if (cursor.time === null) {
      value.textContent = summary;
      return;
    }
    const [time, item] = points[nearest(points, cursor.time)];
    const beside = other && other.points[nearest(other.points, time)];
    value.textContent = [
      format(item), ...(options.details?.(time) ?? []), beside && other.format(beside[1]), xFormat(time),
    ].filter(Boolean).join(" · ");
    if (time < range[0] || time > range[1]) return;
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

  const secondTop = ({ points: list, limit }) =>
    Math.max(Math.ceil(Math.max(...list.map(([, item]) => item)) / limit), 2) * limit;
  const secondY = (other, item) =>
    height - BOTTOM - Math.max(item, 0) / secondTop(other) * SHARE * (height - TOP - BOTTOM);

  function drawSecond(pen, other) {
    const follow = () => {
      pen.beginPath();
      other.points.forEach(([time, item], index) =>
        pen[index ? "lineTo" : "moveTo"](xOf(time), secondY(other, item)));
    };
    pen.strokeStyle = pen.fillStyle = colour(other.color);
    follow();
    pen.lineTo(xOf(other.points.at(-1)[0]), height - BOTTOM);
    pen.lineTo(xOf(other.points[0][0]), height - BOTTOM);
    pen.globalAlpha = 0.22;
    pen.fill();
    pen.globalAlpha = 1;
    pen.lineWidth = 1.3;
    follow();
    pen.stroke();
    pen.strokeStyle = colour("--warn");
    pen.lineWidth = 1;
    pen.setLineDash([5, 4]);
    pen.beginPath();
    pen.moveTo(LEFT, secondY(other, other.limit));
    pen.lineTo(width - right, secondY(other, other.limit));
    pen.stroke();
    pen.setLineDash([]);
  }

  function drawSecondAxis(pen, other) {
    pen.textAlign = "left";
    const top = secondTop(other);
    for (const item of [0, other.limit, top]) {
      pen.fillStyle = colour(item === other.limit ? "--warn" : other.color);
      pen.fillText(String(item), width - right + 6, secondY(other, item));
    }
    pen.fillStyle = colour(other.color);
    pen.fillText(other.unit, width - right + 6, secondY(other, top) - 14);
  }

  function redraw() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(draw);
  }

  /** Instant sous une abscisse de l'ecran. */
  function timeAt(x, [from, to] = range) {
    const ratio = (x - canvas.getBoundingClientRect().left - LEFT) / (width - LEFT - right);
    return from + Math.min(Math.max(ratio, 0), 1) * (to - from);
  }

  const point = (event) => cursor.set(points[nearest(points, timeAt(event.clientX))][0]);

  if (zoom) followGestures();
  else {
    canvas.addEventListener("pointerdown", (event) => {
      if (event.pointerType !== "mouse") canvas.setPointerCapture(event.pointerId);
      point(event);
    });
    canvas.addEventListener("pointermove", point);
  }

  /** Affiche `span` secondes, avec l'instant `time` sous la fraction `ratio` de la largeur. */
  function show(time, ratio, span) {
    const full = whole[1] - whole[0];
    span = Math.min(Math.max(span, Math.min(CLOSEST, full)), full);
    const from = Math.min(Math.max(time - ratio * span, whole[0]), whole[1] - span);
    range = span >= full * 0.999 ? whole : [from, from + span];
    onzoom(full / span);
    redraw();
  }

  /** Deux doigts agrandissent; un doigt lit la courbe, ou la deplace une fois agrandie. */
  function followGestures() {
    const fingers = new Map();
    const ratioAt = (x) => (timeAt(x) - range[0]) / (range[1] - range[0]);
    let start = null;
    let moved = false;
    let lastTap = 0;

    /** Retient ce qui est sous les doigts: le geste le gardera sous eux. */
    const grip = () => {
      const places = [...fingers.values()];
      start = { range, x: places[0], times: places.slice(0, 2).map((x) => timeAt(x)) };
    };
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      if (!fingers.size) moved = false;
      fingers.set(event.pointerId, event.clientX);
      if (fingers.size > 1) moved = true;
      grip();
      if (range === whole && fingers.size === 1) point(event);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!fingers.has(event.pointerId)) {
        if (event.pointerType === "mouse") point(event);
        return;
      }
      fingers.set(event.pointerId, event.clientX);
      const [a, b] = fingers.values();
      if (fingers.size > 1) {
        const gap = ratioAt(b) - ratioAt(a);
        const span = (start.times[1] - start.times[0]) / gap;
        // Doigts croises ou superposes: on attend qu'ils s'ecartent.
        if (span > 0 && Number.isFinite(span)) show(start.times[0], ratioAt(a), span);
      } else if (range === whole) point(event);
      else if (moved || Math.abs(a - start.x) > 8) {
        moved = true;
        show(start.times[0], ratioAt(a), range[1] - range[0]);
      }
    });
    const release = (event) => {
      if (!fingers.delete(event.pointerId)) return;
      if (fingers.size) return grip();
      if (moved || event.type === "pointercancel") return;
      point(event);
      const now = event.timeStamp;
      if (now - lastTap < 320) {
        if (range === whole) show(timeAt(event.clientX), ratioAt(event.clientX), (whole[1] - whole[0]) / 3);
        else show(whole[0], 0, Infinity);
        lastTap = 0;
      } else lastTap = now;
    };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      show(timeAt(event.clientX), ratioAt(event.clientX), (range[1] - range[0]) * 1.0015 ** event.deltaY);
    }, { passive: false });
  }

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
  node.redraw = redraw;
  node.zoom = (factor) => {
    const middle = cursor.time !== null && cursor.time >= range[0] && cursor.time <= range[1]
      ? cursor.time : (range[0] + range[1]) / 2;
    const span = range[1] - range[0];
    show(middle, (middle - range[0]) / span, span / factor);
  };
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
