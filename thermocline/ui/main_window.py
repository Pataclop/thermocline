"""Fenetre principale: liste des plongees, profil, analyses et statistiques."""

from __future__ import annotations

import csv
import datetime as _dt
import html
import logging
import re
import time

from PyQt6 import QtCore, QtGui, QtWidgets

from .. import (
    __version__,
    analytics,
    config,
    dates,
    history,
    places,
    report,
    sheet,
    updates,
)
from ..analytics import DiveStats, Overview, pretty_duration
from ..csv_import import CsvFormatError, annotate_known, import_rows, parse_csv_file
from ..i18n import T, count_label
from ..models import Dive, Sample
from ..storage import Database, DiveSummary, ImportResult
from ..sync import SyncResult
from ..transport import list_serial_ports
from . import theme
from .dialogs import (
    BulkEditDialog,
    CsvImportDialog,
    HiddenDivesDialog,
    ImageDialog,
    ManualDiveDialog,
    measure_spins,
    moment_edit,
    optional_spin,
    suits,
    year_image,
)
from .history_tabs import DiverPage, GroupsPage, HistoryPage
from .place_dialog import PlaceDialog, ZoneFiller
from .plots import (
    SPEED_HISTOGRAM_TOOLTIP,
    TEMP_DEPTH_TOOLTIP,
    TIME_AT_DEPTH_TOOLTIP,
    BarPanel,
    CategoryBarPanel,
    EadPlot,
    GasPressurePlot,
    NavigatorPlot,
    OxygenLoadPlot,
    PpO2Plot,
    ProfilePlot,
    RatePlot,
    ScatterPanel,
    TissueBarPanel,
    TissueLoadPlot,
    TrendPanel,
    ZoomBar,
    sync_cursors,
)
from .printing import PrintableDive, PrintDialog
from .settings_dialog import SettingsDialog
from .widgets import CardRow, KeyValueTable, PressureField, SectionTitle, scrollable
from .workers import ImportWorker, SyncWorker, UpdateWorker, let_go

log = logging.getLogger(__name__)

SORT_ROLE = QtCore.Qt.ItemDataRole.UserRole + 1
UID_ROLE = QtCore.Qt.ItemDataRole.UserRole + 2

LOGBOOK_TAB = 5
MEASURES = ("started_at", "max_depth", "duration", "temp_min")
"""Modifiables seulement pour une plongee saisie a la main."""

COLUMNS: tuple[tuple[str, str], ...] = (
    ("number", "N°"),
    ("date", "Date"),
    ("duration", "Durée"),
    ("max_depth", "Max"),
    ("temp", "Temp."),
    ("gas", "Gaz"),
    ("site", "Site"),
)

#: Largeur initiale de chaque colonne, en pixels. La derniere est elastique.
COLUMN_WIDTHS: tuple[int, ...] = (34, 98, 52, 48, 46, 78, 130)

#: Rythme de la synchronisation automatique, en millisecondes.
SYNC_START_MS = 1_500
SYNC_DELAY_MS = 5_000
"""Apres une saisie: le temps de finir la suivante."""
SYNC_RETRY_MS = 300_000
SYNC_CLOSE_S = 4.0
"""Dernier envoi, fenetre deja fermee."""

CONNECTION_HELP = """<b>Brancher un ordinateur Mares</b><br><br>
1. Clipsez le câble USB Mares sur les contacts au dos de l'ordinateur.<br>
2. Réveillez l'ordinateur en appuyant sur un bouton, et mettez-le en mode
   transfert de données si votre modèle le demande.<br>
3. Choisissez le port dans la barre d'outils — un <b>*</b> signale un
   convertisseur USB-série reconnu — puis cliquez sur
   <b>Importer les plongées</b>.<br><br>
<b>Rien ne se passe ?</b><br>
• Installez le pilote du convertisseur (FTDI, CP210x, CH340 selon le câble).<br>
• Fermez tout autre logiciel qui pourrait tenir le port.<br>
• Les modèles Sirius, Puck 4 et Puck Air 2 ne parlent qu'en Bluetooth : ils ne
  sont pas lisibles par câble.<br>
• Augmentez le délai d'attente dans <b>Paramètres › Ordinateur</b>.<br>
• <b>Aide › Diagnostic</b> résume ce que voit l'application."""

ABOUT_TEXT = """<b>Thermocline {version}</b><br><br>
Carnet de plongée local pour les ordinateurs Mares.<br>
Tout reste sur cette machine, sauf si vous activez la synchronisation avec
votre propre dépôt GitHub privé.<br><br>
Le décodage des données dérive de <b>libdivecomputer</b> (LGPL 2.1) ;
ce projet est distribué sous la même licence.<br><br>
Les calculs de saturation sont <b>indicatifs</b> et ne doivent jamais servir
à planifier une plongée."""

DECO_DISCLAIMER = (
    "Modèle Bühlmann ZH-L16C rejoué à titre indicatif sur un profil déjà "
    "réalisé. Ce n'est pas l'algorithme de l'ordinateur Mares, et cela ne doit "
    "jamais servir à planifier une plongée."
)


def _or_unknown(value: float | None, unknown: float) -> float:
    return unknown if value is None else value


class DiveTableModel(QtCore.QAbstractTableModel):
    """Liste des plongees, en lecture seule."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[DiveSummary] = []

    def set_rows(self, rows: list[DiveSummary]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    @property
    def rows(self) -> list[DiveSummary]:
        return self._rows

    def uids(self) -> set[str]:
        return {row.uid for row in self._rows}

    def summary_at(self, row: int) -> DiveSummary | None:
        return self._rows[row] if 0 <= row < len(self._rows) else None

    # -- API Qt -------------------------------------------------------------

    def rowCount(self, parent: QtCore.QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent and parent.isValid() else len(self._rows)

    def columnCount(self, parent: QtCore.QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent and parent.isValid() else len(COLUMNS)

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: QtCore.Qt.Orientation,
        role: int = QtCore.Qt.ItemDataRole.DisplayRole,
    ):
        if (
            orientation is QtCore.Qt.Orientation.Horizontal
            and role == QtCore.Qt.ItemDataRole.DisplayRole
        ):
            return T(COLUMNS[section][1])
        return None

    def data(self, index: QtCore.QModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        key = COLUMNS[index.column()][0]

        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return self._display(row, key)
        if role == SORT_ROLE:
            return self._sort_value(row, key)
        if role == UID_ROLE:
            return row.uid
        if role == QtCore.Qt.ItemDataRole.TextAlignmentRole:
            if key in ("number", "duration", "max_depth", "temp"):
                return int(
                    QtCore.Qt.AlignmentFlag.AlignRight
                    | QtCore.Qt.AlignmentFlag.AlignVCenter
                )
            return int(
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter
            )
        if (
            role == QtCore.Qt.ItemDataRole.ForegroundRole
            and key == "max_depth"
            and row.max_depth >= 40
        ):
            return QtGui.QColor(theme.WARN)
        if role == QtCore.Qt.ItemDataRole.ToolTipRole:
            bits = [dates.long_datetime(row.started_at)]
            if row.site:
                bits.append(T("Site : {site}").format(site=row.site))
            if row.buddy:
                bits.append(T("Binôme : {buddy}").format(buddy=row.buddy))
            if row.notes:
                bits.append(row.notes)
            return "\n".join(bits)
        return None

    @staticmethod
    def _display(row: DiveSummary, key: str) -> str:
        match key:
            case "number":
                return row.number_text
            case "date":
                return f"{row.started_at:%d/%m/%y %H:%M}"  # i18n: skip
            case "duration":
                return row.duration_label
            case "max_depth":
                return f"{row.max_depth:.1f}" if row.max_depth else "-"  # i18n: skip
            case "temp":
                return f"{row.temp_min:.0f}°" if row.temp_min is not None else "-"  # i18n: skip
            case "gas":
                return row.gas_label
            case _:
                return row.site or "-"

    @staticmethod
    def _sort_value(row: DiveSummary, key: str):
        match key:
            case "number":
                return row.number + row.fraction / 1000
            case "date":
                return row.started_at.timestamp()
            case "duration":
                return row.duration
            case "max_depth":
                return row.max_depth
            case "temp":
                return row.temp_min if row.temp_min is not None else 99.0
            case "gas":
                return row.gas_label
            case _:
                return row.site.lower()


class DiveFilterModel(QtCore.QSortFilterProxyModel):
    """Filtre texte libre sur le site, le binome, les notes et la date."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self._needle = ""

    def set_needle(self, text: str) -> None:
        self._needle = text.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(  # noqa: N802
        self, source_row: int, source_parent: QtCore.QModelIndex
    ) -> bool:
        if not self._needle:
            return True
        model = self.sourceModel()
        assert isinstance(model, DiveTableModel)
        row = model.summary_at(source_row)
        if row is None:
            return False
        haystack = " ".join(
            [
                row.site,
                row.buddy,
                row.notes,
                row.species,
                row.exercises,
                row.gas_label,
                row.mode.label,
                f"{row.started_at:%d/%m/%Y}",  # i18n: skip
            ]
        ).lower()
        return self._needle in haystack


