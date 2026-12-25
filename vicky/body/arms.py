"""Her arms: shoulders, elbows and wrists that bend like those of a person.

We describe an arm by its *angles*, not by the place of the hand. That has a nice
effect: when the angles change softly, the hand moves in a curve, just like a real one,
and the bones always keep their length. Going from a hand to the angles is called
*inverse kinematics*; we only need it when she holds something.

All angles are in degrees: 0 = down, 90 = to the right of the screen, 180 = up.
In an `ArmPose`, "to the right" means *away from her body*, so the same pose fits both arms.
"""

import math
from typing import NamedTuple

from vicky.body.skeleton import FOREARM, SHOULDER_HEIGHT, UPPER_ARM, Point
from vicky.body.springs import Smooth, clamp

FULLY_BENT = 150.0  # an elbow can't close any further
WRIST_LIMIT = 58.0
HEAD = (0.0, -148.0, 27.5, 36.0)  # middle and size of the oval no hand may enter


class ArmPose(NamedTuple):
    """How to hold one arm. `upper` and `fore` are the angles of both bones."""

    upper: float
    fore: float
    wrist: float = 0.0  # how far the fingers turn away from the line of the forearm
    shape: str = "relaxed"


class Hold(NamedTuple):
    """The hand has to be exactly here, because she holds something."""

    place: Point
    wrist: float = 0.0
    shape: str = "grip"
    tight: bool = False  # True = the hand is stuck to it, even when her body moves


def shoulder_x(side: int, turn: float) -> float:
    """Seen from the side, the shoulders are closer together."""
    return side * 21 * (1 - 0.55 * abs(turn))


def shoulder_place(side: int, turn: float, tilt: float = 0.0) -> Point:
    """Where an arm begins. `tilt` in degrees: + = the shoulder on the right is lower."""
    x = shoulder_x(side, turn)
    return x, SHOULDER_HEIGHT + x * math.sin(math.radians(tilt))


def arm_points(shoulder: Point, upper: float, bend: float) -> tuple[Point, Point]:
    """The places of the elbow and the hand, from the angles."""
    a, f = math.radians(upper), math.radians(upper + bend)
    elbow = (shoulder[0] + UPPER_ARM * math.sin(a), shoulder[1] + UPPER_ARM * math.cos(a))
    return elbow, (elbow[0] + FOREARM * math.sin(f), elbow[1] + FOREARM * math.cos(f))


def angles_to(shoulder: Point, hand: Point, way: int) -> tuple[float, float]:
    """The angle of the upper arm and the bend of the elbow that bring the hand here.

    `way` says to which side the forearm turns: 1 = to the right of the screen, -1 = left.
    """
    dx, dy = hand[0] - shoulder[0], hand[1] - shoulder[1]
    nearest = math.sqrt(
        UPPER_ARM**2 + FOREARM**2 + 2 * UPPER_ARM * FOREARM * math.cos(math.radians(FULLY_BENT))
    )
    far = clamp(math.hypot(dx, dy), nearest, UPPER_ARM + FOREARM - 0.05)
    # The law of cosines gives the angles of a triangle when you know its three sides.
    at_elbow = (UPPER_ARM**2 + FOREARM**2 - far**2) / (2 * UPPER_ARM * FOREARM)
    at_shoulder = (UPPER_ARM**2 + far**2 - FOREARM**2) / (2 * UPPER_ARM * far)
    bend = 180 - math.degrees(math.acos(clamp(at_elbow, -1, 1)))
    beside = math.degrees(math.acos(clamp(at_shoulder, -1, 1)))
    return math.degrees(math.atan2(dx, dy)) - way * beside, way * bend


def reach(x: float, y: float, wrist: float = 0.0, shape: str = "relaxed") -> ArmPose:
    """The pose that brings the right hand here, seen from the front (for our libraries)."""
    upper, bend = best_angles(shoulder_place(1, 0.0), (x, y), 1, 0.0, 0)
    return ArmPose(upper, upper + bend, wrist, shape)


def best_angles(shoulder: Point, hand: Point, side: int, turn: float, before: int) -> tuple[float, float]:
    """There are always two ways to bend an elbow. Take the one a person would take.

    From the side an elbow only bends forwards. From the front it should hang low and
    stay outside the body. `before` is the way it bends now: she keeps it if she can.
    """
    if abs(turn) > 0.6:
        way = 1 if turn > 0 else -1
        return _in_range(*angles_to(shoulder, hand, way), way)
    options = []
    for way in (-side, side):
        upper, bend = _in_range(*angles_to(shoulder, hand, way), side)
        elbow, _ = arm_points(shoulder, upper, bend)
        cost = -elbow[1]  # low is good
        cost += 4 * max(0.0, 17 - elbow[0] * side)  # not through her body
        cost += 0.5 * max(0.0, upper * side - 95)
        cost -= 9 if way == before else 0
        options.append((cost, upper, bend))
    return min(options)[1:]


