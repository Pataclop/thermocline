"""Onglets qui racontent le carnet: historique, binomes et sites, formation."""

from __future__ import annotations

import datetime as _dt

from PyQt6 import QtCore, QtWidgets

from .. import dates, history, sheet
from ..i18n import T
from ..storage import Database, DiveSummary
from . import theme
from .plots import CategoryBarPanel
from .widgets import KeyValueTable

UID = QtCore.Qt.ItemDataRole.UserRole


def _titled(title: str, *widgets: QtWidgets.QWidget) -> QtWidgets.QGroupBox:
    box = QtWidgets.QGroupBox(title)
    layout = QtWidgets.QVBoxLayout(box)
    for widget in widgets:
        layout.addWidget(widget)
    return box


def _note(text: str = "") -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text)
    label.setObjectName("subtitle")
    label.setWordWrap(True)
    return label


def _facts(width: int = 190) -> KeyValueTable:
    """Tableau sans en-tete, dont la premiere colonne laisse place aux valeurs."""
    table = KeyValueTable()
    table.horizontalHeader().hide()
    table.horizontalHeader().resizeSection(0, width)
    return table


class DiveList(QtWidgets.QTableWidget):
    """Plongees citees par un onglet; un double clic ouvre la fiche."""

    opened = QtCore.pyqtSignal(str)

    def __init__(self, *headers: str) -> None:
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(list(headers))
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(
            len(headers) - 1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.cellDoubleClicked.connect(self._open)

    def set_rows(self, rows: list[tuple[str, tuple[str, ...]]]) -> None:
        """Lignes `(identifiant, cellules)`."""
        self.setRowCount(len(rows))
        for index, (uid, cells) in enumerate(rows):
            for column, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(text)
                item.setData(UID, uid)
                item.setToolTip(text)
                self.setItem(index, column, item)

    def _open(self, row: int, _column: int) -> None:
        self.opened.emit(self.item(row, 0).data(UID))


class HistoryPage(QtWidgets.QWidget):
    """Souvenirs du jour, caps franchis et bilan d'une annee."""

    opened = QtCore.pyqtSignal(str)
    picture_wanted = QtCore.pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[DiveSummary] = []

        self.today = QtWidgets.QLabel()
        self.today.setWordWrap(True)
        self.today.setTextFormat(QtCore.Qt.TextFormat.RichText)
        self.today.linkActivated.connect(self.opened)
        self.milestones = DiveList(T("Date"), T("Cap"), T("Site"))
        self.milestones.opened.connect(self.opened)

        self.year_combo = QtWidgets.QComboBox()
        self.year_combo.setMinimumWidth(100)
        self.year_combo.currentIndexChanged.connect(self._show_year)
        self.picture_button = QtWidgets.QPushButton(T("Image à partager…"))
        self.picture_button.setObjectName("primary")
        self.picture_button.setToolTip(
            T("Le bilan de l'année en une image, à enregistrer, à copier ou à envoyer."))
        self.picture_button.clicked.connect(
            lambda: self.picture_wanted.emit(self.year_combo.currentData()))
        choice = QtWidgets.QWidget()
        line = QtWidgets.QHBoxLayout(choice)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(QtWidgets.QLabel(T("Année")))
        line.addWidget(self.year_combo)
        line.addStretch(1)
        line.addWidget(self.picture_button)
        self.facts = _facts()
        self.months = CategoryBarPanel(T("Plongées par mois"), T("nombre"), theme.DEPTH)
        self.months.setMinimumHeight(220)
        self.months.setMaximumHeight(300)

        left = QtWidgets.QVBoxLayout()
        left.addWidget(_titled(T("Aujourd'hui"), self.today))
        left.addWidget(_titled(
            T("Caps franchis"), self.milestones,
            _note(T("Double-cliquez sur une ligne pour ouvrir la plongée."))), stretch=1)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)
        layout.addLayout(left, stretch=1)
        layout.addWidget(
            _titled(T("Bilan de l'année"), choice, self.facts, self.months), stretch=1)

    def show_rows(self, rows: list[DiveSummary], diver: dict[str, str]) -> None:
        self.rows = rows
        today = _dt.date.today()
        lines = [
            f'<a href="{item.row.uid}" style="color:{theme.ACCENT}">{_escape(item.text)}</a>'
            f" · {dates.long_date(item.row.started_at)}"
            for item in history.memories(rows, today)
        ]
        lines += [_escape(item.text) for item in history.reminders(diver, today)]
        following = history.next_text(rows)
        if following:
            lines.append(following)
        self.today.setText("<br>".join(lines) or T("Aucun souvenir à cette date."))
        self.milestones.set_rows([
            (item.row.uid, (dates.short_date(item.row.started_at), item.title, item.row.site))
            for item in history.milestones(rows)
        ])
        wanted = self.year_combo.currentData()
        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        for year in history.years(rows):
            self.year_combo.addItem(str(year), year)
        self.year_combo.setCurrentIndex(max(self.year_combo.findData(wanted), 0))
        self.year_combo.blockSignals(False)
        self._show_year()

    def _show_year(self) -> None:
        year = self.year_combo.currentData()
        self.picture_button.setEnabled(year is not None)
        if year is None:
            self.facts.set_rows([])
            self.months.show_values([], [])
            return
        found = history.review(self.rows, year)
        self.facts.set_rows(found.facts())
        self.months.show_values(
            [dates.short_month(month) for month in range(1, 13)], found.months)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;")


