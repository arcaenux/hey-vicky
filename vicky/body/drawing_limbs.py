"""Vicky's arms, legs and sneakers.

An arm or leg is not a line with one thickness. It is a row of joints with a radius each,
and `limb()` stretches the cloth around them. So the thigh is wider than the ankle, and an
elbow stays round however far it bends.

Everything here is in two steps: first `plan_...` works out where the parts are, then
`outline_...` and `draw_...` paint them. The plan is needed twice, because the cream edge
is painted before all the parts.
"""

import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath

from vicky.body.drawing_hands import (
    draw_hand,
    hand_angle,
    hand_shape,
    outline_hand,
    palm_of,
    thumb_side,
    wrist_of,
)
from vicky.body.drawing_tools import (
    INK,
    LIGHTS,
    PAPER,
    SKIN,
    SKIN_DARK,
    SKIN_LIGHT,
    Point,
    blend,
    curve,
    direction,
    fade,
    faded,
    is_large,
    limb,
    line,
    look,
    outline,
    shape,
    smooth,
    stroke,
)
from vicky.body.posing import Pose, shoulder_place
from vicky.body.skeleton import FOREARM, SHIN, THIGH, UPPER_ARM, bend_joint

EDGE = 3.0  # how thick the cream edge is


def between(start: Point, end: Point, share: float) -> Point:
    """A point on the way from one to the other: 0 = the start, 1 = the end."""
    return start[0] + (end[0] - start[0]) * share, start[1] + (end[1] - start[1]) * share


# --- arms ---


@dataclass
class Arm:
    """Where the parts of one arm are."""

    number: int  # 0 = on the left of the picture, 1 = on the right
    shoulder: Point
    elbow: Point
    cuff: Point  # the sleeve is pushed up to here
    wrist: Point
    palm: Point  # the middle of the hand
    angle: float  # where the fingers point
    thumb: float  # see `thumb_side`
    hand: str  # one of HAND_SHAPES


def plan_arm(number: int, pose: Pose) -> Arm:
    """Work out one arm from the pose."""
    side = -1 if number == 0 else 1
    hand = pose.hands[number]
    x, y = shoulder_place(side, pose.turn, pose.shoulder_tilt)
    if pose.elbows is not None:
        elbow = pose.elbows[number]
    else:  # elbows point outwards, and backwards when you see her from the side
        towards = (side * (1 - abs(pose.turn)) - pose.turn, 0.45)
        elbow = bend_joint((x, y), hand, UPPER_ARM, FOREARM, towards)
    # A raised arm lifts the shoulder a little, as it does in real life.
    y -= 2.5 * smooth(y - elbow[1], -4, 22)
    wrist = wrist_of(pose, number, elbow)
    angle = hand_angle(pose, number, elbow)
    return Arm(
        number=number,
        shoulder=(x, y),
        elbow=elbow,
        cuff=between(elbow, wrist, 0.44),
        wrist=wrist,
        palm=palm_of(wrist, angle),
        angle=angle,
        thumb=thumb_side(number, angle, pose.turn),
        hand=hand_shape(pose, number),
    )


def _sleeve(arm: Arm, grow: float = 0.0) -> QPainterPath:
    points = (between(arm.shoulder, arm.elbow, 0.12), arm.elbow, arm.cuff)
    return limb(points, (8.0, 6.6, 6.3), grow, bulge=0.35)


def _forearm(arm: Arm, grow: float = 0.0) -> QPainterPath:
    return limb((between(arm.elbow, arm.wrist, 0.3), arm.wrist), (4.7, 3.4), grow)


def outline_arm(painter: QPainter, arm: Arm) -> None:
    """The cream edge around one arm."""
    painter.fillPath(_sleeve(arm, EDGE + 0.8), PAPER)
    painter.fillPath(_forearm(arm, EDGE), PAPER)
    if arm.hand == "pocket":
        painter.fillPath(_pocket(arm, EDGE), PAPER)
        return
    outline_hand(painter, arm.hand, arm.wrist, arm.angle, arm.thumb)


def _pocket(arm: Arm, grow: float = 0.0) -> QPainterPath:
    """The bump that a hand makes in the pocket of her hoodie."""
    return limb((between(arm.wrist, arm.palm, 0.45), arm.palm), (5.8, 6.0), grow)


