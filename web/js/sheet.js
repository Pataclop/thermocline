// Dessine la fiche d'une plongee a partir des traces du carnet, les memes que
// celles du programme pour ordinateur (`thermocline/sheets/vector.py`).

/** Polices par role. Celles du systeme d'abord, puis celles livrees avec la page. */
const FAMILIES = {
  sans: '"Segoe UI", "Helvetica Neue", Roboto, "Noto Sans", sans-serif',
  tech: 'Bahnschrift, "DIN Alternate", "Avenir Next", Roboto, sans-serif',
  geo: '"Century Gothic", Futura, "Avenir Next", Roboto, sans-serif',
  serif: 'Georgia, "Noto Serif", serif',
  slab: 'Rockwell, "American Typewriter", "Roboto Slab", "Noto Serif", serif',
  hand: '"Segoe Script", "Bradley Hand", "Dancing Script", cursive',
  print: '"Segoe Print", Noteworthy, "Coming Soon", cursive',
};
const STYLES = [
  ...Object.keys(FAMILIES).flatMap((role) => [`${role}-400`, `${role}-700`]),
  "sans-300", "sans-600", "serif-400i",
];
const LETTERS = [
  ...Array.from({ length: 0x180 - 0x20 }, (_, index) => String.fromCharCode(index + 0x20)),
  ..."–—‘’“”…•€★☆",
];

/** `hand-700` donne la police CSS au corps voulu. */
function font(style, size) {
  const [role, weight] = style.split("-");
  return `${weight.endsWith("i") ? "italic " : ""}${parseInt(weight, 10)} ${size}px ${FAMILIES[role]}`;
}

let measured = null;

/** Largeur de chaque caractere pour un corps de 1: le carnet place le texte avec. */
export function widths() {
  measured ??= (async () => {
    await Promise.all(['700 20px "Dancing Script"', '20px "Coming Soon"'].map((name) => document.fonts.load(name)));
    const pen = document.createElement("canvas").getContext("2d");
    pen.fontKerning = "none";
    return Object.fromEntries(STYLES.map((style) => {
      pen.font = font(style, 100);
      return [style, Object.fromEntries(LETTERS.map((letter) => [
        letter, Math.round(pen.measureText(letter).width * 10) / 1000,
      ]))];
    }));
  })();
  return measured;
}

/** Rend la fiche dans un nouveau canevas, `dots` points par millimetre. */
export function paint({ width, height, marks }, dots = 300 / 25.4) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(width * dots);
  canvas.height = Math.round(height * dots);
  // L'image est relue pour etre partagee: la carte graphique n'y gagnerait rien.
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  pen.fillStyle = "#ffffff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.scale(dots, dots);
  pen.fontKerning = "none";
  pen.lineJoin = "round";

  const shade = (fill) => {
    if (typeof fill === "string") return fill;
    const [top, bottom, stops] = fill;
    const gradient = pen.createLinearGradient(0, top, 0, bottom);
    stops.forEach((stop, index) => gradient.addColorStop(index / (stops.length - 1), stop));
    return gradient;
  };
  const ink = (fill, stroke, thickness, dash) => {
    if (fill) {
      pen.fillStyle = shade(fill);
      pen.fill("evenodd");
    }
    if (stroke) {
      pen.strokeStyle = stroke;
      pen.lineWidth = thickness;
      pen.lineCap = dash ? "butt" : "round";
      pen.setLineDash(dash ?? []);
      pen.stroke();
    }
  };
  const box = (x, y, w, h, radius) => {
    pen.beginPath();
    if (radius) pen.roundRect(x, y, w, h, radius);
    else pen.rect(x, y, w, h);
  };
  const disc = (x, y, r) => {
    pen.beginPath();
    pen.arc(x, y, r, 0, Math.PI * 2);
  };
  const rings = (list) => {
    pen.beginPath();
    for (const [points, closed] of list) {
      for (let at = 0; at < points.length; at += 2) pen[at ? "lineTo" : "moveTo"](points[at], points[at + 1]);
      if (closed) pen.closePath();
    }
  };
  const clip = () => {
    pen.save();
    pen.clip("evenodd");
  };
  /** Le texte se trace dix fois plus grand: trop petit, son corps serait arrondi. */
  const write = (x, y, action) => {
    pen.save();
    pen.translate(x, y);
    pen.scale(0.1, 0.1);
    action();
    pen.restore();
  };

  const draw = {
    rect: (x, y, w, h, radius, ...style) => { box(x, y, w, h, radius); ink(...style); },
    circle: (x, y, r, ...style) => { disc(x, y, r); ink(...style); },
    path: (list, ...style) => { rings(list); ink(...style); },
    clip: (list) => { rings(list); clip(); },
    "clip-circle": (x, y, r) => { disc(x, y, r); clip(); },
    "clip-rect": (x, y, w, h, radius) => { box(x, y, w, h, radius); clip(); },
    unclip: () => pen.restore(),
    text: (x, y, size, style, spacing, align, fill, text) => write(x, y, () => {
      pen.font = font(style, size * 10);
      if ("letterSpacing" in pen) pen.letterSpacing = `${spacing * size * 5}px`;
      pen.textAlign = align;
      pen.fillStyle = fill;
      pen.fillText(text, 0, 0);
    }),
    halo: (x, y, size, style, fill, halo, text) => write(x, y, () => {
      pen.font = font(style, size * 10);
      pen.strokeStyle = halo;
      pen.lineWidth = size * 3.2;
      pen.setLineDash([]);
      pen.strokeText(text, 0, 0);
      pen.fillStyle = fill;
      pen.fillText(text, 0, 0);
    }),
  };
  for (const [kind, ...values] of marks) draw[kind](...values);
  return canvas;
}
