"""The speech bubble: what Vicky says, and the line where you type."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from vicky.body.drawing import INK, PAPER, look

WIDTH = 330
TALLEST_TEXT = 260  # longer replies can be scrolled
EDGE = 10  # empty space around the bubble, for its soft shadow
TAIL = 14  # height of the little point that leads to Vicky
LETTERS_PER_SECOND = 48.0

# The look of everything inside. This is CSS, the language that styles web pages.
STYLE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Noto Sans", sans-serif; }
QLabel#words { color: #1c2b2b; font-size: 15px; }
QLabel#you { color: #6d7a72; font-size: 12px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
QScrollBar::handle:vertical { background: #cfc8b4; border-radius: 3px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QLineEdit {
    color: #1c2b2b; background: #ffffff; font-size: 14px;
    border: 1.5px solid #d8d1bd; border-radius: 9px; padding: 7px 10px;
    selection-background-color: #1d5450;
}
QLineEdit:focus { border-color: #1d5450; }
QPushButton {
    color: #1c2b2b; background: #f1ead7; font-family: "Segoe UI", sans-serif; font-size: 14px;
    border: 1.5px solid transparent; border-radius: 9px; padding: 6px 14px;
}
QPushButton:hover { background: #e6ddc4; }
QPushButton#main { color: #1c2b2b; background: ACCENT_LIGHT; }
QPushButton#main:hover { background: ACCENT; }
QPushButton:focus { border-color: #1d5450; }
"""