def _draw_pocket(painter: QPainter, arm: Arm) -> None:
    """Her hand is in the pocket: we only see the cloth over it, and the opening."""
    painter.fillPath(_pocket(arm, 0.7), look.hoodie_shade)
    painter.fillPath(_pocket(arm), look.hoodie)
    x, y = between(arm.wrist, arm.palm, 0.1)
    dx, dy = direction(arm.wrist, arm.palm)
    nx, ny = -dy, dx
    curve(
        painter,
        (x - nx * 5.6, y - ny * 5.6),
        (x + dx * 3.4, y + dy * 3.4),
        (x + nx * 5.6, y + ny * 5.6),
        1.9,
        look.hoodie_dark,
    )


def arm_shadow(painter: QPainter, arm: Arm, color: QColor) -> None:
    """The shadow an arm throws on her body: the same shape, moved down to the right."""
    painter.save()
    painter.translate(1.6, 2.6)
    points = (between(arm.shoulder, arm.elbow, 0.55), arm.elbow, arm.wrist, arm.palm)
    painter.fillPath(limb(points, (7.6, 7.6, 5, 5.5)), color)
    painter.restore()


def draw_arm(painter: QPainter, arm: Arm, pose: Pose) -> None:
    """A sleeve that is pushed up, a forearm, a hand, and on the left a watch."""
    skin = _forearm(arm)
    painter.fillPath(_forearm(arm, 0.65), SKIN_DARK)
    if arm.hand != "pocket":
        draw_hand(painter, arm.hand, arm.wrist, arm.angle, arm.thumb, 1 if arm.number else -1)
    painter.fillPath(skin, _skin_across(arm))
    stroke(
        painter,
        line(between(arm.cuff, arm.wrist, 0.5), between(arm.cuff, arm.wrist, 0.53)),
        faded(SKIN_DARK, 0.75),
        7.4,
    )  # the sleeve throws a shadow on her skin
    if arm.hand == "pocket":
        _draw_pocket(painter, arm)
    elif arm.number == 0:
        _draw_watch(painter, arm, pose)
    _draw_sleeve(painter, arm)


def _skin_across(arm: Arm):
    """Skin that is lighter on the side of the light."""
    x, y = between(arm.elbow, arm.wrist, 0.8)
    return fade((x - 3.5, y - 3.5), (x + 3.5, y + 3.5), SKIN_LIGHT, SKIN)


def _draw_sleeve(painter: QPainter, arm: Arm) -> None:
    """Cloth in three tones, folds in the elbow, and a ribbed cuff."""
    cuff_end = between(arm.elbow, arm.wrist, 0.66)
    cuff_start = between(arm.elbow, arm.wrist, 0.5)
    painter.fillPath(limb((cuff_start, cuff_end), (5.6, 5.2), 0.8), look.hoodie_dark)
    painter.fillPath(limb((cuff_start, cuff_end), (5.6, 5.2)), look.hoodie_shade)

    # Where the arm grows out of the body there must be no edge, so the dark edge and the
    # shade start further down the arm.
    start = between(arm.shoulder, arm.elbow, 0.5)
    lower = (start, arm.elbow, arm.cuff)
    painter.fillPath(limb(lower, (7.0, 6.6, 6.3), 0.8, bulge=0.2), look.hoodie_dark)
    painter.fillPath(_sleeve(arm), look.hoodie)
    painter.fillPath(limb(lower, (6.9, 6.6, 6.3), bulge=0.2), look.hoodie_shade)
    # The light side: the same sleeve, thinner and moved towards the light.
    bright = limb((between(arm.shoulder, arm.elbow, 0.12), arm.elbow, arm.cuff), (7.2, 5.0, 4.7), bulge=0.3)
    painter.save()
    painter.translate(-1.0, -1.0)
    painter.fillPath(bright, look.hoodie)
    painter.restore()
    _draw_elbow_folds(painter, arm)
    _draw_ribs(painter, arm, cuff_start, cuff_end)


