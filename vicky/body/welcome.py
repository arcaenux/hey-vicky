"""The welcome window: Vicky asks for your name and a key, the first time you start her."""

import threading
import time

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vicky.body.drawing import draw_shadow, draw_vicky, look, wear
from vicky.body.motion import Body
from vicky.brain import check_key
from vicky.config import DEFAULT_USER_NAME, ProviderSettings
from vicky.first_start import SERVICES, Service, as_provider, has_key, save_setup, saved_value

STYLE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Noto Sans", sans-serif; color: #222222; }
QDialog { background: #ffffff; }
QLabel#title { font-size: 26px; font-weight: 600; }
QLabel#text { font-size: 15px; color: #6a6a6a; }
QLabel#name { font-size: 14px; font-weight: 600; }
QLabel#small { font-size: 13px; color: #6a6a6a; }
QLabel#problem { font-size: 13px; color: #b3261e; }
QLineEdit {
    background: #ffffff; font-size: 15px; border: 1px solid #b0b0b0; border-radius: 12px;
    padding: 11px 14px; selection-background-color: #222222; selection-color: #ffffff;
}
QLineEdit:focus { border: 2px solid #222222; padding: 10px 13px; }
QPushButton { font-size: 15px; border-radius: 12px; padding: 11px 18px; }
QPushButton#choice { background: #ffffff; border: 1px solid #b0b0b0; }
QPushButton#choice:hover, QPushButton#choice:focus { border-color: #222222; }
QPushButton#choice:checked { background: #f7f7f7; border: 2px solid #222222; font-weight: 600; }
QPushButton#link {
    background: transparent; border: none; padding: 2px 0; font-size: 14px;
    font-weight: 600; text-decoration: underline;
}
QPushButton#later { background: transparent; border: 1px solid transparent; font-weight: 600; }
QPushButton#later:hover { background: #f2f2f2; }
QPushButton#later:focus { border-color: #222222; }
QPushButton#start { background: #222222; color: #ffffff; border: 2px solid #222222; font-weight: 600; }
QPushButton#start:hover { background: #000000; }
QPushButton#start:focus { border-color: ACCENT; }
QPushButton#start:disabled { background: #dddddd; border-color: #dddddd; color: #6a6a6a; }
"""


class Portrait(QWidget):
    """Vicky herself, alive, at the side of the window."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(270)
        self.body = Body()
        self.body.may_walk = False
        self.pose = self.body.update(0.0)
        self._before = time.monotonic()
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._move)
        self._timer.start()
        self.body.cheer(1.6)

    def _move(self) -> None:
        now = time.monotonic()
        self.pose = self.body.update(min(0.05, now - self._before))
        self._before = now
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - the name is given by Qt
        """A soft panel in the colour of her jacket, with Vicky on it."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QPainterPath()
        panel.addRoundedRect(QRectF(self.rect()), 20, 20)
        color = look.accent.lighter(150)
        color.setAlpha(70)
        painter.fillPath(panel, color)
        painter.translate(self.width() / 2, self.height() - 62)
        painter.scale(1.5, 1.5)
        draw_shadow(painter, 0)
        draw_vicky(painter, self.pose)


class Welcome(QDialog):
    """Two questions: your name, and a key for an AI service."""

    checked = Signal(object)  # the answer of the service: True, False or None

    def __init__(self, colors: str = "", check=check_key, save=save_setup) -> None:
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        if colors:
            wear(colors)
        self._check, self._save = check, save
        self.setWindowTitle("Hey Vicky")
        self.setStyleSheet(STYLE.replace("ACCENT", look.accent.name()))
        self.checked.connect(self._on_checked)
        self._build()

    def _build(self) -> None:
        self.name = QLineEdit(saved_value("USER_NAME"), placeholderText="Your name or nickname")
        self.name.setMaxLength(40)
        self.key = QLineEdit(echoMode=QLineEdit.EchoMode.Password)  # shows dots
        self.link = QPushButton(objectName="link", cursor=Qt.CursorShape.PointingHandCursor)
        self.link.clicked.connect(self._open_key_page)
        self.problem = QLabel(objectName="problem", wordWrap=True)
        self.problem.setTextFormat(Qt.TextFormat.PlainText)
        self.later = QPushButton("Later", objectName="later")
        self.later.clicked.connect(self.reject)
        self.start = QPushButton("Start", objectName="start", default=True)
        self.start.clicked.connect(self._start)

        column = QVBoxLayout()
        column.setSpacing(8)
        column.addWidget(QLabel("Hi, I'm Vicky", objectName="title"))
        intro = "I live on your desktop. Tell me two things, and I'm ready."
        column.addWidget(QLabel(intro, objectName="text", wordWrap=True))
        column.addSpacing(14)
        column.addWidget(QLabel("What should I call you?", objectName="name"))
        column.addWidget(self.name)
        column.addSpacing(14)
        column.addWidget(QLabel("Which AI service should I think with?", objectName="name"))
        column.addLayout(self._service_buttons())
        column.addSpacing(14)
        row = QHBoxLayout()
        row.addWidget(QLabel("Your key for this service", objectName="name"))
        row.addStretch()
        row.addWidget(self.link)
        column.addLayout(row)
        column.addWidget(self.key)
        note = "The key is saved on this computer. Your messages go to the service you choose."
        column.addWidget(QLabel(note, objectName="small", wordWrap=True))
        column.addWidget(self.problem)
        column.addStretch()
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(self.later)
        bottom.addWidget(self.start)
        column.addLayout(bottom)

        both = QHBoxLayout(self)
        both.setContentsMargins(24, 24, 28, 24)
        both.setSpacing(32)
        both.addWidget(Portrait())
        both.addLayout(column, 1)
        self.setFixedSize(780, 560)
        self._choose()

    def _service_buttons(self) -> QHBoxLayout:
        """One button for each service. Exactly one is chosen."""
        self.services = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(10)
        ready = next((number for number, service in enumerate(SERVICES) if has_key(service)), 0)
        for number, service in enumerate(SERVICES):
            button = QPushButton(service.title, objectName="choice", checkable=True)
            button.setAutoDefault(False)
            button.setChecked(number == ready)
            self.services.addButton(button, number)
            row.addWidget(button, 1)
        self.services.idClicked.connect(self._choose)
        return row

    @property
    def service(self) -> Service:
        """The service you chose."""
        return SERVICES[self.services.checkedId()]

    def _choose(self, _number: int = 0) -> None:
        self.link.setText(f"Get a free {self.service.title} key")
        saved = "Saved. Type a new key to replace it" if has_key(self.service) else "Paste it here"
        self.key.setPlaceholderText(saved)
        self.problem.clear()

    def _open_key_page(self) -> None:
        QDesktopServices.openUrl(QUrl(self.service.key_page))

    def _start(self) -> None:
        """Try the key first: a typing mistake is easy to fix now and confusing later."""
        self.problem.clear()
        if not self.key.text().strip():
            if has_key(self.service):
                self._finish()
            else:
                self.problem.setText("I need a key to think. You can also choose Later.")
                self.key.setFocus()
            return
        self._busy(True)
        provider = as_provider(self.service, self.key.text())
        threading.Thread(target=self._ask_service, args=(provider,), daemon=True).start()

    def _ask_service(self, provider: ProviderSettings) -> None:
        """Runs on another thread, so the window doesn't freeze."""
        self.checked.emit(self._check(provider))

    def _on_checked(self, works: bool | None) -> None:
        if not self.isVisible():
            return  # you chose Later in the meantime
        self._busy(False)
        if works is False:
            self.problem.setText(f"{self.service.title} doesn't accept this key. Is it complete?")
            self.key.setFocus()
        else:  # it works, or we couldn't ask: then she tells you later if it's wrong
            self._finish()

    def _busy(self, busy: bool) -> None:
        self.start.setText("Checking…" if busy else "Start")
        for part in (self.start, self.name, self.key, *self.services.buttons()):
            part.setEnabled(not busy)

    def _finish(self) -> None:
        try:
            self._save(self.name.text() or DEFAULT_USER_NAME, self.service, self.key.text())
        except OSError:
            self.problem.setText("I couldn't save that. Is the disk full?")
            return
        self.accept()
