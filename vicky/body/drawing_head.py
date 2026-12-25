"""Vicky's head: face, eyes, mouth, glasses, hair and headphones.

When she turns her head, every part of the face moves around an imaginary ball. Parts in
the middle move a lot, parts at the edge only a little, and what is far away gets narrower.
`Head.around()` does that calculation.

Her expression comes from a few numbers in the pose: how far the eyes are open, the smile,
the eyebrows, and the shape of the mouth.
"""

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QRadialGradient,
)

from vicky.body.drawing_tools import (
    BLUSH,
    INK,
    INSIDE_MOUTH,
    LIGHTS,
    LIPS,
    PAPER,
    SKIN,
    SKIN_DARK,
    SKIN_LIGHT,
    SKIN_LINE,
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
    shape,
    smooth,
    stroke,
)
from vicky.body.posing import Pose, State

BALL = 30.0  # the radius of the imaginary ball under her face
EYE_X, EYE_Y = 12.6, -145.5
MOUTH_Y = -124.0
WHITE = QColor("#fffdf6")
DARK_METAL = QColor("#1b2129")


class Head:
    """Her head in one pose."""

    def __init__(self, pose: Pose) -> None:
        self.pose = pose
        # `head_turn` = how much further than her body the face is turned.
        self.turn = max(-1.0, min(1.0, pose.turn + pose.head_turn))
        # Her eyes lead, and the head follows a little.
        degrees = 21 * self.turn + 4.5 * pose.look_x
        self.angle = math.radians(max(-24.0, min(24.0, degrees)))
        self.side = math.sin(self.angle) / math.sin(math.radians(24))  # -1 to 1
        self.nod = 3.4 * pose.head_nod + 1.6 * pose.look_y
        self.swing = pose.swing * 0.35 + 0.8 * math.sin(pose.time * 1.9)
        # Upside down, her hair hangs towards the floor: that is up, seen from her.
        self.hanging = (1 - math.cos(math.radians(pose.angle))) / 2  # 1 = upside down

    def around(self, x: float) -> tuple[float, float]:
        """Where something at `x` on her face is now, and how wide it still looks."""
        start = math.asin(max(-1.0, min(1.0, x / BALL)))
        now = start + self.angle
        return BALL * math.sin(now), max(0.3, math.cos(now) / math.cos(start))

    def move(self, x: float) -> float:
        """Like `around`, for a single point."""
        return self.around(x)[0]

    def front_hair(self, x: float) -> float:
        """Hair over the forehead moves with the face, but not at the edge of the head."""
        return x + 7 * self.side * max(0.0, 1 - (x / 34) ** 2)

    def cup_x(self, side: int) -> float:
        """Where an ear cup is. When she turns, the near one moves towards the middle."""
        near = max(0.0, -side * self.turn)
        far = max(0.0, side * self.turn)
        return side * (38.5 - 11 * near - 2.5 * far)


# --- outlines ---


def face_path(head: Head) -> QPainterPath:
    """The face: wide at the eyes, with a small chin that moves when she turns."""

    def at(x: float, y: float) -> Point:
        low = smooth(y, -160, -116)
        return x * (1 - 0.05 * abs(head.side) * low) + 7.5 * head.side * low, y

    return shape(
        at(-27, -156),
        (*at(-28, -138), *at(-21, -123), *at(-6, -114.5)),
        (*at(0, -111.5), *at(6, -114.5)),
        (*at(21, -123), *at(28, -138), *at(27, -156)),
        (26, -182, -26, -182, *at(-27, -156)),
    )


def _hang(head: Head, normal: tuple, hanging: tuple) -> list[tuple[float, ...]]:
    """Mix two versions of some curves: hair of a standing girl, and hair upside down."""
    if head.hanging < 0.01:
        return list(normal)
    return [
        tuple(blend(a, b, head.hanging) for a, b in zip(one, other, strict=True))
        for one, other in zip(normal, hanging, strict=True)
    ]


