"""Boites de dialogue secondaires."""

from __future__ import annotations

from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets

from .. import config, dates, history, sheets
from ..csv_import import CsvDiveRow, CsvParseResult
from ..i18n import T, count_label
from ..sheets.canvas import H, W
from ..storage import Database, HiddenDive
from . import theme
from .qtcanvas import fitted


class HiddenDivesDialog(QtWidgets.QDialog):
    """Gere les plongees masquees: les consulter et les reautoriser.

    Masquer sert surtout aux ordinateurs d'occasion, dont la memoire contient
    encore les plongees de l'ancien proprietaire.
    """

    def __init__(self, db: Database, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle(T("Plongées masquées"))
        self.resize(620, 420)

        intro = QtWidgets.QLabel(
            T("Ces plongées ont été retirées du carnet et ne seront plus "
            "importées, même lors d'une relecture complète.\n"
            "Les restaurer les rend à nouveau importables : relancez ensuite "
            "« Tout relire » pour les récupérer.")
        )
        intro.setWordWrap(True)
        intro.setObjectName("subtitle")

        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.list.setAlternatingRowColors(True)

        self.restore_button = QtWidgets.QPushButton(T("Restaurer la sélection"))
        self.restore_button.setObjectName("primary")
        self.restore_button.clicked.connect(self._restore_selected)
        close_button = QtWidgets.QPushButton(T("Fermer"))
        close_button.clicked.connect(self.accept)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.restore_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(intro)
        layout.addWidget(self.list, stretch=1)
        layout.addLayout(buttons)

        self.restored = 0
        self.reload()

    def reload(self) -> None:
        self.list.clear()
        hidden = self.db.hidden_dives()
        for entry in hidden:
            item = QtWidgets.QListWidgetItem(self._describe(entry))
            item.setData(
                QtCore.Qt.ItemDataRole.UserRole, (entry.device_serial, entry.fingerprint)
            )
            self.list.addItem(item)
        empty = not hidden
        self.restore_button.setEnabled(not empty)
        if empty:
            placeholder = QtWidgets.QListWidgetItem(T("Aucune plongée masquée."))
            placeholder.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
            placeholder.setForeground(QtCore.Qt.GlobalColor.gray)
            self.list.addItem(placeholder)

    @staticmethod
    def _describe(entry: HiddenDive) -> str:
        label = entry.label
        if entry.hidden_at is not None:
            label += T("    (masquée le {short_date})").format(short_date=dates.short_date(entry.hidden_at))
        return label

    def _restore_selected(self) -> None:
        keys = [
            item.data(QtCore.Qt.ItemDataRole.UserRole)
            for item in self.list.selectedItems()
            if item.data(QtCore.Qt.ItemDataRole.UserRole)
        ]
        if not keys:
            QtWidgets.QMessageBox.information(
                self, T("Restaurer"), T("Sélectionnez au moins une plongée dans la liste.")
            )
            return
        for serial, fingerprint in keys:
            self.db.restore_hidden(serial, fingerprint)
        self.restored += len(keys)
        self.reload()
        QtWidgets.QMessageBox.information(
            self,
            T("Restaurer"),
            T("{len} plongée(s) à nouveau importable(s).\n\nLancez « Tout relire » pour les récupérer depuis l'ordinateur.").format(len=len(keys)),
        )


class CsvImportDialog(QtWidgets.QDialog):
    """Choix des plongees a importer parmi celles lues dans un carnet CSV."""

    def __init__(self, result: CsvParseResult, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(T("Importer un carnet CSV"))
        self.resize(640, 480)

        summary = count_label(
            len(result.rows),
            "{count} plongée trouvée.",
            "{count} plongées trouvées.",
        )
        if result.errors:
            summary += " " + count_label(
                len(result.errors),
                "{count} ligne ignorée.",
                "{count} lignes ignorées.",
            )
        intro = QtWidgets.QLabel(summary)
        intro.setWordWrap(True)
        intro.setObjectName("subtitle")

        self.list = QtWidgets.QListWidget()
        self.list.setAlternatingRowColors(True)
        for row in result.rows:
            label = row.label
            if row.duplicate:
                label += T("    (déjà importée)")
            item = QtWidgets.QListWidgetItem(label)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                QtCore.Qt.CheckState.Unchecked
                if row.duplicate
                else QtCore.Qt.CheckState.Checked
            )
            if row.duplicate:
                item.setForeground(QtCore.Qt.GlobalColor.gray)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, row)
            self.list.addItem(item)

        select_all = QtWidgets.QPushButton(T("Tout cocher"))
        select_all.clicked.connect(lambda: self._set_all(QtCore.Qt.CheckState.Checked))
        select_none = QtWidgets.QPushButton(T("Tout décocher"))
        select_none.clicked.connect(lambda: self._set_all(QtCore.Qt.CheckState.Unchecked))
        top_buttons = QtWidgets.QHBoxLayout()
        top_buttons.addWidget(select_all)
        top_buttons.addWidget(select_none)
        top_buttons.addStretch(1)

        self.import_button = QtWidgets.QPushButton(T("Importer la sélection"))
        self.import_button.setObjectName("primary")
        self.import_button.setEnabled(bool(result.rows))
        self.import_button.clicked.connect(self.accept)
        cancel_button = QtWidgets.QPushButton(T("Annuler"))
        cancel_button.clicked.connect(self.reject)
        bottom_buttons = QtWidgets.QHBoxLayout()
        bottom_buttons.addStretch(1)
        bottom_buttons.addWidget(cancel_button)
        bottom_buttons.addWidget(self.import_button)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(intro)
        if result.errors:
            errors_label = QtWidgets.QLabel("\n".join(result.errors[:10]))
            errors_label.setWordWrap(True)
            errors_label.setObjectName("subtitle")
            layout.addWidget(errors_label)
        layout.addLayout(top_buttons)
        layout.addWidget(self.list, stretch=1)
        layout.addLayout(bottom_buttons)

    def _set_all(self, state: QtCore.Qt.CheckState) -> None:
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def selected_rows(self) -> list[CsvDiveRow]:
        rows = []
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.checkState() == QtCore.Qt.CheckState.Checked:
                rows.append(item.data(QtCore.Qt.ItemDataRole.UserRole))
        return rows


