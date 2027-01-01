"""Choix du lieu d'une plongee sur une carte OpenStreetMap.

Les cartes ne demandent que deux choses au reseau: les tuiles de la carte
affichee tant que cette boite est ouverte, et les alentours d'un site place ici
(`ZoneDownload`) ou sur un autre appareil (`ZoneFiller`, apres une synchronisation).
Le nom du site ne quitte jamais le poste, seules des coordonnees partent.
"""

from __future__ import annotations

import logging
import math
from collections import OrderedDict
from collections.abc import Iterable

from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets

from .. import places
from ..i18n import T

log = logging.getLogger(__name__)

TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OVERPASS = "https://overpass-api.de/api/interpreter"
AGENT = b"dive-logbook/1.1"
"""Les serveurs d'OpenStreetMap refusent les programmes qui ne se nomment pas."""
TILE = 256
MIN_ZOOM, MAX_ZOOM = 2, 17
CACHE_BYTES = 50_000_000
ZONE_LIMIT = 20_000_000
"""Taille maximale du fond de carte d'un site (octets)."""
RETRY_MS = 8_000
ATTEMPTS = 3
PAUSE_MS = 5_000
"""Entre deux sites completes sans que personne n'attende."""

Key = tuple[int, int, int]
Status = QtNetwork.QNetworkReply.NetworkError


def to_world(lat: float, lon: float) -> tuple[float, float]:
    """Projection de Mercator: le monde entier tient dans un carre de cote 1."""
    lat = math.radians(min(max(lat, -85.05), 85.05))
    return lon / 360 + 0.5, 0.5 - math.asinh(math.tan(lat)) / math.tau


def to_position(x: float, y: float) -> tuple[float, float]:
    lat = math.degrees(math.atan(math.sinh((0.5 - y) * math.tau)))
    return lat, ((x % 1.0) - 0.5) * 360


def request(url: str) -> QtNetwork.QNetworkRequest:
    found = QtNetwork.QNetworkRequest(QtCore.QUrl(url))
    found.setRawHeader(b"User-Agent", AGENT)
    found.setTransferTimeout(90_000)
    return found


class ZoneDownload(QtCore.QObject):
    """Telecharge et range les alentours d'un point, un seul a la fois."""

    saved = QtCore.pyqtSignal()
    failed = QtCore.pyqtSignal(str)
    progress = QtCore.pyqtSignal(str)

    def __init__(self, network: QtNetwork.QNetworkAccessManager,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.network = network
        self.spot = (0.0, 0.0)
        self._reply: QtNetwork.QNetworkReply | None = None
        self._attempt = 0
        self._retry = QtCore.QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._fetch)

    @property
    def busy(self) -> bool:
        return self._reply is not None or self._retry.isActive()

    def start(self, lat: float, lon: float) -> None:
        self.spot = (lat, lon)
        self._attempt = 0
        self._fetch()

    def stop(self) -> None:
        self._retry.stop()
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.abort()

    def _fetch(self) -> None:
        self._attempt += 1
        wanted = request(OVERPASS)
        wanted.setHeader(QtNetwork.QNetworkRequest.KnownHeaders.ContentTypeHeader,
                         "application/x-www-form-urlencoded")
        query = QtCore.QUrl.toPercentEncoding(places.zone_query(*self.spot))
        reply = self.network.post(wanted, QtCore.QByteArray(b"data=" + query.data()))
        self._reply = reply
        reply.downloadProgress.connect(lambda done, _total: self._on_progress(reply, done))
        reply.finished.connect(lambda: self._receive(reply))
        self.progress.emit(T("Téléchargement des alentours…"))

    def _on_progress(self, reply: QtNetwork.QNetworkReply, done: int) -> None:
        if done > ZONE_LIMIT:
            reply.setProperty("too_big", True)
            reply.abort()
        elif done:
            self.progress.emit(T("Téléchargement des alentours… {size:.1f} Mo").format(
                size=done / 1e6))

    def _receive(self, reply: QtNetwork.QNetworkReply) -> None:
        reply.deleteLater()
        if self._reply is not reply:
            return  # annule par `stop`
        self._reply = None
        code = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        problem = ""
        if reply.property("too_big"):
            problem = T("la zone est trop lourde")
        elif reply.error() != Status.NoError:
            if code in (429, 502, 503, 504) and self._attempt < ATTEMPTS:
                # Serveur partage et occupe: on patiente un peu.
                self._retry.start(RETRY_MS)
                self.progress.emit(T("Le serveur est occupé, nouvel essai dans un instant…"))
                return
            problem = reply.errorString()
        else:
            try:
                places.save_zone(*self.spot, reply.readAll().data())
            except (OSError, ValueError) as exc:
                problem = str(exc)
        if problem:
            log.warning("Fond de carte non téléchargé : %s", problem)
            self.failed.emit(problem)
        else:
            self.saved.emit()