def hair_path(head: Head) -> QPainterPath:
    """Her whole hairstyle seen from behind: a bob that is longer on one side."""
    swing = head.swing
    left = -4.5 * max(0.0, head.side)  # turned to the right, there is more hair on the left
    right = -4.5 * min(0.0, head.side)
    a, b = swing + left, swing + right
    normal = (
        (25, -194, 38 + right, -176, 36 + right, -152),
        (37 + right, -140, 36 + b, -130, 32 + b, -119),
        (29 + b, -121, 27 + b, -117),
        (20 + swing, -118, 14 + swing * 0.5, -122),
        (-14 + swing * 0.5, -120),
        (-20 + swing, -110, -25 + a, -110),
        (-28 + a, -112, -33 + a, -109.5),
        (-38 + a, -128, -36.5 + left, -140, -36 + left, -152),
        (-38 + left, -176, -25, -194, 0, -193),
    )
    # Upside down, "falling" means towards the top of her head.
    hanging = (
        (25, -194, 34, -180, 34, -152),
        (44, -146, 53 + swing, -168, 50 + swing, -199),
        (46 + swing, -196, 42 + swing, -203),
        (36 + swing, -170, 20, -130),
        (-20, -130),
        (-36 + swing, -170, -43 + swing, -206),
        (-47 + swing, -199, -52 + swing, -203),
        (-54 + swing, -168, -44, -146, -34, -152),
        (-34, -180, -25, -194, 0, -193),
    )
    path = shape((0, -193), *_hang(head, normal, hanging))
    path.setFillRule(Qt.FillRule.WindingFill)  # no holes where the outline crosses itself
    return path


def outline_headphones(painter: QPainter, head: Head) -> None:
    """The cream edge around the headband and both cups."""
    painter.fillPath(_headphones_edge(round(head.turn * 40)), PAPER)


@lru_cache(maxsize=128)
def _headphones_edge(step: int) -> QPainterPath:
    """Kept for every small step of the turn: turning a line into a shape is slow."""
    stroker = QPainterPathStroker()  # turns a line into a shape with a width
    stroker.setWidth(12.4)
    path = stroker.createStroke(_arch(step))
    path.setFillRule(Qt.FillRule.WindingFill)
    for side in (-1, 1):
        path.addRoundedRect(_cup_box(step, side).adjusted(-3, -3, 3, 3), 9.5, 9.5)
    return path.simplified()


def _arch(step: int) -> QPainterPath:
    """The line of the headband from one cup to the other."""
    left, right = _cup_box(step, -1).center().x(), _cup_box(step, 1).center().x()
    return line((left, -158), (-42, -211.5, 42, -211.5, right, -158))


@lru_cache(maxsize=256)
def _cup_box(step: int, side: int) -> QRectF:
    turn = step / 40
    near, far = max(0.0, -side * turn), max(0.0, side * turn)
    x, wide = side * (38.5 - 11 * near - 2.5 * far), 14 + 5 * near - 2 * far
    return QRectF(x - wide / 2, -161, wide, 27)


# --- the whole head ---


def draw_back_hair(painter: QPainter, head: Head) -> None:
    """The hair behind her neck. Little light gets there, so it is darker further down."""
    dark = fade((0, -150), (0, -112), look.hair, look.hair_dark)
    painter.fillPath(hair_path(head), dark)


def draw_neck(painter: QPainter, head: Head) -> None:
    """The neck, with the soft shadow of her chin on it."""
    x = 3.0 * head.side
    neck = shape(
        (-6.6 + x, -124),
        (-6.2 + x * 0.6, -114, -8.6, -111),
        (0, -104.5, 8.6, -111),
        (6.2 + x * 0.6, -114, 6.6 + x, -124),
    )
    painter.fillPath(neck, fade((0, -114), (-2, -107), SKIN_DARK, SKIN))