class GroupsPage(QtWidgets.QWidget):
    """Une page par binome et par site."""

    opened = QtCore.pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.groups: dict[str, list[history.Group]] = {"site": [], "buddy": []}
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(T("Chercher un nom…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.lists = QtWidgets.QTabWidget()
        self.tables: dict[str, DiveList] = {}
        for kind, title in (("site", T("Sites")), ("buddy", T("Binômes"))):
            table = DiveList(T("Dernière fois"), T("Plongées"), T("Nom"))
            table.currentCellChanged.connect(lambda *_: self._show_group())
            self.tables[kind] = table
            self.lists.addTab(table, title)
        self.lists.currentChanged.connect(lambda _: self._show_group())

        self.title = QtWidgets.QLabel()
        self.title.setObjectName("title")
        self.facts = _facts()
        self.months = _facts(95)
        self.others = _facts(150)
        self.months_box = _titled(T("Selon le mois"), self.months)
        self.others_box = _titled(T("Avec qui"), self.others)
        self.dives = DiveList(T("N°"), T("Date"), T("Profondeur"), T("Durée"), T("Site"), T("Binôme"))
        self.dives.opened.connect(self.opened)

        left = QtWidgets.QVBoxLayout()
        left.addWidget(self.search)
        left.addWidget(self.lists)
        tables = QtWidgets.QHBoxLayout()
        tables.addWidget(self.months_box, stretch=3)
        tables.addWidget(self.others_box, stretch=2)
        right = QtWidgets.QVBoxLayout()
        right.addWidget(self.title)
        right.addWidget(self.facts, stretch=3)
        right.addLayout(tables, stretch=3)
        right.addWidget(_titled(
            T("Plongées"), self.dives,
            _note(T("Double-cliquez sur une ligne pour ouvrir la plongée."))), stretch=4)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)
        layout.addLayout(left, stretch=2)
        layout.addLayout(right, stretch=3)

    @property
    def kind(self) -> str:
        return "site" if self.lists.currentIndex() == 0 else "buddy"

    def show_rows(self, rows: list[DiveSummary]) -> None:
        self.groups = {"site": history.sites(rows), "buddy": history.companions(rows)}
        for kind, table in self.tables.items():
            current = table.currentItem()
            wanted = current.data(UID) if current else ""
            table.blockSignals(True)
            table.set_rows([
                (group.name, (dates.short_date(group.last.started_at), str(len(group.rows)), group.name))
                for group in self.groups[kind]
            ])
            names = [group.name for group in self.groups[kind]]
            if names:
                table.setCurrentCell(names.index(wanted) if wanted in names else 0, 0)
            table.blockSignals(False)
        self._filter(self.search.text())
        self._show_group()

    def _filter(self, text: str) -> None:
        wanted = history.plain(text)
        for table in self.tables.values():
            for row in range(table.rowCount()):
                table.setRowHidden(row, wanted not in history.plain(table.item(row, 0).data(UID)))

    def _show_group(self) -> None:
        row, groups = self.tables[self.kind].currentRow(), self.groups[self.kind]
        group = groups[row] if 0 <= row < len(groups) else None
        site = self.kind == "site"
        self.months_box.setVisible(site)
        self.others_box.setTitle(T("Avec qui") if site else T("Où"))
        if group is None:
            self.title.setText(
                "" if groups else T("Aucun site noté pour l'instant.") if site
                else T("Aucun binôme noté. Sélectionnez plusieurs plongées, puis « Modifier la sélection… », "
                       "pour remplir ce champ en une fois."))
            self.title.setWordWrap(True)
            for table in (self.facts, self.months, self.others, self.dives):
                table.set_rows([])
            return
        self.title.setText(group.name)
        self.facts.set_rows(history.group_facts(group))
        self.months.set_rows(history.month_rows(group) if site else [])
        self.others.set_rows([
            (name, f"× {count}") for name, count in (group.people() if site else group.places())])
        self.dives.set_rows([
            (dive.uid, (dive.number_text, dates.short_date(dive.started_at), dive.depth_label,
                        dive.duration_label, dive.site, dive.buddy))
            for dive in group.rows
        ])


class DayField(QtWidgets.QWidget):
    """Une date facultative, en ISO ou vide."""

    changed = QtCore.pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.check = QtWidgets.QCheckBox()
        self.check.setToolTip(T("Décochez si la date n'est pas connue."))
        self.day = QtWidgets.QDateEdit()
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd/MM/yyyy")
        self.day.setDate(QtCore.QDate.currentDate())
        self.day.setMinimumWidth(120)
        self.hint = _note()
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.check)
        layout.addWidget(self.day)
        layout.addWidget(self.hint, stretch=1)
        self.check.toggled.connect(self.day.setEnabled)
        self.check.toggled.connect(lambda _: self.changed.emit())
        self.day.dateChanged.connect(lambda _: self.changed.emit())
        self.day.setEnabled(False)

    def value(self) -> str:
        return self.day.date().toString("yyyy-MM-dd") if self.check.isChecked() else ""

    def set_value(self, text: str) -> None:
        day = QtCore.QDate.fromString(text, "yyyy-MM-dd")
        if day.isValid():
            self.day.setDate(day)
        self.check.setChecked(day.isValid())
        self.day.setEnabled(day.isValid())


