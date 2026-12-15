"""Outils partagés par les tests Qt (boucle d'événements, runners simulés)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEventLoop, QTimer

from smartview.core.models import SmartError
from smartview.ui.smart_service import CommandRunner


def wait_until(predicate: Callable[[], object], timeout_ms: int = 5000) -> None:
    """Fait tourner la boucle d'événements Qt jusqu'à ce que predicate() soit vrai."""
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: predicate() and loop.quit())
    poll.start(10)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    poll.stop()
    assert predicate(), "délai dépassé"


def process_events(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class ScriptedRunner(CommandRunner):
    """Renvoie des réponses prédéfinies, dans l'ordre."""

    def __init__(self, responses: list[tuple[int, str, str] | SmartError]) -> None:
        super().__init__()
        self.responses = responses
        self.commands: list[list[str]] = []

    def start(self, argv: list[str]) -> None:
        self.commands.append(argv)
        response = self.responses.pop(0)
        if isinstance(response, SmartError):
            QTimer.singleShot(0, lambda: self.failed.emit(response))
        else:
            QTimer.singleShot(0, lambda: self.finished.emit(*response))

    def cancel(self) -> None:
        pass


class PendingRunner(CommandRunner):
    """Ne répond jamais : simule un smartctl/pkexec encore en cours."""

    def __init__(self) -> None:
        super().__init__()
        self.commands: list[list[str]] = []
        self.shutdowns: list[int] = []

    def start(self, argv: list[str]) -> None:
        self.commands.append(argv)

    def cancel(self) -> None:
        pass

    def shutdown(self, wait_ms: int) -> None:
        self.shutdowns.append(wait_ms)