def draw_head(painter: QPainter, head: Head) -> None:
    """Everything above the neck, from the back to the front."""
    pose = head.pose
    painter.save()
    painter.translate(pose.look_x * 1.2, pose.look_y * 1.2 + pose.head_nod * 1.5)
    if head.turn:
        _draw_cup(painter, head, 1 if head.turn > 0 else -1)
    _draw_face(painter, head)
    _draw_front_hair(painter, head)
    _draw_eyebrows(painter, head)
    _draw_glasses(painter, head)
    painter.restore()
    _draw_headphones(painter, head)


# --- the face ---


def _draw_face(painter: QPainter, head: Head) -> None:
    """Skin with soft shade, and the features on it."""
    pose = head.pose
    face = face_path(head)
    x = 7 * head.side
    skin = QRadialGradient(QPointF(-7 + x, -148), 47)
    skin.setColorAt(0, SKIN_LIGHT)
    skin.setColorAt(0.55, QColor("#cd8d61"))
    skin.setColorAt(1, SKIN)
    painter.fillPath(face, skin)

    painter.save()
    clip_to(painter, face)
    # The side away from the light, and the shadow of her hair on the forehead.
    shade = faded(SKIN_DARK, 0.34)
    away = shape((30, -172), (19 + x * 0.7, -150, 24 + x * 0.6, -128, 2 + x, -112), (34, -108))
    painter.fillPath(away, fade((12 + x, -140), (27, -134), faded(SKIN_DARK, 0), shade))
    painter.translate(1.8, 3.4)
    painter.fillPath(_fringe(head), faded(SKIN_DARK, 0.38))
    painter.restore()

    painter.save()
    painter.translate(0, head.nod)
    _draw_cheeks(painter, head)
    for side in (-1, 1):
        x, wide = head.around(side * EYE_X)
        painter.save()
        painter.translate(x, EYE_Y)
        painter.scale(wide, 1)
        _draw_eye(painter, side, pose)
        painter.restore()
    _draw_nose(painter, head)
    x, wide = head.around(0.6)
    painter.save()
    painter.translate(x, MOUTH_Y + head.nod * 0.2)
    painter.scale(wide * (1 - 0.06 * abs(head.side)), 1)
    _draw_mouth(painter, pose)
    painter.restore()
    painter.restore()


def _draw_cheeks(painter: QPainter, head: Head) -> None:
    warm = faded(BLUSH, 0.2 + 0.32 * head.pose.happy + 0.1 * max(0.0, head.pose.smile))
    for side in (-1, 1):
        x, wide = head.around(side * 17.5)
        glow(painter, QPointF(x, -131.5), 8.0 * wide, warm, warm.alphaF())


def _draw_nose(painter: QPainter, head: Head) -> None:
    """A small nose: light on the ridge and the tip, shade below it."""
    x = head.move(0) + 1.4 * head.side  # it sticks out, so it moves further than the rest
    lean = 1.0 if head.side > -0.15 else -1.0
    curve(painter, (x - 0.6, -142), (x - 0.9, -138), (x - 0.4, -135.5), 1.6, faded(SKIN_LIGHT, 0.8))
    dot(painter, (x + 0.2, -132.0), 3.1, 1.6, faded(SKIN_DARK, 0.4))
    dot(painter, (x - 0.3, -134.2), 2.3, 1.8, faded(QColor("#e6ad80"), 0.5))
    curve(
        painter,
        (x + lean * 1.0, -135.4),
        (x + lean * 3.4, -132.6),
        (x + lean * 0.2, -131.5),
        1.3,
        SKIN_LINE,
    )
    if is_large(painter):
        dot(painter, (x - 0.9, -135.0), 0.8, 0.6, QColor(255, 236, 214, 150))