def apply_theme(dialog: QtWidgets.QDialog) -> None:
    """Applique la feuille de style sombre a une boite de dialogue isolee."""
    dialog.setStyleSheet(theme.STYLESHEET)


# -- saisie -------------------------------------------------------------------


def suits() -> list[str]:
    """Combinaisons proposees, en plus de celles deja notees."""
    return [T("Shorty"), "3 mm", "5 mm", "7 mm", T("Semi-étanche"), T("Étanche")]


def completed(names: list[str]) -> QtWidgets.QLineEdit:
    """Champ libre qui propose les noms deja saisis."""
    line = QtWidgets.QLineEdit()
    helper = QtWidgets.QCompleter(names, line)
    helper.setCaseSensitivity(QtCore.Qt.CaseSensitivity.CaseInsensitive)
    helper.setFilterMode(QtCore.Qt.MatchFlag.MatchContains)
    line.setCompleter(helper)
    return line


def optional_spin(maximum: float, suffix: str, step: float = 1.0, decimals: int = 0) -> QtWidgets.QDoubleSpinBox:
    """Nombre facultatif: -1 quand le plongeur n'a rien note."""
    spin = QtWidgets.QDoubleSpinBox()
    spin.setRange(-1, maximum)
    spin.setDecimals(decimals)
    spin.setSingleStep(step)
    spin.setSuffix(suffix)
    spin.setSpecialValueText(T("non noté"))
    spin.setValue(-1)
    return spin


def moment_edit() -> QtWidgets.QDateTimeEdit:
    edit = QtWidgets.QDateTimeEdit(QtCore.QDateTime.currentDateTime())
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("dd/MM/yyyy HH:mm")
    return edit


def measure_spins() -> tuple[QtWidgets.QDoubleSpinBox, QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox]:
    """Profondeur, duree et temperature; la plus petite valeur veut dire « inconnue »."""
    depth = QtWidgets.QDoubleSpinBox()
    depth.setRange(0, 330)
    depth.setDecimals(1)
    depth.setSuffix(" m")
    minutes = QtWidgets.QSpinBox()
    minutes.setRange(0, 999)
    minutes.setSuffix(" min")
    temperature = QtWidgets.QDoubleSpinBox()
    temperature.setRange(-10, 45)
    temperature.setDecimals(1)
    temperature.setSuffix(" °C")
    temperature.setValue(-10)
    for spin in (depth, minutes, temperature):
        spin.setSpecialValueText(T("inconnue"))
    return depth, minutes, temperature


