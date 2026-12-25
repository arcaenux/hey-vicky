"""The rope of Vicky's grapple.

Her own window is small, and the rope can cross half the screen. So the rope gets a
window of its own. It's see-through, and clicks go straight through it.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

EDGE = 14  # space around the rope for the hook


class RopeWindow(QWidget):
    """Shows one line with a hook at the end."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput  # the mouse doesn't notice it
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._hand = self._hook = QPointF()

    def stretch(self, hand: QPointF, hook: QPointF) -> None:
        """Show the rope between these two points of the screen."""
        area = QRectF(hand, hook).normalized().adjusted(-EDGE, -EDGE, EDGE, EDGE).toRect()
        self.setGeometry(area)
        corner = QPointF(area.topLeft())
        self._hand, self._hook = hand - corner, hook - corner
        self.show()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - the name is given by Qt
        """Draw the rope and the hook."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for color, width in ((QColor("#fff9ec"), 5.0), (QColor("#2b323c"), 2.2)):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(self._hand, self._hook)
            for side in (-1, 1):  # two claws
                painter.drawLine(self._hook, self._hook + QPointF(side * 7, 7))
