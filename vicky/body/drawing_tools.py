"""The paint box: colours and small helpers that all drawing files share.

`drawing.py` puts Vicky together. Her parts are in `drawing_head.py`, `drawing_torso.py`,
`drawing_limbs.py` and `drawing_hands.py`. All of them take their colours from `look`.
"""

import math
from collections.abc import Iterable
from dataclasses import fields

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from vicky.body.looks import DEFAULT_LOOK, LOOKS, Look
from vicky.body.posing import State

Point = tuple[float, float]

BLUSH = QColor("#ef6a4c")  # her cheeks
SKIN = QColor("#c07f56")
SKIN_LIGHT = QColor("#d99a6c")
SKIN_DARK = QColor("#935a3a")
SKIN_LINE = QColor("#7d482d")  # thin lines on skin: between fingers, eyelids, nose
LIPS = QColor("#b0584a")
INK = QColor("#1c2b2b")
PAPER = QColor("#fff9ec")
INSIDE_MOUTH = QColor("#6b1f2a")
SHADOW = QColor(20, 10, 24, 60)  # see-through: what lies under it gets darker

# The colour of her lights shows what she is doing.
LIGHTS = {
    State.IDLE: QColor("#ffc04d"),
    State.LISTENING: QColor("#6fe3c1"),
    State.THINKING: QColor("#ffd84d"),
    State.TALKING: QColor("#ff8a66"),
    State.SLEEPING: QColor("#8fb4d9"),
}


class _Colors:
    """The colour set she wears now, ready for painting: `look.hoodie` and so on."""


look = _Colors()


def mix(first: QColor, second: QColor, share: float) -> QColor:
    """A colour between two others. `share` = how much of the second one, 0 to 1."""
    parts = zip(first.getRgb(), second.getRgb(), strict=True)
    return QColor(*(round(a + (b - a) * share) for a, b in parts))


def wear(name: str) -> None:
    """Change her colours. An unknown name gives her the normal ones."""
    chosen = LOOKS.get(name, LOOKS[DEFAULT_LOOK])
    for field in fields(Look):
        value = getattr(chosen, field.name)
        if value.startswith("#"):
            setattr(look, field.name, QColor(value))
    LIGHTS[State.TALKING] = look.talking
    # Colours in between, for folds and soft shadows. Mixed once here, not in every frame.
    look.hoodie_shade = mix(look.hoodie, look.hoodie_dark, 0.55)
    look.hoodie_lit = mix(look.hoodie, look.hoodie_light, 0.45)
    look.jeans_shade = mix(look.jeans, look.jeans_dark, 0.6)
    look.jeans_lit = mix(look.jeans, look.cuff, 0.16)
    look.shirt_shade = mix(look.shirt, QColor("#5b6272"), 0.28)
    look.hair_dark = mix(look.hair, QColor("#08060a"), 0.4)
    look.brow = mix(look.hair, QColor("#2a1a16"), 0.35)


wear(DEFAULT_LOOK)


# --- numbers ---


def blend(first: float, second: float, share: float) -> float:
    """The number between two others: share 0 gives the first, 1 the second."""
    return first + (second - first) * share


def smooth(value: float, start: float, end: float) -> float:
    """0 before `start`, 1 after `end`, and a soft change in between."""
    u = max(0.0, min(1.0, (value - start) / (end - start)))
    return u * u * (3 - 2 * u)


