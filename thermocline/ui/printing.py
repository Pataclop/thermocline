"""Impression d'une plongee: fiche en couleur, ou classique en noir sur blanc.

Les designs en couleur sont dans `thermocline/sheets/`; la fiche classique, traits fins et
aucun aplat, est dessinee ici. `draw_sheet` est la seule entree: l'apercu,
l'imprimante et le PDF l'appellent tous les trois, ce qu'on voit est ce qui sort.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6 import QtCore, QtGui, QtPrintSupport, QtWidgets

from .. import analytics, config, dates, places, sheet, sheets
from ..analytics import DiveStats
from ..i18n import T
from ..models import Dive, Sample
from ..storage import DiveSummary
from . import qtcanvas
from .dialogs import ImageDialog

MARGIN = 7.0
"""Marge en mm: la plupart des imprimantes laissent 4 a 6 mm de blanc."""
PREVIEW_DPI = 300
IMAGE_DPI = 300
CHART_SHARE = 0.34
"""Part de la hauteur de page donnee a la courbe."""
BLANK = 24.0
"""Hauteur toujours laissee blanche en bas (mm, en A6)."""
MAX_NOTE_LINES = 7
SPEED_HEIGHT = 11.5
"""Hauteur prise par la vitesse de remontee sous le profil (mm, en A6)."""

CLASSIC = sheet.Look()
BLACK = QtGui.QColor(0, 0, 0)
Align = QtCore.Qt.AlignmentFlag
PAGE_IDS = {
    "A6": QtGui.QPageSize.PageSizeId.A6,
    "A5": QtGui.QPageSize.PageSizeId.A5,
    "A4": QtGui.QPageSize.PageSizeId.A4,
}


@dataclass
class PrintableDive:
    """Tout ce qu'il faut pour dessiner une fiche."""

    summary: DiveSummary
    dive: Dive
    stats: DiveStats


# -- dessin ----------------------------------------------------------------


class _Pen:
    """Peintre en millimetres: garde l'echelle et le facteur de police."""

    def __init__(self, painter: QtGui.QPainter, unit: float, zoom: float) -> None:
        self.p = painter
        self.unit = unit
        self.zoom = zoom
        self.p.setBrush(QtCore.Qt.BrushStyle.NoBrush)

    def line_style(
        self, width: float, style: QtCore.Qt.PenStyle = QtCore.Qt.PenStyle.SolidLine
    ) -> None:
        pen = QtGui.QPen(BLACK, width * self.unit)
        pen.setStyle(style)
        if style is QtCore.Qt.PenStyle.DotLine:
            # A cette finesse, les points standard se rejoignent en un trait.
            pen.setDashPattern([3, 7])
        pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
        self.p.setPen(pen)

    def font(self, height: float, bold: bool = False) -> QtGui.QFontMetricsF:
        """Police dont la hauteur nominale est donnee en mm."""
        font = QtGui.QFont(QtWidgets.QApplication.font().family())
        font.setPixelSize(max(round(height * self.zoom * self.unit), 1))
        font.setBold(bold)
        self.p.setFont(font)
        self.p.setPen(BLACK)
        return QtGui.QFontMetricsF(font, self.p.device())

    def rect(self, x: float, y: float, w: float, h: float) -> QtCore.QRectF:
        u = self.unit
        return QtCore.QRectF(x * u, y * u, w * u, h * u)

    def text(
        self, x: float, y: float, w: float, h: float, text: str,
        align: Align = Align.AlignLeft,
    ) -> None:
        """Une ligne, abregee par des points de suspension si elle deborde."""
        metrics = QtGui.QFontMetricsF(self.p.font(), self.p.device())
        fitted = metrics.elidedText(
            text, QtCore.Qt.TextElideMode.ElideRight, w * self.unit
        )
        flags = align | Align.AlignVCenter | QtCore.Qt.TextFlag.TextSingleLine | QtCore.Qt.TextFlag.TextDontClip
        self.p.drawText(self.rect(x, y, w, h), int(flags), fitted)

    def side_title(
        self, x: float, middle: float, text: str,
        style: QtCore.Qt.PenStyle | None = QtCore.Qt.PenStyle.SolidLine,
    ) -> None:
        """Titre d'axe vertical, centre sur `middle`, suivi de son trait."""
        size = self.font(2.2).horizontalAdvance(text) / self.unit + 0.5
        sample = 5.0 * self.zoom if style is not None else 0.0
        total = size + (sample + 1.0 * self.zoom if sample else 0.0)
        width = 3.0 * self.zoom
        self.p.save()
        self.p.translate(x * self.unit, (middle + total / 2) * self.unit)
        self.p.rotate(-90)
        self.text(0, 0, size, width, text)
        if style is not None:
            solid = style is QtCore.Qt.PenStyle.SolidLine
            self.line_style((0.4 if solid else 0.25) * self.zoom, style)
            self.line(total - sample, width / 2, total, width / 2)
        self.p.restore()

    def line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        u = self.unit
        self.p.drawLine(QtCore.QPointF(x1 * u, y1 * u), QtCore.QPointF(x2 * u, y2 * u))

    def curve(self, points: Sequence[tuple[float, float]]) -> None:
        u = self.unit
        self.p.drawPolyline(
            QtGui.QPolygonF([QtCore.QPointF(x * u, y * u) for x, y in points])
        )


