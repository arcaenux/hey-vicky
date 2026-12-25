"""Tests for the drawing. They paint into a picture in memory and look at the pixels."""

import dataclasses
import math
import random

import pytest
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from vicky.body import drawing
from vicky.body.drawing_hands import draw_hand, thumb_side
from vicky.body.drawing_limbs import plan_arm, plan_leg
from vicky.body.habits import Gadget
from vicky.body.looks import LOOKS
from vicky.body.posing import HAND_SHAPES, Place, Pose, State
from vicky.body.skeleton import SHIN

STANDING = Pose(
    state=State.IDLE, place=Place.GROUND, glow=0.9, glow_left=1, glow_right=1, squash=1, angle=0,
    lean=0, turn=0, hips=60, swing=0, look_x=0, look_y=0, eyes=1, mouth=0, happy=0,
    hands=((-34, -56), (34, -56)), feet=((-11, -7, 0), (11, -7, 0)), knees_out=0, gadget=None,
    mic="off", gadget_size=0, time=3.2,
)  # fmt: skip


@pytest.fixture(scope="module", autouse=True)
def app():
    """Text (the sleeping z's) needs a Qt program around it."""
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def normal_colors():
    drawing.wear("coral")
    yield
    drawing.wear("coral")


def paint(scale: float = 1.0, **changes) -> QImage:
    """A picture of her in a changed pose."""
    image = QImage(400, 400, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.translate(200, 330)
    painter.scale(scale, scale)
    drawing.draw_vicky(painter, dataclasses.replace(STANDING, **changes))
    painter.end()
    return image


def paint_hand(name: str, angle: float = 0.0, thumb: float = 1.0) -> QImage:
    image = QImage(160, 160, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.translate(80, 80)
    painter.scale(4, 4)
    draw_hand(painter, name, (0, 0), angle, thumb, -1)
    painter.end()
    return image


def middle_of(image: QImage) -> tuple[float, float]:
    """The average place of all painted pixels, seen from the middle of the picture."""
    spots = [
        (x, y)
        for x in range(0, image.width(), 2)
        for y in range(0, image.height(), 2)
        if image.pixelColor(x, y).alpha() > 128
    ]
    half = image.width() / 2
    return (
        sum(x for x, _ in spots) / len(spots) - half,
        sum(y for _, y in spots) / len(spots) - half,
    )


def test_every_hand_shape_looks_different() -> None:
    pictures = [paint_hand(name) for name in HAND_SHAPES if name != "pocket"]
    for number, picture in enumerate(pictures):
        assert all(picture != other for other in pictures[number + 1 :])


@pytest.mark.parametrize(("angle", "x", "y"), [(0, 0, 1), (90, 1, 0), (180, 0, -1), (-90, -1, 0)])
def test_fingers_point_where_the_angle_says(angle: float, x: int, y: int) -> None:
    mx, my = middle_of(paint_hand("point", angle))
    assert mx * x + my * y > 15


def test_thumbs_are_on_the_right_side() -> None:
    # Arms down: the thumbs are next to her body.
    assert thumb_side(0, 0, 0) > 0 > thumb_side(1, 0, 0)
    # A raised, open hand (fingers up): the thumb is next to her head. The hand is turned
    # by half a circle then, so "right" while pointing down is "left" on the screen.
    assert thumb_side(0, -180, 0) < 0 < thumb_side(1, 180, 0)
    # Pointing to the side: the thumb is on top.
    left, right = thumb_side(0, -90, 0), thumb_side(1, 90, 0)
    assert left * math.sin(math.radians(-90)) > 0 and right * math.sin(math.radians(90)) > 0
    # From the side both thumbs are in front.
    assert thumb_side(0, 0, 1) == thumb_side(1, 0, 1) == 1
    # The picture agrees: a thumb at the right makes the hand heavier on the right.
    assert middle_of(paint_hand("thumb_up", 0, 1))[0] > 0 > middle_of(paint_hand("thumb_up", 0, -1))[0]


@pytest.mark.parametrize("number", [0, 1])
def test_a_turning_hand_never_jumps(number: int) -> None:
    sides = [thumb_side(number, angle, 0) for angle in range(-360, 361)]
    assert max(abs(a - b) for a, b in zip(sides, sides[1:], strict=False)) < 0.1


@pytest.mark.parametrize("name", LOOKS)
def test_the_colours_of_each_look_are_used(name: str) -> None:
    drawing.wear(name)
    image = paint(1.5)
    colors = {image.pixelColor(x, y).name() for x in range(400) for y in range(400)}
    for part in ("hoodie", "accent", "jeans", "hair"):
        assert QColor(getattr(LOOKS[name], part)).name() in colors, part


def test_joints_from_the_pose_are_used() -> None:
    pose = dataclasses.replace(STANDING, elbows=((-44, -84), (40, -80)), knees=((-14, -33), (15, -34)))
    assert [plan_arm(n, pose).elbow for n in (0, 1)] == [(-44, -84), (40, -80)]
    assert [plan_leg(n, pose).knee for n in (0, 1)] == [(-14, -33), (15, -34)]


def test_crossed_shins_are_not_too_long() -> None:
    pose = dataclasses.replace(STANDING, hips=13, knees_out=1, feet=((20, -6, 0), (-20, -6, 0)))
    for number in (0, 1):
        leg = plan_leg(number, pose)
        assert math.dist(leg.knee, leg.ankle) <= SHIN + 0.01


def test_expressions_can_be_seen() -> None:
    changes = (
        {}, {"smile": 1.0}, {"smile": -1.0}, {"mouth": 0.7}, {"mouth": 0.7, "mouth_wide": -1.0},
        {"squint": 1.0}, {"brow_left": 1.0}, {"brow_right": 1.0}, {"eyes": 0.0}, {"happy": 1.0},
        {"head_tilt": 9.0}, {"head_nod": 1.0}, {"head_turn": 0.6}, {"hip_shift": 4.0},
        {"shoulder_tilt": 6.0}, {"breath": 1.0}, {"toes": (0.0, 0.0)},
    )  # fmt: skip
    pictures = [paint(**change) for change in changes]
    for number, picture in enumerate(pictures):
        assert all(picture != other for other in pictures[number + 1 :]), changes[number]


def test_she_stays_inside_the_area_she_may_paint_in() -> None:
    """A caller can limit her to a frame, and her own limits must not remove that one."""
    image = QImage(400, 400, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setClipRect(200, 0, 200, 400)
    painter.translate(200, 330)
    drawing.draw_vicky(painter, STANDING)
    painter.end()
    assert all(image.pixelColor(x, y).alpha() == 0 for x in range(0, 199, 3) for y in range(0, 400, 3))


@pytest.mark.parametrize("gadget", [None, *Gadget])
def test_random_and_extreme_poses_can_be_drawn(gadget: Gadget | None) -> None:
    rng = random.Random(7)

    def pick(low: float, high: float) -> float:
        return rng.choice((low, high, rng.uniform(low, high)))

    def spot(size: float, low: float, high: float) -> tuple[float, float]:
        return pick(-size, size), pick(low, high)

    for _ in range(12):
        image = paint(
            rng.choice((0.5, 1.0, 3.0)),
            state=rng.choice(list(State)), place=rng.choice(list(Place)), gadget=gadget,
            gadget_size=pick(0, 1.2), angle=pick(0, 360), lean=pick(-22, 22), turn=pick(-1, 1),
            hips=pick(13, 62), swing=pick(-28, 28), look_x=pick(-1, 1), look_y=pick(-1, 1),
            eyes=pick(0, 1), mouth=pick(0, 1), happy=pick(0, 1), knees_out=pick(0, 1),
            hands=(spot(60, -150, -50), spot(60, -150, -50)),
            feet=((*spot(20, -40, 40), pick(-40, 72)), (*spot(20, -40, 40), pick(-40, 72))),
            elbows=rng.choice((None, ((0.0, 0.0), (0.0, 0.0)))),
            hand_shapes=(rng.choice(HAND_SHAPES), rng.choice(HAND_SHAPES)),
            hand_angles=(pick(-400, 400), pick(-400, 400)), mic=rng.choice(("off", "on", "open")),
            head_tilt=pick(-20, 20), head_nod=pick(-1, 1), head_turn=pick(-1, 1),
            smile=pick(-1, 1), squint=pick(0, 1), mouth_wide=pick(-1, 1), squash=pick(0.75, 1.25),
        )  # fmt: skip
        assert any(image.pixelColor(x, y).alpha() for x in range(0, 400, 4) for y in range(0, 400, 4))


def test_a_hand_in_a_pocket_shows_no_fingers() -> None:
    def skin_low_down(name: str) -> int:
        image = paint(hand_shapes=(name, name), hands=((-25, -61), (25, -61)))
        # Below her sleeves, skin is the only thing that is much more red than blue.
        colors = (image.pixelColor(x, y) for x in range(130, 270) for y in range(262, 290))
        return sum(c.red() - c.blue() > 70 and c.red() > 120 for c in colors)

    assert skin_low_down("open") > skin_low_down("pocket") + 100


def test_an_unknown_hand_shape_does_no_harm() -> None:
    paint(hand_shapes=("claw", "open"))
