"""Taches longues executees hors du fil de l'interface.

Une connexion SQLite ne peut pas etre partagee entre fils d'execution: le
worker ouvre donc la sienne sur le meme fichier, et l'interface recharge
depuis sa propre connexion quand l'import est fini.
"""

from __future__ import annotations

import logging
import math
import time
import traceback
from collections.abc import Callable, Generator
from pathlib import Path

from PyQt6 import QtCore, sip

from .. import secret_store, sync
from ..config import Settings
from ..i18n import T
from ..importer import NoPortFoundError, import_from_port, open_source
from ..storage import Database, ImportResult

log = logging.getLogger(__name__)

TIMEOUT_ADVICE = (
    "L'ordinateur ne répond pas. Vérifiez que le clip USB est bien enfoncé sur "
    "les contacts et que l'ordinateur est réveillé (appuyez sur un bouton), "
    "puis relancez. Si cela se reproduit, augmentez le délai d'attente dans "
    "Paramètres › Ordinateur."
)


_abandoned: list[QtCore.QThread] = []


def let_go(worker: QtCore.QThread, wait_ms: int) -> bool:
    """Attend un fil au plus `wait_ms`; s'il tourne encore, s'en separe sans risque.

    Detruire un `QThread` en marche arrete tout le programme. Un fil bloque dans
    un appel au reseau ou au port serie est donc confie a Qt, qui ne le detruira
    pas, et s'eteint avec le programme.
    """
    if worker.wait(max(wait_ms, 0)):
        return True
    worker.blockSignals(True)
    worker.setParent(None)
    sip.transferto(worker, None)
    _abandoned.append(worker)
    return False


