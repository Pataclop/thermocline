# Journal des versions · Changelog

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## 1.6.0

### Français

- **Historique** : « il y a un an… », caps franchis, et le bilan de chaque année avec une
  image à partager.
- **Binômes et sites** : une page pour chacun, avec les plongées, la dernière sortie, et la
  température et la visibilité selon le mois.
- **Conditions** : visibilité, courant, lestage, combinaison, espèces vues et exercices
  validés. Le dernier lestage dans la même eau est rappelé.
- **Formation** : niveau, certificat médical, licence et révision du matériel, avec un
  rappel quand une date approche.
- **Ajouter une plongée** faite sans ordinateur, et **modifier plusieurs plongées** à la fois.
- **Image à partager** de la fiche d'une plongée, sur l'ordinateur aussi.
- **Nouvelle version** : l'application prévient quand il y en a une.
- **Changé** : une pression qui n'a pas été saisie compte comme inconnue. Les
  consommations calculées avec des valeurs supposées disparaissent.

### English

- **History**: “one year ago…”, milestones, and each year in review with an image to share.
- **Buddies and sites**: a page for each, with dives, last outing, and temperature and
  visibility by month.
- **Conditions**: visibility, current, weights, suit, species seen and exercises completed.
  The weight last used in the same water is recalled.
- **Training**: level, medical certificate, licence and gear service, with a reminder when
  a date is near.
- **Add a dive** made without a computer, and **edit several dives** at once.
- **Image to share** of a dive sheet, now on the computer too.
- **New version**: the app tells you when there is one.
- **Changed**: a pressure that was never entered counts as unknown. Consumption figures
  based on assumed values are gone.

## 1.5.0

### Français

- **Pression inconnue** : une case « Je ne sais pas » pour la pression de départ et pour
  celle de fin. La consommation et la courbe de pression de cette plongée ne sont alors
  pas calculées, et elle ne compte pas dans la courbe de consommation des statistiques.

### English

- **Unknown pressure**: an “I don't know” box for the start and the end pressure. The
  consumption and pressure curve of that dive are then not computed, and it is left out of
  the consumption chart in the statistics.

## 1.4.0

### Français

- **Synchronisation guidée** : l'application mène pas à pas, avec des pages GitHub déjà
  remplies. Il suffit ensuite de coller la clé, elle trouve le carnet toute seule.
- **Corrigé** : sur Android, la courbe en plein écran pouvait se refermer aussitôt.

### English

- **Guided sync setup**: the app leads you step by step, with GitHub pages already filled
  in. Then just paste the key, and it finds the logbook by itself.
- **Fixed**: on Android, the full screen chart could close at once.

## 1.3.0

### Français

- **Fiche en image** sur le téléphone, la tablette et la page web : les six designs de
  l'impression, avec le globe, la carte du site et la vitesse de remontée au choix. À
  partager, ou à enregistrer dans la galerie.
- **Courbe en plein écran** : elle occupe tout l'écran quand on tourne le téléphone, et
  se zoome avec deux doigts.
- **Vitesse de remontée** sur la même courbe que la profondeur, en option.
- Une profondeur ou une durée inconnue s'affiche « - » et ne fausse plus les moyennes :
  on peut ajouter au carnet des plongées faites sans ordinateur.
- **Corrigé** : en anglais, la température de la fiche Lagon n'avait pas sa couleur.

### English

- **Dive sheet as an image** on phones, tablets and the web page: the six print designs,
  with the globe, the site map and the ascent rate if wanted. Share it, or save it to
  the gallery.
- **Full screen chart**: it fills the screen when the phone is turned, and zooms with
  two fingers.
- **Ascent rate** on the same chart as the depth, as an option.
- An unknown depth or duration shows as "-" and no longer skews the averages, so dives
  made without a computer can be added to the logbook.
- **Fixed**: in English, the temperature on the Lagoon sheet had lost its colour.

## 1.2.1

### Français

- **Corrigé** : sur Android, la lecture de l'ordinateur de plongée s'arrêtait aussitôt
  sur une erreur.
- **Corrigé** : les statistiques du téléphone comptaient les fosses et les piscines.

### English

- **Fixed**: on Android, reading the dive computer stopped at once with an error.
- **Fixed**: the phone's statistics counted pool and pit training.

## 1.2.0

### Français