class ZoneFiller(QtCore.QObject):
    """Complete sans bruit les fonds de carte des sites places sur un autre appareil."""

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._waiting: list[tuple[float, float]] = []
        self._refused: set[tuple[float, float]] = set()
        self._download = ZoneDownload(QtNetwork.QNetworkAccessManager(self), self)
        self._download.saved.connect(self._rest)
        self._download.failed.connect(self._give_up)
        self._pause = QtCore.QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.timeout.connect(self._next)

    def fill(self, sites: Iterable[str]) -> None:
        """Cherche ce qui manque pour ces sites; sans effet pour les autres."""
        known = (places.position(site) for site in dict.fromkeys(sites))
        self._waiting = [
            spot for spot in dict.fromkeys(known)
            if spot and abs(spot[0]) <= places.MAX_LATITUDE and spot not in self._refused
        ]
        if not self._download.busy and not self._pause.isActive():
            self._next()

    def stop(self) -> None:
        self._waiting.clear()
        self._pause.stop()
        self._download.stop()

    def _next(self) -> None:
        while self._waiting:
            spot = self._waiting.pop(0)
            if not places.zone_path(*spot).exists():
                self._download.start(*spot)
                return

    def _rest(self) -> None:
        if self._waiting:
            self._pause.start(PAUSE_MS)

    def _give_up(self, _problem: str) -> None:
        """Serveur indisponible: on le laisse tranquille jusqu'a la prochaine fois."""
        self._refused.add(self._download.spot)
        self._waiting.clear()


