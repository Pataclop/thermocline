// Garde la page et Pyodide pour qu'ils marchent sans reseau.
// `tools/build_web.py` remplit la version et la liste des fichiers.

const VERSION = "__VERSION__";
const FILES = ["__FILES__"];
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const PYODIDE_FILES = [
  "pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json",
];

const SHELL_CACHE = `thermocline-page-${VERSION}`;
const PYTHON_CACHE = `thermocline-python-${PYODIDE}`;
const ROOT = new URL("./", self.location).href;

async function fillShell() {
  const cache = await caches.open(SHELL_CACHE);
  // `reload` ecarte le cache ordinaire: jamais deux versions melangees.
  await cache.addAll(FILES.map((name) => new Request(ROOT + name, { cache: "reload" })));
}

async function fillPython() {
  const cache = await caches.open(PYTHON_CACHE);
  await Promise.all(PYODIDE_FILES.map(async (name) => {
    if (!(await cache.match(PYODIDE + name))) await cache.add(PYODIDE + name);
  }));
}

self.addEventListener("install", (event) => {
  event.waitUntil(Promise.all([fillShell(), fillPython()]));
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    // Le stockage est commun a toutes les pages du meme compte GitHub: on ne
    // touche qu'a nos propres caches.
    for (const name of await caches.keys()) {
      if (name.startsWith("thermocline-") && name !== SHELL_CACHE && name !== PYTHON_CACHE) {
        await caches.delete(name);
      }
    }
    await self.clients.claim();
  })());
});

self.addEventListener("message", (event) => {
  if (event.data === "update") self.skipWaiting();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = request.url.split(/[?#]/)[0];
  const isPython = url.startsWith(PYODIDE);
  // GitHub et les tuiles de la carte passent tout droit.
  if (!isPython && !url.startsWith(ROOT)) return;
  event.respondWith((async () => {
    const cache = await caches.open(isPython ? PYTHON_CACHE : SHELL_CACHE);
    const wanted = request.mode === "navigate" ? `${ROOT}index.html` : url;
    return (await cache.match(wanted)) ?? fetch(request);
  })());
});
