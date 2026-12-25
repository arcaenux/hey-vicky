"""Drawing the things from Vicky's backpack.

Every function draws one gadget in her own coordinates. `size` goes from 0 to 1 while
she takes it out. `light` is the colour of her lights, so everything belongs together.
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

from vicky.body.drawing_tools import smooth
from vicky.body.posing import Pose, drone_place

METAL = QColor("#2b323c")
METAL_LIGHT = QColor("#5d6877")
EDGE = QColor("#fff9ec")


def _pop(painter: QPainter, x: float, y: float, size: float) -> None:
    """Make what follows grow from the point (x, y)."""
    painter.translate(x, y)
    painter.scale(max(0.01, size), max(0.01, size))
    painter.setPen(Qt.PenStyle.NoPen)


def _line(painter: QPainter, points: list[tuple], color: QColor, width: float) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolyline([QPointF(*point) for point in points])
    painter.setPen(Qt.PenStyle.NoPen)


def _box(painter: QPainter, rect: QRectF, round_by: float, color, edge: float = 3) -> None:
    """A rounded box with the same cream edge that she has, and light from the upper left."""
    if edge:
        painter.setBrush(EDGE)
        around = rect.adjusted(-edge, -edge, edge, edge)
        painter.drawRoundedRect(around, round_by + edge, round_by + edge)
    shade = QLinearGradient(rect.topLeft(), rect.bottomRight())
    shade.setColorAt(0, color.lighter(128))
    shade.setColorAt(0.5, color)
    shade.setColorAt(1, color.darker(125))
    painter.setBrush(shade)
    painter.drawRoundedRect(rect, round_by, round_by)


def draw_board(painter: QPainter, size: float, light: QColor, time: float) -> None:
    """The hoverboard under her feet, with two glowing engines."""
    painter.save()
    _pop(painter, 0, 2, size)
    for side in (-1, 1):  # the air shimmers below the engines
        for ring in range(3):
            glow = QColor(light)
            step = (time * 2.2 + ring / 3) % 1
            glow.setAlphaF(0.5 * (1 - step))
            _line(
                painter,
                [
                    (side * 22 - 7 + 4 * step, 9 + 12 * step),
                    (side * 22 + 7 - 4 * step, 9 + 12 * step),
                ],
                glow,
                2.4,
            )
    deck = QPainterPath(QPointF(-43, -5))
    deck.quadTo(-38, 2, -28, 2)
    deck.lineTo(28, 2)
    deck.quadTo(38, 2, 43, -5)
    painter.save()
    pen = QPen(EDGE, 13)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawPath(deck)
    painter.setPen(QPen(METAL, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawPath(deck)
    painter.restore()
    _line(painter, [(-26, 4), (26, 4)], light, 2)
    for side in (-1, 1):
        _box(painter, QRectF(side * 22 - 7, 3, 14, 5), 2.5, METAL_LIGHT, 0)
    painter.restore()


def draw_boots(painter: QPainter, pose: Pose, light: QColor) -> None:
    """Magnet boots: glowing clamps around her sneakers."""
    glow = QColor(light)
    glow.setAlphaF(min(1.0, pose.gadget_size))
    for x, y, tilt in pose.feet:
        painter.save()
        painter.translate(x, y)
        painter.rotate(-tilt * (1 if pose.turn >= 0 else -1))
        _line(painter, [(-9, 6.5), (12, 6.5)] if pose.turn >= 0 else [(-12, 6.5), (9, 6.5)], glow, 3.2)
        _line(painter, [(-6, -5), (6, -5)], glow, 2.6)
        painter.restore()


def draw_umbrella(painter: QPainter, hand: tuple, size: float, accent: QColor) -> None:
    """An umbrella that lets her glide."""
    painter.save()
    painter.translate(*hand)
    painter.rotate(-8)  # leaning over her head
    top = -98
    hook = QPainterPath(QPointF(0, top - 6))
    hook.lineTo(0, 13)
    hook.cubicTo(0, 20, 8, 20, 8, 14)
    for color, width in ((EDGE, 7), (METAL, 2.8)):
        painter.strokePath(hook, QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    wide = 62 * min(1.15, size)
    cloth = QPainterPath(QPointF(-wide, top + 30))
    cloth.cubicTo(-wide * 0.85, top - 12, wide * 0.85, top - 12, wide, top + 30)
    for part in range(4):  # the scalloped edge at the bottom
        right = wide - part * wide / 2
        cloth.quadTo(right - wide / 4, top + 18, right - wide / 2, top + 30)
    painter.setPen(QPen(EDGE, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(cloth)
    shade = QLinearGradient(0, top - 5, 0, top + 30)
    shade.setColorAt(0, accent.lighter(115))
    shade.setColorAt(1, accent.darker(112))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    painter.drawPath(cloth)
    for x in (-0.5, 0, 0.5):  # the ribs
        rib = QPainterPath(QPointF(0, top))
        rib.quadTo(x * wide * 0.9, top + 4, x * wide, top + 29)
        painter.strokePath(rib, QPen(accent.darker(135), 1.4))
    painter.restore()


def draw_grapple(painter: QPainter, hand: tuple, size: float, light: QColor) -> None:
    """The grapple: a grip with a barrel that points up. The rope is a window of its own."""
    painter.save()
    _pop(painter, *hand, size)
    _box(painter, QRectF(-3.4, -8, 6.8, 19), 3, METAL)  # the grip, inside her hand
    _box(painter, QRectF(-6, -21, 12, 13), 4, METAL)
    _box(painter, QRectF(-3.4, -27, 6.8, 8), 2, METAL_LIGHT, 0)
    _line(painter, [(-3, -22.5), (3, -22.5)], METAL, 1)
    painter.setBrush(METAL.darker(150))
    painter.drawEllipse(QPointF(0, -14.5), 3.8, 3.8)
    painter.setBrush(light)
    painter.drawEllipse(QPointF(0, -14.5), 2.7, 2.7)
    painter.setBrush(QColor(255, 255, 255, 130))
    painter.drawEllipse(QPointF(-0.9, -15.4), 0.8, 0.8)
    painter.restore()


def draw_laptop(painter: QPainter, size: float, accent: QColor, light: QColor) -> None:
    """Her laptop, seen from behind. She types on the other side of the lid."""
    painter.save()
    _pop(painter, 0, -50, size)
    _box(painter, QRectF(-27, -34, 54, 35), 4, METAL)
    _line(painter, [(-23, -33), (23, -33)], QColor(255, 255, 255, 70), 0.9)  # light on the edge
    _box(painter, QRectF(-30, -1, 60, 5), 2.4, METAL_LIGHT, 0)
    _line(painter, [(-6, -0.4), (6, -0.4)], METAL, 1.6)  # the notch where you open it
    # Stickers, of course.
    glow = QColor(light)
    glow.setAlpha(45)
    painter.setBrush(glow)
    painter.drawEllipse(QPointF(1, -17), 14, 10)
    _line(painter, [(-6, -22), (0, -17), (-6, -12)], light, 2.8)
    _line(painter, [(3, -11.5), (9, -11.5)], light, 2.8)
    painter.setBrush(EDGE)
    painter.drawEllipse(QPointF(-19, -8), 4.6, 4.6)
    painter.setBrush(accent)
    painter.drawEllipse(QPointF(-19, -8), 3.5, 3.5)
    painter.setBrush(EDGE)
    painter.drawRoundedRect(QRectF(13, -29.5, 9.4, 8.4), 2.6, 2.6)
    painter.setBrush(QColor("#6fe3c1"))
    painter.drawRoundedRect(QRectF(14.1, -28.4, 7.2, 6.2), 1.8, 1.8)
    painter.restore()


def draw_tablet(painter: QPainter, hand: tuple, size: float, light: QColor, time: float) -> None:
    """A tablet with lines that run across it while she looks something up."""
    painter.save()
    _pop(painter, hand[0], hand[1], size)
    painter.rotate(-6)
    painter.translate(13, -4)  # her hand holds the left edge
    _box(painter, QRectF(-15, -12, 30, 24), 3.5, METAL)
    painter.setBrush(QColor("#0f1a20"))
    painter.drawRoundedRect(QRectF(-12.5, -9.8, 25, 19.6), 2, 2)
    for row in range(4):
        length = 5 + 13 * abs(math.sin(time * 1.7 + row * 2.1))
        y = -6 + row * 4
        _line(painter, [(-9, y), (-9 + length, y)], light, 1.7)
    shine = QPainterPath(QPointF(3, -9.8))  # light on the glass
    shine.lineTo(9, -9.8)
    shine.lineTo(-1, 9.8)
    shine.lineTo(-7, 9.8)
    painter.fillPath(shine, QColor(255, 255, 255, 26))
    painter.restore()


def draw_coffee(painter: QPainter, hand: tuple, size: float, accent: QColor, time: float) -> None:
    """A mug with steam. Her fingers lie around its right side."""
    painter.save()
    _pop(painter, hand[0] - 6, hand[1] - 2, size)
    body = QPainterPath(QPointF(-7.6, -9))
    body.cubicTo(-7.6, 2, -7.6, 9, -4.5, 9.4)
    body.lineTo(4.5, 9.4)
    body.cubicTo(7.6, 9, 7.6, 2, 7.6, -9)
    body.closeSubpath()
    painter.strokePath(
        body,
        QPen(EDGE, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin),
    )
    shade = QLinearGradient(-8, 0, 8, 2)
    shade.setColorAt(0, accent.lighter(118))
    shade.setColorAt(0.5, accent)
    shade.setColorAt(1, accent.darker(130))
    painter.fillPath(body, shade)
    _line(painter, [(-5.3, -5), (-5.1, 4)], QColor(255, 255, 255, 90), 1.3)
    painter.setBrush(EDGE)
    painter.drawEllipse(QPointF(0, -9), 7.6, 2.6)
    painter.setBrush(QColor("#4a2a18"))
    painter.drawEllipse(QPointF(0, -8.8), 6.3, 1.8)
    for side in (-1, 1):
        rise = (time * 0.6 + (side > 0) * 0.5) % 1
        steam = QColor(255, 255, 255, int(150 * math.sin(math.pi * rise)))
        x, y = side * 2.5 + 2 * math.sin(time * 3 + side), -13 - 12 * rise
        wisp = QPainterPath(QPointF(x, y))
        wisp.cubicTo(x + 2.5, y - 2, x - 2, y - 4, x + 1, y - 6.5)
        painter.strokePath(wisp, QPen(steam, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.restore()


def draw_drone(painter: QPainter, size: float, light: QColor, time: float) -> None:
    """A little drone that flies around her head and looks at things."""
    x, y = drone_place(time)
    # It starts at her backpack and flies up to its place.
    x, y = x * min(1.0, size), -100 + (y + 100) * min(1.0, size)
    painter.save()
    _pop(painter, x, y, 0.4 + 0.6 * min(1.0, size))
    painter.rotate(9 * math.cos(time * 1.3))
    for side in (-1, 1):
        _line(painter, [(side * 6, -1), (side * 16, -6)], EDGE, 6)
        _line(painter, [(side * 6, -1), (side * 16, -6)], METAL_LIGHT, 2.6)
        wide = 9 * abs(math.sin(time * 40 + side))
        _line(
            painter,
            [(side * 16 - wide, -8), (side * 16 + wide, -8)],
            QColor(220, 230, 235, 190),
            2.2,
        )
    painter.setBrush(EDGE)
    painter.drawEllipse(QPointF(0, 0), 12, 10)
    painter.setBrush(METAL)
    painter.drawEllipse(QPointF(0, 0), 9.3, 7.4)
    painter.setBrush(METAL_LIGHT)
    painter.drawEllipse(QPointF(-1.5, -4), 5, 1.7)  # light on its back
    painter.setBrush(METAL.darker(170))
    painter.drawEllipse(QPointF(1.5 * math.cos(time * 1.3), 0.5), 4.6, 4.6)
    painter.setBrush(light)
    painter.drawEllipse(QPointF(1.5 * math.cos(time * 1.3), 0.5), 3.4, 3.4)
    painter.restore()


def draw_controller(painter: QPainter, left: tuple, right: tuple, size: float, light: QColor) -> None:
    """The controller for the drone, between both hands."""
    painter.save()
    _pop(painter, (left[0] + right[0]) / 2, (left[1] + right[1]) / 2 - 2, size)
    painter.rotate(math.degrees(math.atan2(right[1] - left[1], max(1.0, right[0] - left[0]))))
    half = max(8.0, min(17.0, (right[0] - left[0]) / 2 + 2))
    _line(painter, [(half - 5, -5), (half - 5, -13)], EDGE, 5)  # the antenna
    _line(painter, [(half - 5, -5), (half - 5, -13)], METAL_LIGHT, 1.6)
    _box(painter, QRectF(-half, -6, 2 * half, 12), 5, METAL)
    for side in (-1, 1):
        painter.setBrush(METAL.darker(160))
        painter.drawEllipse(QPointF(side * 3.4, -1.5), 2.6, 2.6)
        painter.setBrush(light)
        painter.drawEllipse(QPointF(side * 3.4, -1.5), 1.5, 1.5)
    _line(painter, [(-3, 3.2), (3, 3.2)], light, 1.2)
    painter.restore()


def draw_backpack(painter: QPainter, turn: float, color: QColor, dark: QColor, accent: QColor) -> None:
    """Where all of this comes from. You see most of it from the side."""
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    # While she only turns a little, her body still hides it.
    painter.translate(-turn * 25 * smooth(abs(turn), 0.25, 0.7), 0)
    wide = 17 + 4 * (1 - abs(turn))
    _box(painter, QRectF(-wide, -112, 2 * wide, 47), 11, dark)
    _line(painter, [(-wide + 5, -99), (wide - 5, -99)], color, 1.4)  # the zip of the big pocket
    _box(painter, QRectF(-wide + 3, -92, 2 * wide - 6, 23), 6, color.lighter(118), 0)
    _line(painter, [(-wide + 7, -85), (wide - 7, -85)], accent, 2)
    painter.restore()
