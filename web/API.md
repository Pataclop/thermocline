# Contrat entre la page et le carnet

La même page (`web/`) sert partout. Elle parle au carnet, écrit en Python
(`thermocline/mobile.py`), par l'une de deux plateformes :

| Plateforme | Python | Câble |
|---|---|---|
| Application Android | Chaquopy, dans l'application | pilote série Android |
| Navigateur (Mac, Linux, Windows, iPad, iPhone) | Pyodide, dans la page | Web Serial ou WebUSB, si le navigateur les a |

## Commandes

`call(nom, json) -> json`. La réponse est `{"ok": valeur}` ou
`{"error": "phrase déjà traduite, à afficher telle quelle"}`.

| Commande | Paramètres | Rend |
|---|---|---|
| `info` | | `version, language, dives` |
| `dives` | | liste, la plus récente d'abord |
| `dive` | `uid` | plongée complète : `form` (avec `usual`, pressions à proposer quand on en saisit une, et `weight_hint`), `position, cards, tables, profile, series, tissues, time_at_depth, limits` |
| `save` | `uid, fields` | la plongée relue ; champs : `site buddy notes rating(0-5) training dive_number(0=auto) tank_volume pressure_start pressure_end` ; une pression à 0 est inconnue, et la consommation n'est pas calculée. Aussi `visibility` et `weight` (-1 efface), `suit`, `drift` (vide, `none light medium strong`), `species`, `exercises`. Si la plongée est `manual` : `started_at` (ISO), `max_depth`, `duration` (s), `temp_min` (-10 efface) |
| `save_many` | `uids, fields` | mêmes champs pour plusieurs plongées : `message` |
| `add_dive` | `started_at, max_depth, duration, temp_min, salinity (salt, fresh), site, buddy, training` | l'identifiant d'une plongée faite sans ordinateur |
| `hide` / `hidden` / `restore` | `uid` / / `serial, fingerprint` | masquage |
| `join` / `separate` | `uids` / `uid` | réunion de deux enregistrements |
| `suggestions` | | `site: [...], buddy: [...]` |
| `sites` / `position` / `set_position` | / `site` / `site, lat, lon` | positions |
| `overview` | | statistiques |
| `history` | | `memories` (`text, uid, date`), `reminders` (`key, text, late`), `next`, `milestones` (`title, uid, site, date`), `years` |
| `review` | `year` | bilan : `facts, places, people, months` |
| `draw_year` | `year, widths` | le bilan en traits, comme `draw_sheet` |
| `groups` | | `buddies` et `sites` : `name, count, count_text, last` |
| `group` | `kind` (`buddy`, `site`), `label` | `name, facts, months, others, position, dives` |
| `diver` / `set_diver` | / `values` | `values` (`level, level_date, medical_until, licence_until, gear_until`), `deadlines` (`key, label, text, late`), `exercises` |
| `is_newer` | `version` | vrai si cette version publiée est plus récente |
| `settings` / `set_settings` | / `values` | réglages |
| `designs` | | styles de fiche : `[nom, titre]` |
| `draw_sheet` | `uid, design, speed, map, widths` | la fiche, en traits à dessiner sur un canvas : `width, height` (mm), `marks, placed, zone`. Si `zone` est rempli, la page pose cette question à OpenStreetMap, appelle `save_zone`, puis redemande la fiche |
| `save_zone` | `lat, lon, content` | range les alentours d'un site |
| `import_csv` | `text` | `message, added, errors` |
| `demo` / `clear_demo` | | plongées inventées |
| `sync_find` | | cherche le dépôt avec la clé seule ; suite par `sync_step`, fin : `repository` |
| `sync_start` / `sync_step` | `repository` / `status, body` | voir plus bas |
| `sync_forget` | | à appeler quand on change de dépôt |

Les couples de `series` sont `[seconde, valeur]`. `cards` : `key, label, value,
hint, tone` (`warn`, `good`, `muted` ou vide).

## Synchronisation

`sync_start` rend `{"done": false, method, url, body}`. La page envoie cette
requête avec l'en-tête `Authorization: Bearer <clé>` et **`cache: "no-store"`**,
puis passe `status` et le corps JSON à `sync_step`, jusqu'à `{"done": true,
message, changed, conflicts}`. Réseau absent : `status` vaut 0. La clé reste
dans la page ou l'application : Python ne la voit jamais. Elle ne part que vers
`https://api.github.com`.

## Lecture de l'ordinateur

`mobile.read_computer(link, full, progress)` bloque jusqu'à la fin. `link` a les
méthodes `open()`, `close()`, `purge()`, `write(bytes)` et
`read(size, timeout_ms)`, qui rend au plus `size` octets, ou rien si le délai
passe. Réglages : 115200 bauds, 8 bits, parité **paire**, 1 stop, DTR et RTS
relâchés.

## Pont Android

L'application expose `window.ThermoclineAndroid` :

- `call(id, nom, json)` et `readComputer(id, full)` rendent la main aussitôt ;
  la réponse arrive par `window.thermoclineReply(id, json)` (json : texte) ;
- l'avancement arrive par `window.thermoclineProgress(texte)` ;
- un câble branché est annoncé par `window.thermoclineCable(true|false)` ;
- `getSecret(nom)` / `setSecret(nom, valeur)` gardent la clé d'accès ;
- `pasteKey()` rend la clé GitHub copiée, et seulement elle ;
- `fullscreen(mode)` masque ou rend les barres du système ;
- `deliverImage(id, nom, base64, partager)` range une image dans la galerie, ou
  ouvre le partage d'Android.

Toutes les commandes Python passent par un seul et même fil.