def _draw_eye(painter: QPainter, side: int, pose: Pose) -> None:
    """One eye around (0, 0): the lids are two curves, and everything else is between them."""
    asleep = pose.state is State.SLEEPING
    opened = 0.0 if asleep else max(0.0, min(1.15, pose.eyes))
    joy = smooth(pose.happy, 0.25, 0.75)
    inner, outer = (-side * 6.6, 1.5), (side * 7.1, -0.7)
    # Blinking brings the upper lid down. Joy pushes the lower lid up, until both meet.
    top = blend(6.4, -10.0, opened)
    low = 8.2 - 3.2 * pose.squint * opened
    low = blend(low, top + 1.0, joy)
    if opened < 0.16 or joy > 0.86:
        middle = 7.0 if opened < 0.16 and joy < 0.5 else -8.5
        curve(painter, inner, (0, middle), outer, 2.3)
        if middle > 0:
            _draw_lashes(painter, side, outer, 1.4)
        return

    eye = shape(inner, (0, top, *outer), (side, low, *inner))
    painter.fillPath(eye, WHITE)
    painter.save()
    clip_to(painter, eye)  # the coloured part must not leave the eye
    x, y = pose.look_x * 2.4, -0.7 + pose.look_y * 1.8
    iris = QRadialGradient(QPointF(x, y + 3.2), 7.4)
    iris.setColorAt(0, QColor("#c98147"))
    iris.setColorAt(0.5, QColor("#8a5230"))
    iris.setColorAt(1, QColor("#3d2114"))
    dot(painter, (x, y), 5.2, 5.7, QColor("#2c1710"))
    painter.setBrush(iris)
    painter.drawEllipse(QPointF(x, y), 4.7, 5.2)
    if is_large(painter):  # fine rays in the iris
        rays = QPainterPath()
        for number in range(14):
            turned = number * math.tau / 14
            rays.moveTo(x + 2.8 * math.cos(turned), y + 3.2 * math.sin(turned))
            rays.lineTo(x + 4.2 * math.cos(turned), y + 4.7 * math.sin(turned))
        stroke(painter, rays, QColor(225, 160, 95, 90), 0.45)
    dot(painter, (x, y), 2.4, 2.8, QColor("#150d0c"))
    # The upper lid throws a shadow on the eye.
    stroke(painter, line(inner, (0, top + 1.6, *outer)), QColor(60, 30, 30, 80), 2.6)
    dot(painter, (x - 1.6, y - 2.0), 1.6, 1.8, QColor("white"))  # the light, upper left
    dot(painter, (x + 1.8, y + 2.2), 0.8, 0.9, QColor(255, 255, 255, 150))
    painter.restore()

    lid = line(inner, (0, top - 0.4, *outer))
    if opened > 0.5:  # the fold above the eye
        fold = line((-side * 5.0, -2.8), (0, top - 3.2, side * 6.6, -3.4))
        stroke(painter, fold, faded(SKIN_LINE, 0.6), 0.9)
    lower = line((-side * 3.5, 3.0), (side * 1.4, low - 0.9, *outer))
    stroke(painter, lower, faded(SKIN_LINE, 0.55 + 0.3 * pose.squint), 0.9)
    stroke(painter, lid, INK, 2.3)
    _draw_lashes(painter, side, outer, -1.6 - 1.2 * opened)


def _draw_lashes(painter: QPainter, side: int, outer: Point, rise: float) -> None:
    """The lashes end in a small wing at the outer corner."""
    x, y = outer
    curve(painter, (x - side * 1.2, y - 0.2), (x + side * 0.6, y), (x + side * 1.9, y + rise), 1.5)


def _brow_heights(pose: Pose) -> tuple[float, float]:
    """How far both eyebrows are raised, in pixels."""
    if pose.brow_left or pose.brow_right:
        left, right = 0.4 + 4.2 * pose.brow_left, 1.2 + 4.2 * pose.brow_right
    else:  # nobody planned them: her usual face for this state. One is always a bit higher.
        left, right = {State.LISTENING: (3.0, 3.0), State.THINKING: (-1.5, 4.5)}.get(pose.state, (0.0, 1.2))
    return left + 3 * pose.happy, right + 3 * pose.happy


