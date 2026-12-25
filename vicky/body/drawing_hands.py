"""Vicky's hands: a palm, four fingers and a thumb in every shape of `HAND_SHAPES`.

A hand is planned in its own small world: the wrist is at (0, 0), the fingers point down
(positive y) and the thumb is at positive x. Afterwards it is mirrored if needed, turned
by `hand_angles` and moved to the end of her arm.

Which side is the thumb on? With arms hanging down we see the back of her hands and the
thumbs are next to her body. When she waves we see her palms, and the thumbs are still on
the side of her head. In between the forearm turns, so the hand is seen from its edge.
`thumb_side` works that out as one number that changes smoothly.
"""

import math
from functools import lru_cache

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainter, QPainterPath, QRadialGradient

from vicky.body.drawing_tools import (
    PAPER,
    SKIN,
    SKIN_DARK,
    SKIN_LIGHT,
    SKIN_LINE,
    Point,
    blend,
    direction,
    faded,
    is_large,
    limb,
    line,
    smooth,
    stroke,
)
from vicky.body.habits import Gadget
from vicky.body.posing import Place, Pose

WRIST_BACK = 6.0  # the wrist is this far before the point in `pose.hands`
SIZE = 1.06

# Where each finger goes: from the knuckle over the joints to the tip. The order is index
# finger, middle finger, ring finger, little finger.
_CURLED = [
    [(3.3, 7.6), (3.5, 10.4)],
    [(1.2, 8.2), (1.2, 11.2)],
    [(-1.1, 8.0), (-1.2, 10.9)],
    [(-3.2, 7.2), (-3.4, 9.7)],
]
_FINGERS = {
    "open": [
        [(3.4, 8.2), (4.9, 12.4), (6.0, 16.0)],
        [(1.2, 8.8), (1.6, 13.4), (1.8, 17.4)],
        [(-1.1, 8.6), (-1.9, 12.8), (-2.5, 16.6)],
        [(-3.3, 7.6), (-5.0, 11.0), (-6.3, 13.9)],
    ],
    "flat": [
        [(3.2, 8.2), (3.3, 12.4), (3.0, 16.3)],
        [(1.1, 8.8), (1.1, 13.2), (1.0, 17.4)],
        [(-1.1, 8.6), (-1.1, 12.8), (-1.0, 16.6)],
        [(-3.2, 7.6), (-3.2, 11.2), (-2.9, 14.4)],
    ],
    "relaxed": [
        [(3.2, 8.0), (4.0, 11.8), (3.4, 14.6)],
        [(1.1, 8.6), (1.8, 12.8), (1.0, 15.8)],
        [(-1.1, 8.4), (-0.7, 12.4), (-1.4, 15.0)],
        [(-3.1, 7.4), (-3.0, 10.8), (-3.6, 13.0)],
    ],
    "point": [[(3.0, 8.0), (3.3, 13.0), (3.4, 17.8)], *_CURLED[1:]],
    "fist": _CURLED,
    "grip": [
        [(3.4, 7.4), (4.3, 9.8), (3.4, 12.0)],
        [(1.2, 8.0), (1.6, 10.8), (0.9, 12.7)],
        [(-1.1, 7.8), (-1.0, 10.6), (-1.6, 12.3)],
        [(-3.2, 7.0), (-3.4, 9.4), (-3.8, 10.8)],
    ],
    "pinch": [
        [(3.2, 8.0), (6.4, 10.6), (7.0, 13.6)],
        [(1.2, 8.6), (3.0, 12.6), (3.2, 15.8)],
        [(-1.0, 8.4), (-0.4, 12.8), (-0.8, 16.0)],
        [(-3.1, 7.4), (-3.8, 11.2), (-4.7, 14.2)],
    ],
    "thumb_up": _CURLED,
}
_THUMBS = {
    "open": [(2.6, 2.8), (6.6, 5.6), (9.6, 8.8)],
    "flat": [(2.6, 3.0), (5.4, 6.2), (5.7, 10.0)],
    "relaxed": [(2.6, 3.0), (5.3, 6.4), (5.2, 10.4)],
    "point": [(2.8, 3.2), (5.0, 6.6), (1.4, 9.0)],
    "fist": [(2.8, 3.2), (5.2, 6.8), (1.0, 8.8)],
    "grip": [(2.8, 2.8), (6.4, 5.0), (6.9, 9.4)],
    "pinch": [(2.6, 2.8), (7.6, 6.6), (8.4, 12.2)],
    "thumb_up": [(2.4, 4.2), (6.6, 3.4), (11.6, 2.0)],
}
_THUMB_ON_TOP = ("point", "fist")  # here the thumb lies across the fingers