def _draw_elbow_folds(painter: QPainter, arm: Arm) -> None:
    """Bent cloth is pressed together on the inside of the elbow."""
    up, down = direction(arm.elbow, arm.shoulder), direction(arm.elbow, arm.wrist)
    inside = (up[0] + down[0], up[1] + down[1])
    bend = math.hypot(*inside) / 2  # 0 = a straight arm, 1 = folded up completely
    ex, ey = arm.elbow
    folds = QPainterPath()
    if bend > 0.12:
        ix, iy = inside[0] / (2 * bend), inside[1] / (2 * bend)
        deep = 6.4 * (0.6 + 0.4 * bend)
        start = (ex + ix * 7.4, ey + iy * 7.4)
        for along, length in ((up, 0.95), (down, 0.7)):
            ax, ay = along
            end = (
                ex + ix * (6 - deep * length) + ax * 5.5,
                ey + iy * (6 - deep * length) + ay * 5.5,
            )
            middle = (ex + ix * 3.4 + ax * 1.6, ey + iy * 3.4 + ay * 1.6)
            folds.addPath(line(start, (*middle, *end)))
    else:  # an almost straight sleeve still has a few soft creases
        nx, ny = -up[1], up[0]
        for step, wide in ((-2.4, 4.0), (1.4, 2.6)):
            cx, cy = ex + up[0] * step, ey + up[1] * step
            tip = (cx + nx * 6.5, cy + ny * 6.5)
            folds.addPath(line(tip, (cx + nx * 4, cy + ny * 4 + 1.4, cx + nx * (6 - wide), cy + ny * 2)))
    # The sleeve was pushed up, so there are folds above the cuff as well.
    px, py = between(arm.elbow, arm.wrist, 0.4)
    nx, ny = -down[1], down[0]
    folds.addPath(
        line(
            (px + nx * 6.2, py + ny * 6.2),
            (px + nx * 2 + down[0] * 2, py + ny * 2 + down[1] * 2, px - nx * 1.5, py - ny * 1.5),
        )
    )
    stroke(painter, folds, look.hoodie_dark, 1.1)
    if is_large(painter):
        painter.save()
        painter.translate(-0.7, -0.8)
        stroke(painter, folds, faded(look.hoodie_light, 0.55), 0.6)
        painter.restore()


def _draw_ribs(painter: QPainter, arm: Arm, start: Point, end: Point) -> None:
    """Little lines on the cuff, and a dark line where the sleeve hangs over it."""
    ux, uy = direction(start, end)
    nx, ny = -uy, ux
    if is_large(painter):
        ribs = QPainterPath()
        for step in (-4, -2, 0, 2, 4):
            ribs.moveTo(start[0] + nx * step + ux * 6, start[1] + ny * step + uy * 6)
            ribs.lineTo(end[0] + nx * step + ux * 3.6, end[1] + ny * step + uy * 3.6)
        stroke(painter, ribs, look.hoodie_dark, 0.6)


def _draw_watch(painter: QPainter, arm: Arm, pose: Pose) -> None:
    """A smartwatch. It turns with her wrist."""
    x, y = between(arm.elbow, arm.wrist, 0.93)
    dx, dy = direction(arm.elbow, arm.wrist)
    painter.save()
    painter.translate(x, y)
    painter.rotate(math.degrees(math.atan2(-dx, dy)))  # now the arm goes down
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(INK)
    painter.drawRoundedRect(QRectF(-4.6, -2.0, 9.2, 4.0), 1.4, 1.4)  # the strap
    shift = 0.7 * arm.thumb * -1
    painter.setBrush(QColor("#46505c"))
    painter.drawRoundedRect(QRectF(-4.3 + shift, -4.4, 8.6, 8.8), 2.6, 2.6)
    painter.setBrush(QColor("#0d1418"))
    painter.drawRoundedRect(QRectF(-3.6 + shift, -3.7, 7.2, 7.4), 2.0, 2.0)
    light = LIGHTS[pose.state]
    painter.setBrush(light)
    painter.drawRoundedRect(QRectF(-2.8 + shift, -2.9, 5.6, 5.8), 1.4, 1.4)
    if is_large(painter):  # two hands of a clock, and a shine on the glass
        stroke(painter, line((shift, -1.5), (shift, 0.2), (shift + 1.3, 0.9)), QColor("#0d1418"), 0.7)
        shine = shape((-2.4 + shift, -2.6), (0.4 + shift, -2.6), (-2.4 + shift, 0.6))
        painter.fillPath(shine, QColor(255, 255, 255, 70))
    painter.restore()


# --- legs ---


@dataclass
class Leg:
    """Where the parts of one leg are."""

    number: int
    hip: Point
    knee: Point
    ankle: Point
    shoe: "Shoe"