- **Synchronisation** facultative du carnet entre l'ordinateur, le téléphone et la
  tablette, par un dépôt GitHub privé qui vous appartient
  (**Paramètres › Synchronisation**). Automatique à l'ouverture, après une modification
  et en quittant, ou d'un clic sur « Synchroniser ». Les commentaires écrits sur deux
  appareils sont tous les deux gardés, et la clé d'accès va dans le coffre du système.
- **Application Android**, qui lit aussi l'ordinateur de plongée par câble, et
  **[page web](https://pataclop.github.io/thermocline/)** pour tous les autres
  appareils. Sur iPad et iPhone, le carnet est synchronisé, mais la lecture par câble
  n'est pas possible.
- Les fonds de carte des sites placés sur un autre appareil se téléchargent tout seuls.
- **Impression d'une plongée** (`Ctrl+P`) : six designs en couleur (Aquarelle, Lagon,
  Abysses, Rétro, Marée, Grand bleu) et une fiche classique en noir sur blanc, avec les
  valeurs importantes et les courbes de profondeur, de température et de vitesse de remontée. A5 réduit
  (13,2 × 19 cm) par défaut, A6, A5 et A4 au choix, sur papier ou en PDF, plusieurs fiches par feuille
  si on veut, avec une place libre pour le tampon.
- Sur les fiches en couleur, la courbe de profondeur prend la couleur de la
  température, et un **globe** et une **carte** des alentours s'ajoutent quand la
  position du site est connue. Vitesse de remontée et carte se décochent.
- **Placer un site sur une carte** OpenStreetMap, d'un clic, depuis le carnet ou
  l'aperçu avant impression.
- La note d'une plongée va de 1 à 5, ou reste « non renseignée ».
- **Numéro de plongée** personnel, facultatif, affiché et imprimé.
- **Joindre** des enregistrements coupés par une remontée en surface en une
  seule plongée, par clic droit ; réversible.
- **Entraînements** (fosse, piscine…) gardés dans le carnet sans être comptés comme des
  plongées : numéro à décimale (6.1), hors statistiques.
- **Corrigé** : enregistrer une note ne fait plus passer le bloc supposé pour un
  bloc saisi.

### English

- Optional **synchronisation** of the logbook between computer, phone and tablet,
  through a private GitHub repository that belongs to you (**Settings › Sync**).
  Automatic on opening, after a change and on quitting, or with a click on
  "Synchronise". Comments written on two devices are both kept, and the access token
  goes into the system's credential store.