class MainWindow(QtWidgets.QMainWindow):
    """Fenetre unique de l'application."""

    def __init__(
        self,
        db: Database,
        demo: bool = False,
        settings: config.Settings | None = None,
    ) -> None:
        super().__init__()
        self.db = db
        self.settings = settings or config.settings()
        self.worker: ImportWorker | None = None
        self.sync_worker: SyncWorker | None = None
        self._sync_manual = False
        self._sync_pending = False
        self._sync_stopped = False
        self._import_waiting: bool | None = None
        self._form_uid = ""
        self._form_filled: dict[str, object] = {}
        self._keep_typed = False
        self._shown_position: tuple[float, float] | None = None
        self._closed = False
        self._new_version = ""
        self._update_worker: UpdateWorker | None = None
        self.current: DiveSummary | None = None
        self.current_dive: Dive | None = None
        self.current_stats: DiveStats | None = None
        self._splitter_sized = False
        self._syncing_range = False

        self.setWindowTitle(T("Thermocline — carnet de plongée"))
        self.resize(1560, 940)

        self._build_menus()
        self._build_toolbar(demo)
        self._build_central()
        self._build_statusbar()
        self._restore_geometry()
        self.tabs.setCurrentIndex(self.settings.start_tab)
        self.gf_spin.setValue(self.settings.gradient_factor)
        self.reload()

        self.zones = ZoneFiller(self)
        self._sync_timer = QtCore.QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(lambda: self.start_sync())
        self._reload_timer = QtCore.QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(500)
        self._reload_timer.timeout.connect(self._reload_after_sync)
        if self.settings.sync_repository:
            self._sync_timer.start(SYNC_START_MS)

    # -- construction -------------------------------------------------------

    def _build_menus(self) -> None:
        """Barre de menus: tout est aussi accessible depuis la barre d'outils."""
        bar = self.menuBar()

        carnet = bar.addMenu(T("&Carnet"))
        self._action(carnet, T("Importer les plongées"), lambda: self.start_import(),
                     shortcut="Ctrl+I")
        self._action(carnet, T("Tout relire"), lambda: self.start_import(full=True))
        carnet.addSeparator()
        self._action(carnet, T("Ajouter une plongée…"), self.add_dive, shortcut="Ctrl+N")
        self._action(carnet, T("Importer un CSV…"), self.import_csv)
        self._action(carnet, T("Exporter le carnet…"), self.export_csv, shortcut="Ctrl+E")
        self._action(carnet, T("Exporter le profil…"), self.export_profile_csv)
        carnet.addSeparator()
        self._action(carnet, T("Imprimer…"), lambda: self.print_dives(), shortcut="Ctrl+P")
        carnet.addSeparator()
        self._action(carnet, T("Synchroniser"), lambda: self.start_sync(manual=True))
        carnet.addSeparator()
        self._action(carnet, T("Quitter"), self.close, shortcut="Ctrl+Q")

        outils = bar.addMenu(T("&Outils"))
        self._action(outils, T("Plongées masquées…"), self.open_hidden_dialog)
        self._action(outils, T("Rafraîchir les ports série"), self.refresh_ports,
                     shortcut="F5")
        outils.addSeparator()
        self._action(outils, T("Paramètres…"), self.open_settings, shortcut="Ctrl+,")

        aide = bar.addMenu(T("&Aide"))
        self._action(aide, T("Brancher mon ordinateur…"), self.show_connection_help)
        self._action(aide, T("Diagnostic…"), self.show_diagnostic)
        aide.addSeparator()
        self._action(aide, T("À propos de Thermocline"), self.show_about)

    def _action(
        self,
        menu: QtWidgets.QMenu,
        label: str,
        slot,
        shortcut: str = "",
    ) -> QtGui.QAction:
        action = QtGui.QAction(label, self)
        if shortcut:
            action.setShortcut(QtGui.QKeySequence(shortcut))
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    def _build_toolbar(self, demo: bool) -> None:
        bar = QtWidgets.QToolBar(T("Actions"))
        bar.setMovable(False)
        self.addToolBar(bar)

        bar.addWidget(QtWidgets.QLabel(T("Port  ")))
        self.port_combo = QtWidgets.QComboBox()
        # Etroit, pour que « Paramètres » reste visible; la liste, elle, s'ouvre en grand.
        self.port_combo.setFixedWidth(150)
        self.port_combo.view().setMinimumWidth(320)
        self.port_combo.currentTextChanged.connect(self.port_combo.setToolTip)
        bar.addWidget(self.port_combo)

        refresh = QtGui.QAction(T("Rafraîchir"), self)
        refresh.setToolTip(T("Relire la liste des ports série"))
        refresh.triggered.connect(self.refresh_ports)
        bar.addAction(refresh)
        bar.addSeparator()

        self.import_button = QtWidgets.QPushButton(T("Importer les plongées"))
        self.import_button.setObjectName("primary")
        self.import_button.clicked.connect(lambda: self.start_import(full=False))
        bar.addWidget(self.import_button)

        self.full_button = QtWidgets.QPushButton(T("Tout relire"))
        self.full_button.setToolTip(
            T("Relit tout l'historique de l'ordinateur, sans s'arrêter à la "
            "dernière plongée connue")
        )
        self.full_button.clicked.connect(lambda: self.start_import(full=True))
        bar.addWidget(self.full_button)

        self.demo_check = QtWidgets.QCheckBox(T("Mode démo"))
        self.demo_check.setToolTip(T("Importe des plongées simulées, sans ordinateur branché"))
        self.demo_check.setChecked(demo)
        bar.addWidget(self.demo_check)

        bar.addSeparator()

        import_csv_button = QtWidgets.QPushButton(T("Importer un CSV…"))
        import_csv_button.setToolTip(
            T("Ajouter des plongées depuis un carnet CSV (le format d'« Exporter le "
            "carnet », ou compatible) ; vous choisissez ensuite lesquelles importer")
        )
        import_csv_button.clicked.connect(self.import_csv)
        bar.addWidget(import_csv_button)

        self.sync_button = QtWidgets.QPushButton(T("Synchroniser"))
        self.sync_button.setToolTip(
            T("Échange les plongées et les notes avec vos autres appareils, à travers "
              "votre dépôt GitHub privé")
        )
        self.sync_button.clicked.connect(lambda: self.start_sync(manual=True))
        bar.addWidget(self.sync_button)

        spacer = QtWidgets.QWidget()
        # Sans fond transparent, l'espaceur se peint comme un champ vide.
        spacer.setObjectName("toolbarSpacer")
        spacer.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred
        )
        bar.addWidget(spacer)

        export = QtWidgets.QPushButton(T("Exporter le carnet"))
        export.setToolTip(T("Une ligne par plongée, au format CSV"))
        export.clicked.connect(self.export_csv)
        bar.addWidget(export)

        self.hidden_button = QtWidgets.QPushButton(T("Masquées"))
        self.hidden_button.setToolTip(
            T("Consulter les plongées masquées et les rendre à nouveau importables")
        )
        self.hidden_button.clicked.connect(self.open_hidden_dialog)
        bar.addWidget(self.hidden_button)

        profile_export = QtWidgets.QPushButton(T("Exporter le profil"))
        profile_export.setToolTip(
            T("Toutes les séries calculées de la plongée affichée, au format CSV")
        )
        profile_export.clicked.connect(self.export_profile_csv)
        bar.addWidget(profile_export)

        print_button = QtWidgets.QPushButton(T("Imprimer"))
        print_button.setToolTip(
            T("Imprimer la fiche de la plongée sélectionnée, en noir sur blanc "
            "(A6, A5 ou A4)")
        )
        print_button.clicked.connect(lambda: self.print_dives())
        bar.addWidget(print_button)

        settings_button = QtWidgets.QPushButton(T("Paramètres"))
        settings_button.setToolTip(
            T("Langue, modèle d'ordinateur, délais de connexion, bloc, seuils…")
        )
        settings_button.clicked.connect(self.open_settings)
        bar.addWidget(settings_button)

        self.refresh_ports()

    def _build_central(self) -> None:
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.splitter.addWidget(self._build_list_panel())
        self.splitter.addWidget(self._build_tabs())
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.setCentralWidget(self.splitter)

    def showEvent(self, event: QtGui.QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        # La repartition n'est fiable qu'une fois la largeur reelle connue:
        # appliquee dans le constructeur, elle est renormalisee par Qt.
        if not self._splitter_sized:
            self._splitter_sized = True
            total = self.splitter.width()
            left = min(max(int(total * 0.3), 360), 520)
            self.splitter.setSizes([left, total - left])

    def _build_list_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 5, 10)
        layout.setSpacing(8)

        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(T("Filtrer : site, binôme, notes, date…"))
        self.search.setClearButtonEnabled(True)
        self.notice = QtWidgets.QLabel()
        self.notice.setObjectName("notice")
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.notice.linkActivated.connect(self._follow_notice)
        self.notice.hide()
        layout.addWidget(self.notice)
        layout.addWidget(self.search)

        self.model = DiveTableModel(self)
        self.proxy = DiveFilterModel(self)
        self.proxy.setSourceModel(self.model)
        self.search.textChanged.connect(self.proxy.set_needle)

        self.table = QtWidgets.QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(1, QtCore.Qt.SortOrder.DescendingOrder)
        self.table.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        header = self.table.horizontalHeader()
        # Largeurs fixees puis ajustables: en mode ResizeToContents la colonne
        # Site finissait hors du panneau.
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate(COLUMN_WIDTHS):
            header.resizeSection(column, width)
        header.setSectionResizeMode(
            len(COLUMNS) - 1, QtWidgets.QHeaderView.ResizeMode.Stretch
        )
        self.table.setTextElideMode(QtCore.Qt.TextElideMode.ElideRight)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollMode(
            QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.table.selectionModel().currentRowChanged.connect(self._on_row_changed)
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.table)

        add_button = QtWidgets.QPushButton(T("Ajouter une plongée…"))
        add_button.setToolTip(T("Pour une plongée faite sans ordinateur"))
        add_button.clicked.connect(self.add_dive)
        self.edit_button = QtWidgets.QPushButton(T("Modifier la sélection…"))
        self.edit_button.setToolTip(
            T("Sélectionnez plusieurs plongées avec Ctrl ou Maj, puis changez-les ensemble"))
        self.edit_button.clicked.connect(lambda: self.edit_dives(self._selected_summaries()))
        self.edit_button.setEnabled(False)
        self.table.selectionModel().selectionChanged.connect(
            lambda *_: self.edit_button.setEnabled(
                len(self.table.selectionModel().selectedRows()) > 1))
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(add_button)
        buttons.addWidget(self.edit_button)
        layout.addLayout(buttons)

        self.count_label = QtWidgets.QLabel()
        self.count_label.setObjectName("subtitle")
        layout.addWidget(self.count_label)
        return panel

    def _build_tabs(self) -> QtWidgets.QWidget:
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_profile_tab(), T("Profil"))
        self.tabs.addTab(self._build_analysis_tab(), T("Analyse"))
        self.tabs.addTab(self._build_oxygen_tab(), T("Oxygène et tissus"))
        self.tabs.addTab(self._build_details_tab(), T("Détails"))
        self.tabs.addTab(self._build_dashboard_tab(), T("Statistiques"))
        self.tabs.addTab(self._build_logbook_tab(), T("Carnet"))
        self.history_page = HistoryPage()
        self.history_page.opened.connect(self.open_dive)
        self.history_page.picture_wanted.connect(self.share_year)
        self.groups_page = GroupsPage()
        self.groups_page.opened.connect(self.open_dive)
        self.diver_page = DiverPage(self.db)
        self.diver_page.opened.connect(self.open_dive)
        self.diver_page.saved.connect(self._on_diver_saved)
        self.tabs.addTab(self.history_page, T("Historique"))
        self.tabs.addTab(self.groups_page, T("Binômes et sites"))
        self.tabs.addTab(self.diver_page, T("Formation"))

        # Un curseur de lecture commun a tous les graphiques temporels.
        self.time_panels = [
            self.profile_plot,
            self.rate_plot,
            self.pressure_plot,
            self.ppo2_plot,
            self.oxygen_plot,
            self.tissue_plot,
            self.ead_plot,
        ]
        sync_cursors(self.time_panels)
        return self.tabs

    # -- onglet Profil ------------------------------------------------------

    def _build_profile_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.dive_title = SectionTitle(T("Aucune plongée sélectionnée"), "")
        layout.addWidget(self.dive_title)

        self.dive_cards = CardRow(
            [
                ("max_depth", T("Prof. max")),
                ("duration", T("Durée")),
                ("avg_depth", T("Prof. moy")),
                ("temp", T("Temp. min")),
                ("ascent", T("Remontée max")),
                ("safety", T("Palier 3-6 m")),
            ]
        )
        layout.addWidget(self.dive_cards)

        self.dive_cards2 = CardRow(
            [
                ("gas", T("Mélange")),
                ("ppo2", T("ppO2 max")),
                ("cns", T("CNS")),
                ("otu", T("OTU")),
                ("ead", T("Prof. équiv. air")),
                ("sac", T("Conso.")),
            ]
        )
        layout.addWidget(self.dive_cards2)

        self.profile_plot = ProfilePlot()
        layout.addWidget(ZoomBar([self.profile_plot]))
        layout.addWidget(self.profile_plot, stretch=1)

        self.navigator = NavigatorPlot()
        self.navigator.setToolTip(
            T("Vue d'ensemble du profil : déplacez ou redimensionnez la fenêtre "
            "claire pour zoomer sur une phase de la plongée")
        )
        layout.addWidget(self.navigator)

        self.navigator.range_changed.connect(self._on_navigator_moved)
        self.profile_plot.item.sigXRangeChanged.connect(self._on_profile_range_changed)
        return page

    # -- onglet Analyse ----------------------------------------------------

    def _build_analysis_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.rate_plot = RatePlot()
        self.pressure_plot = GasPressurePlot()
        self.time_at_depth_plot = BarPanel(
            "", T("Temps (min)"), T("Profondeur (m)"), theme.DEPTH, horizontal=True, invert_y=True
        )
        self.speed_hist_plot = BarPanel("", T("Vitesse (m/min)"), T("Temps (min)"), theme.ASCENT)
        self.time_at_depth_plot.setToolTip(T(TIME_AT_DEPTH_TOOLTIP))
        self.speed_hist_plot.setToolTip(T(SPEED_HISTOGRAM_TOOLTIP))

        layout.addWidget(
            ZoomBar(
                [
                    self.rate_plot,
                    self.pressure_plot,
                    self.time_at_depth_plot,
                    self.speed_hist_plot,
                ],
                [self.rate_plot, self.pressure_plot],
            )
        )

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(self._titled(T("Vitesse verticale"), self.rate_plot), 0, 0)
        grid.addWidget(self._titled(T("Pression du bloc"), self.pressure_plot), 0, 1)
        grid.addWidget(
            self._titled(T("Temps par tranche de 3 m"), self.time_at_depth_plot), 1, 0
        )
        grid.addWidget(
            self._titled(T("Répartition des vitesses verticales"), self.speed_hist_plot), 1, 1
        )
        for index in (0, 1):
            grid.setRowStretch(index, 1)
            grid.setColumnStretch(index, 1)
        layout.addLayout(grid, stretch=1)
        return page

    # -- onglet Oxygene & tissus -------------------------------------------

    def _build_oxygen_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.ppo2_plot = PpO2Plot()
        self.oxygen_plot = OxygenLoadPlot()
        self.tissue_plot = TissueLoadPlot()
        self.ead_plot = EadPlot()
        self.tissue_bars = TissueBarPanel()

        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(
            ZoomBar(
                [
                    self.ppo2_plot,
                    self.oxygen_plot,
                    self.tissue_plot,
                    self.ead_plot,
                    self.tissue_bars,
                ],
                [self.ppo2_plot, self.oxygen_plot, self.tissue_plot, self.ead_plot],
            ),
            stretch=1,
        )
        controls.addWidget(QtWidgets.QLabel(T("Facteur de gradient")))
        self.gf_spin = QtWidgets.QSpinBox()
        self.gf_spin.setRange(30, 100)
        self.gf_spin.setValue(100)
        self.gf_spin.setSuffix(" %")
        self.gf_spin.setMinimumWidth(90)
        self.gf_spin.setToolTip(
            T("Marge appliquée aux M-values : 100 % = limites Bühlmann brutes, "
            "une valeur plus basse est plus conservatrice")
        )
        self.gf_spin.valueChanged.connect(self._on_gradient_factor_changed)
        controls.addWidget(self.gf_spin)
        layout.addLayout(controls)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(self._titled(T("Pression partielle d'oxygène"), self.ppo2_plot), 0, 0)
        grid.addWidget(self._titled(T("Charge CNS et OTU cumulées"), self.oxygen_plot), 0, 1)
        grid.addWidget(
            self._titled(T("Compartiment directeur et plafond"), self.tissue_plot), 1, 0
        )
        grid.addWidget(self._titled(T("Profondeur équivalente air"), self.ead_plot), 1, 1)
        grid.addWidget(
            self._titled(T("Charge des 16 compartiments à la sortie"), self.tissue_bars),
            2, 0, 1, 2,
        )
        for index in (0, 1, 2):
            grid.setRowStretch(index, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid, stretch=1)

        disclaimer = QtWidgets.QLabel(T(DECO_DISCLAIMER))
        disclaimer.setObjectName("subtitle")
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)
        return page

    # -- onglet Details ----------------------------------------------------

    def _build_details_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(page)
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setSpacing(10)

        self.profile_table = KeyValueTable()
        self.gas_table = KeyValueTable()
        self.device_table = KeyValueTable()
        self.temp_depth_plot = ScatterPanel(
            "", T("Profondeur (m)"), T("Température (°C)"), theme.TEMP
        )
        self.temp_depth_plot.setToolTip(T(TEMP_DEPTH_TOOLTIP))

        grid.addWidget(self._titled(T("Profondeur, durée, vitesses"), self.profile_table), 0, 0)
        grid.addWidget(self._titled(T("Gaz, oxygène, décompression"), self.gas_table), 0, 1)
        grid.addWidget(
            self._titled(T("Température en fonction de la profondeur"), self.temp_depth_plot),
            1, 0,
        )
        grid.addWidget(self._titled(T("Ordinateur et enregistrement"), self.device_table), 1, 1)
        grid.setRowStretch(0, 3)
        grid.setRowStretch(1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return page

    # -- onglet Statistiques ------------------------------------------------

    def _build_dashboard_tab(self) -> QtWidgets.QWidget:
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        self.overview_cards = CardRow(
            [
                ("dives", T("Plongées")),
                ("time", T("Temps immergé")),
                ("max_depth", T("Record")),
                ("avg_depth", T("Prof. moyenne")),
                ("avg_duration", T("Durée moyenne")),
                ("coldest", T("Eau la + froide")),
            ]
        )
        layout.addWidget(self.overview_cards)

        self.overview_cards2 = CardRow(
            [
                ("avg_max", T("Prof. max moyenne")),
                ("descent", T("Cumul descendu")),
                ("streak", T("Jours d'affilée")),
                ("rolling", T("Sur 12 mois")),
                ("sites", T("Sites visités")),
                ("last", T("Dernière sortie")),
            ]
        )
        layout.addWidget(self.overview_cards2)

        self.per_month_chart = CategoryBarPanel(T("Plongées par mois"), T("nombre"), theme.DEPTH)
        self.per_year_chart = CategoryBarPanel(T("Plongées par année"), T("nombre"), theme.GOOD)
        self.per_weekday_chart = CategoryBarPanel(T("Jour de la semaine"), T("nombre"), theme.PPO2)
        self.per_hour_chart = CategoryBarPanel(T("Heure de mise à l'eau"), T("nombre"), theme.TEMP)
        self.depth_distribution = CategoryBarPanel(
            T("Tranches de profondeur"), T("plongées"), theme.PPO2
        )
        self.duration_distribution = CategoryBarPanel(
            T("Tranches de durée"), T("plongées"), theme.ASCENT
        )
        self.sites_chart = CategoryBarPanel(
            T("Sites les plus plongés"), T("plongées"), theme.DEPTH, horizontal=True
        )

        self.depth_trend = TrendPanel(T("Profondeur maximale"), "m", theme.DEPTH, invert=True)
        self.avg_depth_trend = TrendPanel(
            T("Profondeur moyenne"), "m", theme.ACCENT, invert=True
        )
        self.duration_trend = TrendPanel(T("Durée des plongées"), "min", theme.GOOD)
        self.temp_trend = TrendPanel(T("Température minimale"), "°C", theme.TEMP)
        self.cumulative_trend = TrendPanel(T("Temps immergé cumulé"), T("heures"), theme.GOOD)
        self.cumulative_dives_trend = TrendPanel(
            T("Nombre de plongées cumulé"), T("plongées"), theme.DEPTH
        )
        self.rolling_trend = TrendPanel(
            T("Plongées sur 12 mois glissants"), T("plongées"), theme.PPO2
        )
        self.sac_trend = TrendPanel(T("Consommation (SAC)"), T("L/min"), theme.WARN)
        self.interval_chart = TrendPanel(
            T("Intervalles de surface (< 24 h)"), T("heures"), theme.TEMP
        )

        self.global_time_at_depth = BarPanel(
            "", T("Temps (min)"), T("Profondeur (m)"), theme.DEPTH, horizontal=True, invert_y=True
        )
        self.duration_depth_scatter = ScatterPanel(
            "", T("Durée (min)"), T("Profondeur max (m)"), theme.ACCENT, invert_y=True
        )

        charts = [
            self.per_month_chart,
            self.per_year_chart,
            self.depth_trend,
            self.avg_depth_trend,
            self.duration_trend,
            self.temp_trend,
            self.cumulative_trend,
            self.cumulative_dives_trend,
            self.rolling_trend,
            self.sac_trend,
            self.per_weekday_chart,
            self.per_hour_chart,
            self.depth_distribution,
            self.duration_distribution,
            self.duration_depth_scatter,
            self.interval_chart,
            self.sites_chart,
            self.global_time_at_depth,
        ]
        for chart in charts:
            chart.setMinimumHeight(210)
            chart.setMinimumWidth(230)
        layout.addWidget(ZoomBar(charts))

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(10)
        titles = {
            id(self.duration_depth_scatter): T("Durée en fonction de la profondeur maximale"),
            id(self.global_time_at_depth): T("Temps total par tranche de 3 m"),
        }
        for index, chart in enumerate(charts):
            row, column = divmod(index, 2)
            title = titles.get(id(chart))
            grid.addWidget(self._titled(title, chart) if title else chart, row, column)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        self.records_table = KeyValueTable()
        self.records_table.setMinimumHeight(300)
        records_box = QtWidgets.QGroupBox(T("Records et repères"))
        records_layout = QtWidgets.QVBoxLayout(records_box)
        records_layout.addWidget(self.records_table)
        layout.addWidget(records_box)
        return scrollable(content)

    # -- onglet Carnet ------------------------------------------------------

    def _build_logbook_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        form_box = QtWidgets.QGroupBox(T("Mes notes"))
        form = QtWidgets.QFormLayout(form_box)
        form.setSpacing(8)

        self.number_spin = QtWidgets.QSpinBox()
        self.number_spin.setRange(0, 99999)
        self.number_spin.setSpecialValueText(T("automatique"))
        self.number_spin.setToolTip(
            T("Votre numéro de plongée, affiché dans la liste et imprimé sur la "
            "fiche. Les plongées suivantes continuent à partir de lui. Sur "
            "« automatique », c'est le numéro qui suit la plongée précédente.")
        )
        self.site_edit = QtWidgets.QLineEdit()
        self.place_button = QtWidgets.QPushButton(T("Carte…"))
        self.place_button.setToolTip(
            T("Place le site sur une carte, pour l'imprimer sur la fiche. "
              "Demande une connexion à Internet.")
        )
        self.place_button.clicked.connect(self.place_current_site)
        site_row = QtWidgets.QHBoxLayout()
        site_row.addWidget(self.site_edit, stretch=1)
        site_row.addWidget(self.place_button)
        self.training_check = QtWidgets.QCheckBox(
            T("Entraînement : ne pas compter comme une plongée")
        )
        self.training_check.setToolTip(
            T("Reste dans la liste et s'imprime, avec un numéro à décimale (6.1), "
            "mais ne compte ni dans la numérotation ni dans les statistiques.")
        )
        self.training_check.toggled.connect(self.number_spin.setDisabled)
        self.site_edit.textEdited.connect(self._suggest_training)
        self.position_label = QtWidgets.QLabel()
        self.position_label.setObjectName("subtitle")
        self.position_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.site_edit.textChanged.connect(self._show_position)
        self.buddy_edit = QtWidgets.QLineEdit()
        self.rating_spin = QtWidgets.QSpinBox()
        self.rating_spin.setRange(0, 5)
        self.rating_spin.setSuffix(" / 5")
        self.rating_spin.setSpecialValueText(T("non renseignée"))
        self.rating_spin.setToolTip(T("De 1 à 5, ou rien si vous ne notez pas la plongée."))
        self.notes_edit = QtWidgets.QTextEdit()
        self.notes_edit.setMinimumHeight(160)

        self.tank_spin = QtWidgets.QDoubleSpinBox()
        self.tank_spin.setRange(0, 40)
        self.tank_spin.setDecimals(1)
        self.tank_spin.setSuffix(" L")
        self.start_spin = PressureField(lambda: self.settings.pressure_start)
        self.end_spin = PressureField(lambda: self.settings.pressure_end)

        form.addRow(T("Numéro"), self.number_spin)
        form.addRow(T("Site"), site_row)
        form.addRow("", self.position_label)
        form.addRow("", self.training_check)
        form.addRow(T("Binôme"), self.buddy_edit)
        form.addRow(T("Note"), self.rating_spin)
        form.addRow(T("Bloc"), self.tank_spin)
        form.addRow(T("Pression départ"), self.start_spin)
        form.addRow(T("Pression fin"), self.end_spin)
        form.addRow(T("Commentaire"), self.notes_edit)

        hint = QtWidgets.QLabel(
            T(
                "Quand l'ordinateur ne mesure pas la pression du bloc, saisir "
                "ici le bloc et les pressions permet de calculer la "
                "consommation ramenée à la surface et d'estimer la courbe de "
                "pression. Les modèles à intégration d'air remplissent ces "
                "champs tout seuls. Si vous ne connaissez pas une des "
                "pressions, cochez « Je ne sais pas » : rien n'est calculé."
            )
        )
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)
        form.addRow(hint)

        self.save_button = QtWidgets.QPushButton(T("Enregistrer"))
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self.save_annotations)
        form.addRow(self.save_button)

        history_box = QtWidgets.QGroupBox(T("Historique des imports"))
        history_layout = QtWidgets.QVBoxLayout(history_box)
        self.history_table = KeyValueTable()
        history_layout.addWidget(self.history_table)

        side = QtWidgets.QVBoxLayout()
        side.addWidget(self._build_measures_box())
        side.addWidget(self._build_conditions_box())
        side.addWidget(history_box, stretch=1)
        layout.addWidget(form_box, stretch=1)
        layout.addLayout(side, stretch=1)
        return page

    def _build_measures_box(self) -> QtWidgets.QWidget:
        """Mesures d'une plongee saisie a la main; un ordinateur a toujours raison."""
        self.measures_box = QtWidgets.QGroupBox(T("Plongée saisie à la main"))
        self.moment_edit = moment_edit()
        self.depth_spin, self.minutes_spin, self.temp_spin = measure_spins()
        form = QtWidgets.QFormLayout(self.measures_box)
        form.addRow(T("Date et heure"), self.moment_edit)
        form.addRow(T("Profondeur max"), self.depth_spin)
        form.addRow(T("Durée"), self.minutes_spin)
        form.addRow(T("Température au fond"), self.temp_spin)
        return self.measures_box

    def _build_conditions_box(self) -> QtWidgets.QWidget:
        box = QtWidgets.QGroupBox(T("Conditions"))
        self.visibility_spin = optional_spin(99, " m")
        self.drift_combo = QtWidgets.QComboBox()
        for value, label in (("", T("non noté")), ("none", T("aucun")), ("light", T("faible")),
                             ("medium", T("moyen")), ("strong", T("fort"))):
            self.drift_combo.addItem(label, value)
        self.weight_spin = optional_spin(40, " kg", 0.5, 1)
        self.weight_label = QtWidgets.QLabel()
        self.weight_label.setObjectName("subtitle")
        self.weight_label.setWordWrap(True)
        self.suit_combo = QtWidgets.QComboBox()
        self.suit_combo.setEditable(True)
        self.suit_combo.addItems(["", *suits()])
        self.species_edit = QtWidgets.QLineEdit()
        self.species_edit.setPlaceholderText(T("ex. poulpe, deux hippocampes…"))
        self.exercises_edit = QtWidgets.QLineEdit()
        self.exercises_edit.setPlaceholderText(T("ex. vidage de masque, assistance…"))
        form = QtWidgets.QFormLayout(box)
        form.addRow(T("Visibilité"), self.visibility_spin)
        form.addRow(T("Courant"), self.drift_combo)
        form.addRow(T("Lestage"), self.weight_spin)
        form.addRow("", self.weight_label)
        form.addRow(T("Combinaison"), self.suit_combo)
        form.addRow(T("Vu sous l'eau"), self.species_edit)
        form.addRow(T("Exercices validés"), self.exercises_edit)
        return box

    @staticmethod
    def _titled(title: str, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        box = QtWidgets.QGroupBox(title)
        layout = QtWidgets.QVBoxLayout(box)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(widget)
        return box

    def _build_statusbar(self) -> None:
        self.status = self.statusBar()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setMaximumWidth(220)
        self.progress.setVisible(False)
        self.sync_label = QtWidgets.QLabel()
        self.sync_label.setObjectName("subtitle")
        self.sync_label.setMinimumWidth(1)  # un long message ne doit pas elargir la fenetre
        self.status.addPermanentWidget(self.sync_label)
        self.status.addPermanentWidget(self.progress)
        self.status.showMessage(T("Prêt."))

    # -- donnees ------------------------------------------------------------

    def refresh_ports(self) -> None:
        previous = (
            self.port_combo.currentData()
            or self.settings.port
            or (self.settings.last_port if self.settings.remember_port else "")
        )
        self.port_combo.clear()
        ports = list_serial_ports()
        for port in ports:
            self.port_combo.addItem(port.label, port.device)
        if not ports:
            self.port_combo.addItem(T("Aucun port détecté"), None)
        if previous:
            index = self.port_combo.findData(previous)
            if index >= 0:
                self.port_combo.setCurrentIndex(index)

    def reload(self, select_uid: str | None = None) -> None:
        """Recharge la liste depuis la base et rafraichit les statistiques."""
        rows = self.db.list_dives()
        self.model.set_rows(rows)
        label = (
            count_label(len(rows), "{count} plongée en base", "{count} plongées en base")
            if rows
            else T("Base vide")
        )
        training = sum(row.training for row in rows)
        if training:
            label = count_label(
                len(rows) - training, "{count} plongée", "{count} plongées"
            ) + count_label(
                training, " · {count} entraînement", " · {count} entraînements"
            )
        hidden = self.db.hidden_count()
        if hidden:
            label += count_label(hidden, " · {count} masquée", " · {count} masquées")
        self.count_label.setText(f"{label} · {self.db.path.name}")
        self.count_label.setToolTip(str(self.db.path))
        self.hidden_button.setText(T("Masquées ({hidden})").format(hidden=hidden) if hidden else T("Masquées"))
        self.hidden_button.setEnabled(bool(hidden))
        self._update_dashboard(rows)
        self._update_history()
        self._update_story(rows)

        if not rows:
            self._clear_dive_view()
            return
        target = select_uid or (self.current.uid if self.current else rows[0].uid)
        self._select_uid(target)

    def _select_uid(self, uid: str) -> None:
        for row in range(self.proxy.rowCount()):
            index = self.proxy.index(row, 0)
            if self.proxy.data(index, UID_ROLE) == uid:
                self.table.setCurrentIndex(index)
                return
        if self._keep_typed and self.search.text() and uid in self.model.uids():
            # Renommee ailleurs, la plongee affichee ne passe plus le filtre.
            self.search.clear()
            self._select_uid(uid)
            return
        if self.proxy.rowCount():
            self.table.setCurrentIndex(self.proxy.index(0, 0))

    def _on_row_changed(
        self, current: QtCore.QModelIndex, _previous: QtCore.QModelIndex
    ) -> None:
        if not current.isValid():
            return
        summary = self.model.summary_at(self.proxy.mapToSource(current).row())
        if summary is None:
            return
        if (
            self._keep_typed
            and summary == self.current
            and places.position(summary.site) == self._shown_position
        ):
            return  # rien de neuf: le zoom et la saisie restent en place
        self.current = summary
        self.current_dive = self.db.load_dive(summary.uid)
        if self.current_dive is None:
            return
        self._show_dive(summary, self.current_dive)

    def _clear_dive_view(self) -> None:
        self.current = None
        self.current_dive = None
        self.current_stats = None
        self.dive_title.set_text(T("Aucune plongée sélectionnée"), "")
        self.dive_cards.reset()
        self.dive_cards2.reset()
        self.profile_plot.clear()
        self.navigator.show_dive([])
        self.rate_plot.show_series([])
        self.pressure_plot.show_series([], False)
        self.time_at_depth_plot.show_buckets([])
        self.speed_hist_plot.show_buckets([])
        self.ppo2_plot.show_series([])
        self.oxygen_plot.show_series([], [])
        self.tissue_plot.show_series([], [], [])
        self.ead_plot.show_series([], [])
        self.tissue_bars.show_loadings([])
        self.temp_depth_plot.show_points([])
        for table in (self.profile_table, self.gas_table, self.device_table):
            table.set_rows([])

    # -- affichage d'une plongee -------------------------------------------

    def _show_dive(self, summary: DiveSummary, dive: Dive) -> None:
        stats = analytics.compute(
            dive,
            tank_volume=summary.tank_volume,
            pressure_start=summary.pressure_start,
            pressure_end=summary.pressure_end,
            gradient_factor=self.gf_spin.value() / 100.0,
        )
        self.current_stats = stats
        samples = analytics.effective_samples(dive)

        title = sheet.title(summary)
        subtitle = (
            T("{long_datetime} · {label} · {water} · un point toutes les {sample_interval} s").format(long_datetime=dates.long_datetime(summary.started_at), label=dive.mode.label, water=T('eau douce') if dive.salinity == 'fresh' else T('eau de mer'), sample_interval=dive.sample_interval)
        )
        self._shown_position = found = places.position(summary.site)
        if found:
            subtitle += f" · {places.coordinates(*found)}"
        self.dive_title.set_text(f"#{summary.number_text} · {title}", subtitle)

        self._fill_cards(summary, dive, stats)
        self._fill_plots(dive, samples, stats, summary.pressures_known)
        self._fill_form(summary)
        self._fill_tables(summary, dive, stats)

    def _fill_cards(
        self, summary: DiveSummary, dive: Dive, stats: DiveStats
    ) -> None:
        colors = {"warn": theme.WARN, "good": theme.GOOD, "muted": theme.TEXT_MUTED}
        rows = (self.dive_cards, self.dive_cards2)
        for index, card in enumerate(report.cards(summary, dive, stats)):
            rows[index // 6].set(card.key, card.value, card.hint, colors.get(card.tone))

    def _fill_plots(
        self, dive: Dive, samples: list[Sample], stats: DiveStats, pressures_known: bool
    ) -> None:
        self.profile_plot.show_dive(dive, samples, stats)
        self.navigator.show_dive(samples)
        self.rate_plot.show_series(stats.ascent_series)
        self.pressure_plot.show_series(
            stats.pressure_series, measured=any(s.pressure for s in samples),
            known=pressures_known, end=samples[-1].time if samples else 60,
        )
        self.time_at_depth_plot.show_buckets(
            [(low, seconds / 60.0) for low, seconds in stats.time_at_depth], 3.0
        )
        self.speed_hist_plot.show_buckets(
            [(low, seconds / 60.0) for low, seconds in stats.speed_histogram], 2.0
        )
        self.ppo2_plot.show_series(stats.ppo2_series)
        self.oxygen_plot.show_series(stats.cns_series, stats.otu_series)
        self.tissue_plot.show_series(
            stats.deco.loading_series,
            stats.deco.ceiling_series,
            stats.deco.surface_loading_series,
        )
        self.ead_plot.show_series(samples, stats.ead_series)
        self.tissue_bars.show_loadings(stats.deco.final_loadings)
        self.temp_depth_plot.show_points(stats.temp_vs_depth)

    def _fill_form(self, summary: DiveSummary) -> None:
        typed = self._typed() if self._keep_typed and summary.uid == self._form_uid else {}
        notes_before = self._form_filled.get("notes")
        fields = (
            ("dive_number", self.number_spin.setValue, summary.dive_number or 0),
            ("site", self.site_edit.setText, summary.site),
            ("training", self.training_check.setChecked, summary.training),
            ("buddy", self.buddy_edit.setText, summary.buddy),
            ("notes", self.notes_edit.setPlainText, summary.notes),
            ("rating", self.rating_spin.setValue, summary.rating),
            ("tank_volume", self.tank_spin.setValue, summary.tank_volume),
            ("pressure_start", self.start_spin.setValue, summary.pressure_start),
            ("pressure_end", self.end_spin.setValue, summary.pressure_end),
            ("visibility", self.visibility_spin.setValue, _or_unknown(summary.visibility, -1)),
            ("weight", self.weight_spin.setValue, _or_unknown(summary.weight, -1)),
            ("drift", lambda value: self.drift_combo.setCurrentIndex(
                max(self.drift_combo.findData(value), 0)), summary.drift),
            ("suit", self.suit_combo.setCurrentText, summary.suit),
            ("species", self.species_edit.setText, summary.species),
            ("exercises", self.exercises_edit.setText, summary.exercises),
            ("started_at", self.moment_edit.setDateTime, summary.started_at),
            ("max_depth", self.depth_spin.setValue, summary.max_depth),
            ("duration", lambda value: self.minutes_spin.setValue(value // 60), summary.duration),
            ("temp_min", self.temp_spin.setValue, _or_unknown(summary.temp_min, -10)),
        )
        self.measures_box.setVisible(summary.manual)
        hint = history.weight_hint(self.model.rows, summary)
        self.weight_label.setText(hint)
        self.weight_label.setVisible(bool(hint))
        for name, fill, value in fields:
            if name not in typed:
                fill(value)
        self._show_position(self.site_edit.text())
        self._form_uid = summary.uid
        self._form_filled = self._form_values()
        for name, _fill, value in fields:
            if name in typed:
                self._form_filled[name] = value
        arrived = summary.notes.strip()
        if "notes" in typed and arrived != notes_before and arrived not in str(typed["notes"]):
            # Un commentaire arrive pendant qu'on en tape un: on garde les deux.
            end = QtGui.QTextCursor(self.notes_edit.document())
            end.movePosition(QtGui.QTextCursor.MoveOperation.End)
            end.insertText(f"\n{arrived}")

    def _form_values(self) -> dict[str, object]:
        return {
            "site": self.site_edit.text().strip(),
            "buddy": self.buddy_edit.text().strip(),
            "notes": self.notes_edit.toPlainText().strip(),
            "rating": self.rating_spin.value(),
            "dive_number": self.number_spin.value(),
            "training": self.training_check.isChecked(),
            "tank_volume": self.tank_spin.value(),
            "pressure_start": self.start_spin.value(),
            "pressure_end": self.end_spin.value(),
            "visibility": self.visibility_spin.value(),
            "weight": self.weight_spin.value(),
            "drift": self.drift_combo.currentData(),
            "suit": self.suit_combo.currentText().strip(),
            "species": self.species_edit.text().strip(),
            "exercises": self.exercises_edit.text().strip(),
            "started_at": self.moment_edit.dateTime().toPyDateTime(),
            "max_depth": self.depth_spin.value(),
            "duration": self.minutes_spin.value() * 60,
            "temp_min": self.temp_spin.value(),
        }

    def _typed(self) -> dict[str, object]:
        """Ce que le plongeur a change dans la fiche depuis qu'elle est affichee."""
        return {
            name: value for name, value in self._form_values().items()
            if value != self._form_filled.get(name)
        }

    def _fill_tables(self, summary: DiveSummary, dive: Dive, stats: DiveStats) -> None:
        self.profile_table.set_rows(report.profile_rows(dive, stats))
        self.gas_table.set_rows(report.gas_rows(summary, dive, stats, self.gf_spin.value()))
        self.device_table.set_rows(report.device_rows(summary, dive))

    def _on_gradient_factor_changed(self) -> None:
        if self.current is not None and self.current_dive is not None:
            self._show_dive(self.current, self.current_dive)

    # -- navigation temporelle ---------------------------------------------

    def _on_navigator_moved(self, start: float, end: float) -> None:
        if self._syncing_range or end <= start:
            return
        self._syncing_range = True
        self.profile_plot.item.setXRange(start, end, padding=0)
        self._syncing_range = False

    def _on_profile_range_changed(self, _view, view_range) -> None:
        if self._syncing_range:
            return
        self._syncing_range = True
        self.navigator.set_window(view_range[0], view_range[1])
        self._syncing_range = False

    # -- statistiques globales ----------------------------------------------

    def _update_dashboard(self, rows: list[DiveSummary]) -> None:
        # Fosses et piscines restent dans la liste, pas dans les statistiques.
        rows = [row for row in rows if not row.training]
        overview = analytics.compute_overview(rows)
        if not rows:
            self.overview_cards.reset()
            self.overview_cards2.reset()
            self._clear_dashboard_charts()
            self.records_table.set_rows([])
            return
        self._fill_overview_cards(overview)
        self._fill_dashboard_charts(overview)
        self.records_table.set_rows(report.records_rows(overview, rows))

    # -- historique -----------------------------------------------------------

    def _update_story(self, rows: list[DiveSummary]) -> None:
        self.history_page.show_rows(rows, self.db.diver())
        self.groups_page.show_rows(rows)
        self.diver_page.show_rows(rows)
        self._update_notice()

    def _on_diver_saved(self) -> None:
        self.history_page.show_rows(self.model.rows, self.db.diver())
        self._update_notice()
        self._logbook_changed()

    def _update_notice(self) -> None:
        """Au-dessus de la liste: nouvelle version, echeances, souvenir du jour."""
        today = _dt.date.today()
        link = f'<a href="{{}}" style="color:{theme.ACCENT}">{{}}</a>'
        lines = []
        if self._new_version:
            lines.append(link.format(updates.PAGE, T("Version {version} disponible").format(
                version=self._new_version)))
        lines += [link.format("diver", item.text)
                  for item in history.reminders(self.db.diver(), today)]
        lines += [link.format(item.row.uid, html.escape(item.text))
                  for item in history.memories(self.model.rows, today)[:2]]
        self.notice.setText("<br>".join(lines))
        self.notice.setVisible(bool(lines))

    def _follow_notice(self, target: str) -> None:
        if target.startswith("https://"):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(target))
        elif target == "diver":
            self.tabs.setCurrentWidget(self.diver_page)
        else:
            self.open_dive(target)

    def open_dive(self, uid: str) -> None:
        """Montre une plongee citee ailleurs, meme si le filtre la cachait."""
        self.search.clear()
        self._select_uid(uid)
        self.tabs.setCurrentIndex(0)

    def share_year(self, year: int) -> None:
        image = year_image(history.review(self.model.rows, year))
        ImageDialog(image, T("Mon année {year}").format(year=year), f"thermocline-{year}.png",
                    self.settings.exports, self).exec()

    def check_updates(self) -> None:
        """Une question a l'ouverture; une panne de reseau passe sous silence."""
        if not self.settings.check_updates:
            return
        self._update_worker = UpdateWorker(self)
        self._update_worker.found.connect(self._on_new_version)
        self._update_worker.start()

    def _on_new_version(self, version: str) -> None:
        self._new_version = version
        self._update_notice()

    def _clear_dashboard_charts(self) -> None:
        for chart in (
            self.per_month_chart,
            self.per_year_chart,
            self.per_weekday_chart,
            self.per_hour_chart,
            self.depth_distribution,
            self.duration_distribution,
            self.sites_chart,
        ):
            chart.show_values([], [])
        for trend in (
            self.depth_trend,
            self.avg_depth_trend,
            self.duration_trend,
            self.temp_trend,
            self.cumulative_trend,
            self.cumulative_dives_trend,
            self.rolling_trend,
            self.sac_trend,
            self.interval_chart,
        ):
            trend.show_series([])
        self.global_time_at_depth.show_buckets([])
        self.duration_depth_scatter.show_points([])

    def _fill_overview_cards(self, overview: Overview) -> None:
        cards = self.overview_cards
        cards.set(
            "dives",
            str(overview.total_dives),
            T("depuis le {started_at:%d/%m/%Y}").format(started_at=overview.first.started_at) if overview.first else "",
        )
        cards.set(
            "time",
            overview.total_duration_label,
            T("plus longue {duration_label}").format(duration_label=overview.longest.duration_label) if overview.longest else "",
        )
        cards.set(
            "max_depth",
            f"{overview.max_depth:.1f} m",
            (overview.deepest.site or f"{overview.deepest.started_at:%d/%m/%Y}")
            if overview.deepest
            else "",
        )
        cards.set("avg_depth", f"{overview.avg_depth:.1f} m")
        cards.set("avg_duration", pretty_duration(overview.avg_duration))
        cards.set(
            "coldest",
            f"{overview.coldest.temp_min:.1f} °C"
            if overview.coldest and overview.coldest.temp_min is not None
            else "-",
            overview.coldest.site if overview.coldest else "",
        )

        cards2 = self.overview_cards2
        cards2.set("avg_max", f"{overview.avg_max_depth:.1f} m")
        cards2.set("descent", f"{overview.total_descent:.0f} m", T("profondeurs max cumulées"))
        cards2.set("streak", str(overview.longest_streak), T("jours consécutifs"))
        cards2.set(
            "rolling",
            str(int(overview.rolling_year[-1][1])) if overview.rolling_year else "-",
            T("12 mois glissants"),
        )
        cards2.set("sites", str(len(overview.per_site)) if overview.per_site else "-")
        cards2.set(
            "last",
            dates.short_date(overview.last.started_at) if overview.last else "-",
            self._days_since(overview.last),
        )

    @staticmethod
    def _days_since(summary: DiveSummary | None) -> str:
        if summary is None:
            return ""
        days = (_dt.datetime.now() - summary.started_at).days
        if days <= 0:
            return T("aujourd'hui")
        return count_label(days, "il y a {count} jour", "il y a {count} jours")

    def _fill_dashboard_charts(self, overview: Overview) -> None:
        self.per_month_chart.show_values(
            [dates.month_label(label) for label, _ in overview.per_month],
            [float(count) for _, count in overview.per_month],
        )
        self.per_year_chart.show_values(
            [str(year) for year, _ in overview.per_year],
            [float(count) for _, count in overview.per_year],
        )
        self.per_weekday_chart.show_values(
            [label for label, _ in overview.per_weekday],
            [float(count) for _, count in overview.per_weekday],
        )
        self.per_hour_chart.show_values(
            [f"{hour}h" for hour, _ in overview.per_hour],
            [float(count) for _, count in overview.per_hour],
        )
        self.depth_distribution.show_values(
            [f"{int(low)}-{int(low) + 10} m" for low, _ in overview.depth_buckets],
            [float(count) for _, count in overview.depth_buckets],
        )
        self.duration_distribution.show_values(
            [f"{int(low)}-{int(low) + 10}" for low, _ in overview.duration_buckets],
            [float(count) for _, count in overview.duration_buckets],
        )
        self.sites_chart.show_values(
            [site for site, _ in overview.per_site],
            [float(count) for _, count in overview.per_site],
        )

        self.depth_trend.show_series(overview.depth_progression)
        self.avg_depth_trend.show_series(overview.avg_depth_progression)
        self.duration_trend.show_series(overview.duration_progression)
        self.temp_trend.show_series(overview.temp_progression)
        self.cumulative_trend.show_series(overview.cumulative, with_trend=False)
        self.cumulative_dives_trend.show_series(overview.cumulative_dives, with_trend=False)
        self.rolling_trend.show_series(overview.rolling_year, with_trend=False)
        self.sac_trend.show_series(overview.sac_progression)
        self.interval_chart.show_series(overview.surface_intervals, with_trend=False)

        self.global_time_at_depth.show_buckets(
            [(low, seconds / 60.0) for low, seconds in self.db.depth_histogram()], 3.0
        )
        self.duration_depth_scatter.show_points(overview.duration_vs_depth)

    def _update_history(self) -> None:
        rows = [
            (
                row["at"][:16].replace("T", " "),
                row["message"]
                + (f" — s/n {row['device_serial']}" if row["device_serial"] else ""),
            )
            for row in self.db.import_history(30)
        ]
        self.history_table.set_rows(rows or [(T("Aucun import"), "-")])

    # -- actions ------------------------------------------------------------

    def start_import(self, full: bool = False) -> None:
        if self._importing or self._import_waiting is not None:
            return
        demo = self.demo_check.isChecked()
        port = self.port_combo.currentData()
        if not demo and not port:
            QtWidgets.QMessageBox.warning(
                self,
                T("Aucun port"),
                T(
                    "Aucun port série n'est sélectionné. Branchez le câble USB "
                    "Mares puis cliquez sur Rafraîchir, ou cochez le mode démo."
                ),
            )
            return
        if port and self.settings.remember_port and port != self.settings.last_port:
            self.settings.last_port = port
            self._save_settings()

        self._set_busy(True)
        self.status.showMessage(T("Connexion à l'ordinateur…"))
        if self.sync_worker is not None:
            # Jamais les deux a la fois: l'import part des que l'echange s'arrete.
            self._import_waiting = full
            self._sync_stopped = True
            self.sync_worker.hurry()
            return
        self.worker = ImportWorker(
            self.db.path,
            port,
            demo=demo,
            demo_model=self.settings.demo_model,
            full=full,
            settings=self.settings,
            parent=self,
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_import_done)
        self.worker.failed.connect(self._on_import_failed)
        self.worker.finished.connect(self._on_import_finished)
        self.worker.start()

    def _set_busy(self, busy: bool) -> None:
        self.import_button.setEnabled(not busy)
        self.full_button.setEnabled(not busy)
        self.sync_button.setEnabled(not busy and self.sync_worker is None)
        self.progress.setVisible(busy)
        if busy:
            self.progress.setRange(0, 0)

    @property
    def _importing(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _on_import_finished(self) -> None:
        if self._closed:
            return  # la base est deja fermee
        self._set_busy(False)
        if self._sync_pending:
            self._logbook_changed()

    def _on_progress(self, step: str, done: int, total: object) -> None:
        self.status.showMessage(step)
        if isinstance(total, int) and total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(done)

    def _on_import_done(self, result: ImportResult) -> None:
        if self._closed:
            return  # la base est deja fermee
        self.status.showMessage(result.message, 15000)
        select = result.added[-1].uid if result.added else None
        self.reload(select_uid=select)
        self._logbook_changed()
        if result.errors:
            QtWidgets.QMessageBox.warning(
                self,
                T("Import partiel"),
                T("Certains enregistrements n'ont pas pu être lus :")
                + "\n\n"
                + "\n".join(result.errors[:10]),
            )

    def _on_import_failed(self, message: str, details: str) -> None:
        if self._closed:
            return  # la base est deja fermee
        self.status.showMessage(T("Import en échec."), 10000)
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Critical)
        box.setWindowTitle(T("Import impossible"))
        box.setText(message)
        if details:
            box.setDetailedText(details)
        box.exec()

    def _show_position(self, site: str) -> None:
        """Position du site nomme dans la fiche, des qu'elle est connue."""
        found = places.position(site)
        self.position_label.setText(
            places.coordinates(*found) if found else T("Pas encore placé sur la carte")
        )

    def _suggest_training(self, site: str) -> None:
        """Coche la case quand on tape « fosse » ou « piscine »; reste modifiable."""
        if re.search(r"\b(fosse|piscine|pool)\b", site, re.IGNORECASE):
            self.training_check.setChecked(True)

    def place_current_site(self) -> None:
        """Ouvre la carte pour la plongee affichee, puis enregistre la fiche."""
        if self.current is None:
            return
        dialog = PlaceDialog(self.site_edit.text().strip(), self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        self.site_edit.setText(dialog.site)
        self.save_annotations()
        self.status.showMessage(T("Lieu enregistré : {site}").format(site=dialog.site), 6000)

    def _locate(self, summary: DiveSummary, parent: QtWidgets.QWidget) -> bool:
        """Place le site d'une plongee depuis l'apercu avant impression."""
        dialog = PlaceDialog(summary.site, parent)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return False
        if dialog.site != summary.site:
            self.db.update_annotations(summary.uid, site=dialog.site)
            summary.site = dialog.site
        self._located = True
        self._logbook_changed()
        return True

    def save_annotations(self) -> None:
        if self.current is None:
            return
        # Seul ce qui a change est transmis: enregistrer une simple note ferait
        # sinon passer le bloc suppose pour un bloc saisi, et effacerait ce qui
        # vient d'arriver d'un autre appareil.
        typed = self._typed()
        measures = {name: typed.pop(name) for name in MEASURES if name in typed}
        self.db.update_annotations(self.current.uid, **typed)
        self.db.update_record(self.current.uid, **measures)
        self.status.showMessage(T("Notes enregistrées."), 4000)
        self.reload(select_uid=self.current.uid)
        self._logbook_changed()

    def _selected_summaries(self) -> list[DiveSummary]:
        rows = sorted(
            {self.proxy.mapToSource(index).row() for index in self.table.selectionModel().selectedRows()}
        )
        summaries = (self.model.summary_at(row) for row in rows)
        return [summary for summary in summaries if summary is not None]

    def _on_context_menu(self, position: QtCore.QPoint) -> None:
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        # Un clic droit hors de la selection courante la remplace par la ligne visee,
        # comme le fait l'Explorateur de fichiers.
        if not self.table.selectionModel().isSelected(index):
            self.table.setCurrentIndex(index)
            self.table.selectionModel().select(
                index,
                QtCore.QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QtCore.QItemSelectionModel.SelectionFlag.Rows,
            )
        summaries = self._selected_summaries()
        if not summaries:
            return
        menu = QtWidgets.QMenu(self)
        edit_action = None
        if len(summaries) > 1:
            edit_action = menu.addAction(T("Modifier la sélection…"))
        print_action = menu.addAction(T("Imprimer…"))
        number_action = menu.addAction(T("Numéroter…"))
        training_action = menu.addAction(T("Entraînement (non compté)"))
        training_action.setCheckable(True)
        training_action.setChecked(all(summary.training for summary in summaries))
        join_action = separate_action = None
        if len(summaries) > 1:
            join_action = menu.addAction(T("Joindre en une seule plongée"))
        elif summaries[0].parts > 1:
            separate_action = menu.addAction(T("Séparer les enregistrements joints"))
        menu.addSeparator()
        if len(summaries) > 1:
            hide = menu.addAction(
                T("Masquer ces {len} plongées (ne plus les importer)").format(len=len(summaries))
            )
        else:
            hide = menu.addAction(T("Masquer cette plongée (ne plus l'importer)"))
        menu.addSeparator()
        manage = menu.addAction(T("Gérer les plongées masquées…"))
        chosen = menu.exec(self.table.viewport().mapToGlobal(position))
        if chosen is None:
            return
        if chosen is print_action:
            self.print_dives()
        elif edit_action is not None and chosen is edit_action:
            self.edit_dives(summaries)
        elif chosen is number_action:
            self.number_dives(summaries)
        elif chosen is training_action:
            self.mark_training(summaries, training_action.isChecked())
        elif chosen is join_action:
            self.join_dives(summaries)
        elif chosen is separate_action:
            self.db.separate_dive(summaries[0].uid)
            self.reload(select_uid=summaries[0].uid)
            self._logbook_changed()
        elif chosen is hide:
            self.hide_dives(summaries)
        elif chosen is manage:
            self.open_hidden_dialog()

    def add_dive(self) -> None:
        """Ajoute une plongee faite sans ordinateur, puis ouvre sa fiche."""
        dialog = ManualDiveDialog(self.db, self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        self.reload(select_uid=dialog.uid)
        self.open_dive(dialog.uid)
        self.tabs.setCurrentIndex(LOGBOOK_TAB)
        self._logbook_changed()

    def edit_dives(self, summaries: list[DiveSummary]) -> None:
        """Change plusieurs plongees en une fois."""
        if len(summaries) < 2:
            return
        dialog = BulkEditDialog(self.db, [summary.uid for summary in summaries], self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        self.reload(select_uid=summaries[0].uid)
        self.status.showMessage(count_label(
            len(summaries), "{count} plongée modifiée", "{count} plongées modifiées"), 5000)
        self._logbook_changed()

    def mark_training(self, summaries: list[DiveSummary], training: bool) -> None:
        """Compte ou non la selection comme de vraies plongees."""
        for summary in summaries:
            self.db.update_annotations(summary.uid, training=training)
        self.reload(select_uid=summaries[0].uid)
        self._logbook_changed()

    def join_dives(self, summaries: list[DiveSummary]) -> None:
        """Reunit la selection, coupee par une remontee en surface."""
        uid = self.db.join_dives(summary.uid for summary in summaries)
        if uid is None:
            self.status.showMessage(
                T("Trop de temps en surface entre ces plongées pour les joindre."), 6000
            )
            return
        self.reload(select_uid=uid)
        self._logbook_changed()

    def number_dives(self, summaries: list[DiveSummary]) -> None:
        """Numerote la selection a la suite, de la plus ancienne a la plus recente."""
        ordered = sorted(
            (summary for summary in summaries if not summary.training),
            key=lambda summary: summary.started_at,
        )
        if not ordered:
            self.status.showMessage(
                T("Les entraînements suivent la numérotation des plongées."), 6000
            )
            return
        first, accepted = QtWidgets.QInputDialog.getInt(
            self,
            T("Numéroter les plongées"),
            T("Numéro de la plus ancienne plongée sélectionnée ; les suivantes "
              "sont numérotées à la suite :"),
            max(ordered[0].number, 1),
            1,
            99999,
        )
        if not accepted:
            return
        self.db.number_dives([summary.uid for summary in ordered], first)
        self.reload(select_uid=ordered[-1].uid)
        self._logbook_changed()

    def hide_dives(self, summaries: list[DiveSummary]) -> None:
        """Retire une ou plusieurs plongees du carnet et interdit leur reimportation."""
        if not summaries:
            return
        if len(summaries) == 1:
            summary = summaries[0]
            question = (
                T("Masquer la plongée du {started_at:%d/%m/%Y à %H:%M} ({max_depth:.1f} m) ?\n\nElle disparaît du carnet et ne sera plus réimportée, même avec « Tout relire ». Pratique pour les plongées de l'ancien propriétaire d'un ordinateur d'occasion.\n\nElle reste dans la mémoire de l'ordinateur, et le bouton « Masquées » permet de revenir en arrière.").format(started_at=summary.started_at, max_depth=summary.max_depth)
            )
        else:
            question = (
                T("Masquer ces {len} plongées ?\n\nElles disparaissent du carnet et ne seront plus réimportées, même avec « Tout relire ». Pratique pour les plongées de l'ancien propriétaire d'un ordinateur d'occasion.\n\nElles restent dans la mémoire de l'ordinateur, et le bouton « Masquées » permet de revenir en arrière.").format(len=len(summaries))
            )
        if self.settings.confirm_hide:
            confirm = QtWidgets.QMessageBox.question(
                self, T("Masquer la plongée"), question
            )
            if confirm is not QtWidgets.QMessageBox.StandardButton.Yes:
                return
        for summary in summaries:
            self.db.hide_dive(summary.uid)
        self.current = None
        message = (
            T("Plongée masquée ; elle ne sera plus importée.")
            if len(summaries) == 1
            else T("{len} plongées masquées ; elles ne seront plus importées.").format(len=len(summaries))
        )
        self.status.showMessage(message, 6000)
        self.reload()
        self._logbook_changed()

    def open_hidden_dialog(self) -> None:
        dialog = HiddenDivesDialog(self.db, self)
        dialog.exec()
        if dialog.restored:
            self.reload()
            self._logbook_changed()

    def import_csv(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, T("Importer un carnet CSV"), str(self.settings.exports), "CSV (*.csv)"
        )
        if not path:
            return
        try:
            result = parse_csv_file(path)
        except CsvFormatError as exc:
            QtWidgets.QMessageBox.warning(self, "Import CSV", str(exc))
            return
        if not result.rows:
            message = T("Aucune plongée exploitable dans ce fichier.")
            if result.errors:
                message += "\n\n" + "\n".join(result.errors[:10])
            QtWidgets.QMessageBox.information(self, T("Import CSV"), message)
            return
        annotate_known(self.db, result)

        dialog = CsvImportDialog(result, self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        chosen = dialog.selected_rows()
        if not chosen:
            return
        self._on_import_done(import_rows(self.db, chosen))

    def export_csv(self) -> None:
        rows = self.db.list_dives(order="asc")
        if not rows:
            QtWidgets.QMessageBox.information(self, T("Export"), T("Aucune plongée à exporter."))
            return
        default = str(
            self.settings.exports
            / T("plongees-{today:%Y%m%d}.csv").format(today=_dt.date.today())
        )
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, T("Exporter le carnet"), default, "CSV (*.csv)"
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(
                [
                    "numero", "date", "heure", "mode", "duree_s", "duree",
                    "prof_max_m", "prof_moy_m", "temp_min_c", "temp_max_c",
                    "melanges", "eau", "site", "binome", "note", "bloc_l",
                    "pression_depart_bar", "pression_fin_bar", "commentaire",
                    "numero_plongee", "entrainement", "visibilite_m", "lestage_kg",
                    "combinaison", "courant", "vu", "exercices",
                ]
            )
            for row in rows:
                writer.writerow(
                    [
                        row.number_text,
                        f"{row.started_at:%Y-%m-%d}",
                        f"{row.started_at:%H:%M}",
                        row.mode.label,
                        row.duration,
                        row.duration_label,
                        f"{row.max_depth:.1f}",
                        f"{row.avg_depth:.1f}" if row.avg_depth else "",
                        f"{row.temp_min:.1f}" if row.temp_min is not None else "",
                        f"{row.temp_max:.1f}" if row.temp_max is not None else "",
                        row.gas_label,
                        "douce" if row.salinity == "fresh" else "mer",
                        row.site,
                        row.buddy,
                        row.rating or "",
                        f"{row.tank_volume:.1f}" if row.tank_volume else "",
                        # Le zero dit « inconnue »; vide, rien n'a ete saisi.
                        f"{row.pressure_start:.0f}" if row.tank_source != "default" else "",
                        f"{row.pressure_end:.0f}" if row.tank_source != "default" else "",
                        row.notes.replace("\n", " "),
                        row.dive_number or "",
                        1 if row.training else "",
                        "" if row.visibility is None else f"{row.visibility:g}",
                        "" if row.weight is None else f"{row.weight:g}",
                        row.suit, row.drift, row.species, row.exercises,
                    ]
                )
        self.status.showMessage(T("Carnet exporté vers {path}").format(path=path), 8000)

    def export_profile_csv(self) -> None:
        """Exporte toutes les series calculees de la plongee affichee."""
        if self.current is None or self.current_dive is None or self.current_stats is None:
            QtWidgets.QMessageBox.information(
                self, T("Export"), T("Sélectionnez d'abord une plongée.")
            )
            return
        dive = self.current_dive
        stats = self.current_stats
        default = str(
            self.settings.exports
            / T("profil-{datetime:%Y%m%d-%H%M}.csv").format(datetime=dive.datetime)
        )
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, T("Exporter le profil"), default, "CSV (*.csv)"
        )
        if not path:
            return

        rates = dict(stats.ascent_series)
        ppo2 = dict(stats.ppo2_series)
        cns = dict(stats.cns_series)
        otu = dict(stats.otu_series)
        ead = dict(stats.ead_series)
        pressure = dict(stats.pressure_series)
        ceiling = dict(stats.deco.ceiling_series)
        loading = dict(stats.deco.loading_series)

        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(
                [
                    "temps_s", "profondeur_m", "temperature_c", "melange",
                    "vitesse_m_min", "ppo2_bar", "cns_pct", "otu",
                    "prof_equiv_air_m", "pression_bar", "plafond_m",
                    "sursaturation_pct",
                ]
            )
            for sample in analytics.effective_samples(dive):
                writer.writerow(
                    [
                        sample.time,
                        f"{sample.depth:.1f}",
                        f"{sample.temperature:.1f}"
                        if sample.temperature is not None
                        else "",
                        sample.gasmix if sample.gasmix is not None else "",
                        f"{rates.get(sample.time, 0.0):.2f}",
                        f"{ppo2.get(sample.time, 0.0):.3f}",
                        f"{cns.get(sample.time, 0.0):.2f}",
                        f"{otu.get(sample.time, 0.0):.2f}",
                        f"{ead.get(sample.time, 0.0):.1f}",
                        f"{pressure.get(sample.time, 0.0):.1f}" if pressure else "",
                        f"{ceiling.get(sample.time, 0.0):.2f}",
                        f"{loading.get(sample.time, 0.0):.1f}",
                    ]
                )
        self.status.showMessage(T("Profil exporté vers {path}").format(path=path), 8000)

    def print_dives(self) -> None:
        """Ouvre l'apercu avant impression, une page par plongee selectionnee."""
        summaries = self._selected_summaries() or ([self.current] if self.current else [])
        items = []
        for summary in summaries:
            dive = self.db.load_dive(summary.uid)
            if dive is None:
                continue
            stats = analytics.compute(
                dive,
                tank_volume=summary.tank_volume,
                pressure_start=summary.pressure_start,
                pressure_end=summary.pressure_end,
            )
            items.append(PrintableDive(summary, dive, stats))
        if not items:
            QtWidgets.QMessageBox.information(
                self, T("Imprimer"), T("Sélectionnez d'abord une plongée.")
            )
            return
        self._located = False
        dialog = PrintDialog(items, self.settings, self, locate=self._locate)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        if self._located:
            self.reload(select_uid=self.current.uid if self.current else None)
        if accepted:
            self.settings.print_format = dialog.fiche
            self.settings.print_paper = dialog.paper
            self.settings.print_design = dialog.look.design
            self.settings.print_speed = dialog.look.speed
            self.settings.print_map = dialog.look.map
            self._save_settings()
            self.status.showMessage(dialog.done_message, 8000)

    # -- synchronisation ----------------------------------------------------

    def _logbook_changed(self) -> None:
        """A appeler apres chaque modification du carnet faite ici."""
        self._sync_pending = True
        if self.settings.sync_repository and not self._closed:
            self._sync_timer.start(SYNC_DELAY_MS)

    def start_sync(self, manual: bool = False) -> None:
        """Lance un echange, sauf s'il y en a deja un ou si un import est en cours."""
        if not self.settings.sync_repository:
            if manual:
                self.open_settings(sync=True)
            return
        if self._importing or self._import_waiting is not None:
            return  # `_on_import_finished` s'en occupera
        if self.sync_worker is not None:
            self._sync_manual |= manual
            return
        self._sync_timer.stop()
        self._sync_manual = manual
        self._sync_pending = self._sync_stopped = False
        self._say_sync(T("Synchronisation…"))
        self.sync_button.setEnabled(False)
        self.sync_worker = self._new_sync_worker()
        self.sync_worker.start()

    def _new_sync_worker(self, **options: float) -> SyncWorker:
        worker = SyncWorker(
            self.db.path, self.settings.sync_repository, parent=self, **options
        )
        worker.succeeded.connect(self._on_sync_done)
        worker.failed.connect(self._on_sync_failed)
        worker.finished.connect(self._on_sync_finished)
        return worker

    def _say_sync(self, text: str, details: str = "") -> None:
        self.sync_label.setText(text)
        self.sync_label.setToolTip(details or text)

    def _on_sync_done(self, result: SyncResult) -> None:
        if self._closed:
            return  # la base est deja fermee
        message = result.message
        if result.conflicts:
            message = self._describe_conflicts(result.conflicts)
        self._say_sync(
            T("Synchronisé à {time}").format(time=f"{_dt.datetime.now():%H:%M}"), message
        )
        if self._sync_manual or result.changed or result.conflicts:
            self.status.showMessage(message, 20_000 if result.conflicts else 8_000)
        if result.changed:
            self._reload_after_sync()
        self.zones.fill(row.site for row in self.db.list_dives() if row.site)

    def _describe_conflicts(self, conflicts: list[str]) -> str:
        """Nomme les plongees (ou les sites) que deux appareils avaient changes."""
        known = {row.uid: dates.short_date(row.started_at) for row in self.db.list_dives()}
        names = [
            known.get(name, name) for name in conflicts if name in known or places.position(name)
        ]
        listed = ", ".join(dict.fromkeys(names[:3])) + ("…" if len(names) != len(names[:3]) else "")
        return T(
            "Modifié sur deux appareils ({names}) : les commentaires ont été réunis, et "
            "le reste garde la saisie de cet ordinateur."
        ).format(names=listed or "…")

    def _on_sync_failed(self, message: str) -> None:
        if self._closed:
            return  # la base est deja fermee
        self._sync_pending = True
        if self._sync_stopped:
            self._say_sync("")
            return
        self._say_sync(message)
        self._sync_timer.start(SYNC_RETRY_MS)
        if self._sync_manual:
            QtWidgets.QMessageBox.warning(self, T("Synchronisation"), message)

    def _on_sync_finished(self) -> None:
        if self._closed:
            return  # la base est deja fermee
        if self.sync_worker is not None:
            self.sync_worker.deleteLater()
            self.sync_worker = None
        self.sync_button.setEnabled(True)
        if self._import_waiting is not None:
            full, self._import_waiting = self._import_waiting, None
            self._set_busy(False)
            self.start_import(full=full)
        elif self._sync_pending and not self._sync_timer.isActive():
            self._logbook_changed()

    def _reload_after_sync(self) -> None:
        """Montre ce qui est arrive sans deranger: selection, zoom et saisie restent."""
        if self._closed:
            return
        if (
            QtWidgets.QApplication.activeModalWidget() is not None
            or QtWidgets.QApplication.activePopupWidget() is not None
        ):
            self._reload_timer.start()  # une boite ou un menu se sert de la liste
            return
        selected = {summary.uid for summary in self._selected_summaries()}
        scroll = self.table.verticalScrollBar().value()
        self._keep_typed = True
        try:
            self.reload()
        finally:
            self._keep_typed = False
        if len(selected) > 1:
            flags = QtCore.QItemSelectionModel.SelectionFlag
            for row in range(self.proxy.rowCount()):
                index = self.proxy.index(row, 0)
                if self.proxy.data(index, UID_ROLE) in selected:
                    self.table.selectionModel().select(index, flags.Select | flags.Rows)
        self.table.verticalScrollBar().setValue(scroll)

    def _last_sync(self) -> None:
        """Dernier envoi avant de quitter: fenetre fermee, et quelques secondes au plus."""
        end = time.monotonic() + SYNC_CLOSE_S

        def finish(worker: SyncWorker) -> bool:
            left = max(end - time.monotonic(), 0.0)
            worker.hurry(left)
            return let_go(worker, int(left * 1000))

        running, self.sync_worker = self.sync_worker, None
        if running is not None and not finish(running):
            return
        if self._sync_pending and self.settings.sync_repository:
            worker = self._new_sync_worker(timeout=SYNC_CLOSE_S / 2)
            worker.blockSignals(True)  # plus personne n'ecoute
            worker.start()
            finish(worker)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        if self.settings.remember_geometry:
            self.settings.geometry = bytes(
                self.saveGeometry().toBase64()
            ).decode("ascii")
            self._save_settings()
        if not self._closed:
            self._closed = True
            self.hide()
            self._sync_timer.stop()
            self._reload_timer.stop()
            self.zones.stop()
            if self._update_worker is not None:
                let_go(self._update_worker, 0)
            if self._importing:
                let_go(self.worker, 3000)
            else:
                self._last_sync()
        self.db.close()
        super().closeEvent(event)

    # -- reglages et aide ---------------------------------------------------

    def _save_settings(self) -> None:
        """Ecrit les reglages sans jamais faire echouer l'action en cours."""
        try:
            self.settings.save()
        except OSError as exc:  # pragma: no cover - disque plein, droits...
            log.warning("Réglages non enregistrés : %s", exc)

    def _restore_geometry(self) -> None:
        if not (self.settings.remember_geometry and self.settings.geometry):
            return
        try:
            data = QtCore.QByteArray.fromBase64(self.settings.geometry.encode("ascii"))
            self.restoreGeometry(data)
        except (ValueError, TypeError) as exc:  # pragma: no cover - reglage abime
            log.warning("Géométrie de fenêtre illisible : %s", exc)

    def open_settings(self, sync: bool = False) -> None:
        """Ouvre les parametres et applique tout de suite ce qui peut l'etre."""
        dialog = SettingsDialog(self.settings, self)
        if sync:
            dialog.tabs.setCurrentWidget(dialog.sync_page)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        before, self.settings = self.settings.sync_repository, dialog.draft
        config.apply(self.settings)
        self._follow_settings(before, dialog.key_changed)
        self.refresh_ports()
        self.reload(select_uid=self.current.uid if self.current else None)
        if dialog.needs_restart:
            QtWidgets.QMessageBox.information(
                self,
                T("Paramètres"),
                T(
                    "Enregistré. La langue, le thème et la base de plongées "
                    "s'appliqueront au prochain démarrage."
                ),
            )
        else:
            self.status.showMessage(T("Paramètres enregistrés."), 5000)

    def _follow_settings(self, before: str, key_changed: bool) -> None:
        """Reagit a un changement de depot ou de cle.

        L'etat garde pour l'ancien depot est oublie au debut de l'echange suivant
        (`workers.follow_repository`): un echange en cours ne peut donc pas le remettre.
        """
        repository = self.settings.sync_repository
        if repository == before and not key_changed:
            return
        self._sync_timer.stop()
        self._say_sync("")
        if self.sync_worker is not None:
            self._sync_stopped = True
            self.sync_worker.hurry()
        if repository:
            self._sync_pending = True
            self._sync_timer.start(SYNC_START_MS)

    def show_connection_help(self) -> None:
        """Rappelle la marche a suivre pour brancher l'ordinateur."""
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Information)
        box.setWindowTitle(T("Brancher mon ordinateur"))
        box.setTextFormat(QtCore.Qt.TextFormat.RichText)
        box.setText(T(CONNECTION_HELP))
        box.exec()

    def show_diagnostic(self) -> None:
        """Affiche versions, chemins et ports: de quoi demander de l'aide."""
        report = config.diagnostic().as_text()
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Information)
        box.setWindowTitle(T("Diagnostic"))
        box.setText(T("Copiez ce texte pour toute demande d'aide."))
        box.setDetailedText(report)
        copy = box.addButton(T("Copier"), QtWidgets.QMessageBox.ButtonRole.ActionRole)
        box.addButton(QtWidgets.QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is copy:
            clipboard = QtWidgets.QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(report)

    def show_about(self) -> None:
        QtWidgets.QMessageBox.about(
            self,
            T("À propos de Thermocline"),
            T(ABOUT_TEXT).format(version=__version__),
        )