class DiverPage(QtWidgets.QWidget):
    """Niveau, echeances et exercices valides."""

    opened = QtCore.pyqtSignal(str)
    saved = QtCore.pyqtSignal()

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.loading = False
        self.shown: dict[str, str] = {}
        self.level = QtWidgets.QLineEdit()
        self.level.setPlaceholderText(T("ex. Niveau 2, Open Water…"))
        self.level_date = DayField()
        self.deadlines = {key: DayField() for key in history.deadline_labels()}
        form_box = QtWidgets.QGroupBox(T("Mon niveau et mes échéances"))
        form = QtWidgets.QFormLayout(form_box)
        form.setSpacing(10)
        form.addRow(T("Niveau"), self.level)
        form.addRow(T("Obtenu le"), self.level_date)
        for key, label in history.deadline_labels().items():
            form.addRow(label, self.deadlines[key])
        form.addRow(_note(T(
            "Un rappel s'affiche au-dessus de la liste des plongées quand une échéance "
            "approche ou est dépassée. Tout s'enregistre au fur et à mesure.")))

        self.exercises = DiveList(T("Date"), T("Exercices validés"), T("Site"))
        self.exercises.horizontalHeader().setSectionResizeMode(
            1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.exercises.opened.connect(self.opened)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)
        left = QtWidgets.QVBoxLayout()
        left.addWidget(form_box)
        left.addStretch(1)
        layout.addLayout(left, stretch=1)
        layout.addWidget(_titled(
            T("Exercices validés"), self.exercises,
            _note(T("Notez-les dans l'onglet Carnet de chaque plongée ou fosse."))), stretch=1)

        self.level.editingFinished.connect(self._save)
        for day in (self.level_date, *self.deadlines.values()):
            day.changed.connect(self._save)

    def _fields(self) -> dict[str, DayField]:
        return {"level_date": self.level_date, **self.deadlines}

    def show_rows(self, rows: list[DiveSummary]) -> None:
        values = self.db.diver()
        self.loading = True
        if not self.level.hasFocus() or self.level.text() == self.shown.get("level", ""):
            self.level.setText(values["level"])
        for key, day in self._fields().items():
            day.set_value(values[key])
        self.loading = False
        self.shown = values
        self._show_hints(values)
        self.exercises.set_rows([
            (row.uid, (dates.short_date(row.started_at), row.exercises, sheet.title(row)))
            for row in history.exercises(rows)
        ])

    def _show_hints(self, values: dict[str, str]) -> None:
        today = _dt.date.today()
        for key, field in self.deadlines.items():
            until = history.parse_day(values[key])
            field.hint.setText(history.deadline_text(until, today) if until else "")
            late = until is not None and until < today
            field.hint.setStyleSheet(f"color: {theme.WARN};" if late else "")

    def _save(self) -> None:
        if self.loading:
            return
        values = {"level": self.level.text().strip()} | {
            key: day.value() for key, day in self._fields().items()}
        if values == self.shown:
            return
        self.db.update_diver(values)
        self.shown = values
        self._show_hints(values)
        self.saved.emit()