class _Hand:
    """The shapes of one hand, worked out once and then used again and again."""

    def __init__(self, name: str, thumb: float) -> None:
        wide = 0.7 + 0.3 * abs(thumb)  # seen from the edge, a hand is narrower
        spread = thumb if abs(thumb) > 0.3 else math.copysign(0.3, thumb or 1.0)
        # A curled finger is seen from its knuckle, so it looks thicker.
        curled = len(_FINGERS[name][3]) == 2
        fingers = [[(x * spread, y) for x, y in finger] for finger in _FINGERS[name]]
        thumb_line = [(x * blend(spread, thumb, 0.5), y) for x, y in _THUMBS[name]]

        def body(grow: float) -> QPainterPath:
            palm = [3.0 * wide, 3.7 * wide, 4.7 * wide]
            path = limb([(0, 0), (0, 2.2), (0, 6.0)], palm, grow)
            thick = 1.6 if curled else 1.42
            for finger in fingers:
                radii = [thick + 0.12, thick, thick - 0.12][: len(finger)]
                path.addPath(limb(finger, radii, grow))
            return path

        def with_thumb(grow: float) -> QPainterPath:
            path = body(grow)
            path.addPath(limb(thumb_line, [2.1, 1.75, 1.45], grow))
            return path.simplified()

        # `simplified` melts all the overlapping pieces into one outline. That is slow, but
        # it happens only once, and one outline is much faster to paint.
        self.body = body(0).simplified()
        self.thumb = limb(thumb_line, [2.1, 1.75, 1.45]).simplified()
        self.edge = with_thumb(0.65)
        self.cream = with_thumb(3 / SIZE)

        # A thin line between neighbours. Spread fingers only need a short one.
        self.gaps = QPainterPath()
        for one, other in zip(fingers, fingers[1:], strict=False):
            ends = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(one, other, strict=False)]
            self.gaps.addPath(line((ends[0][0], ends[0][1] - 0.4), *ends[1:]))
        if name in ("pinch", "grip", "relaxed", "flat"):  # and one between thumb and finger
            (ax, ay), (bx, by) = fingers[0][-1], thumb_line[-1]
            (cx, cy), (dx, dy) = fingers[0][0], thumb_line[1]
            web = ((cx + dx) / 2, (cy + dy) / 2)
            self.gaps.addPath(line(web, ((ax + bx) / 2, (ay + by) / 2)))
        self.base = QPainterPath()
        self.base.addEllipse(QPointF(*thumb_line[0]), 2.8, 2.8)
        self.nails = QPainterPath()
        if not curled:
            for joint, tip in ((finger[-2], finger[-1]) for finger in fingers):
                ux, uy = direction(joint, tip)
                self.nails.addEllipse(QPointF(tip[0] + ux * 0.2, tip[1] + uy * 0.2), 0.72, 0.85)
        # The fold at the base of the thumb, seen in her palm.
        x = 2.0 * spread
        self.palm_line = line((x * 0.2, 2.6), (x * 0.1, 5.4, x * 1.5, 7.4))
        self.knuckles = QPainterPath()
        for finger in fingers:
            fx, fy = finger[0]
            self.knuckles.addPath(line((fx - 0.7, fy - 0.2), (fx, fy - 0.9, fx + 0.7, fy - 0.2)))


@lru_cache(maxsize=512)
def _hand(name: str, thumb_step: int) -> _Hand:
    """The shapes are kept, because working them out takes longer than painting them."""
    return _Hand(name, thumb_step / 10)