def _draw_eyebrows(painter: QPainter, head: Head) -> None:
    """Eyebrows carry most of her attitude."""
    pose = head.pose
    for side, lift in zip((-1, 1), _brow_heights(pose), strict=True):
        lift = min(6.4, lift)
        # Low near the nose = determined. A raised eyebrow relaxes, a sad one goes up there.
        inner = 2.2 * (1 - pose.happy) - 0.35 * lift + 1.4 * min(0.0, pose.smile)
        if pose.state is State.SLEEPING:
            inner = -0.5
        x, wide = head.around(side * EYE_X)
        painter.save()
        painter.translate(x, -159 - lift * 0.8 + head.nod * 0.9)
        painter.scale(wide * side, 1)  # drawn for the right one, mirrored for the left one
        brow = shape(
            (-8.0, inner - 1.0),
            (-1.5, -4.9 - lift * 0.12, 8.6, 1.2),
            (-0.5, -2.0 - lift * 0.1, -7.6, inner + 1.9),
        )
        stroke(painter, brow, look.brow, 0.9)
        painter.fillPath(brow, look.brow)
        painter.restore()


def _draw_mouth(painter: QPainter, pose: Pose) -> None:
    """Her mouth around (0, 0): closed lips, or open with teeth and tongue."""
    smile = max(-1.0, min(1.0, pose.smile + 0.7 * pose.happy))
    asleep, thinking = pose.state is State.SLEEPING, pose.state is State.THINKING
    if thinking and pose.smile == 0.3:  # nobody planned it: a small "hmm"
        smile = -0.25
    opening = max(pose.mouth, 0.75 * smooth(pose.happy, 0.3, 0.8))
    if asleep:
        opening, smile = 0.16 + 0.05 * math.sin(pose.time * 1.5), 0.0
    wide = 5.6 + 1.5 * smooth(smile, 0.2, 1) + (1.5 if pose.mouth_wide > 0 else 2.6) * pose.mouth_wide
    if asleep:
        wide = 2.6
    left = (-wide, -0.4 - 1.9 * smile)
    right = (wide, -0.6 - 2.3 * smile - (0.7 if smile > 0 else 0))  # her crooked smile
    sag = 2.4 * smile  # the middle hangs down in a smile, and goes up in a sad mouth

    if opening < 0.07:
        lower = shape(left, (0, sag + 5.2 - abs(smile), *right), (0, sag * 1.7 + 0.4, *left))
        painter.fillPath(lower, faded(LIPS, 0.62))
        upper = shape(
            left,
            (-2.0, sag - 3.0, 0, sag * 0.8 - 1.0),
            (2.0, sag - 3.0, *right),
            (0, sag * 1.8 + 0.4, *left),
        )
        painter.fillPath(upper, faded(LIPS, 0.85))
        stroke(painter, line(left, (0.4, sag * 1.9 + 0.3, *right)), INSIDE_MOUTH, 1.5)
        shine = (-1.6, sag + 2.2), (0.4, sag + 2.9, 2.4, sag + 2.0)
        stroke(painter, line(*shine), QColor(255, 226, 205, 85), 0.8)
        if smile > 0.15:  # small dimples
            x, y = right
            curve(
                painter,
                (x + 0.4, y - 0.9),
                (x + 1.5, y),
                (x + 0.8, y + 1.2),
                0.9,
                faded(SKIN_LINE, 0.7),
            )
        return

    deep = 1.4 + 8.4 * opening
    corner = min(0.8, wide * 0.15)
    mouth = shape(
        left,
        (-wide * 0.3, sag * 0.8 - 1.2 * opening, wide * 0.3, sag * 0.8 - 1.2 * opening, *right),
        (wide + corner, sag + deep, -wide - corner, sag + deep, *left),
    )
    stroke(painter, mouth, LIPS, 2.3)
    painter.fillPath(mouth, INSIDE_MOUTH)
    painter.save()
    clip_to(painter, mouth)
    dot(painter, (0.3, sag * 0.9 + deep * 0.84), wide * 0.62, deep * 0.3, QColor("#d0605f"))
    teeth = shape(
        (-wide, left[1] - 2),
        (wide, right[1] - 2),
        (wide * 0.86, sag * 0.7 + 1.0 + 0.8 * opening),
        (0, sag * 0.95 + 2.2 + 1.2 * opening, -wide * 0.86, sag * 0.7 + 1.0 + 0.8 * opening),
    )
    if not asleep and pose.mouth_wide > -0.7:
        painter.fillPath(teeth, WHITE)
    painter.restore()
    stroke(painter, line(left, (0, sag * 1.3 - 2.0 * opening, *right)), INSIDE_MOUTH, 0.8)


