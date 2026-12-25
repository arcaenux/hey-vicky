"""Legs and arms: how joints bend, and how feet and hands take turns.

Two ideas make movement look real:

1. A standing foot does not slide. While she walks, the foot on the ground must stay
   on the same spot of the screen, and only the other foot moves forward.
2. Bones don't change their length. We choose where the foot is, and work out where the
   knee must be. This is called *inverse kinematics*: from the goal back to the joints.
"""

import math

Point = tuple[float, float]

THIGH = SHIN = 27.3
UPPER_ARM, FOREARM = 25.0, 27.0
SHOULDER_HEIGHT = -101.0  # both measured with the hips at 60
# Her feet roll over the ball (the toes bend there) and over the heel. Seen from the ankle:
TOE, HEEL, SOLE = 8.0, -8.6, 7.0


def bend_joint(start: Point, end: Point, first: float, second: float, towards: Point) -> Point:
    """Where the knee or elbow is, between a hip or shoulder and a foot or hand.

    The three points form a triangle and we know all its sides, so its height follows
    from Pythagoras. `towards` says to which side the joint sticks out.
    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    distance = max(1e-6, math.hypot(dx, dy))
    reach = min(distance, first + second)  # can't stretch further than the bones
    along = (first**2 - second**2 + reach**2) / (2 * reach)
    along = max(-first, min(first, along))
    height = math.sqrt(max(0.0, first**2 - along**2))
    ux, uy = dx / distance, dy / distance
    side = 1 if -uy * towards[0] + ux * towards[1] >= 0 else -1
    return (
        start[0] + ux * along - uy * height * side,
        start[1] + uy * along + ux * height * side,
    )


def within_reach(start: Point, end: Point, longest: float) -> Point:
    """The point itself, or the furthest point in that direction she can reach."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    distance = math.hypot(dx, dy)
    if distance <= longest:
        return end
    return (start[0] + dx * longest / distance, start[1] + dy * longest / distance)


def take_turn(phase: float, length: float, standing: float) -> tuple[float, float, float]:
    """One foot (or hand) at a moment of its cycle. `phase` runs from 0 to 1.

    First it stands: the body moves on, so seen from the body it goes straight back.
    Then it swings to the front through the air. `standing` is the share of the cycle
    on the ground: more than half when walking, less than half when running.

    Returns: how far in front (+) or behind (-), how high (0-1), and the tilt of the
    foot in degrees (+ = toes up).
    """
    phase %= 1.0
    if phase < standing:
        u = phase / standing
        if u < 0.18:  # the heel lands first, then the foot rolls flat
            tilt = 20 * (1 - u / 0.18)
        elif u < 0.6:
            tilt = 0.0
        else:  # the heel comes up and the toes push off
            tilt = -38 * ((u - 0.6) / 0.4) ** 1.5
        return length * (0.5 - u), 0.0, tilt
    u = (phase - standing) / (1 - standing)
    smooth = u * u * (3 - 2 * u)  # starts and ends gently
    return length * (smooth - 0.5), math.sin(math.pi * u**0.8), -38 + 58 * smooth


def roll_over(tilt: float) -> Point:
    """How far the ankle moves when the foot rolls over its toes (-) or its heel (+).

    The toes (or the heel) stay on the same spot of the floor. Returns how far the ankle
    goes forward and how far it goes up.
    """
    corner = TOE if tilt < 0 else HEEL
    turned = math.radians(-tilt)
    ahead = corner * math.cos(turned) - SOLE * math.sin(turned)
    down = corner * math.sin(turned) + SOLE * math.cos(turned)
    return corner - ahead, down - SOLE


def lowest_point(tilt: float) -> float:
    """How far the lowest corner of the shoe is below the ankle."""
    turned = math.radians(-tilt)
    up, along = SOLE * math.cos(turned), math.sin(turned)
    return max(TOE * along + up, HEEL * along + up)


def knee_place(hip: Point, foot: Point, to_the_right: float) -> Point:
    """Where the knee is.

    From the side (`to_the_right` = 1 or -1) you see how far the knee sticks out. From
    the front (near 0) it comes towards you, so it hardly moves on the screen.
    """
    dx, dy = foot[0] - hip[0], foot[1] - hip[1]
    distance = max(1e-6, math.hypot(dx, dy))
    out = math.sqrt(max(0.0, THIGH**2 - (min(distance, 2 * THIGH) / 2) ** 2)) * to_the_right
    return (
        (hip[0] + foot[0]) / 2 + dy / distance * out,
        (hip[1] + foot[1]) / 2 - dx / distance * out,
    )