def direction(start: Point, end: Point) -> Point:
    """An arrow of length 1 from one point towards another."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    far = math.hypot(dx, dy)
    return (dx / far, dy / far) if far > 1e-6 else (0.0, 1.0)


# --- shapes ---


def shape(start: Point, *curves: tuple[float, ...]) -> QPainterPath:
    """A closed shape made of curves.

    Six numbers are a cubic curve (two points that pull, then where it ends), four numbers
    a simpler curve with one pulling point, and two numbers a straight line.
    """
    path = line(start, *curves)
    path.closeSubpath()
    return path


def line(start: Point, *curves: tuple[float, ...]) -> QPainterPath:
    """Like `shape`, but open at the end."""
    path = QPainterPath(QPointF(*start))
    for numbers in curves:
        if len(numbers) == 6:
            path.cubicTo(*numbers)
        elif len(numbers) == 4:
            path.quadTo(*numbers)
        else:
            path.lineTo(*numbers)
    return path


def limb(
    points: Iterable[Point], radii: Iterable[float], grow: float = 0.0, bulge: float = 0.0
) -> QPainterPath:
    """A rounded shape along some joints that gets thicker and thinner.

    Think of a ball at every joint, and cloth stretched around each two of them. `grow`
    makes everything thicker (for an edge around it), `bulge` rounds the sides.
    """
    path = QPainterPath()
    # With this rule, parts that lie on top of each other count as one shape.
    path.setFillRule(Qt.FillRule.WindingFill)
    points, radii = list(points), [radius + grow for radius in radii]
    for point, radius in zip(points, radii, strict=True):
        path.addEllipse(QPointF(*point), radius, radius)
    for (a, b), (ra, rb) in zip(
        zip(points, points[1:], strict=False), zip(radii, radii[1:], strict=False), strict=True
    ):
        ux, uy = direction(a, b)
        nx, ny = uy, -ux  # at a right angle to the bone
        mx, my, middle = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (ra + rb) / 2 + bulge * 2
        path.moveTo(a[0] + nx * ra, a[1] + ny * ra)
        path.quadTo(mx + nx * middle, my + ny * middle, b[0] + nx * rb, b[1] + ny * rb)
        path.lineTo(b[0] - nx * rb, b[1] - ny * rb)
        path.quadTo(mx - nx * middle, my - ny * middle, a[0] - nx * ra, a[1] - ny * ra)
        path.closeSubpath()
    return path


# --- painting ---


def stroke(painter: QPainter, path: QPainterPath, color: QColor, width: float) -> None:
    """Draw a line with round ends along a path."""
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.strokePath(path, pen)


def curve(
    painter: QPainter, start: Point, bend: Point, end: Point, width: float, color: QColor = INK
) -> None:
    """A curved line from `start` to `end`, pulled towards `bend`."""
    stroke(painter, line(start, (*bend, *end)), color, width)


def outline(painter: QPainter, paths: Iterable[QPainterPath], width: float = 6) -> None:
    """Fill the shapes with cream, a little bigger than they are."""
    for path in paths:
        stroke(painter, path, PAPER, width)
        painter.fillPath(path, PAPER)


def glow(painter: QPainter, center: QPointF, radius: float, color: QColor, alpha: float) -> None:
    """A soft light: strong in the middle, gone at the edge."""
    light = QRadialGradient(center, radius)
    light.setColorAt(0, faded(color, alpha))
    light.setColorAt(1, faded(color, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(light)
    painter.drawEllipse(center, radius, radius)


def faded(color: QColor, alpha: float) -> QColor:
    """The same colour, see-through. 0 = invisible, 1 = solid."""
    result = QColor(color)
    result.setAlphaF(max(0.0, min(1.0, alpha)))
    return result


def fade(start: Point, end: Point, *colors: QColor) -> QLinearGradient:
    """Colours that flow into each other from one point to another."""
    gradient = QLinearGradient(QPointF(*start), QPointF(*end))
    for number, color in enumerate(colors):
        gradient.setColorAt(number / (len(colors) - 1), color)
    return gradient


def clip_to(painter: QPainter, path: QPainterPath) -> None:
    """From here on, only paint inside this shape (and inside any earlier limit)."""
    painter.setClipPath(path, Qt.ClipOperation.IntersectClip)


def dot(painter: QPainter, center: Point, width: float, height: float, color: QColor) -> None:
    """A filled ellipse. Width and height are measured from the middle."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(*center), width, height)


def is_large(painter: QPainter) -> bool:
    """Is she drawn big enough to see tiny details, such as stitches and finger nails?

    On the desktop they would be smaller than a pixel, so we save the time.
    """
    now = painter.worldTransform()
    return abs(now.determinant()) > 4.5  # a bit more than twice her normal size