def _draw_glasses(painter: QPainter, head: Head) -> None:
    """Big glasses. A light streak crosses the lenses now and then."""
    pose = head.pose
    shine = (pose.time * 0.35) % 3  # runs from 0 to 3, visible only from 0 to 1
    painter.save()
    painter.translate(0, head.nod)
    frames = QPainterPath()
    edges = {}
    for side in (-1, 1):
        x, wide = head.around(side * 12.8)
        half = 10.6 * (0.35 + 0.65 * wide)
        edges[side] = (x - half, x + half)
        lens = QPainterPath()
        lens.addRoundedRect(QRectF(x - half, -155.5, 2 * half, 18.5), 7 * wide, 7)
        frames.addPath(lens)
        painter.fillPath(
            lens,
            fade((x - half, -155), (x + 4, -140), QColor(255, 255, 255, 40), QColor(255, 255, 255, 0)),
        )
        if shine < 1:
            painter.save()
            clip_to(painter, lens)
            at = x - 18 + 36 * shine
            curve(painter, (at + 5, -157), (at, -146), (at - 5, -135), 3.5, QColor(255, 255, 255, 105))
            painter.restore()
    # Over the nose, and to both ears.
    left, right = edges[-1][1], edges[1][0]
    frames.addPath(line((left - 0.3, -148), ((left + right) / 2, -151.2, right + 0.3, -148)))
    for side, edge in ((-1, edges[-1][0]), (1, edges[1][1])):
        ear = head.cup_x(side) * 0.8 if side * head.turn <= 0 else side * 27.5
        if side * (ear - edge) > 0:
            frames.addPath(line((edge, -149), (edge + side, -150.4, ear, -150.8)))
    painter.save()
    painter.translate(0.5, 1.0)
    stroke(painter, frames, faded(SKIN_LINE, 0.45), 2.3)  # the shadow on her skin
    painter.restore()
    stroke(painter, frames, INK, 2.4)
    if is_large(painter):
        for side in (-1, 1):  # light on the thick frame
            x0, x1 = edges[side]
            curve(
                painter,
                (x0 + 2.2, -154.6),
                (x0 + 3.4, -155.9),
                ((x0 + x1) / 2, -155.8),
                0.7,
                QColor("#6d8080"),
            )
    painter.restore()


# --- hair ---


def _fringe(head: Head) -> QPainterPath:
    """The front hair, combed to one side, with two loose tips."""

    def at(x: float, y: float) -> Point:
        low = smooth(y, -186, -166)
        return blend(x, head.front_hair(x), low), y

    edge = 2.0 * head.side
    return shape(
        (-32 + edge, -152),
        (-36, -184, -15, -194.5, 4, -192.5),
        (23, -192, 35, -180, 32 + edge, -152),
        (*at(28, -168), *at(12, -178.5)),
        (*at(8, -171), *at(-4, -167)),
        (*at(-3, -165), *at(-3.4, -163.4)),
        (*at(-10, -165.4), *at(-17, -163.4)),
        (*at(-17, -161.4), *at(-18.4, -159.4)),
        (*at(-27, -160), -32 + edge, -152),
    )