class ImportWorker(QtCore.QThread):
    """Importe les plongees en tache de fond."""

    progress = QtCore.pyqtSignal(str, int, object)
    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str, str)

    def __init__(
        self,
        db_path: Path,
        port: str | None,
        *,
        demo: bool = False,
        demo_model: str = "Quad",
        limit: int | None = None,
        full: bool = False,
        settings: Settings | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.db_path = db_path
        self.port = port
        self.demo = demo
        self.demo_model = demo_model
        self.limit = limit
        self.full = full
        self.settings = settings

    def run(self) -> None:  # noqa: D102 - execute dans le fil du worker
        database: Database | None = None
        try:
            database = Database(self.db_path)
            result: ImportResult = import_from_port(
                database,
                self.port,
                demo=self.demo,
                demo_model=self.demo_model,
                limit=self.limit,
                full=self.full,
                settings=self.settings,
                progress=lambda step, done, total: self.progress.emit(step, done, total),
            )
            self.succeeded.emit(result)
        except NoPortFoundError as exc:
            self.failed.emit(str(exc), "")
        except TimeoutError:
            self.failed.emit(T(TIMEOUT_ADVICE), traceback.format_exc())
        except Exception as exc:  # noqa: BLE001 - remonte tel quel a l'interface
            log.exception("Import en échec")
            self.failed.emit(f"{type(exc).__name__}: {exc}", traceback.format_exc())
        finally:
            if database is not None:
                database.close()


class ProbeWorker(QtCore.QThread):
    """Se connecte a l'ordinateur, dit ce qu'il est, puis raccroche.

    C'est le « Tester la connexion » des parametres: il repond a la seule
    question qui compte quand rien ne marche, a savoir si le cable, le pilote
    et le modele sont bons, sans toucher a la base.
    """

    succeeded = QtCore.pyqtSignal(str)
    failed = QtCore.pyqtSignal(str)

    def __init__(
        self, settings: Settings, parent: QtCore.QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.settings = settings

    def run(self) -> None:  # noqa: D102 - execute dans le fil du worker
        source = None
        try:
            source = open_source(settings=self.settings)
            info = source.connect()
            self.succeeded.emit(info.label)
        except NoPortFoundError as exc:
            self.failed.emit(str(exc))
        except TimeoutError:
            self.failed.emit(T(TIMEOUT_ADVICE))
        except Exception as exc:  # noqa: BLE001 - remonte tel quel a l'interface
            log.exception("Test de connexion en échec")
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if source is not None:
                try:
                    source.close()
                except Exception:  # noqa: BLE001 - fermeture au mieux
                    pass


# -- synchronisation ----------------------------------------------------------

REPOSITORY_KEY = "sync_repository"


def open_sender(key: str = "", timeout: float = 20.0) -> Callable[[sync.Request], sync.Response]:
    """Envoi vers GitHub, avec la cle donnee ou celle du coffre."""
    key = key or secret_store.read()
    if not key:
        raise sync.SyncError(
            T("La clé d'accès GitHub manque : ajoutez-la dans Paramètres › Synchronisation.")
        )
    return sync.http_sender(key, timeout)


def follow_repository(db: Database, repository: str) -> None:
    """Oublie la derniere synchronisation si elle visait un autre depot.

    Comparer un depot neuf a l'etat de l'ancien ferait passer toutes les
    plongees pour supprimees. Le nom du depot est donc note dans la base.
    """
    row = db.conn.execute("SELECT value FROM meta WHERE key = ?", (REPOSITORY_KEY,)).fetchone()
    if row is not None and row["value"] == repository:
        return
    sync.forget(db)
    with db.conn:
        db.conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (REPOSITORY_KEY, repository)
        )


class SyncWorker(QtCore.QThread):
    """Synchronise le carnet en tache de fond."""

    succeeded = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(
        self,
        db_path: Path,
        repository: str,
        *,
        timeout: float = 20.0,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.db_path = db_path
        self.repository = repository
        self.timeout = timeout
        self._deadline = math.inf

    def hurry(self, seconds: float = 0.0) -> None:
        """Plus aucune requete ne part apres ce delai; le carnet reste intact."""
        self._deadline = time.monotonic() + seconds

    def run(self) -> None:  # noqa: D102 - execute dans le fil du worker
        database: Database | None = None
        try:
            send = open_sender(timeout=self.timeout)

            def send_in_time(request: sync.Request) -> sync.Response:
                return sync.Response(0) if time.monotonic() > self._deadline else send(request)

            database = Database(self.db_path)
            follow_repository(database, self.repository)
            self.succeeded.emit(
                sync.run(sync.synchronize(database, self.repository), send_in_time)
            )
        except sync.SyncError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - remonte tel quel a l'interface
            log.exception("Synchronisation en échec")
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if database is not None:
                database.close()


def check_access(repository: str) -> Generator[sync.Request, sync.Response, None]:
    """Verifie le depot et les droits de la cle; leve `SyncError` sinon."""
    sync._check_repository(repository)
    about = yield from sync._ask(sync.Request("GET", f"/repos/{repository}"))
    if not about.get("private"):
        raise sync.SyncError(
            T("Ce dépôt est public : vos plongées y seraient visibles de tous. "
              "Choisissez un dépôt privé.")
        )
    # GitHub ne dit pas si la cle peut ecrire. Un contenu qu'aucun fichier ne
    # designe le prouve sans rien changer au depot; un depot vide repond 409.
    answer = yield sync.Request(
        "POST", f"/repos/{repository}/git/blobs", {"content": "Thermocline"}
    )
    if answer.status not in (201, 409):
        raise sync.SyncError(sync._explain(answer))


class AccessWorker(QtCore.QThread):
    """Le bouton « Tester » de la synchronisation."""

    succeeded = QtCore.pyqtSignal()
    failed = QtCore.pyqtSignal(str)

    def __init__(
        self, repository: str, key: str, parent: QtCore.QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.repository = repository
        self.key = key

    def run(self) -> None:  # noqa: D102 - execute dans le fil du worker
        try:
            sync.run(check_access(self.repository), open_sender(self.key, timeout=10.0))
            self.succeeded.emit()
        except sync.SyncError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - remonte tel quel a l'interface
            log.exception("Test de la synchronisation en échec")
            self.failed.emit(f"{type(exc).__name__}: {exc}")
