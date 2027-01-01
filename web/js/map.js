// Carte OpenStreetMap a faire glisser. Seules les tuiles affichees sont
// demandees; aucun nom de site ne part vers le serveur de la carte.

import { t } from "./i18n.js";
import { el, icon, iconButton } from "./ui.js";

const TILE = 256;
const MIN_ZOOM = 2;
const MAX_ZOOM = 18;
const MAX_LATITUDE = 80;
const RETRY = 8000;

/** Projection de Mercator: le monde tient dans un carre de cote 1. */
function toWorld(lat, lon) {
  const angle = (Math.min(Math.max(lat, -85.05), 85.05) * Math.PI) / 180;
  return [lon / 360 + 0.5, 0.5 - Math.asinh(Math.tan(angle)) / (2 * Math.PI)];
}

function toPosition(x, y) {
  const lat = (Math.atan(Math.sinh((0.5 - y) * 2 * Math.PI)) * 180) / Math.PI;
  return [lat, ((((x % 1) + 1) % 1) - 0.5) * 360];
}

const round = (value) => Math.round(value * 1e4) / 1e4;
const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

/** Lit `43.2110, 5.3870` ou `43,211° N 5,387° E`; rien si ce n'est pas clair. */
export function parsePosition(text) {
  const pattern = /([-+]?\d+(?:[.,]\d+)?)\s*°?\s*([NSEWO])?/gi;
  const found = [...text.matchAll(pattern)];
  if (found.length !== 2 || text.replace(pattern, "").replace(/[\s,;/]/g, "")) return null;
  const sides = found.map((part) => (part[2] ?? "").toUpperCase());
  if (["E", "W", "O"].includes(sides[0]) || ["N", "S"].includes(sides[1])) return null;
  const [lat, lon] = found.map((part, index) =>
    Number(part[1].replace(",", ".")) * (["S", "W", "O"].includes(sides[index]) ? -1 : 1));
  if (Math.abs(lat) > MAX_LATITUDE || Math.abs(lon) > 180) return null;
  return [round(lat), round(lon)];
}

export class SlippyMap {
  #center = toWorld(43, 6);
  #zoom = 5;
  #tiles = new Map();
  #pins = [];
  #pointers = new Map();
  #moved = 0;
  #pinched = false;
  #frame = 0;
  #width = 0;
  #height = 0;

  /** `onpick(lat, lon)` recoit chaque appui sur la carte. */
  constructor({ onpick } = {}) {
    this.onpick = onpick;
    this.ground = el("div", { class: "tiles" });
    this.above = el("div", { class: "pins" });
    this.note = el("div", { class: "map-note", hidden: true }, t("map_offline"));
    this.surface = el("div", { class: "map-surface", tabindex: "0", role: "application", "aria-label": t("map_label") },
      this.ground, this.above);
    this.node = el("div", { class: "map" }, this.surface, this.note,
      el("div", { class: "map-zoom" },
        iconButton("add", t("map_zoom_in"), () => this.zoomBy(1)),
        iconButton("minus", t("map_zoom_out"), () => this.zoomBy(-1))),
      el("a", {
        class: "map-credit", target: "_blank", rel: "noopener",
        href: "https://www.openstreetmap.org/copyright",
      }, t("map_attribution")));
    this.#listen();
    new ResizeObserver(() => {
      this.#width = this.surface.clientWidth;
      this.#height = this.surface.clientHeight;
      if (this.wanted) this.fit(this.wanted);
      this.#redraw();
    }).observe(this.surface);
  }