def _draw_front_hair(painter: QPainter, head: Head) -> None:
    """Side locks with coloured ends, the fringe over them, and single strands."""
    for side, length in ((-1, 0.0), (1, -9.0)):  # one side is shorter
        _draw_side_lock(painter, head, side, length)

    painter.fillPath(_fringe(head), fade((-14, -193), (8, -160), look.hair_light, look.hair, look.hair))

    def at(x: float, y: float) -> Point:
        return blend(x, head.front_hair(x), smooth(y, -188, -168)), y

    strands = QPainterPath()
    for start, bend, end in (
        ((12, -179), (-6, -181), (-24, -161)),
        ((13, -180), (-10, -187), (-29, -164)),
        ((13, -179.5), (-1, -178), (-12, -166)),
        ((15, -180), (24, -178), (29, -163)),
    ):
        strands.addPath(line(at(*start), (*at(*bend), *at(*end))))
    stroke(painter, strands, look.hair_dark, 1.0)
    # The light on her hair: a soft band that follows the round head.
    shine = QPainterPath()
    shine.addPath(line(at(7, -183.5), (*at(-9, -186), *at(-21, -172.5))))
    shine.addPath(line(at(1, -181), (*at(-9, -181), *at(-17, -171))))
    stroke(painter, shine, look.hair_light, 1.5)
    curve(painter, at(12, -179), at(13, -187), at(17, -190.5), 1.0, look.hair_dark)  # the parting


def _draw_side_lock(painter: QPainter, head: Head, side: int, length: float) -> None:
    """The hair next to her face. Its ends move the most when she moves."""
    swing, tip = head.swing, -111 + length
    near = max(0.0, -side * head.side)  # turned away from this side, we see more of the lock
    far = max(0.0, side * head.side)
    root = side * (22 - 3 * near + 2 * far)
    inner = side * (27.4 - 6.5 * near + 1.4 * far)
    low = side * (24 - 5.0 * near + 2.5 * far) + swing
    normal = (
        (side * 37, -165, side * 36 + swing * 0.4, -138, side * 33 + swing, tip),
        (side * 30.5 + swing, tip - 2.5, side * 29 + swing, tip + 1.2),
        (side * 26 + swing, tip - 1, low, tip - 7),
        (inner, -134, inner, -152, root, -176),
    )
    end = -199 + length / 3
    hanging = (
        (side * 34, -150, side * 50 + swing, -160, side * 49 + swing, end),
        (side * 46 + swing, end + 3, side * 44 + swing, end - 2),
        (side * 41 + swing, end + 4, side * 38 + swing, end + 6),
        (side * 36, -166, side * 28, -156, root, -176),
    )
    lock = shape((root, -176), *_hang(head, normal, hanging))
    bottom = blend(tip + 2, -203, head.hanging)
    painter.fillPath(lock, fade((0, -165), (0, bottom), look.hair, look.hair, look.hair, look.accent))
    if head.hanging > 0.1:
        return
    middle = (side * 31.5 + inner) / 2 + side * 2 + swing * 0.4
    strands = line((side * 27, -168), (side * 33, -150, middle, -130, side * 29.6 + swing, tip - 1))
    strands.addPath(
        line(
            (side * 29, -160),
            (side * 34, -146, side * 34 + swing * 0.5, -130, side * 32 + swing, tip - 5),
        )
    )
    stroke(painter, strands, faded(look.hair_dark, 0.7), 0.9)
    if side < 0:  # the side of the light
        shine = line((-31.5, -158), (-33.4, -146, -33 + swing * 0.4, -134))
        stroke(painter, shine, faded(look.hair_light, 0.8), 1.1)


# --- headphones ---