class Bubble(QWidget):
    """A small window that floats above Vicky's head."""

    said = Signal(str)  # you typed something and pressed Enter
    stop_clicked = Signal()
    answered = Signal(bool)
    talk_clicked = Signal()  # you want to say something aloud
    done_clicked = Signal()  # you've said it
    closed = Signal()  # you pressed Esc

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint  # no title bar
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # no button in the taskbar
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setWindowTitle("Vicky's bubble")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.use_colors()
        self.setFixedWidth(WIDTH)

        self._full = ""  # everything she has said so far in this reply
        self._shown = 0.0  # how many letters of it are on screen
        self._pace: float | None = None  # letters per second while she speaks aloud
        self._tail_x = WIDTH / 2
        self.can_talk = False  # True when her ears are ready
        self._build()

    def _build(self) -> None:
        """Create the parts and put them in place."""
        self.you = QLabel(objectName="you")
        self.words = QLabel(objectName="words")
        for label in (self.you, self.words):
            label.setWordWrap(True)
            # Plain text: whatever the model writes, it can't add pictures or links.
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.words.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.scroll = QScrollArea()
        self.scroll.setWidget(self.words)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.typing = QLineEdit(placeholderText="Say something to Vicky")
        self.typing.returnPressed.connect(self._send)
        self.send = QPushButton("Send", objectName="main")
        self.send.clicked.connect(self._send)
        self.talk = QPushButton("Talk", objectName="main")
        self.talk.clicked.connect(self.talk_clicked)
        self.done = QPushButton("Done", objectName="main")
        self.done.clicked.connect(self.done_clicked)
        self.typing.textChanged.connect(self._choose_button)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(self.stop_clicked)
        self.stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # so Enter can't press it by accident
        self.yes = QPushButton("Yes", objectName="main")
        self.yes.clicked.connect(lambda: self.answered.emit(True))
        self.no = QPushButton("No")
        self.no.clicked.connect(lambda: self.answered.emit(False))

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addWidget(self.typing, 1)  # 1 = take all the space that's left
        for button in (self.send, self.talk, self.done, self.stop, self.no, self.yes):
            bottom.addWidget(button)

        column = QVBoxLayout(self)
        column.setContentsMargins(EDGE + 16, EDGE + 13, EDGE + 16, EDGE + TAIL + 14)
        column.setSpacing(8)
        column.addWidget(self.you)
        column.addWidget(self.scroll)
        column.addLayout(bottom)
        self.show_controls()

    def use_colors(self) -> None:
        """Give the buttons the colour of what she's wearing."""
        light = look.accent.lighter(112).name()
        self.setStyleSheet(STYLE.replace("ACCENT_LIGHT", light).replace("ACCENT", look.accent.name()))

    # --- what is in the bubble ---

    def show_controls(
        self, typing: bool = False, stop: bool = False, ask: bool = False, hearing: bool = False
    ) -> None:
        """Choose what is at the bottom: the typing line, Stop, Yes and No, or Done."""
        self.typing.setVisible(typing)
        self._choose_button()
        self.done.setVisible(hearing)
        self.stop.setVisible(stop)
        self.yes.setVisible(ask)
        self.no.setVisible(ask)
        self._fit()

    def _choose_button(self) -> None:
        """Beside the typing line: Talk while it's empty, Send when there's text."""
        typing = not self.typing.isHidden()
        talk = self.can_talk and not self.typing.text()
        self.send.setVisible(typing and not talk)
        self.talk.setVisible(typing and talk)

    def set_you(self, text: str) -> None:
        """Show what you said, in small grey letters. Empty text hides the line."""
        if len(text) > 90:
            text = text[:88].rstrip() + "…"
        self.you.setText(f"You: {text}" if text else "")
        self._fit()

    def start_words(self, text: str = "", at_once: bool = False) -> None:
        """Begin something new. `at_once` shows it without the typing effect."""
        self._full = text
        self._shown = float(len(text)) if at_once else 0.0
        self._pace = None
        self._update_words()

    def add_words(self, text: str, seconds: float = 0.0) -> None:
        """More of the same reply. With `seconds`, the letters keep pace with her voice."""
        self._full += text
        self._pace = self.letters_left / seconds if seconds > 0 else None

    def cut_words(self) -> None:
        """Drop the letters that aren't on screen yet (you pressed Stop)."""
        self._full = self._full[: int(self._shown)]

    @property
    def letters_left(self) -> int:
        """How many letters still have to appear."""
        return len(self._full) - int(self._shown)

    def reveal(self, dt: float) -> None:
        """Show a few more letters. Without sound, long replies go faster."""
        if self.letters_left <= 0:
            return
        speed = self._pace or LETTERS_PER_SECOND + self.letters_left * 0.35
        before = int(self._shown)
        self._shown = min(len(self._full), self._shown + speed * dt)
        if int(self._shown) != before:
            self._update_words()

    def _update_words(self) -> None:
        self.words.setText(self._full[: int(self._shown)])
        self._fit()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())  # keep the newest line in view

    def _send(self) -> None:
        text = self.typing.text().strip()
        if text:
            self.typing.clear()
            self.said.emit(text)

    # --- size and place ---

    def _fit(self) -> None:
        """Make the bubble exactly as tall as its contents. The bottom edge stays put."""
        inside = WIDTH - 2 * (EDGE + 16)
        self.you.setVisible(bool(self.you.text()))
        has_words = bool(self.words.text())
        self.scroll.setVisible(has_words)
        if has_words:
            # 8 pixels are kept free for the scroll bar.
            text_height = self.words.heightForWidth(inside - 8)
            self.scroll.setFixedHeight(min(text_height + 2, TALLEST_TEXT))
        bottom = self.geometry().bottom()
        self.layout().activate()
        tall = self.layout().totalHeightForWidth(WIDTH)
        if tall < 0:  # Qt says -1 when nothing inside depends on the width
            tall = self.layout().totalSizeHint().height()
        self.setFixedHeight(tall)
        self.move(self.x(), bottom - self.height() + 1)

    def place(self, head_x: int, head_y: int, screen: QRectF) -> None:
        """Put the bubble above her head, but always on the screen."""
        x = min(max(head_x - WIDTH / 2, screen.left()), screen.right() - WIDTH)
        y = max(head_y - self.height(), screen.top())
        self.move(int(x), int(y))
        tail = min(max(head_x - x, EDGE + 30), WIDTH - EDGE - 30)
        if abs(tail - self._tail_x) > 0.5:
            self._tail_x = tail
            self.update()

    # --- Qt calls these ---

    def paintEvent(self, event) -> None:  # noqa: N802 - the name is given by Qt
        """Draw the paper shape with its tail. Qt draws the parts on top."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(EDGE, EDGE, WIDTH - 2 * EDGE, self.height() - 2 * EDGE - TAIL)
        shape = QPainterPath()
        shape.addRoundedRect(box, 14, 14)
        tail = QPainterPath(QPointF(self._tail_x - 12, box.bottom() - 1))
        tail.quadTo(self._tail_x - 2, box.bottom() + 4, self._tail_x + 2, box.bottom() + TAIL)
        tail.quadTo(self._tail_x + 6, box.bottom() + 5, self._tail_x + 12, box.bottom() - 1)
        tail.closeSubpath()
        shape = shape.united(tail)

        # A soft shadow: the same shape a few times, each a little bigger and very light.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for spread in range(1, 7):
            painter.setPen(QPen(QColor(10, 30, 30, 9), spread * 2))
            painter.drawPath(shape.translated(0, 2))
        painter.setPen(QPen(INK, 1.4))
        painter.setBrush(PAPER)
        painter.drawPath(shape)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Esc closes the bubble."""
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)