def plan_leg(number: int, pose: Pose) -> Leg:
    """Work out one leg and its sneaker from the pose."""
    side = -1 if number == 0 else 1
    side_view = abs(pose.turn)
    x, y, tilt = pose.feet[number]
    hip = (side * 8.5 * (1 - 0.6 * side_view) + pose.hip_shift, -pose.hips)
    out = max(0.0, min(1.0, pose.knees_out))
    knee = pose.knees[number] if pose.knees is not None else _guess_knee(side, hip, (x, y), pose)
    if out > 0:  # cross-legged: the shin lies in front of her, and can't be longer than it is
        far = math.hypot(x - knee[0], y - knee[1])
        x, y = between(knee, (x, y), blend(1, min(1.0, SHIN / max(far, 1)), out))
    # The sneaker: from the front its toes point a little outwards, from the side ahead.
    if pose.toes is not None:
        toes = pose.toes[number]
    else:
        toes = side * 0.42 * (1 - side_view) + pose.turn
        toes = blend(max(-1.0, min(1.0, toes)), -side * 0.95, out)
    return Leg(number, hip, knee, (x, y), Shoe((x, y), toes, tilt, 16 * out))


def _guess_knee(side: int, hip: Point, foot: Point, pose: Pose) -> Point:
    """Where the knee is if the pose doesn't say it."""
    side_view = abs(pose.turn)
    if foot[1] > 6 and pose.hips < 30:  # she sits on an edge and her legs hang down
        return hip[0] + side * 2, min(-7.0, foot[1] - SHIN)
    towards = (pose.turn + side * 0.3 * (1 - side_view), -0.25)
    knee = bend_joint(hip, foot, THIGH, SHIN, towards)
    # From the front you see a knee come towards you, so it hardly moves sideways.
    seen = max(side_view, 0.3)
    middle = between(hip, foot, 0.5)
    knee = between(middle, knee, seen)
    # Cross-legged, the knees lie on the floor to the left and right.
    return between(knee, (side * 27.0, -9.0), pose.knees_out)


def _trousers(leg: Leg, grow: float = 0.0) -> QPainterPath:
    x, y = leg.ankle
    ux, uy = direction(leg.knee, leg.ankle)
    end = (x - ux * 7, y - uy * 7)
    return limb((leg.hip, leg.knee, end), (8.3, 6.7, 5.9), grow, bulge=0.35)


def outline_leg(painter: QPainter, leg: Leg) -> None:
    """The cream edge around a leg and its shoe."""
    painter.fillPath(_trousers(leg, EDGE + 0.8), PAPER)
    outline(painter, [leg.shoe.outline()])


def draw_pelvis(painter: QPainter, legs: list[Leg], edge: bool = False) -> None:
    """The top of her jeans. It closes the gap between both legs."""
    points = [leg.hip for leg in legs]
    if edge:
        painter.fillPath(limb(points, (8.3, 8.3), EDGE + 0.8), PAPER)
        return
    painter.fillPath(limb(points, (8.3, 8.3), 0.7), look.jeans_dark)
    painter.fillPath(limb(points, (8.2, 8.2)), look.jeans_shade)


def draw_leg(painter: QPainter, leg: Leg) -> None:
    """Jeans with folds at the knee and a turned-up edge, and a sneaker."""
    leg.shoe.draw(painter)
    painter.fillPath(_trousers(leg, 0.8), look.jeans_dark)
    painter.fillPath(_trousers(leg), look.jeans_shade)
    ux, uy = direction(leg.knee, leg.ankle)
    x, y = leg.ankle
    end = (x - ux * 7, y - uy * 7)
    painter.save()
    painter.translate(-1.1, -0.6)
    painter.fillPath(limb((leg.hip, leg.knee, end), (7.0, 5.3, 4.6), bulge=0.3), look.jeans)
    painter.restore()
    _draw_knee_folds(painter, leg)
    _draw_turn_up(painter, leg, (ux, uy))