class MapView(QtWidgets.QWidget):
    """Carte a faire glisser; un clic pose l'epingle."""

    picked = QtCore.pyqtSignal(float, float)
    offline = QtCore.pyqtSignal(bool)

    def __init__(self, network: QtNetwork.QNetworkAccessManager,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.network = network
        self.zoom = 5
        self.center = to_world(43.0, 6.0)
        self.pin: tuple[float, float] | None = None
        self._tiles: OrderedDict[Key, QtGui.QPixmap] = OrderedDict()
        self._pending: dict[Key, QtNetwork.QNetworkReply] = {}
        self._failed: set[Key] = set()
        self._again = QtCore.QTimer(self)
        self._again.setSingleShot(True)
        self._again.setInterval(5_000)
        self._again.timeout.connect(self._try_again)
        self._land: QtGui.QPainterPath | None = None
        self._press: QtCore.QPointF | None = None
        self._grab = self.center
        self._dragged = False
        self._wheel = 0
        self.setMinimumSize(420, 320)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)

    # -- deplacements

    @property
    def scale(self) -> float:
        """Cote du monde en pixels."""
        return TILE * 2.0**self.zoom

    def go(self, lat: float, lon: float, zoom: int | None = None) -> None:
        if zoom is not None:
            self.zoom = min(max(zoom, MIN_ZOOM), MAX_ZOOM)
        self._move(*to_world(lat, lon))

    def set_pin(self, lat: float, lon: float) -> None:
        self.pin = (lat, lon)
        self.update()

    def zoom_by(self, step: int, at: QtCore.QPointF | None = None) -> None:
        """Change d'echelle en gardant le point `at` sous le curseur."""
        zoom = min(max(self.zoom + step, MIN_ZOOM), MAX_ZOOM)
        if zoom == self.zoom:
            return
        at = at or QtCore.QPointF(self.width() / 2, self.height() / 2)
        x, y = self._world(at)
        self.zoom = zoom
        self._failed.clear()
        self._move(x - (at.x() - self.width() / 2) / self.scale,
                   y - (at.y() - self.height() / 2) / self.scale)

    def _move(self, x: float, y: float) -> None:
        self.center = (x % 1.0, min(max(y, 0.0), 1.0))
        self._drop_hidden()
        self.update()

    def _world(self, point: QtCore.QPointF) -> tuple[float, float]:
        return (self.center[0] + (point.x() - self.width() / 2) / self.scale,
                self.center[1] + (point.y() - self.height() / 2) / self.scale)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._press, self._grab, self._dragged = event.position(), self.center, False

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if self._press is None:
            return
        moved = event.position() - self._press
        if not self._dragged and moved.manhattanLength() < 5:
            return
        self._dragged = True
        self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
        self._move(self._grab[0] - moved.x() / self.scale,
                   self._grab[1] - moved.y() / self.scale)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() != QtCore.Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
        if not self._dragged:
            lat, lon = to_position(*self._world(event.position()))
            if abs(lat) <= places.MAX_LATITUDE:
                self.picked.emit(round(lat, 4), round(lon, 4))

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        # Un pave tactile envoie de petits pas: on attend l'equivalent d'un cran.
        self._wheel += event.angleDelta().y()
        steps = int(self._wheel / 120)
        if steps:
            self._wheel -= steps * 120
            self.zoom_by(steps, event.position())
        event.accept()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        keys = QtCore.Qt.Key
        ways = {keys.Key_Left: (-1, 0), keys.Key_Right: (1, 0),
                keys.Key_Up: (0, -1), keys.Key_Down: (0, 1)}
        if event.key() in ways:
            dx, dy = ways[event.key()]
            self._move(self.center[0] + dx * 80 / self.scale,
                       self.center[1] + dy * 80 / self.scale)
        elif event.key() in (keys.Key_Plus, keys.Key_Equal):
            self.zoom_by(1)
        elif event.key() == keys.Key_Minus:
            self.zoom_by(-1)
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        self._drop_hidden()

    # -- dessin

    def _visible(self) -> list[tuple[int, int]]:
        """Colonnes et rangees de tuiles a l'ecran; une colonne peut depasser le monde."""
        left, top = self._world(QtCore.QPointF(0, 0))
        right, bottom = self._world(QtCore.QPointF(self.width(), self.height()))
        count = 2**self.zoom
        return [
            (x, y)
            for y in range(max(math.floor(top * count), 0),
                           min(math.floor(bottom * count), count - 1) + 1)
            for x in range(math.floor(left * count), math.floor(right * count) + 1)
        ]

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QtGui.QColor("#aad3df"))
        left = self.width() / 2 - self.center[0] * self.scale
        top = self.height() / 2 - self.center[1] * self.scale
        self._paint_land(painter, left, top)
        count = 2**self.zoom
        for x, y in self._visible():
            spot = QtCore.QRectF(left + x * TILE, top + y * TILE, TILE, TILE)
            self._paint_tile(painter, (self.zoom, x % count, y), spot)
        if self.pin:
            x, y = to_world(*self.pin)
            for turn in (-1, 0, 1):
                self._paint_pin(painter, left + (x + turn) * self.scale, top + y * self.scale)

    def _paint_land(self, painter: QtGui.QPainter, left: float, top: float) -> None:
        """Continents embarques: la carte se lit avant l'arrivee des tuiles, ou sans reseau."""
        if self._land is None:
            self._land = QtGui.QPainterPath()
            for ring in places.outlines():
                self._land.addPolygon(QtGui.QPolygonF(
                    [QtCore.QPointF(*to_world(lat, lon)) for lon, lat in ring]))
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor("#f2efe9"))
        for turn in (-1, 0, 1):
            painter.setTransform(QtGui.QTransform(
                self.scale, 0, 0, self.scale, left + turn * self.scale, top), False)
            painter.drawPath(self._land)
        painter.restore()

    def _paint_tile(self, painter: QtGui.QPainter, key: Key, spot: QtCore.QRectF) -> None:
        zoom, x, y = key
        found = self._tiles.get(key)
        if found is not None:
            self._tiles.move_to_end(key)
            painter.drawPixmap(spot, found, QtCore.QRectF(found.rect()))
            return
        self._ask(key)
        # En attendant, un morceau agrandi d'une tuile de plus petite echelle.
        for up in range(1, min(zoom, 6) + 1):
            parent = self._tiles.get((zoom - up, x >> up, y >> up))
            if parent is not None:
                part = TILE / 2**up
                mask = 2**up - 1
                painter.drawPixmap(
                    spot, parent, QtCore.QRectF((x & mask) * part, (y & mask) * part, part, part))
                return

    @staticmethod
    def _paint_pin(painter: QtGui.QPainter, x: float, y: float) -> None:
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.translate(x, y)
        shape = QtGui.QPainterPath(QtCore.QPointF(0, 0))
        shape.cubicTo(-4, -12, -12, -15, -12, -25)
        shape.arcTo(QtCore.QRectF(-12, -37, 24, 24), 180, -180)
        shape.cubicTo(12, -15, 4, -12, 0, 0)
        painter.setPen(QtGui.QPen(QtCore.Qt.GlobalColor.white, 2))
        painter.setBrush(QtGui.QColor("#e4573d"))
        painter.drawPath(shape)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtCore.Qt.GlobalColor.white)
        painter.drawEllipse(QtCore.QPointF(0, -25), 4.5, 4.5)
        painter.restore()

    # -- tuiles

    def _ask(self, key: Key) -> None:
        if key in self._pending or key in self._failed:
            return
        zoom, x, y = key
        wanted = request(TILES.format(z=zoom, x=x, y=y))
        wanted.setAttribute(
            QtNetwork.QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QtNetwork.QNetworkRequest.CacheLoadControl.PreferCache)
        reply = self.network.get(wanted)
        self._pending[key] = reply
        reply.finished.connect(lambda: self._receive(key, reply))

    def _receive(self, key: Key, reply: QtNetwork.QNetworkReply) -> None:
        reply.deleteLater()
        if self._pending.get(key) is reply:
            del self._pending[key]
        if reply.error() == Status.OperationCanceledError:
            return
        pixmap = QtGui.QPixmap()
        if reply.error() == Status.NoError and pixmap.loadFromData(reply.readAll()):
            self._tiles[key] = pixmap
            while len(self._tiles) > 300:
                self._tiles.popitem(last=False)
            self.offline.emit(False)
        else:
            log.debug("Tuile %s : %s", key, reply.errorString())
            self._failed.add(key)
            if not self._again.isActive():
                self._again.start()
            self.offline.emit(True)
        self.update()

    def _try_again(self) -> None:
        """Redemande les tuiles manquantes, tant que la carte est ouverte."""
        self._failed.clear()
        self.update()

    def _drop_hidden(self) -> None:
        """Annule les tuiles qui ne seront plus vues: inutile de charger le serveur."""
        count = 2**self.zoom
        wanted = {(self.zoom, x % count, y) for x, y in self._visible()}
        for key in [key for key in self._pending if key not in wanted]:
            self._pending.pop(key).abort()

    def stop(self) -> None:
        self._again.stop()
        for reply in [*self._pending.values()]:
            reply.abort()
        self._pending.clear()


