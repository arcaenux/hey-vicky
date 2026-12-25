"""Drawing Vicky: turns a `Pose` (numbers) into a picture.

Vicky is a young techie: glasses, big headphones, a zip hoodie over a T-shirt with a
glowing terminal prompt, jeans, sneakers and a smartwatch. The lights on her headphones,
shirt and watch change colour with what she does.

She is drawn with shapes, not loaded from an image file. That keeps her sharp at any
size, and every part can move by itself, like a paper puppet.

This file decides what lies in front of what. The parts themselves are in
`drawing_head.py`, `drawing_torso.py`, `drawing_limbs.py`, `drawing_hands.py` and
`gadgets.py`, and the colours in `drawing_tools.py`.

Coordinates: (0, 0) is the floor between her feet. Up is negative, so her eyes are
around y = -146. She is about 200 units tall. The light always comes from the upper left.
"""

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QRadialGradient

from vicky.body import gadgets
from vicky.body.drawing_head import (
    Head,
    draw_back_hair,
    draw_head,
    draw_neck,
    hair_path,
    outline_headphones,
)
from vicky.body.drawing_limbs import (
    Arm,
    Leg,
    arm_shadow,
    draw_arm,
    draw_leg,
    draw_pelvis,
    outline_arm,
    outline_leg,
    plan_arm,
    plan_leg,
)
from vicky.body.drawing_tools import (
    INK,
    LIGHTS,
    PAPER,
    SHADOW,
    clip_to,
    dot,
    faded,
    look,
    outline,
    wear,
)
from vicky.body.drawing_torso import Torso, draw_hood, draw_torso, hood_path
from vicky.body.habits import Gadget
from vicky.body.posing import Place, Pose, State

# Other files import these from here.
__all__ = ["INK", "LIGHTS", "PAPER", "draw_shadow", "draw_vicky", "look", "wear"]

NECK = QPointF(0, -110)  # the head turns around this point
HIPS = QPointF(0, -60)  # the upper body leans around this point