- **Android application**, which also reads the dive computer over a cable, and a
  **[web page](https://pataclop.github.io/thermocline/)** for every other device. On
  iPad and iPhone the logbook is synchronised, but cable reading is not possible.
- Maps of sites placed on another device are downloaded on their own.
- **Print a dive** (`Ctrl+P`): six colour designs (Watercolour, Lagoon, Abyss, Retro,
  Tide, Big blue) and a classic black-on-white sheet, with the key figures and
  the depth, temperature and ascent rate curves. Small A5
  (13.2 × 19 cm) by default, A6, A5 and A4 available, on paper
  or as a PDF, several sheets per page if wanted, with room for a stamp.
- On colour sheets the depth curve is tinted by temperature, and a **globe** and a
  **map** of the surroundings appear when the position of the site is known. Ascent
  rate and map can be switched off.
- **Place a site on a map** (OpenStreetMap) with one click, from the logbook or the
  print preview.
- A dive is rated from 1 to 5, or left "not rated".
- Optional personal **dive number**, shown and printed.
- **Join** recordings split by a trip to the surface into a single dive, by
  right-click; reversible.
- **Training dives** (pit, pool…) stay in the logbook without counting as dives: decimal
  number (6.1), not in the statistics.
- **Fixed**: saving a note no longer marks the assumed tank as entered.

## 1.1.0

### Français

**Tous les ordinateurs Mares, pas seulement le Quad.** Vingt-deux modèles
répartis en trois familles de protocole :

- **IconHD** — Quad, Quad Air, Puck Pro, Puck 2, Matrix, Nemo Wide 2,
  Icon HD, Icon AIR : lecture directe de la mémoire flash ;
- **Smart** — Smart, Smart Air, Smart Apnea : même mémoire, mais le type de
  plongée et le nombre d'échantillons sont rangés à l'autre bout de l'en-tête,
  et la géométrie dépend du mode ;
- **Genius / Sirius** — Genius, Horizon, Sirius, Sirius L, **Quad Ci**,
  **Quad2**, Puck 4, Puck Air 2 : plus de lecture de mémoire du tout, un
  protocole par objets numérotés avec profils à enregistrements typés et CRC.

**Menu Paramètres** (`Ctrl+,`), six volets :

- **Interface** — langue, thème clair ou sombre, taille du texte, onglet
  d'ouverture, mémoire de la fenêtre ;
- **Ordinateur** — modèle forcé, port série, et surtout les délais : temps
  d'attente, nombre de tentatives, pause entre deux essais, pause à
  l'ouverture, taille des paquets, vitesse, lignes DTR/RTS. C'est ce qu'on
  règle quand un ordinateur reste muet ou se bloque en cours d'import ;
- **Bloc** — volume et pressions par défaut, appliqués aux plongées importées
  ensuite ;
- **Analyse** — facteur de gradient, vitesse de remontée maximale, seuils
  ppO2, bande et durée du palier, lissage des vitesses ;
- **Données** — emplacement de la base et du dossier d'export ;
- **Diagnostic** — versions, chemins et ports, à copier dans une demande
  d'aide.

**Ajouté**

- Interface, ligne de commande et messages d'erreur en **français et en
  anglais**, choisis automatiquement d'après la langue du système.
- **Intégration d'air** : sur les modèles qui la mesurent, la pression du bloc
  est lue depuis l'ordinateur et la fiche indique « mesuré » au lieu de
  « supposé ».
- **Trimix** et **recycleur semi-fermé** reconnus (famille Genius).
- **Mode portable** : un fichier `portable.txt` posé à côté de l'application
  range la base et les réglages au même endroit — pratique sur clé USB ou sur
  un poste où le dossier personnel est verrouillé.
- **Test de connexion** dans les paramètres : vérifie câble, pilote et modèle
  sans rien écrire en base.
- Aide **« Brancher mon ordinateur »** et fenêtre de diagnostic.
- Thème clair.
- Mode démonstration paramétrable : Quad, Puck Pro, Smart, Quad Air, Quad2 ou
  Sirius.
- Exécutables Windows, macOS (Apple Silicon et Intel) et Linux publiés à
  chaque version.
- Commandes `thermocline models` et `thermocline diagnostic`.

**Modifié**

- Le projet s'appelle **Thermocline** ; le paquet Python passe de `maresquad`
  à `thermocline`. Un carnet laissé dans `~/.maresquad` est repris
  automatiquement au premier démarrage.
- Les seuils d'analyse ne sont plus figés dans le code.
- Le protocole série lit ses délais dans les réglages.
- Messages d'erreur de connexion complétés par le conseil correspondant au
  système (groupe `dialout` sous Linux, pilote CP210x sous macOS,
  Gestionnaire de périphériques sous Windows).

### English

**Every Mares dive computer, not just the Quad.** Twenty-two models across
three protocol families: **IconHD** (flash memory read), **Smart** (same
memory, header laid out differently) and **Genius / Sirius** (object protocol,
which covers the **Quad Ci** and **Quad2**).

**Added**

- A **Settings** dialog (`Ctrl+,`) with six panes: interface, dive computer
  (model, port and all the timings you reach for when a computer answers
  poorly), tank defaults, analysis thresholds, data locations and diagnostics.
- **French and English** throughout — interface, command line and error
  messages — picked from the system language.
- **Air integration**: tank pressure read from the computer where it is
  measured, shown as "measured" rather than "assumed".
- **Trimix** and **semi-closed rebreather** modes (Genius family).
- **Portable mode** via a `portable.txt` file next to the application.
- **Connection test** in the settings, a **"Connecting my dive computer"**
  help page and a **diagnostics** window.
- Light theme, configurable demo model.
- Windows, macOS (Apple Silicon and Intel) and Linux executables built for
  every release.

**Changed**

- The project is now called **Thermocline**; the Python package moved from
  `maresquad` to `thermocline`. An existing logbook in `~/.maresquad` is
  picked up automatically on first start.
- Analysis thresholds and serial timings are settings, no longer constants.

## 1.0.0

Première version : import USB depuis un Mares Quad, base SQLite, profil,
analyses, oxygène et tissus, statistiques du carnet, plongées masquées,
exports CSV.

First release: USB import from a Mares Quad, SQLite database, profile,
analysis, oxygen and tissues, logbook statistics, hidden dives, CSV exports.