class PlaceDialog(QtWidgets.QDialog):
    """Nomme le site, le place sur la carte et recupere ses alentours."""

    def __init__(self, site: str, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(T("Placer le site"))
        self.resize(860, 660)
        self.network = QtNetwork.QNetworkAccessManager(self)
        cache = QtNetwork.QNetworkDiskCache(self)
        cache.setCacheDirectory(str(places.folder() / "tuiles"))
        cache.setMaximumCacheSize(CACHE_BYTES)
        self.network.setCache(cache)
        self.zone = ZoneDownload(self.network, self)
        self.zone.saved.connect(self._done)
        self.zone.failed.connect(self._on_failed)
        self.zone.progress.connect(self._on_progress)
        self._offline = False

        self.site_edit = QtWidgets.QLineEdit(site)
        self.site_edit.setPlaceholderText(T("Nom du site"))
        self.site_edit.textChanged.connect(self._refresh)
        self.position_edit = QtWidgets.QLineEdit()
        self.position_edit.setPlaceholderText("43.2110, 5.3870")
        self.position_edit.setMaximumWidth(190)
        self.position_edit.setToolTip(
            T("Latitude et longitude, si vous les connaissez déjà."))
        self.position_edit.textEdited.connect(self._type_position)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel(T("Site")))
        top.addWidget(self.site_edit, stretch=1)
        top.addWidget(QtWidgets.QLabel(T("Position")))
        top.addWidget(self.position_edit)

        self.map = MapView(self.network)
        self.map.picked.connect(self._pick)
        self.map.offline.connect(self._on_offline)
        buttons = QtWidgets.QVBoxLayout()
        buttons.setSpacing(4)
        for text, step in (("+", 1), ("−", -1)):
            button = QtWidgets.QPushButton(text)
            button.setFixedSize(34, 34)
            button.setAutoDefault(False)
            button.setStyleSheet("padding: 0; font-size: 16px;")
            button.clicked.connect(lambda _=False, step=step: self.map.zoom_by(step))
            buttons.addWidget(button)
        buttons.addStretch(1)
        credit = QtWidgets.QLabel(
            '© <a href="https://www.openstreetmap.org/copyright" style="color:#0b6fa4">'
            "OpenStreetMap</a>")
        credit.setOpenExternalLinks(True)
        credit.setStyleSheet(
            "background: rgba(255, 255, 255, 210); color: #333333; padding: 2px 6px;")
        over = QtWidgets.QGridLayout(self.map)
        over.setContentsMargins(10, 10, 0, 0)
        corner = QtCore.Qt.AlignmentFlag
        over.addLayout(buttons, 0, 0, corner.AlignLeft | corner.AlignTop)
        over.addWidget(credit, 1, 1, corner.AlignRight | corner.AlignBottom)
        over.setRowStretch(0, 1)
        over.setColumnStretch(0, 1)

        self.hint = QtWidgets.QLabel()
        self.hint.setObjectName("subtitle")
        self.hint.setWordWrap(True)
        self.cancel_button = QtWidgets.QPushButton(T("Annuler"))
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QtWidgets.QPushButton(T("Enregistrer le lieu"))
        self.save_button.setObjectName("primary")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.save)
        bottom = QtWidgets.QHBoxLayout()
        bottom.addWidget(self.hint, stretch=1)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.save_button)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.map, stretch=1)
        layout.addLayout(bottom)

        known = places.position(site)
        if known:
            self._pick(*known)
            self.map.go(*known, 12)
        elif others := list(places.positions().values()):
            # Le dernier site place est souvent dans la meme region.
            self.map.go(*others[-1], 9)
        self._refresh()
        (self.map if site else self.site_edit).setFocus()

    @property
    def site(self) -> str:
        return self.site_edit.text().strip()

    # -- choix du point

    def _pick(self, lat: float, lon: float) -> None:
        if self._busy:
            return
        self.position_edit.setText(f"{lat:.4f}, {lon:.4f}")
        self.map.set_pin(lat, lon)
        self._refresh()

    def _type_position(self, text: str) -> None:
        found = places.parse_position(text)
        self.map.pin = found
        if found:
            self.map.go(*found, max(self.map.zoom, 11))
        self.map.update()
        self._refresh()

    @property
    def _busy(self) -> bool:
        return self.zone.busy

    def _refresh(self) -> None:
        busy = self._busy
        self.save_button.setEnabled(bool(self.site and self.map.pin) and not busy)
        for widget in (self.site_edit, self.position_edit):
            widget.setEnabled(not busy)
        if busy:
            return
        if not self.map.pin:
            text = T("Cliquez sur la carte à l'endroit de la plongée. "
                     "Molette pour zoomer, glisser pour se déplacer.")
        elif not self.site:
            text = T("Donnez un nom au site pour l'enregistrer.")
        else:
            text = T("Cette position servira à toutes les plongées de ce site.")
        self.hint.setText(text)

    def _on_offline(self, offline: bool) -> None:
        if offline == self._offline or self._busy:
            return
        self._offline = offline
        if not offline:
            self._refresh()
        else:
            self.hint.setText(T("La carte ne se charge pas : vérifiez la connexion à Internet."))

    # -- alentours du site

    def save(self) -> None:
        if not self.site or not self.map.pin or self._busy:
            return
        if places.zone_path(*self.map.pin).exists():
            self._done()
        else:
            self.zone.start(*self.map.pin)

    def _on_progress(self, text: str) -> None:
        self._refresh()
        self.hint.setText(text)

    def _on_failed(self, problem: str) -> None:
        self._refresh()
        self.hint.setText(
            T("Les alentours n'ont pas pu être téléchargés ({problem}). Réessayez "
              "dans un moment.").format(problem=problem))

    def _done(self) -> None:
        try:
            places.remember(self.site, *self.map.pin)
        except OSError as exc:
            self._refresh()
            self.hint.setText(str(exc))
            return
        self.accept()

    def done(self, result: int) -> None:
        """Fermeture, quelle qu'en soit la cause: plus rien ne doit circuler."""
        self.zone.stop()
        self.map.stop()
        super().done(result)