def thumb_side(number: int, angle: float, turn: float) -> float:
    """Where the thumb is while the fingers point down: 1 = right, -1 = left, 0 = in front."""
    side = -1 if number == 0 else 1
    outwards = (side * angle + 150) % 360 - 150  # 0 = down, 90 = away from her body
    if outwards < 0:  # across her body, up to her chin
        palm = -0.62 - 0.38 * smooth(-outwards, 5, 45)
        palm *= 1 - smooth(-outwards, 125, 150)
    else:
        palm = blend(-0.62, 1.0, smooth(outwards, 15, 75)) * (1 - smooth(outwards, 192, 210))
    # From the side, both thumbs point to where she is looking.
    return blend(palm * side, math.copysign(1.0, turn), smooth(abs(turn), 0.3, 0.8))


def hand_shape(pose: Pose, number: int) -> str:
    """The shape of a hand. Somebody who holds a mug never has an open hand."""
    name = pose.hand_shapes[number]
    holding = number == 1 and pose.gadget in (Gadget.COFFEE, Gadget.GRAPPLE)
    umbrella = number == 1 and pose.gadget is Gadget.UMBRELLA and pose.place is Place.AIR
    if name == "relaxed" and (holding or umbrella):
        return "grip"
    return name if name in _FINGERS or name == "pocket" else "relaxed"


def hand_angle(pose: Pose, number: int, elbow: Point) -> float:
    """Where the fingers point. Without a plan, the hand simply continues the forearm."""
    if pose.elbows is not None or pose.hand_angles != (0.0, 0.0):
        return pose.hand_angles[number]
    dx, dy = direction(elbow, pose.hands[number])
    return math.degrees(math.atan2(dx, dy))


def wrist_of(pose: Pose, number: int, elbow: Point) -> Point:
    """Where the arm ends and the hand begins."""
    x, y = pose.hands[number]
    dx, dy = direction(elbow, (x, y))
    return x - dx * WRIST_BACK, y - dy * WRIST_BACK


def palm_of(wrist: Point, angle: float, along: float = 8.0) -> Point:
    """The middle of the hand: that is where she holds things."""
    turned = math.radians(angle)
    return wrist[0] + along * math.sin(turned), wrist[1] + along * math.cos(turned)


def outline_hand(painter: QPainter, name: str, wrist: Point, angle: float, thumb: float) -> None:
    """The cream edge around a hand."""
    painter.save()
    _go_to(painter, wrist, angle)
    painter.fillPath(_hand(name, round(thumb * 10)).cream, PAPER)
    painter.restore()


def draw_hand(painter: QPainter, name: str, wrist: Point, angle: float, thumb: float, side: int) -> None:
    """One hand. `side` is -1 for the hand on the left of the picture, 1 for the other."""
    hand = _hand(name, round(thumb * 10))
    painter.save()
    _go_to(painter, wrist, angle)
    # The light comes from the upper left of the screen, so we turn it back into the hand.
    turned = math.radians(angle)
    light = QPointF(-3 * math.cos(turned) + 4 * math.sin(turned), 7 - 3 * math.sin(turned))
    light.setY(light.y() - 4 * math.cos(turned))
    skin = QRadialGradient(light, 15)
    skin.setColorAt(0, SKIN_LIGHT)
    skin.setColorAt(1, SKIN)

    painter.fillPath(hand.edge, SKIN_LINE)
    painter.fillPath(hand.body, skin)
    painter.fillPath(hand.thumb, skin)
    stroke(painter, hand.gaps, SKIN_DARK, 0.75)
    palm = thumb * side > 0  # do we look into her hand?
    if is_large(painter):
        if not palm:
            painter.fillPath(hand.nails, faded(PAPER, 0.42))
            stroke(painter, hand.knuckles, faded(SKIN_DARK, 0.55), 0.45)
        elif name in ("open", "flat"):
            stroke(painter, hand.palm_line, faded(SKIN_DARK, 0.7), 0.55)
    if name in _THUMB_ON_TOP:
        stroke(painter, hand.thumb, SKIN_DARK, 1.1)
        painter.fillPath(hand.thumb, skin)
        painter.fillPath(hand.base, skin)  # it grows out of the palm, without a line there
    painter.restore()


def _go_to(painter: QPainter, wrist: Point, angle: float) -> None:
    painter.translate(*wrist)
    painter.rotate(-angle)
    painter.scale(SIZE, SIZE)