def _in_range(upper: float, bend: float, side: int) -> tuple[float, float]:
    """The same angle, written so that it lies between -120 and 240 for this shoulder."""
    turned = upper * side
    while turned > 240:
        turned -= 360
    while turned < -120:
        turned += 360
    return turned * side, bend


class Arm:
    """One arm that moves softly to whatever pose she wants."""

    def __init__(self, side: int) -> None:
        self.side = side
        # The forearm and the hand come a little later than the upper arm. This is how
        # a movement flows through an arm.
        self.upper = Smooth(side * 9.0, 9.0)
        self.bend = Smooth(-side * 7.0, 8.0)
        self.wrist = Smooth(0.0, 7.5)
        self.shape = "relaxed"
        self._new_shape_for = 0.0
        self._gap = (Smooth(0.0, 13.0), Smooth(0.0, 13.0))  # to a tight hold
        self._tight = False

    def follow(
        self, goal: ArmPose | Hold, shoulder: Point, turn: float, dt: float, hurry: float = 1.0
    ) -> None:
        """Move on for one frame."""
        tight = isinstance(goal, Hold) and goal.tight
        if isinstance(goal, Hold):
            before = 1 if self.bend.value > 0 else -1
            upper, bend = best_angles(shoulder, goal.place, self.side, turn, before)
        else:
            upper, bend = goal.upper * self.side, (goal.fore - goal.upper) * self.side
        if abs(turn) > 0.7:  # seen from the side, elbows only bend to the front
            ahead = 1 if turn > 0 else -1
            bend = ahead * max(4.0, bend * ahead)
        bend = clamp(bend, -FULLY_BENT, FULLY_BENT)
        if tight:
            self._hold_tight(upper, bend, dt)
        else:
            if bend * self.bend.value < 0 and abs(self.bend.value) > 30:
                # The elbow has to bend the other way. She lets the arm sink first, close
                # to her body, instead of throwing it out to the side.
                upper = 0.25 * upper + self.side * 4
            self.upper.move_to(upper, dt, self.upper.quick * hurry)
            self.bend.move_to(bend, dt, self.bend.quick * hurry)
        self._tight = tight
        wrist = clamp(goal.wrist, -WRIST_LIMIT, WRIST_LIMIT)
        self.wrist.move_to(wrist * self.side, dt, self.wrist.quick * hurry)
        self._change_shape(goal.shape, dt)

    def _hold_tight(self, upper: float, bend: float, dt: float) -> None:
        """Follow exactly. Only the gap at the beginning closes softly."""
        for value, goal, gap in zip((self.upper, self.bend), (upper, bend), self._gap, strict=True):
            if not self._tight:
                gap.value, gap.speed = value.value - goal, value.speed
            new = goal + gap.move_to(0.0, dt)
            value.speed = clamp((new - value.value) / dt, -500, 500) if dt else 0.0
            value.value = new

    def _change_shape(self, shape: str, dt: float) -> None:
        """Fingers need a moment. This also hides very short changes of mind."""
        self._new_shape_for = self._new_shape_for + dt if shape != self.shape else 0.0
        if self._new_shape_for > 0.09:
            self.shape = shape
            self._new_shape_for = 0.0

    def points(self, shoulder: Point, may_touch_face: bool = False) -> tuple[Point, Point, float]:
        """Elbow, hand, and where the fingers point."""
        elbow, hand = arm_points(shoulder, self.upper.value, self.bend.value)
        if not may_touch_face:
            outside = _out_of_head(hand)
            if outside is not hand:
                way = 1 if self.bend.value > 0 else -1
                upper, bend = angles_to(shoulder, outside, way)
                elbow, hand = arm_points(shoulder, upper, clamp(bend, -FULLY_BENT, FULLY_BENT))
        fore = self.upper.value + self.bend.value
        return elbow, hand, fore + self.wrist.value


def _out_of_head(hand: Point) -> Point:
    """The same point, or the nearest one on the edge of her head."""
    x, y, wide, high = HEAD
    dx, dy = (hand[0] - x) / wide, (hand[1] - y) / high
    far = math.hypot(dx, dy)
    if far >= 1 or far == 0:
        return hand
    return x + dx / far * wide, y + dy / far * high