def _draw_headphones(painter: QPainter, head: Head) -> None:
    """The headband over her hair, then the ear cups."""
    step = round(head.turn * 40)
    arch = _arch(step)
    metal = fade((-30, -200), (35, -140), QColor("#5a6675"), QColor("#2b333e"), DARK_METAL)
    painter.strokePath(arch, _brush_pen(DARK_METAL, 6.6))
    painter.save()
    painter.translate(-0.3, -0.5)
    painter.strokePath(arch, _brush_pen(metal, 5.2))
    painter.restore()
    curve(painter, (-17, -195), (0, -201.4), (17, -195), 2.2, look.accent)
    if is_large(painter):
        curve(painter, (-29, -186), (-24, -192.5), (-18.5, -196.5), 0.8, QColor(255, 255, 255, 90))
    if head.turn > 0:
        sides = (-1,)
    elif head.turn < 0:
        sides = (1,)
    else:
        sides = (-1, 1)
    for side in sides:  # the far one is already there, behind her face
        _draw_cup(painter, head, side)
    if head.pose.mic != "off":
        _draw_microphone(painter, head)


def _brush_pen(brush: QLinearGradient | QColor, width: float) -> QPen:
    return QPen(brush, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)


def _draw_cup(painter: QPainter, head: Head, side: int) -> None:
    """One ear cup: a soft cushion towards her head, a shell, and a ring that lights up."""
    pose = head.pose
    box = _cup_box(round(head.turn * 40), side)
    x, wide = box.center().x(), box.width()
    near = max(0.0, -side * head.turn)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#10151b"))
    painter.drawRoundedRect(box, 6.5, 6.5)
    cushion = 3.2 * (1 - 0.6 * near)
    shell = box.adjusted(cushion if side > 0 else 0.6, 0.6, -0.6 if side > 0 else -cushion, -0.6)
    painter.setBrush(fade((x - wide / 2, -160), (x + wide / 2, -136), QColor("#5a6675"), QColor("#1f2630")))
    painter.drawRoundedRect(shell, 5.6, 6.2)
    color = LIGHTS[pose.state]
    strength = pose.glow_left if side < 0 else pose.glow_right
    power = max(0.0, min(1.0, pose.glow * (0.25 + 0.75 * strength)))
    middle = QPointF(shell.center().x() + side * 0.4, -147.5)
    glow(painter, middle, 17, color, 0.5 * power)
    half = 2.7 + 1.5 * near
    ring = QRectF(middle.x() - half, middle.y() - 8, 2 * half, 16)
    painter.setBrush(QColor("#0d1116"))
    painter.drawRoundedRect(ring.adjusted(-1, -1, 1, 1), half + 1, half + 1)
    painter.setBrush(color.darker(int(170 - 70 * power)))
    painter.drawRoundedRect(ring, half, half)
    if is_large(painter):
        curve(
            painter,
            (middle.x() - half * 0.4, -153),
            (middle.x() - half * 0.5, -150),
            (middle.x() - half * 0.45, -146),
            0.9,
            QColor(255, 255, 255, 120),
        )


def _draw_microphone(painter: QPainter, head: Head) -> None:
    """The little arm of her headset. Its tip is red while the microphone is open."""
    side = 1 if head.turn >= 0 else -1  # on the far side, so it doesn't cover her face
    start = (head.cup_x(side), -137)
    tip = (side * 13 + head.turn * 7, -118 + head.nod)
    bend = (start[0] - side, -118 + head.nod)
    curve(painter, start, bend, tip, 5.0, PAPER)
    curve(painter, start, bend, tip, 2.4, QColor("#2b323c"))
    is_open = head.pose.mic == "open"
    red = QColor("#ff3b30")
    if is_open:
        glow(painter, QPointF(*tip), 11, red, 0.6)
    dot(painter, tip, 4.0, 3.4, QColor("#2b323c"))
    dot(painter, tip, 3.0, 2.5, red if is_open else QColor("#465260"))