class ManualDiveDialog(QtWidgets.QDialog):
    """Ajoute une plongee faite sans ordinateur."""

    def __init__(self, db: Database, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.uid = ""
        self.setWindowTitle(T("Ajouter une plongée"))
        self.setMinimumWidth(460)
        rows = db.list_dives()
        self.moment = moment_edit()
        self.site = completed(sorted({row.site for row in rows if row.site}, key=str.casefold))
        self.buddy = completed([group.name for group in history.companions(rows)])
        self.depth, self.minutes, self.temperature = measure_spins()
        self.fresh = QtWidgets.QCheckBox(T("Eau douce"))
        self.training = QtWidgets.QCheckBox(T("Entraînement : ne pas compter comme une plongée"))

        form = QtWidgets.QFormLayout()
        form.setSpacing(9)
        intro = QtWidgets.QLabel(T(
            "Pour une plongée faite sans ordinateur. Laissez « inconnue » ce que vous ne savez "
            "plus : rien ne sera inventé."))
        intro.setObjectName("subtitle")
        intro.setWordWrap(True)
        form.addRow(intro)
        for label, widget in (
            (T("Date et heure"), self.moment), (T("Site"), self.site), (T("Binôme"), self.buddy),
            (T("Profondeur max"), self.depth), (T("Durée"), self.minutes),
            (T("Température au fond"), self.temperature), ("", self.fresh), ("", self.training),
        ):
            form.addRow(label, widget)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(T("Ajouter"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        buttons.addButton(T("Annuler"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._add)
        buttons.rejected.connect(self.reject)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _add(self) -> None:
        temperature = self.temperature.value()
        self.uid = self.db.create_dive(
            self.moment.dateTime().toPyDateTime().replace(second=0, microsecond=0, tzinfo=None),
            self.depth.value(), self.minutes.value() * 60,
            temperature if temperature > -5 else None,
            "fresh" if self.fresh.isChecked() else "salt", self.site.text().strip(),
        )
        self.db.update_annotations(
            self.uid, buddy=self.buddy.text().strip(), training=self.training.isChecked())
        self.accept()


class BulkEditDialog(QtWidgets.QDialog):
    """Applique les memes valeurs a plusieurs plongees: seules les lignes cochees changent."""

    def __init__(self, db: Database, uids: list[str], parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.db, self.uids = db, uids
        self.setWindowTitle(T("Modifier {count} plongées").format(count=len(uids)))
        self.setMinimumWidth(500)
        rows = db.list_dives()
        self.site = completed(sorted({row.site for row in rows if row.site}, key=str.casefold))
        self.buddy = completed([group.name for group in history.companions(rows)])
        self.suit = completed(suits())
        self.weight = optional_spin(40, " kg", .5, 1)
        self.visibility = optional_spin(99, " m")
        self.volume = QtWidgets.QDoubleSpinBox()
        self.volume.setRange(1, 40)
        self.volume.setSuffix(" L")
        self.volume.setValue(config.settings().tank_volume)
        self.volume.setDecimals(1)
        self.pressures = QtWidgets.QLabel(T("la consommation n'est pas calculée"))
        self.training = QtWidgets.QComboBox()
        self.training.addItem(T("Entraînement, non compté"), True)
        self.training.addItem(T("Vraie plongée"), False)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(9)
        self.checks: dict[str, QtWidgets.QCheckBox] = {}
        for index, (name, label, widget) in enumerate((
            ("buddy", T("Binôme"), self.buddy), ("site", T("Site"), self.site),
            ("suit", T("Combinaison"), self.suit), ("weight", T("Lestage"), self.weight),
            ("visibility", T("Visibilité"), self.visibility), ("tank_volume", T("Bloc"), self.volume),
            ("pressures", T("Pressions inconnues"), self.pressures),
            ("training", T("Type"), self.training),
        )):
            check = QtWidgets.QCheckBox(label)
            check.toggled.connect(widget.setEnabled)
            check.toggled.connect(lambda _: self._update())
            widget.setEnabled(False)
            self.checks[name] = check
            grid.addWidget(check, index, 0)
            grid.addWidget(widget, index, 1)
        grid.setColumnStretch(1, 1)
        intro = QtWidgets.QLabel(T("Cochez ce que vous voulez changer ; le reste ne bouge pas."))
        intro.setObjectName("subtitle")
        buttons = QtWidgets.QDialogButtonBox()
        self.save_button = buttons.addButton(
            T("Appliquer"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_button.setObjectName("primary")
        buttons.addButton(T("Annuler"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addLayout(grid)
        layout.addWidget(buttons)
        self._update()

    def _update(self) -> None:
        self.save_button.setEnabled(any(check.isChecked() for check in self.checks.values()))

    def values(self) -> dict[str, object]:
        known = {
            "buddy": self.buddy.text().strip(), "site": self.site.text().strip(),
            "suit": self.suit.text().strip(), "weight": self.weight.value(),
            "visibility": self.visibility.value(), "tank_volume": self.volume.value(),
            "training": self.training.currentData(),
        }
        chosen: dict[str, object] = {
            name: value for name, value in known.items() if self.checks[name].isChecked()}
        if self.checks["pressures"].isChecked():
            chosen |= {"pressure_start": 0.0, "pressure_end": 0.0}
        return chosen

    def _apply(self) -> None:
        values = self.values()
        for uid in self.uids:
            self.db.update_annotations(uid, **values)
        self.accept()


# -- images -------------------------------------------------------------------


def year_image(review: history.Review, dpi: int = 300) -> QtGui.QImage:
    """Bilan d'une annee, en image."""
    unit = dpi / 25.4
    image = QtGui.QImage(round(W * unit), round(H * unit), QtGui.QImage.Format.Format_RGB32)
    image.fill(QtCore.Qt.GlobalColor.white)
    painter = QtGui.QPainter(image)
    with fitted(painter, "A5R", unit) as canvas:
        sheets.year.draw(canvas, review)
    painter.end()
    return image


def save_image(image: QtGui.QImage, name: str, folder: Path, parent: QtWidgets.QWidget) -> str:
    """Demande ou ranger l'image; rend le chemin, ou rien."""
    path, _ = QtWidgets.QFileDialog.getSaveFileName(
        parent, T("Enregistrer l'image"), str(folder / name), "PNG (*.png);;JPEG (*.jpg)")
    if not path:
        return ""
    if not Path(path).suffix:
        path += ".png"
    if not image.save(path):
        QtWidgets.QMessageBox.warning(
            parent, T("Enregistrer l'image"), T("L'image n'a pas pu être écrite à cet endroit."))
        return ""
    return path


class ImageDialog(QtWidgets.QDialog):
    """Apercu d'une image a enregistrer ou a coller dans un message."""

    def __init__(self, image: QtGui.QImage, title: str, name: str, folder: Path,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.image, self.name, self.folder = image, name, folder
        self.setWindowTitle(title)
        self.resize(620, 900)
        self.preview = QtWidgets.QLabel()
        self.preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(280, 380)
        self.preview.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Ignored)
        self.note = QtWidgets.QLabel()
        self.note.setObjectName("subtitle")
        copy = QtWidgets.QPushButton(T("Copier l'image"))
        copy.setToolTip(T("Puis collez-la dans un message ou un courriel."))
        copy.clicked.connect(self.copy)
        save = QtWidgets.QPushButton(T("Enregistrer…"))
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        close = QtWidgets.QPushButton(T("Fermer"))
        close.clicked.connect(self.reject)
        line = QtWidgets.QHBoxLayout()
        line.addWidget(self.note, stretch=1)
        for widget in (close, copy, save):
            line.addWidget(widget)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.preview, stretch=1)
        layout.addLayout(line)

    def copy(self) -> None:
        QtWidgets.QApplication.clipboard().setImage(self.image)
        self.note.setText(T("Image copiée."))

    def save(self) -> None:
        path = save_image(self.image, self.name, self.folder, self)
        if path:
            self.note.setText(T("Image enregistrée."))

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event: QtGui.QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit()

    def _fit(self) -> None:
        ratio = self.devicePixelRatioF()
        scaled = QtGui.QPixmap.fromImage(self.image).scaled(
            self.preview.size() * ratio, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.preview.setPixmap(scaled)