def draw_sheet(
    painter: QtGui.QPainter,
    item: PrintableDive,
    paper: str,
    unit: float,
    look: sheet.Look = CLASSIC,
) -> None:
    """Dessine une fiche a l'origine du peintre; `unit` = pixels par mm."""
    if look.colored:
        with qtcanvas.fitted(painter, paper, unit) as canvas:
            sheets.draw(
                canvas, look.design, item.summary, item.dive, item.stats,
                look.speed, places.find(item.summary.site) if look.map else None,
            )
        return
    width, height = sheet.FICHE_SIZES[paper]
    # Une A4 n'a pas besoin de caracteres deux fois plus gros qu'une A6.
    zoom = {"A6": 1.0, "A5R": 1.15, "A5": 1.25, "A4": 1.5}[paper]
    pen = _Pen(painter, unit, zoom)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

    summary, dive = item.summary, item.dive
    left, inner = MARGIN, width - 2 * MARGIN
    y = MARGIN

    # -- en-tete
    pen.font(5.0, bold=True)
    pen.text(left, y, inner - 23 * zoom, 6.5 * zoom, sheet.title(summary))
    pen.font(6.0, bold=True)
    pen.text(left + inner - 22 * zoom, y, 22 * zoom, 6.5 * zoom,
             f"#{summary.number_text}", Align.AlignRight)
    y += 6.5 * zoom
    pen.font(3.0)
    water = T("eau douce") if dive.salinity == "fresh" else T("eau de mer")
    header = [dates.long_datetime(summary.started_at), water]
    if dive.mode.label != dive.gas_label:
        header.insert(1, dive.mode.label)
    pen.text(left, y, inner, 4.2 * zoom, " · ".join(header))
    y += 5.2 * zoom
    pen.line_style(0.25)
    pen.line(left, y, left + inner, y)
    y += 1.5 * zoom

    # Hauteurs du bas vers le haut: ce qui n'est pas utilise reste blanc, pour
    # un tampon ou quelques mots a la main.
    main, others = sheet.split_parameters(sheet.parameters(summary, dive, item.stats))
    row_height = 4.0 * zoom
    key_height = 12.0 * zoom
    table_height = -(-len(others) // 2) * row_height

    line_height = pen.font(2.8).lineSpacing() / unit
    people = [T("Binôme : {buddy}").format(buddy=summary.buddy)] if summary.buddy else []
    if summary.rating:
        people.append(T("Note : {rating}/5").format(rating=summary.rating))
    lines = [" · ".join(people)] if people else []
    wrapped, _ = _wrap(" ".join(sheet.notes(summary).split()), painter.font(), painter.device(),
                       [inner * unit] * (MAX_NOTE_LINES - len(lines)))
    lines += wrapped

    # Seules des notes tres longues rognent la courbe, jamais la zone blanche.
    used = key_height + table_height + len(lines) * line_height + 5.0 * zoom
    blank = BLANK * min(zoom, 1.25)
    chart = min(height * CHART_SHARE, height - MARGIN - blank - used - y)
    _draw_profile(pen, item, left, y, inner, chart, look.speed)
    keys = y + chart + 1.0 * zoom
    table = keys + key_height + 1.0 * zoom

    # -- valeurs cles, en grand
    pen.line_style(0.15)
    pen.line(left, keys, left + inner, keys)
    pen.line(left, keys + key_height, left + inner, keys + key_height)
    cell = inner / max(len(main), 1)
    for index, (label, value) in enumerate(main):
        at = left + index * cell
        pen.font(2.6)
        pen.text(at, keys + 1.0 * zoom, cell, 3.2 * zoom, label, Align.AlignHCenter)
        pen.font(5.4, bold=True)
        pen.text(at, keys + 4.2 * zoom, cell, 7.0 * zoom, value, Align.AlignHCenter)

    # -- autres parametres, sur deux colonnes
    cell = inner / 2
    for index, (label, value) in enumerate(others):
        at = left + (index % 2) * cell
        top = table + (index // 2) * row_height
        pen.font(2.7)
        pen.text(at, top, 20 * zoom, row_height, label)
        pen.font(2.7, bold=True)
        pen.text(at + 20 * zoom, top, cell - 20 * zoom - 1, row_height, value)

    # -- binome et notes
    pen.font(2.8)
    top = table + table_height + 1.5 * zoom
    for index, line in enumerate(lines):
        pen.text(left, top + index * line_height, inner, line_height, line)


def _wrap(
    text: str, font: QtGui.QFont, device: QtGui.QPaintDevice, widths: Sequence[float]
) -> tuple[list[str], bool]:
    """Coupe un texte en lignes de largeurs donnees; dit si tout y tient.

    Le surplus reste sur la derniere ligne, que `_Pen.text` abrege.
    """
    metrics = QtGui.QFontMetricsF(font, device)
    lines: list[str] = []
    words = text.split()
    for rank, width in enumerate(widths):
        if not words:
            break
        count = 1
        while (
            count < len(words)
            and metrics.horizontalAdvance(" ".join(words[: count + 1])) <= width
        ):
            count += 1
        if rank == len(widths) - 1 and count < len(words):
            lines.append(" ".join(words))
            return lines, False
        lines.append(" ".join(words[:count]))
        words = words[count:]
    return lines, True


def _draw_profile(
    pen: _Pen, item: PrintableDive, x: float, y: float, w: float, h: float,
    speed: bool = True,
) -> None:
    """Profondeur en trait plein, temperature en tirets, vitesse au-dessous."""
    zoom = pen.zoom
    samples = analytics.effective_samples(item.dive)
    if len(samples) < 2:
        pen.font(3.0)
        pen.text(x, y, w, h, T("Aucun profil enregistré"), Align.AlignHCenter)
        return

    temps = [(s.time, s.temperature) for s in samples if s.temperature is not None]
    dash = QtCore.Qt.PenStyle.DashLine
    dot = QtCore.Qt.PenStyle.DotLine

    # Les titres sont ecrits le long des axes: toute la hauteur va aux courbes.
    gutter = 9.0 * zoom
    left, right = x + gutter, x + w - (gutter if temps else 1.0)
    # Sur une courbe deja rognee par de longues notes, la vitesse disparait.
    strip = SPEED_HEIGHT * zoom if speed and h >= 36.0 * zoom else 0.0
    top, bottom = y + 1.5 * zoom, y + h - 4.5 * zoom - strip
    start, end = samples[0].time, max(samples[-1].time, samples[0].time + 1)
    deepest = max(samples, key=lambda s: s.depth)
    floor = max(deepest.depth * 1.08, 1.0)

    def px(time: float) -> float:
        return left + (time - start) / (end - start) * (right - left)

    def py(depth: float) -> float:
        return top + max(depth, 0.0) / floor * (bottom - top)

    # -- grille et graduations
    text_height = 3.0 * zoom
    for depth in sheet.ticks(0.0, floor):
        pen.line_style(0.1, dot)
        pen.line(left, py(depth), right, py(depth))
        pen.font(2.4)
        pen.text(x + 3 * zoom, py(depth) - text_height / 2, gutter - 4.0 * zoom, text_height,
                 f"{depth:g}", Align.AlignRight)
    for minute in sheet.ticks(start / 60.0, end / 60.0, 6):
        at = px(minute * 60.0)
        pen.line_style(0.15)
        pen.line(at, bottom, at, bottom + 0.8 * zoom)
        pen.font(2.4)
        pen.text(at - 6 * zoom, bottom + 1.0 * zoom, 12 * zoom, text_height,
                 f"{minute:g}", Align.AlignHCenter)
    pen.font(2.4)
    pen.text(x, bottom + 1.0 * zoom, gutter - 1.0 * zoom, text_height, "min",
             Align.AlignRight)
    pen.line_style(0.2)
    pen.line(left, top, left, bottom)
    pen.line(left, bottom, right, bottom)

    # -- temperature, sur l'axe de droite
    if temps:
        values = [value for _, value in temps]
        low, high = min(values), max(values)
        pad = max((high - low) * 0.1, 0.5)
        low, high = low - pad, high + pad

        def ty(value: float) -> float:
            return bottom - (value - low) / (high - low) * (bottom - top)

        pen.line_style(0.2)
        pen.line(right, top, right, bottom)
        for value in sheet.ticks(low, high, 4):
            pen.line_style(0.15)
            pen.line(right, ty(value), right + 0.8 * zoom, ty(value))
            pen.font(2.4)
            pen.text(right + 1.2 * zoom, ty(value) - text_height / 2,
                     gutter - 1.2 * zoom, text_height, f"{value:g}")
        pen.line_style(0.25 * zoom, dash)
        pen.curve([(px(time), ty(value)) for time, value in temps])

    # -- profondeur
    pen.line_style(0.4 * zoom)
    pen.curve([(px(s.time), py(s.depth)) for s in samples])

    # -- titres des axes, chacun avec un echantillon de son trait
    middle = (top + bottom) / 2
    pen.side_title(x, middle, T("Profondeur (m)"))
    if temps:
        pen.side_title(x + w - 3.0 * zoom, middle, T("Température (°C)"), dash)

    if strip:
        _draw_speed(pen, samples, x, bottom + 5.2 * zoom, strip - 1.7 * zoom,
                    left, right, px)


def _draw_speed(
    pen: _Pen,
    samples: Sequence[Sample],
    x: float,
    top: float,
    height: float,
    left: float,
    right: float,
    px: Callable[[float], float],
) -> None:
    """Vitesse de remontee sous le profil, avec la limite en pointilles.

    Les descentes restent a zero: seule la remontee est a surveiller.
    """
    zoom = pen.zoom
    limit = analytics.LIMITS.ascent_limit
    # La vitesse est une moyenne glissante: on la place au milieu de sa fenetre.
    shift = analytics.LIMITS.rate_window / 2
    rates = [
        (time - shift, max(rate, 0.0))
        for time, rate in analytics.vertical_rates(list(samples))
    ]
    # Graduation toujours au-dessus du maximum, et au moins deux fois la limite:
    # d'une fiche a l'autre, les courbes restent comparables.
    steps = max(math.ceil(max((rate for _, rate in rates), default=0.0) / limit), 2)
    highest = steps * limit
    base = top + height

    def ry(rate: float) -> float:
        # Le haut laisse la place d'une valeur ecrite sur le plus haut pic.
        return base - rate / highest * (height - 1.0 * zoom)

    pen.line_style(0.2)
    pen.line(left, top, left, base)
    pen.line(left, base, right, base)
    pen.line_style(0.12, QtCore.Qt.PenStyle.DashLine)
    pen.line(left, ry(limit), right, ry(limit))
    pen.line_style(0.1, QtCore.Qt.PenStyle.DotLine)
    pen.line(left, ry(highest), right, ry(highest))
    pen.line_style(0.25 * zoom)
    pen.curve([(max(px(time), left), ry(rate)) for time, rate in rates])

    # Vitesse maximale de chaque remontee, en tout petit.
    metrics = pen.font(2.0)
    for time, rate in sheet.peaks(rates, limit / 2, 3.6 * zoom / (px(1.0) - px(0.0))):
        text = f"{rate:.0f}"
        size = metrics.horizontalAdvance(text) / pen.unit + 0.4
        at, above = px(time) - size / 2, ry(rate) - 2.4 * zoom
        if above < top - 1.2 * zoom:
            # Au ras du haut, la valeur toucherait les minutes: a cote du pic.
            at, above = px(time) + 1.0 * zoom, top - 1.0 * zoom
        at = min(max(at, left + 0.4), right - size)
        # Fond blanc: les pointilles ne barrent pas le chiffre.
        pen.p.fillRect(pen.rect(at, above, size, 2.1 * zoom), QtCore.Qt.GlobalColor.white)
        pen.text(at, above, size + 0.5, 2.1 * zoom, text)

    text_height = 3.0 * zoom
    pen.font(2.4)
    for rate in (0.0, limit, highest):
        pen.text(x + 3 * zoom, ry(rate) - text_height / 2, left - x - 4.0 * zoom,
                 text_height, f"{rate:g}", Align.AlignRight)
    pen.text(right + 1.2 * zoom, ry(limit) - text_height / 2, 8.0 * zoom,
             text_height, "m/min")
    pen.side_title(x, (top + base) / 2, T("Remontée"), None)


def draw_page(
    painter: QtGui.QPainter,
    items: Sequence[PrintableDive],
    fiche: str,
    paper: str,
    unit: float,
    look: sheet.Look = CLASSIC,
) -> None:
    """Dispose les fiches d'une feuille, avec un filet pour les decouper."""
    width, height = sheet.FICHE_SIZES[fiche]
    columns, _, _ = sheet.tiling(fiche, paper)
    for index, item in enumerate(items):
        painter.save()
        painter.translate(
            (index % columns) * width * unit, (index // columns) * height * unit
        )
        draw_sheet(painter, item, fiche, unit, look)
        if paper != fiche:
            pen = _Pen(painter, unit, 1.0)
            pen.line_style(0.1, QtCore.Qt.PenStyle.DotLine)
            painter.drawRect(pen.rect(0, 0, width, height))
        painter.restore()


def pages(
    items: Sequence[PrintableDive], fiche: str, paper: str
) -> list[Sequence[PrintableDive]]:
    """Repartit les fiches entre les feuilles."""
    columns, rows, _ = sheet.tiling(fiche, paper)
    size = columns * rows
    return [items[start : start + size] for start in range(0, len(items), size)]


def render_image(
    items: Sequence[PrintableDive], fiche: str, paper: str, dpi: int = PREVIEW_DPI,
    look: sheet.Look = CLASSIC,
) -> QtGui.QImage:
    """Une feuille en image, pour l'apercu."""
    width, height = sheet.PAPER_SIZES[paper]
    if sheet.tiling(fiche, paper)[2]:
        width, height = height, width
    unit = dpi / 25.4
    image = QtGui.QImage(
        round(width * unit), round(height * unit), QtGui.QImage.Format.Format_RGB32
    )
    image.fill(QtCore.Qt.GlobalColor.white)
    painter = QtGui.QPainter(image)
    draw_page(painter, items, fiche, paper, unit, look)
    painter.end()
    return image


# -- sortie papier ou PDF --------------------------------------------------


def orientation(fiche: str, paper: str) -> QtGui.QPageLayout.Orientation:
    if sheet.tiling(fiche, paper)[2]:
        return QtGui.QPageLayout.Orientation.Landscape
    return QtGui.QPageLayout.Orientation.Portrait


def configure(
    printer: QtPrintSupport.QPrinter, fiche: str, paper: str, look: sheet.Look = CLASSIC
) -> None:
    """Regle format, orientation et couleur."""
    printer.setPageSize(QtGui.QPageSize(PAGE_IDS[paper]))
    printer.setPageOrientation(orientation(fiche, paper))
    printer.setFullPage(True)
    modes = QtPrintSupport.QPrinter.ColorMode
    printer.setColorMode(modes.Color if look.colored else modes.GrayScale)


def supports(info: QtPrintSupport.QPrinterInfo, paper: str) -> bool:
    """Vrai si le pilote accepte ce format; une liste vide ne prouve rien."""
    sizes = [size.id() for size in info.supportedPageSizes()]
    if paper == "A4" or not sizes or PAGE_IDS[paper] in sizes:
        return True
    # Un pilote peut accepter des tailles libres, mais dans des bornes qui
    # excluent les petits formats.
    if not info.supportsCustomPageSizes():
        return False
    unit = QtGui.QPageSize.Unit.Millimeter
    low = info.minimumPhysicalPageSize().size(unit)
    high = info.maximumPhysicalPageSize().size(unit)
    width, height = sheet.PAPER_SIZES[paper]
    return (
        low.width() <= width <= high.width() and low.height() <= height <= high.height()
    )


def print_sheets(
    device: QtGui.QPagedPaintDevice,
    items: Sequence[PrintableDive],
    fiche: str,
    paper: str,
    look: sheet.Look = CLASSIC,
) -> bool:
    """Imprime toutes les feuilles. Rend faux si la sortie refuse de s'ouvrir.

    Si l'imprimante impose une feuille plus petite que prevu, tout est reduit
    pour tenir; si elle est plus grande, les fiches gardent leur vraie taille.
    """
    painter = QtGui.QPainter()
    if not painter.begin(device):
        return False
    try:
        width, height = sheet.PAPER_SIZES[paper]
        if sheet.tiling(fiche, paper)[2]:
            width, height = height, width
        unit = device.logicalDpiX() / 25.4
        page = device.pageLayout().fullRect(QtGui.QPageLayout.Unit.Millimeter)
        scale = min(1.0, page.width() / width, page.height() / height)
        painter.scale(scale, scale)
        for index, group in enumerate(pages(items, fiche, paper)):
            if index and not device.newPage():
                return False
            draw_page(painter, group, fiche, paper, unit, look)
    finally:
        ended = painter.end()
    return ended


class PrintDialog(QtWidgets.QDialog):
    """Apercu, choix du format, puis imprimante ou PDF."""

    def __init__(
        self,
        items: list[PrintableDive],
        settings: config.Settings,
        parent: QtWidgets.QWidget | None = None,
        locate: Callable[[DiveSummary, QtWidgets.QWidget], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.items = items
        self.locate = locate
        self.settings = settings
        self.page = 0
        self.done_message = ""
        self.setWindowTitle(T("Imprimer"))
        self.resize(820, 800)

        self.design_combo = QtWidgets.QComboBox()
        names = {"classique": T("Classique (noir et blanc)"), **sheets.labels()}
        for name in sheet.DESIGNS:
            self.design_combo.addItem(names[name], name)
        self.design_combo.setCurrentIndex(
            self.design_combo.findData(sheet.design_name(settings.print_design))
        )
        self.speed_check = QtWidgets.QCheckBox(T("Vitesse de remontée"))
        self.speed_check.setChecked(settings.print_speed)
        self.map_check = QtWidgets.QCheckBox(T("Carte du site"))
        self.map_check.setChecked(settings.print_map)
        self.place_button = QtWidgets.QPushButton(T("Placer le site…"))
        self.place_button.setAutoDefault(False)
        self.place_button.clicked.connect(self._place_site)
        self._update_map_check()
        self.design_combo.currentIndexChanged.connect(self._on_design_changed)
        self.speed_check.toggled.connect(lambda: self.refresh())
        self.map_check.toggled.connect(lambda: self.refresh())

        self.fiche_combo = QtWidgets.QComboBox()
        for name in sheet.FICHE_SIZES:
            self.fiche_combo.addItem(sheet.fiche_label(name), name)
        self.fiche_combo.setCurrentIndex(
            self.fiche_combo.findData(sheet.fiche_name(settings.print_format))
        )
        self.paper_combo = QtWidgets.QComboBox()
        self._fill_papers(settings.print_paper)
        self.fiche_combo.currentIndexChanged.connect(self._on_fiche_changed)
        self.paper_combo.currentIndexChanged.connect(self._on_paper_changed)

        self.previous_button = QtWidgets.QPushButton("‹")
        self.previous_button.clicked.connect(lambda: self._turn(-1))
        self.next_button = QtWidgets.QPushButton("›")
        self.next_button.clicked.connect(lambda: self._turn(1))
        self.page_label = QtWidgets.QLabel()

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel(T("Fiche")))
        top.addWidget(self.fiche_combo)
        top.addWidget(QtWidgets.QLabel(T("Feuille")))
        top.addWidget(self.paper_combo)
        top.addWidget(self.place_button)
        top.addStretch(1)
        options = QtWidgets.QHBoxLayout()
        options.addWidget(QtWidgets.QLabel(T("Design")))
        options.addWidget(self.design_combo)
        options.addWidget(self.speed_check)
        options.addWidget(self.map_check)
        options.addStretch(1)
        for widget in (self.previous_button, self.page_label, self.next_button):
            options.addWidget(widget)

        self.preview = QtWidgets.QLabel()
        self.preview.setAlignment(Align.AlignCenter)
        self.preview.setMinimumSize(300, 420)
        self.preview.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Ignored
        )

        pdf_button = QtWidgets.QPushButton(T("Enregistrer en PDF…"))
        pdf_button.clicked.connect(self.save_pdf)
        cancel_button = QtWidgets.QPushButton(T("Annuler"))
        cancel_button.clicked.connect(self.reject)
        print_button = QtWidgets.QPushButton(T("Imprimer…"))
        print_button.setObjectName("primary")
        print_button.setDefault(True)
        print_button.clicked.connect(self.print_paper)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(pdf_button)
        image_button = QtWidgets.QPushButton(T("Image à partager…"))
        image_button.setToolTip(T("La fiche en image, à enregistrer, à copier ou à envoyer."))
        image_button.clicked.connect(self.share_image)
        bottom.addWidget(image_button)
        bottom.addStretch(1)
        bottom.addWidget(cancel_button)
        bottom.addWidget(print_button)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addLayout(options)
        layout.addLayout(top)
        layout.addWidget(self.preview, stretch=1)
        layout.addLayout(bottom)
        self.refresh()

    @property
    def fiche(self) -> str:
        return self.fiche_combo.currentData()

    @property
    def paper(self) -> str:
        return self.paper_combo.currentData()

    @property
    def look(self) -> sheet.Look:
        return sheet.Look(
            self.design_combo.currentData(),
            self.speed_check.isChecked(),
            self.map_check.isChecked(),
        )

    def _update_map_check(self) -> None:
        """La carte demande un design en couleur et un site dont on a la position."""
        colored = self.design_combo.currentData() != "classique"
        self.has_places = any(places.find(item.summary.site) for item in self.items)
        self.map_check.setEnabled(colored and self.has_places)
        if not colored:
            reason = T("La fiche classique n'a pas de carte.")
        elif not self.has_places:
            reason = T("La position de ce site n'est pas encore connue.")
        else:
            reason = T("Un globe et les alentours du site, sur une quinzaine de kilomètres.")
        self.map_check.setToolTip(reason)

    def _unplaced(self, group: Sequence[PrintableDive]) -> PrintableDive | None:
        """Premiere plongee de la feuille dont le site n'est pas encore sur la carte."""
        if self.locate is None or not self.look.colored:
            return None
        return next((i for i in group if not places.find(i.summary.site)), None)

    def _place_site(self) -> None:
        group = pages(self.items, self.fiche, self.paper)[self.page]
        item = self._unplaced(group)
        if item is not None and self.locate(item.summary, self):
            self._update_map_check()
            self.map_check.setChecked(True)
            self.refresh()

    def _on_design_changed(self) -> None:
        self._update_map_check()
        self.refresh()

    def _fill_papers(self, wanted: str) -> None:
        """Feuilles qui conviennent a la fiche choisie."""
        self.paper_combo.blockSignals(True)
        self.paper_combo.clear()
        for paper, count in sheet.papers_for(self.fiche):
            label = (
                T("{paper}, une fiche").format(paper=paper)
                if count == 1
                else T("{paper}, {count} fiches par feuille").format(
                    paper=paper, count=count
                )
            )
            self.paper_combo.addItem(label, paper)
        self.paper_combo.setCurrentIndex(max(self.paper_combo.findData(wanted), 0))
        self.paper_combo.blockSignals(False)

    def _on_fiche_changed(self) -> None:
        self._fill_papers(self.paper)
        self._on_paper_changed()

    def _on_paper_changed(self) -> None:
        self.page = 0
        self.refresh()

    def refresh(self) -> None:
        """Redessine la fiche courante au format choisi."""
        groups = pages(self.items, self.fiche, self.paper)
        # Une carte a l'aquarelle demande un instant.
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            self._pixmap = QtGui.QPixmap.fromImage(
                render_image(groups[self.page], self.fiche, self.paper, look=self.look)
            )
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.page_count = len(groups)
        missing = self._unplaced(groups[self.page])
        self.place_button.setVisible(missing is not None)
        if missing is not None:
            self.place_button.setToolTip(
                T("Montrer sur une carte où était « {site} »").format(
                    site=sheet.title(missing.summary)))
        for widget in (self.previous_button, self.page_label, self.next_button):
            widget.setVisible(self.page_count > 1)
        self.page_label.setText(f"{self.page + 1} / {self.page_count}")
        self.previous_button.setEnabled(self.page > 0)
        self.next_button.setEnabled(self.page < self.page_count - 1)
        self._fit()

    def _turn(self, step: int) -> None:
        self.page = min(max(self.page + step, 0), self.page_count - 1)
        self.refresh()

    def _fit(self) -> None:
        ratio = self.devicePixelRatioF()
        scaled = self._pixmap.scaled(
            self.preview.size() * ratio,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(ratio)
        self.preview.setPixmap(scaled)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        self._fit()

    def print_paper(self) -> None:
        if not QtPrintSupport.QPrinterInfo.availablePrinterNames():
            QtWidgets.QMessageBox.warning(
                self,
                T("Imprimer"),
                T("Le système ne propose aucune imprimante. Sous Windows, vérifiez "
                  "que le service « Spouleur d'impression » est démarré.\n\n"
                  "En attendant, la fiche peut être enregistrée en PDF."),
            )
            return
        printer = QtPrintSupport.QPrinter(QtPrintSupport.QPrinter.PrinterMode.HighResolution)
        configure(printer, self.fiche, self.paper, self.look)
        printer.setDocName(f"Thermocline - {sheet.title(self.items[0].summary)}")
        dialog = QtPrintSupport.QPrintDialog(printer, self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        if not supports(QtPrintSupport.QPrinterInfo(printer), self.paper):
            answer = QtWidgets.QMessageBox.question(
                self,
                T("Imprimer"),
                T("Cette imprimante ne propose pas le format {paper}. Imprimer sur "
                  "une feuille A4, à découper ?").format(paper=self.paper),
            )
            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                return
            self.paper_combo.setCurrentIndex(self.paper_combo.findData("A4"))
        # Changer d'imprimante dans la boite du systeme ramene son format par
        # defaut: on redemande le notre.
        configure(printer, self.fiche, self.paper, self.look)
        self._finish(
            print_sheets(printer, self.items, self.fiche, self.paper, self.look),
            T("Envoyé à l'imprimante.")
        )

    def save_pdf(self) -> None:
        moment = self.items[0].summary.started_at
        default = self.settings.exports / T("plongee-{moment:%Y%m%d-%H%M}.pdf").format(
            moment=moment
        )
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, T("Enregistrer en PDF"), str(default), "PDF (*.pdf)"
        )
        if path:
            self._finish(
                write_pdf(path, self.items, self.fiche, self.paper, self.look),
                T("Fiche enregistrée dans {path}").format(path=path),
            )

    def share_image(self) -> None:
        """Une seule fiche par image: la premiere de la feuille affichee."""
        item = pages(self.items, self.fiche, self.paper)[self.page][0]
        width, height = sheet.FICHE_SIZES[self.fiche]
        unit = IMAGE_DPI / 25.4
        image = QtGui.QImage(
            round(width * unit), round(height * unit), QtGui.QImage.Format.Format_RGB32)
        image.fill(QtCore.Qt.GlobalColor.white)
        painter = QtGui.QPainter(image)
        draw_sheet(painter, item, self.fiche, unit, self.look)
        painter.end()
        name = T("plongee-{moment:%Y%m%d-%H%M}.png").format(moment=item.summary.started_at)
        ImageDialog(image, sheet.title(item.summary), name, self.settings.exports, self).exec()

    def _finish(self, success: bool, message: str) -> None:
        if not success:
            QtWidgets.QMessageBox.warning(
                self,
                T("Imprimer"),
                T("L'impression a échoué. Vérifiez l'imprimante, ou que le "
                  "fichier n'est pas ouvert ailleurs."),
            )
            return
        self.done_message = message
        self.accept()


def write_pdf(
    path: str, items: Sequence[PrintableDive], fiche: str, paper: str,
    look: sheet.Look = CLASSIC,
) -> bool:
    """Ecrit les fiches dans un PDF au format exact."""
    writer = QtGui.QPdfWriter(path)
    writer.setResolution(600)
    writer.setPageSize(QtGui.QPageSize(PAGE_IDS[paper]))
    writer.setPageOrientation(orientation(fiche, paper))
    writer.setPageMargins(QtCore.QMarginsF(0, 0, 0, 0))
    writer.setCreator("Thermocline")
    return print_sheets(writer, items, fiche, paper, look)
