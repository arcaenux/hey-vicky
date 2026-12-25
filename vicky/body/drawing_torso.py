"""Vicky's upper body: an open zip hoodie with a hood, over a T-shirt with a glowing ">_".

How do you turn a flat drawing? Two tricks are used here:

1. The outline exists twice, from the front and half from the side. What we see is a mix.
2. Everything on the front of her body sits on a round column. `Torso.around()` turns that
   column, so the zip and the text move to one side and get narrower, as in real life.
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

from vicky.body.drawing_tools import (
    LIGHTS,
    PAPER,
    SHADOW,
    SKIN_DARK,
    Point,
    blend,
    clip_to,
    curve,
    dot,
    fade,
    faded,
    glow,
    is_large,
    line,
    look,
    mix,
    shape,
    smooth,
    stroke,
)
from vicky.body.posing import Pose, State

MOST_TURNED = math.radians(43)  # her body is never seen completely from the side

# The outline of the hoodie: a start, then curves with three points each.
_FRONT = (
    (-10, -115), (-19, -113), (-28.6, -110), (-29, -99), (-29, -89), (-24.4, -82), (-24.2, -73),
    (-24.2, -66), (-27.4, -63), (-26.8, -56), (-26.4, -52.4), (-23.5, -51.6), (-20, -51.4),
    (-8, -50), (8, -50), (20, -51.4), (23.5, -51.6), (26.4, -52.4), (26.8, -56),
    (27.4, -63), (24.2, -66), (24.2, -73), (24.4, -82), (29, -89), (29, -99),
    (28.6, -110), (19, -113), (10, -115),
)  # fmt: skip
_SIDE = (  # looking to the right: a round back on the left, her chest on the right
    (-9, -115), (-16, -113), (-20.5, -108), (-20.5, -98), (-20.5, -88), (-16.4, -82), (-16.2, -73),
    (-16.2, -66), (-20.6, -63), (-20.4, -56), (-20.2, -52.4), (-17.5, -51.6), (-14, -51.4),
    (-5, -50), (5, -50), (12, -51.4), (15.5, -51.6), (18, -52.4), (18.2, -56),
    (18.2, -63), (16.6, -66), (16.6, -73), (16.8, -82), (20, -88), (18.6, -97),
    (17.4, -108), (13, -113), (8, -115),
)  # fmt: skip


class Torso:
    """Her upper body in one pose: the outline, and where things on it are."""

    def __init__(self, pose: Pose) -> None:
        self.pose = pose
        self.turn = max(-1.0, min(1.0, pose.turn))
        self.angle = self.turn * MOST_TURNED
        self.slope = math.sin(math.radians(pose.shoulder_tilt))
        points = [self._live(*self._mixed(a, b)) for a, b in self._pairs()]
        curves = [(*points[i], *points[i + 1], *points[i + 2]) for i in range(1, len(points) - 1, 3)]
        self.outline = shape(points[0], *curves)

    def _pairs(self):
        """The points of both outlines. Turned to the left, the side view is mirrored."""
        if self.turn >= 0:
            return zip(_FRONT, _SIDE, strict=True)
        mirrored = [(-x, y) for x, y in reversed(_SIDE)]
        return zip(_FRONT, mirrored, strict=True)

    def _mixed(self, front: Point, side: Point) -> Point:
        share = abs(self.turn)
        return blend(front[0], side[0], share), blend(front[1], side[1], share)

    def _live(self, x: float, y: float) -> Point:
        """Breathing, tilted shoulders and shifted hips move every point a little."""
        high = smooth(-y, 60, 105)  # 0 at her hips, 1 at her shoulders
        chest = math.exp(-(((y + 93) / 14) ** 2))
        x += x * 0.028 * self.pose.breath * chest + self.pose.hip_shift * (1 - high)
        y += (x * self.slope - 0.8 * self.pose.breath) * high
        return x, y

    def around(self, x: float, y: float) -> Point:
        """Where a point on her front is seen after the turn."""
        angle = math.asin(max(-1.0, min(1.0, x / 28))) + self.angle
        reach = blend(28, 20.5, abs(self.turn))
        return self._live(reach * math.sin(max(-1.45, min(1.45, angle))), y)

    def on_front(self, start: Point, *curves: tuple[float, ...]) -> QPainterPath:
        """Like `line()`, but drawn on her turned front."""
        moved = []
        for numbers in curves:
            pairs = zip(numbers[::2], numbers[1::2], strict=True)
            moved.append(tuple(value for x, y in pairs for value in self.around(x, y)))
        return line(self.around(*start), *moved)


def hood_path(turn: float) -> QPainterPath:
    """The hood, lying on her shoulders behind her neck."""
    x, wide = -5 * turn, 1 - 0.3 * abs(turn)
    return shape(
        (-25 * wide + x, -101),
        (-30 * wide + x, -120, -17 * wide + x, -127, x, -127),
        (17 * wide + x, -127, 30 * wide + x, -120, 25 * wide + x, -101),
    )


def draw_hood(painter: QPainter, pose: Pose) -> None:
    """The back part of the hood, with a fold."""
    painter.fillPath(hood_path(pose.turn), look.hoodie_dark)
    x = -5 * pose.turn
    curve(painter, (-22 + x, -106), (-22 + x, -121), (-8 + x, -124), 1.6, look.hoodie_shade)


def draw_torso(painter: QPainter, torso: Torso) -> None:
    """The hoodie, the shirt and everything on them."""
    pose = torso.pose
    stroke(painter, torso.outline, look.hoodie_dark, 1.6)
    painter.fillPath(torso.outline, look.hoodie)
    painter.save()
    clip_to(painter, torso.outline)  # from here on, only paint inside the hoodie
    _draw_volume(painter, torso)
    _draw_shirt(painter, torso)
    _draw_hem(painter, torso)
    _draw_pockets(painter, torso)
    painter.restore()
    _draw_prompt(painter, torso)
    _draw_collar(painter, torso)
    _draw_strings(painter, torso, pose)
    _draw_strap(painter, torso)


def _draw_volume(painter: QPainter, torso: Torso) -> None:
    """Light on the left, shade on the right, and folds at the waist and armpits."""
    clear = faded(look.hoodie_dark, 0)
    shade = fade((11, -99), (28, -62), clear, faded(look.hoodie_dark, 0.85))
    painter.fillRect(QRectF(-34, -118, 68, 68), shade)
    glow(painter, QPointF(-21, -76), 15, look.hoodie_light, 0.55)
    folds = QPainterPath()
    for side in (-1, 1):
        folds.addPath(torso.on_front((side * 27, -88), (side * 23, -86, side * 19, -80)))
        folds.addPath(torso.on_front((side * 26, -71), (side * 22, -69, side * 18, -71)))
        folds.addPath(torso.on_front((side * 27, -66), (side * 23, -63, side * 20, -64)))
    stroke(painter, folds, look.hoodie_dark, 1.2)


def _draw_shirt(painter: QPainter, torso: Torso) -> None:
    """The T-shirt between both halves of the hoodie, her neckline, and the zip."""
    left = ((-12, -118), (-15, -96, -15, -76, -13.5, -48))
    shirt = torso.on_front(*left)
    shirt.lineTo(*torso.around(13.5, -48))
    shirt.connectPath(torso.on_front((13.5, -48), (15, -76, 15, -96, 12, -118)))
    shirt.closeSubpath()
    x = torso.around(0, -80)[0]
    painter.fillPath(shirt, fade((x - 12, -84), (x + 15, -76), look.shirt, look.shirt_shade))

    folds = QPainterPath()
    folds.addPath(torso.on_front((-15, -70), (-9, -67, -4, -69)))
    folds.addPath(torso.on_front((14, -64), (8, -60, 1, -61)))
    folds.addPath(torso.on_front((-14, -58), (-9, -56, -5, -57)))
    stroke(painter, folds, look.shirt_shade, 1.1)
    # The halves of the hoodie throw a soft shadow on the shirt.
    edge = torso.on_front((-10.6, -118), (-13.6, -96, -13.6, -76, -12, -48))
    stroke(painter, edge, SHADOW, 4)

    # Neckline: skin, and the rounded edge of the shirt.
    nx, ny = torso.around(0, -115)
    wide = 9 * (1 - 0.12 * abs(torso.turn))
    dot(painter, (nx, ny), wide + 1.8, 9.6, look.shirt_shade)
    dot(painter, (nx, ny - 0.4), wide, 8.2, SKIN_DARK)

    for side in (-1, 1):  # the zip runs along both edges
        zipper = torso.on_front((side * 12, -118), (side * 15, -96, side * 15, -76, side * 13.5, -48))
        stroke(painter, zipper, look.accent, 3)
        if is_large(painter):
            stroke(painter, zipper, look.accent_dark, 0.8)
            _dashes(painter, zipper, mix(look.accent, PAPER, 0.35))


def _dashes(painter: QPainter, path: QPainterPath, color: QColor) -> None:
    """A dotted line, for the teeth of a zip or a seam."""
    pen = QPen(color, 1.1)
    pen.setDashPattern([0.6, 1.0])
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.strokePath(path, pen)


def _draw_hem(painter: QPainter, torso: Torso) -> None:
    """The ribbed band at the bottom, on both sides of the open zip."""
    for side in (-1, 1):
        inner, outer = side * 14.6, side * 27.9
        top = torso.on_front((inner, -58.6), (side * 21, -57.6, outer, -59))
        end, start = torso.around(outer, -48), torso.around(inner, -48)
        top.lineTo(*end)
        top.lineTo(*start)
        top.closeSubpath()
        painter.fillPath(top, look.hoodie_shade)
        ribs = QPainterPath()
        for step in range(5):
            x = side * (16.6 + 2.4 * step)
            ribs.moveTo(*torso.around(x, -57.6))
            ribs.lineTo(*torso.around(x * 0.985, -51))
        ribs.addPath(torso.on_front((inner, -58.6), (side * 21, -57.6, outer, -59)))
        stroke(painter, ribs, look.hoodie_dark, 0.9)


def _draw_pockets(painter: QPainter, torso: Torso) -> None:
    """Two slanted pockets, open at the side."""
    for side in (-1, 1):
        opening = torso.on_front((side * 19.4, -77), (side * 21, -74, side * 25, -70, side * 25.4, -61))
        seam = torso.on_front((side * 19.4, -77), (side * 18.2, -70, side * 18, -60))
        stroke(painter, seam, look.hoodie_dark, 0.9)
        stroke(painter, opening, look.hoodie_dark, 1.9)
        painter.save()
        painter.translate(-0.8, -0.7)
        stroke(painter, opening, look.hoodie_light, 0.8)
        painter.restore()


def _draw_prompt(painter: QPainter, torso: Torso) -> None:
    """The glowing ">_" on her shirt, like the start of a line in a terminal."""
    pose = torso.pose
    light = LIGHTS[pose.state]
    left, right = torso.around(-7.5, -83), torso.around(7.5, -83)
    slim = max(0.2, (right[0] - left[0]) / 15)
    painter.save()
    painter.translate((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
    painter.scale(slim, 1)
    glow(painter, QPointF(0, 0), 16, light, 0.4 * pose.glow)
    stroke(painter, line((-7.5, -6), (-1.5, -1), (-7.5, 4)), light, 2.8)
    if pose.time % 1.1 < 0.65 or pose.state is State.SLEEPING:  # a blinking cursor
        stroke(painter, line((1.5, 4.5), (7.5, 4.5)), light, 2.8)
    painter.restore()


def _draw_collar(painter: QPainter, torso: Torso) -> None:
    """The front edges of the hood. They lie around her neck like a thick collar."""
    for side in (-1, 1):
        if side * torso.turn > 0.5:
            continue  # this one is behind her neck now
        near = 1.0 if side * torso.turn <= 0 else 1 - 0.55 * abs(torso.turn)
        top = torso.around(side * 13, -117)
        out = torso.around(side * 21, -110)
        low = torso.around(side * 14.4, -99)
        inner = torso.around(side * 10.4, -109)
        flap = shape(
            top,
            (*blend_point(top, out, 0.8 * near), *blend_point(low, out, 0.9 * near), *low),
            (*inner, *top),
        )
        stroke(painter, flap, look.hoodie_dark, 1.5)
        painter.fillPath(flap, look.hoodie_lit if side < 0 else look.hoodie)


def blend_point(start: Point, end: Point, share: float) -> Point:
    """A point between two others."""
    return blend(start[0], end[0], share), blend(start[1], end[1], share)


def _draw_strings(painter: QPainter, torso: Torso, pose: Pose) -> None:
    """Two strings hang from the hood and swing when she moves."""
    falls_up = 35 * (1 - math.cos(math.radians(pose.angle))) / 2  # upside down
    for side in (-1, 1):
        if side * torso.turn > 0.45:
            continue  # it hangs on the side that we don't see
        start = torso.around(side * 13, -103)
        x, y = torso.around(side * 14, -87 + side * 1.5)
        end = (x + pose.swing * 0.35, y - falls_up)
        bend = ((start[0] + end[0]) / 2 + side * 1.2, (start[1] + end[1]) / 2)
        curve(painter, start, bend, end, 1.7, PAPER)
        tip = (end[0] + pose.swing * 0.03, end[1] + (2.6 if falls_up < 17 else -2.6))
        stroke(painter, line(end, tip), look.accent, 1.9)
        dot(painter, start, 1.2, 1.2, look.hoodie_dark)


def _draw_strap(painter: QPainter, torso: Torso) -> None:
    """The strap of her backpack. You only notice it when she turns."""
    seen = smooth(abs(torso.turn), 0.25, 0.6)
    if seen == 0:
        return
    side = -1 if torso.turn > 0 else 1
    strap = torso.on_front((side * 21, -112), (side * 15.5, -104, side * 16.5, -92, side * 25, -80))
    stroke(painter, strap, faded(look.hoodie_dark, seen), 5.4)
    stroke(painter, strap, faded(QColor("#2b323c"), seen), 3.8)