def _draw_knee_folds(painter: QPainter, leg: Leg) -> None:
    """Folds behind a bent knee, and a light spot where the cloth is stretched over it."""
    up, down = direction(leg.knee, leg.hip), direction(leg.knee, leg.ankle)
    inside = (up[0] + down[0], up[1] + down[1])
    bend = math.hypot(*inside) / 2
    kx, ky = leg.knee
    folds = QPainterPath()
    if bend > 0.15:
        ix, iy = inside[0] / (2 * bend), inside[1] / (2 * bend)
        start = (kx + ix * 6.8, ky + iy * 6.8)
        for ax, ay in (up, down):
            folds.addPath(
                line(
                    start,
                    (kx + ix * 3 + ax * 1.5, ky + iy * 3 + ay * 1.5, kx + ax * 6, ky + ay * 6),
                )
            )
        curve(
            painter,
            (kx - ix * 4.6 + up[0] * 4, ky - iy * 4.6 + up[1] * 4),
            (kx - ix * 6.6, ky - iy * 6.6),
            (kx - ix * 4.4 + down[0] * 4, ky - iy * 4.4 + down[1] * 4),
            1.5,
            look.jeans_lit,
        )
    else:  # a straight leg: two small creases at the sides of the knee
        nx, ny = -down[1], down[0]
        for across, step in ((6.2, 1.5), (-6.2, -1.0)):
            tip = (kx + nx * across + down[0] * step, ky + ny * across + down[1] * step)
            folds.addPath(
                line(
                    tip,
                    (
                        kx + nx * across * 0.6,
                        ky + step + 1.8,
                        kx + nx * across * 0.2,
                        ky + step + 1.2,
                    ),
                )
            )
    # Jeans always pile up a little above the shoe.
    bx, by = between(leg.knee, leg.ankle, 0.66)
    nx, ny = -down[1], down[0]
    folds.addPath(
        line(
            (bx + nx * 5.4, by + ny * 5.4),
            (bx + nx * 2, by + ny * 2 + 1.8, bx - nx * 1.5, by - ny * 1.5),
        )
    )
    stroke(painter, folds, look.jeans_dark, 1.1)
    if is_large(painter):  # the seam on the outside of the leg
        seam = line(between(leg.hip, leg.knee, 0.3), leg.knee, between(leg.knee, leg.ankle, 0.8))
        shift = 5.4 if leg.number else -5.4
        painter.save()
        painter.translate(shift * 0.8, 0)
        stroke(painter, seam, faded(look.jeans_dark, 0.45), 0.6)
        painter.restore()


def _draw_turn_up(painter: QPainter, leg: Leg, down: Point) -> None:
    """The turned-up edge of her jeans."""
    x, y = leg.ankle
    ux, uy = down
    nx, ny = -uy, ux
    top, low = (x - ux * 7.4, y - uy * 7.4), (x - ux * 3.6, y - uy * 3.6)
    wide = 6.5
    band = shape(
        (top[0] - nx * (wide - 0.4), top[1] - ny * (wide - 0.4)),
        (
            top[0] + ux * 1.4,
            top[1] + uy * 1.4,
            top[0] + nx * (wide - 0.4),
            top[1] + ny * (wide - 0.4),
        ),
        (low[0] + nx * wide, low[1] + ny * wide),
        (low[0] + ux * 1.8, low[1] + uy * 1.8, low[0] - nx * wide, low[1] - ny * wide),
    )
    stroke(painter, band, look.jeans_dark, 1.5)
    painter.fillPath(band, fade((x - 6, y), (x + 7, y + 1), look.cuff, look.cuff.darker(118)))
    if is_large(painter):
        seam = line(
            (low[0] - nx * (wide - 0.6) - ux * 1.2, low[1] - ny * (wide - 0.6) - uy * 1.2),
            (
                low[0] + ux * 0.6,
                low[1] + uy * 0.6,
                low[0] + nx * (wide - 0.6) - ux * 1.2,
                low[1] + ny * (wide - 0.6) - uy * 1.2,
            ),
        )
        stroke(painter, seam, faded(look.jeans_dark, 0.4), 0.4)


# --- sneakers ---

# Every line of the sneaker exists twice: seen from the front, and from the side with the
# toes to the right. What we see in between is a mix of both. (0, 0) is her ankle.
_SOLE_Y = 6.0
_UPPER = (
    ((-5.2, -6.5), (-6.0, -4), (-7.4, 0), (-7.4, 4.0), (-3, 5.4), (3, 5.4), (7.4, 4.0),
     (7.4, 0), (6.0, -4), (5.2, -6.5)),
    ((-6.2, -7), (-8.0, -4), (-8.6, 0), (-8.0, 4.2), (-3, 5.0), (9, 5.0), (14.2, 4.2),
     (14.4, -0.2), (8.6, -1.8), (5.6, -7)),
)  # fmt: skip
_SOLE = (
    ((-7.9, 2.2), (-8.6, 4.8), (-7.4, _SOLE_Y), (-5, _SOLE_Y), (5, _SOLE_Y), (7.4, _SOLE_Y),
     (8.6, 4.8), (7.9, 2.2), (3, 3.8), (-3, 3.8)),
    ((-8.7, 2.4), (-9.6, 4.8), (-8.9, _SOLE_Y), (-7, _SOLE_Y), (12.5, _SOLE_Y), (14.6, _SOLE_Y),
     (16.0, 4.0), (14.6, 1.9), (9, 3.6), (-3, 3.6)),
)  # fmt: skip
_STRIPE = (((-8.0, 4.5), (0, 5.4), (8.0, 4.5)), ((-8.9, 4.6), (3, 5.2), (15.0, 4.3)))
_TOE_CAP = (((-6.0, 3.2), (0, 0.4), (6.0, 3.2)), ((8.2, 3.6), (8.2, -0.2), (11.2, -1.2)))
_TONGUE = (
    ((-3.4, -5.0), (-3.8, -0.8), (0, 2.6), (3.8, -0.8), (3.4, -5.0)),
    ((1.2, -5.6), (3.0, -1.6), (7.6, 1.6), (9.4, -0.8), (5.8, -5.8)),
)
_LACES = (
    ((-3.8, -2.7), (3.8, -2.7), (-3.4, -1.0), (3.4, -1.0), (-2.4, 0.6), (2.4, 0.6)),
    ((2.4, -2.8), (7.0, -3.6), (4.0, -1.0), (8.2, -2.0), (6.0, 0.6), (9.2, -0.6)),
)