def draw_vicky(painter: QPainter, pose: Pose) -> None:
    """Draw her with her feet at the painter's (0, 0)."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)  # smooth edges
    painter.setPen(Qt.PenStyle.NoPen)
    painter.save()
    # Squash and stretch: when she gets flatter she also gets a little wider.
    painter.scale(1 / math.sqrt(pose.squash), pose.squash)

    # Seen from the side, one arm and one leg are behind her body.
    order = (0, 1) if pose.turn < 0 else (1, 0)  # the far side first, then the near one
    legs = [plan_leg(number, pose) for number in order]
    arms = [plan_arm(number, pose) for number in order]
    torso, head = Torso(pose), Head(pose)
    light = LIGHTS[pose.state]
    behind = abs(pose.turn) > 0.35  # is the far arm hidden behind her?

    # First a cream edge around everything, like a sticker, so she stands out on any
    # wallpaper.
    for leg in legs:
        outline_leg(painter, leg)
    draw_pelvis(painter, legs, edge=True)
    painter.save()
    _place_upper_body(painter, pose)
    gadgets.draw_backpack(painter, pose.turn, look.hoodie_dark, QColor("#1b2129"), look.accent)
    outline(painter, [hood_path(pose.turn), torso.outline])
    for arm in arms:
        outline_arm(painter, arm)
    painter.save()
    _turn_head(painter, pose)
    outline(painter, [hair_path(head)])
    outline_headphones(painter, head)
    painter.restore()
    painter.restore()

    # Then the parts, from back to front.
    if pose.gadget is Gadget.BOARD:
        gadgets.draw_board(painter, pose.gadget_size, light, pose.time)
    if behind:
        painter.save()
        _place_upper_body(painter, pose)
        _draw_arm_and_gadget(painter, arms[0], pose, light)
        painter.restore()
    sitting = pose.knees_out > 0.4  # cross-legged: her shins lie in front of her
    if not sitting:
        _draw_legs(painter, legs, pose, light)
    painter.save()
    _place_upper_body(painter, pose)
    draw_hood(painter, pose)
    painter.save()
    _turn_head(painter, pose)
    draw_back_hair(painter, head)
    painter.restore()
    draw_torso(painter, torso)
    _draw_soft_shadows(painter, torso.outline, arms[1:] if behind else arms, pose)
    painter.restore()
    if sitting:
        _draw_legs(painter, legs, pose, light)
    painter.save()
    _place_upper_body(painter, pose)
    draw_neck(painter, head)
    painter.save()
    _turn_head(painter, pose)
    draw_head(painter, head)
    painter.restore()
    _draw_gadget_for_two_hands(painter, arms, pose, light)
    for arm in arms[1:] if behind else arms:
        _draw_arm_and_gadget(painter, arm, pose, light)
    if pose.gadget is Gadget.LAPTOP:  # we see its lid, and she types behind it
        gadgets.draw_laptop(painter, pose.gadget_size, look.accent, light)
    painter.restore()
    painter.restore()

    if pose.state is State.SLEEPING:
        painter.save()
        painter.translate(0, 60 - pose.hips)
        _draw_sleep_letters(painter, pose)
        painter.restore()


def _draw_legs(painter: QPainter, legs: list[Leg], pose: Pose, light: QColor) -> None:
    """Jeans and sneakers, with her magnet boots if she wears them."""
    draw_pelvis(painter, legs)
    for leg in legs:
        draw_leg(painter, leg)
    if pose.gadget is Gadget.BOOTS:
        gadgets.draw_boots(painter, pose, light)


def _place_upper_body(painter: QPainter, pose: Pose) -> None:
    """Everything above the hips sinks with them, and leans around them."""
    painter.translate(0, 60 - pose.hips)
    painter.translate(HIPS)
    painter.rotate(pose.lean)
    painter.translate(-HIPS)


def _turn_head(painter: QPainter, pose: Pose) -> None:
    """Turn everything drawn next around her neck. Her chest lifts it as she breathes in."""
    painter.translate(NECK + QPointF(0, -0.6 * pose.breath))
    painter.rotate(pose.lean * 0.5 + pose.head_tilt)
    painter.translate(-NECK)


def _draw_soft_shadows(painter: QPainter, body: QPainterPath, arms: list[Arm], pose: Pose) -> None:
    """The head and the arms throw a soft shadow on her body. It is what gives her depth."""
    painter.save()
    clip_to(painter, body)
    dot(painter, (2 + 4 * pose.turn, -112), 23, 9, SHADOW)
    for arm in arms:
        arm_shadow(painter, arm, faded(SHADOW, 0.2))
    painter.restore()


def _draw_arm_and_gadget(painter: QPainter, arm: Arm, pose: Pose, light: QColor) -> None:
    """One arm. What she holds in this hand comes first, so her fingers lie around it."""
    size = pose.gadget_size
    if arm.number == 1:  # she uses the hand on the right of the picture
        if pose.gadget is Gadget.COFFEE:
            gadgets.draw_coffee(painter, arm.palm, size, look.accent, pose.time)
        elif pose.gadget is Gadget.GRAPPLE:
            gadgets.draw_grapple(painter, arm.palm, size, light)
        elif pose.gadget is Gadget.UMBRELLA and pose.place is Place.AIR:
            gadgets.draw_umbrella(painter, arm.palm, size, look.accent)
    draw_arm(painter, arm, pose)


def _draw_gadget_for_two_hands(painter: QPainter, arms: list[Arm], pose: Pose, light: QColor) -> None:
    """Things she holds with both hands. The hands are painted over them afterwards."""
    left, right = (arm.palm for arm in sorted(arms, key=lambda arm: arm.number))
    if pose.gadget is Gadget.TABLET:
        gadgets.draw_tablet(painter, left, pose.gadget_size, light, pose.time)
    elif pose.gadget is Gadget.DRONE:
        gadgets.draw_controller(painter, left, right, pose.gadget_size, light)
        gadgets.draw_drone(painter, pose.gadget_size, light, pose.time)


def draw_shadow(painter: QPainter, height: float) -> None:
    """A soft shadow on the floor. It gets smaller and lighter as she goes up."""
    strength = max(0.0, 1 - height / 220)
    if strength == 0:
        return
    shadow = QRadialGradient(QPointF(0, 0), 46)
    shadow.setColorAt(0, QColor(10, 30, 30, int(95 * strength)))
    shadow.setColorAt(1, QColor(10, 30, 30, 0))
    painter.save()
    painter.scale(0.6 + 0.4 * strength, 0.16)  # a flattened circle
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shadow)
    painter.drawEllipse(QPointF(0, 0), 46, 46)
    painter.restore()


def _draw_sleep_letters(painter: QPainter, pose: Pose) -> None:
    """Three z's that float up one after another."""
    font = painter.font()
    font.setBold(True)
    for i in range(3):
        progress = (pose.time * 0.28 + i / 3) % 1.0  # 0 = just appeared, 1 = gone
        font.setPixelSize(int(13 + 11 * progress))
        spot = QPointF(40 + 20 * progress + 4 * math.sin(progress * 9), -182 - 40 * progress)
        letter = QPainterPath()
        letter.addText(spot, font, "z")
        painter.save()
        painter.setOpacity(math.sin(progress * math.pi))  # fade in and out
        outline(painter, [letter])
        painter.fillPath(letter, look.hoodie)
        painter.restore()