  get #scale() {
    return TILE * 2 ** this.#zoom;
  }

  go(lat, lon, zoom = this.#zoom) {
    this.#zoom = clamp(zoom, MIN_ZOOM, MAX_ZOOM);
    this.#move(...toWorld(lat, lon));
  }

  /** Cadre la carte sur ces points `[lat, lon]`. */
  fit(points) {
    if (!points.length) return;
    this.wanted = points;
    if (!this.#width) return;
    this.wanted = null;
    const world = points.map(([lat, lon]) => toWorld(lat, lon));
    const [left, right] = [0, 1].map((side) => Math[side ? "max" : "min"](...world.map(([x]) => x)));
    const [top, bottom] = [0, 1].map((side) => Math[side ? "max" : "min"](...world.map(([, y]) => y)));
    const room = Math.min(
      (this.#width - 90) / (right - left || 1e-9), (this.#height - 110) / (bottom - top || 1e-9));
    this.#zoom = clamp(Math.floor(Math.log2(room / TILE)), MIN_ZOOM, 12);
    this.#move((left + right) / 2, (top + bottom) / 2);
  }

  /** `{lat, lon, label, count, onclick}` pour chaque epingle. */
  setPins(pins) {
    this.#pins = pins.map((pin) => {
      const node = el(pin.onclick ? "button" : "div", {
        class: "pin", title: pin.label, "aria-label": pin.label, onclick: pin.onclick,
      }, icon("pin"), pin.count > 1 && el("b", {}, String(pin.count)));
      return { node, world: toWorld(pin.lat, pin.lon) };
    });
    this.above.replaceChildren(...this.#pins.map((pin) => pin.node));
    this.#redraw();
  }

  /** Change d'echelle en gardant le point `at` (pixels) a sa place. */
  zoomBy(step, at = [this.#width / 2, this.#height / 2]) {
    this.#zoomTo(Math.round(this.#zoom + step), at);
  }

  #zoomTo(zoom, [px, py]) {
    const [x, y] = this.#worldAt(px, py);
    this.#zoom = clamp(zoom, MIN_ZOOM, MAX_ZOOM);
    this.#move(x - (px - this.#width / 2) / this.#scale, y - (py - this.#height / 2) / this.#scale);
  }

  #worldAt(px, py) {
    return [
      this.#center[0] + (px - this.#width / 2) / this.#scale,
      this.#center[1] + (py - this.#height / 2) / this.#scale,
    ];
  }

  #move(x, y) {
    this.#center = [((x % 1) + 1) % 1, clamp(y, 0, 1)];
    this.#redraw();
  }

  #redraw() {
    this.#frame ||= requestAnimationFrame(() => {
      this.#frame = 0;
      if (this.#width) this.#draw();
    });
  }

  #draw() {
    const level = clamp(Math.round(this.#zoom), MIN_ZOOM, MAX_ZOOM);
    const count = 2 ** level;
    const [left, top] = this.#worldAt(0, 0);
    const [right, bottom] = this.#worldAt(this.#width, this.#height);
    const visible = new Set();
    for (let y = Math.max(Math.floor(top * count), 0); y <= Math.min(Math.floor(bottom * count), count - 1); y++) {
      for (let x = Math.floor(left * count); x <= Math.floor(right * count); x++) {
        const key = `${level}/${x}/${y}`;
        visible.add(key);
        if (!this.#tiles.has(key)) this.#load(key, level, x, y, count);
      }
    }
    const waiting = [...visible].some((key) => !this.#tiles.get(key).ready);
    for (const [key, tile] of this.#tiles) {
      // L'ancienne echelle reste dessous tant que la nouvelle n'est pas la.
      if (!visible.has(key) && !(waiting && tile.ready && tile.level !== level)) {
        tile.image.remove();
        this.#tiles.delete(key);
        continue;
      }
      const side = this.#scale / 2 ** tile.level;
      const px = (tile.x / 2 ** tile.level - left) * this.#scale;
      const py = (tile.y / 2 ** tile.level - top) * this.#scale;
      tile.image.style.transform = `translate(${px}px, ${py}px) scale(${side / TILE})`;
      tile.image.style.zIndex = tile.level === level ? "1" : "0";
    }
    for (const { node, world } of this.#pins) {
      // La copie du monde la plus proche du centre.
      const turn = Math.round(this.#center[0] - world[0]);
      const px = (world[0] + turn - left) * this.#scale;
      const py = (world[1] - top) * this.#scale;
      node.style.transform = `translate(${px}px, ${py}px)`;
    }
  }

  #load(key, level, x, y, count) {
    const image = el("img", { alt: "", draggable: "false", decoding: "async" });
    const tile = { image, level, x, y, ready: false };
    this.#tiles.set(key, tile);
    image.addEventListener("load", () => {
      tile.ready = true;
      image.classList.add("ready");
      this.note.hidden = true;
      this.#redraw();
    });
    image.addEventListener("error", () => {
      this.note.hidden = false;
      setTimeout(() => {
        if (this.#tiles.get(key) !== tile) return;
        image.remove();
        this.#tiles.delete(key);
        if (this.node.isConnected) this.#redraw();
      }, RETRY);
    });
    image.src = `https://tile.openstreetmap.org/${level}/${((x % count) + count) % count}/${y}.png`;
    this.ground.append(image);
  }

  // -- gestes ------------------------------------------------------------------

  #at(event) {
    const box = this.surface.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  }

  #listen() {
    const { surface } = this;
    surface.addEventListener("pointerdown", (event) => {
      if (event.button || event.target.closest("button")) return;
      surface.setPointerCapture(event.pointerId);
      if (!this.#pointers.size) {
        this.#moved = 0;
        this.#pinched = false;
      }
      this.#pointers.set(event.pointerId, this.#at(event));
      if (this.#pointers.size > 1) this.#pinched = true;
    });
    surface.addEventListener("pointermove", (event) => {
      const before = this.#pointers.get(event.pointerId);
      if (!before) return;
      const now = this.#at(event);
      const other = [...this.#pointers].find(([id]) => id !== event.pointerId)?.[1];
      this.#pointers.set(event.pointerId, now);
      this.#moved += Math.hypot(now[0] - before[0], now[1] - before[1]);
      if (other) {
        const spread = (point) => Math.hypot(point[0] - other[0], point[1] - other[1]) || 1;
        const middle = (point) => [(point[0] + other[0]) / 2, (point[1] + other[1]) / 2];
        const [from, to] = [middle(before), middle(now)];
        this.#drag(to[0] - from[0], to[1] - from[1]);
        this.#zoomTo(this.#zoom + Math.log2(spread(now) / spread(before)), to);
      } else if (this.#moved > 6) this.#drag(now[0] - before[0], now[1] - before[1]);
    });
    const release = (event) => {
      if (!this.#pointers.delete(event.pointerId) || this.#pointers.size) return;
      if (event.type === "pointerup" && this.#moved <= 6 && !this.#pinched && this.onpick) {
        const [lat, lon] = toPosition(...this.#worldAt(...this.#at(event)));
        if (Math.abs(lat) <= MAX_LATITUDE) this.onpick(round(lat), round(lon));
      }
    };
    surface.addEventListener("pointerup", release);
    surface.addEventListener("pointercancel", release);
    surface.addEventListener("dblclick", (event) => this.zoomBy(1, this.#at(event)));
    let wheel = 0;
    surface.addEventListener("wheel", (event) => {
      event.preventDefault();
      // Un pave tactile envoie de petits pas: on attend l'equivalent d'un cran.
      wheel += event.deltaMode ? event.deltaY * 40 : event.deltaY;
      if (Math.abs(wheel) < 60) return;
      this.zoomBy(-Math.sign(wheel), this.#at(event));
      wheel = 0;
    }, { passive: false });
    surface.addEventListener("keydown", (event) => {
      const way = {
        ArrowLeft: [80, 0], ArrowRight: [-80, 0], ArrowUp: [0, 80], ArrowDown: [0, -80],
      }[event.key];
      if (way) this.#drag(...way);
      else if (event.key === "+" || event.key === "=") this.zoomBy(1);
      else if (event.key === "-") this.zoomBy(-1);
      else return;
      event.preventDefault();
    });
  }

  #drag(dx, dy) {
    this.#move(this.#center[0] - dx / this.#scale, this.#center[1] - dy / this.#scale);
  }
}