class Shoe:
    """One sneaker: white, with a coloured stripe in the sole, laces and a toe cap."""

    def __init__(self, ankle: Point, toes: float, tilt: float, lying: float = 0.0) -> None:
        """`toes`: 1 = they point to the right, 0 = to us, -1 = to the left."""
        self.ankle = ankle
        self.facing = math.copysign(1.0, toes)
        self.side = min(1.0, abs(toes))  # 0 = seen from the front, 1 = from the side
        self.angle = math.radians(tilt + lying) * self.side
        # When the heel comes up, the toes stay flatter: the shoe bends at the ball of the foot.
        self.bend = max(0.0, min(3.2, (-tilt - 8) * 0.11)) * smooth(self.side, 0.4, 0.9)

    def _place(self, lines: tuple) -> list[Point]:
        """Mix the front and the side view of some points, then bend, turn and move them."""
        result = []
        for front, side in zip(*lines, strict=True):
            x, y = blend(front[0], side[0], self.side), blend(front[1], side[1], self.side)
            if self.bend:  # strongest at the ball, nothing at the heel and the tip
                y += self.bend * max(0.0, 1 - ((x - 5) / 9) ** 2)
            tx = x * math.cos(self.angle) + y * math.sin(self.angle)
            ty = -x * math.sin(self.angle) + y * math.cos(self.angle)
            result.append((self.ankle[0] + tx * self.facing, self.ankle[1] + ty))
        return result

    def _upper(self) -> QPainterPath:
        p = self._place(_UPPER)
        return shape(p[0], (*p[1], *p[2], *p[3]), (*p[4], *p[5], *p[6]), (*p[7], *p[8], *p[9]))

    def _sole(self) -> QPainterPath:
        p = self._place(_SOLE)
        ball = self._place((((0, _SOLE_Y),), ((5, _SOLE_Y + self.bend * 0.8),)))[0]
        return shape(
            p[0],
            (*p[1], *p[2], *p[3]),
            (*ball, *p[4]),
            (*p[5], *p[6], *p[7]),
            (*p[8], *p[9], *p[0]),
        )

    def outline(self) -> QPainterPath:
        """The whole shoe as one shape."""
        path = self._upper()
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addPath(self._sole())
        return path

    def draw(self, painter: QPainter) -> None:
        """Paint the shoe."""
        x, y = self.ankle
        upper, sole = self._upper(), self._sole()
        stroke(painter, upper, QColor("#8d8a92"), 1.0)
        white = fade((x - 8, y - 6), (x + 10, y + 7), QColor("#ffffff"), QColor("#d3d0d6"))
        painter.fillPath(upper, white)
        cap = self._place(_TOE_CAP)
        curve(painter, cap[0], cap[1], cap[2], 0.8, QColor("#aaa6ae"))
        tongue = self._place(_TONGUE)
        painter.fillPath(shape(tongue[0], (*tongue[1], *tongue[2]), (*tongue[3], *tongue[4])), look.hoodie)
        ends = self._place(_LACES)
        laces = QPainterPath()
        for start, end in zip(ends[::2], ends[1::2], strict=True):
            laces.addPath(line(start, end))
        stroke(painter, laces, QColor("#ffffff"), 0.95)
        stroke(painter, sole, QColor("#8d8a92"), 0.9)
        painter.fillPath(sole, QColor("#fbfaf7"))
        stripe = self._place(_STRIPE)
        curve(painter, stripe[0], stripe[1], stripe[2], 1.9, look.accent)
