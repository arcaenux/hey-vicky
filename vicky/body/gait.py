"""Her feet: walking, running, and the small steps in between.

The most important rule: **a foot on the ground stays where it is.** So we don't draw a
cycle and hope that it fits. We remember where each foot stands. When she moves on, that
place moves back below her, until the foot has to come off the ground. Then it swings to
the next place in front of her.

The numbers come from how people really walk:
- the heel lands first, the foot rolls flat, later the heel comes up and the toes push off
- walking: each foot is on the ground for 62 % of the time, so sometimes both are
- running: only 34 %, so in between she flies
- her steps fit the length of her legs
"""

import math

from vicky.body.skeleton import SOLE, lowest_point, roll_over
from vicky.body.springs import clamp, ease, mix

ANKLE = 7.0  # height of the ankle when the foot is flat

# What a foot does in the air: (moment from 0 to 1, height of the ankle, tilt).
WALK_SWING = ((0.0, 3.4, -38), (0.22, 9.0, -46), (0.55, 6.5, -14), (0.8, 3.8, 8), (1.0, 2.3, 18))
RUN_SWING = ((0.0, 3.6, -45), (0.3, 19.0, -72), (0.55, 18.0, -48), (0.8, 7.0, -4), (1.0, 0.9, 6))


def on_curve(keys: tuple, moment: float) -> tuple[float, float]:
    """The height and tilt at a moment, on a smooth line through all the keys."""
    last = len(keys) - 1
    i = 0
    while i < last - 1 and moment > keys[i + 1][0]:
        i += 1
    before, a, b, after = keys[max(0, i - 1)], keys[i], keys[i + 1], keys[min(last, i + 2)]
    long = b[0] - a[0]
    u = (moment - a[0]) / long
    # A Hermite curve: it goes through both points, with a given slope at each of them.
    start = u * (1 - u) ** 2 * long
    end = u * u * (u - 1) * long
    smooth = u * u * (3 - 2 * u)
    values = []
    for n in (1, 2):
        slope_a = (b[n] - before[n]) / (b[0] - before[0])
        slope_b = (after[n] - a[n]) / (after[0] - a[0])
        values.append(a[n] + (b[n] - a[n]) * smooth + slope_a * start + slope_b * end)
    return values[0], values[1]


class Foot:
    """One foot. `x` is measured from the middle of her body, in her own pixels."""

    def __init__(self, x: float, toes: float) -> None:
        self.spot = x  # where the ankle is when the foot is flat on this place
        self.x = x
        self.lift = 0.0  # height of the ankle above its flat place
        self.tilt = 0.0  # + = toes up
        self.toes = toes  # where it points: -1 = left, 0 = to you, 1 = right
        self.in_air = False
        self.since = 0.0  # 0-1, how much of the swing or the small step is done
        self._from = (x, 0.0, 0.0, toes)  # where it came off the ground
        self._began = 0.0
        self._keys = WALK_SWING
        self._stepping = 1.0  # how far one of the small steps is

    def leave(self, moment: float = 0.0, keys: tuple = WALK_SWING) -> None:
        """Come off the ground. `keys` = how the foot will fly."""
        self._keys = keys
        self.in_air = True
        self.since = self._began = moment
        self._stepping = 0.0
        self._from = (self.x, self.lift, self.tilt, self.toes)

    def land(self, spot: float) -> None:
        """Stand here."""
        self.in_air = False
        self.spot = spot

    def swing(self, moment: float, length: float, middle: float, ahead: int) -> None:
        """Fly forward to the next place, like in a real step."""
        self.since = moment
        x, lift, tilt = self._ideal(moment, length, middle, ahead)
        # It starts where the foot really was, and blends into the ideal curve.
        old_x, old_lift, old_tilt = self._ideal(self._began, length, middle, ahead)
        rest = 1 - ease((moment - self._began) / max(0.01, 1 - self._began))
        self.x = x + (self._from[0] - old_x) * rest
        self.tilt = tilt + (self._from[2] - old_tilt) * rest
        lift += (self._from[1] - old_lift) * rest
        self.lift = max(lift, lowest_point(self.tilt) - SOLE)  # never through the floor
        self.toes = mix(self._from[3], ahead, ease(moment * 1.4))

    def _ideal(self, moment: float, length: float, middle: float, ahead: int) -> tuple[float, float, float]:
        keys = self._keys
        lift, tilt = on_curve(keys, moment)
        start = -0.5 * length + roll_over(keys[0][2])[0]
        end = 0.5 * length + roll_over(keys[-1][2])[0]
        smooth = moment * moment * (3 - 2 * moment)
        # It already goes back a little when it lands, just like the ground does.
        pull_back = moment * moment * (1 - moment) * 0.5 * length
        return middle + ahead * (start + (end - start) * smooth + pull_back), lift, tilt

    def small_step(self, spot: float, toes: float, dt: float) -> None:
        """A small step on the spot: up, over, down."""
        u = self._stepping = min(1.0, self._stepping + dt / 0.3)
        old_x, old_lift, old_tilt, old_toes = self._from
        part = ease(u)
        self.x = mix(old_x, spot, part)
        self.tilt = old_tilt * (1 - part) - 13 * math.sin(math.pi * u) ** 2 * (1 - u)
        self.toes = mix(old_toes, toes, part)
        lift = old_lift * (1 - part) + 5.5 * math.sin(math.pi * u)
        self.lift = max(lift, lowest_point(self.tilt) - SOLE)
        if u >= 1:
            self.land(spot)
            self.lift = self.tilt = 0.0
            self.toes = toes


class Gait:
    """The rhythm of her steps. It only moves on when she moves on."""

    def __init__(self) -> None:
        self.phase = 0.0  # 0-1, the left foot lands at 0 and the right one at 0.5
        self.length = 0.0  # how far she moves while a foot stands
        self.running = 0.0  # 0 = walking, 1 = running
        self.walking = False
        self.ahead = 1  # -1 = to the left
        self.feet = (Foot(-11.0, -0.7), Foot(11.0, 0.7))
        self._moved = False

    @property
    def contact(self) -> float:
        """The share of a cycle in which a foot touches the ground."""
        return 0.62 - 0.28 * self.running

    @property
    def standing(self) -> float:
        """The share of a cycle until its heel has come up for the push-off."""
        return self._heel_up + 0.05

    @property
    def _heel_up(self) -> float:
        return 0.40 - 0.22 * self.running

    # --- walking and running ---

    def move(self, distance: float, speed: float) -> None:
        """She moved this far (- = to the left) at this speed, in her own pixels."""
        self.running = clamp((speed - 95) / 70, 0.0, 1.0)
        full = 46 + 5 * self.running
        self.length = full * clamp(speed / 55, 0.35, 1.0)  # small steps to start and stop
        if distance:
            self.ahead = 1 if distance > 0 else -1
        if not self.walking:
            self._set_off()
        self._moved = True
        self.phase = (self.phase + abs(distance) * self.contact / self.length) % 1.0
        for foot, side in zip(self.feet, (-1, 1), strict=True):
            self._walk_with(foot, side, distance)

    def _set_off(self) -> None:
        """The first step: the foot that is further back goes first."""
        self.walking = True
        left, right = self.feet
        first = left if (right.x - left.x) * self.ahead >= 0 else right
        for foot in self.feet:
            if foot.in_air:
                first = foot
        moment = 0.35
        first.leave(moment)
        first.x = first._from[0]
        phase = self.contact + (1 - self.contact) * moment
        self.phase = (phase + (0.0 if first is left else 0.5)) % 1.0
        other = right if first is left else left
        other.in_air = False
        other.spot = other.x - self.ahead * roll_over(other.tilt)[0]

    def _own_phase(self, side: int) -> float:
        return (self.phase + (0.5 if side > 0 else 0.0)) % 1.0

    def _walk_with(self, foot: Foot, side: int, distance: float) -> None:
        phase = self._own_phase(side)
        middle = side * 3.0
        if phase >= self.contact:
            if not foot.in_air:
                foot.leave(0.0, WALK_SWING if self.running < 0.5 else RUN_SWING)
            moment = (phase - self.contact) / (1 - self.contact)
            foot.swing(max(moment, foot._began), self.length, middle, self.ahead)
            return
        if foot.in_air:
            # The heel is down. The flat place follows from where the heel is.
            foot.land(foot.x - self.ahead * roll_over(foot.tilt)[0])
            foot._from = (foot.x, foot.lift, foot.tilt, foot.toes)
        foot.spot -= distance
        foot.tilt = self._tilt_on_ground(phase, foot._from[2])
        forward, foot.lift = roll_over(foot.tilt)
        foot.x = foot.spot + self.ahead * forward
        foot.toes = mix(foot.toes, self.ahead, 0.2) if foot.toes * self.ahead > 0 else foot.toes

    def _tilt_on_ground(self, phase: float, landed: float) -> float:
        """Heel first, then flat, then up on the toes."""
        if phase < 0.05:
            return max(0.0, landed) * (1 - ease(phase / 0.05))
        if phase < self._heel_up:
            return 0.0
        part = (phase - self._heel_up) / (self.contact - self._heel_up)
        return -(38 + 7 * self.running) * part**1.6

    # --- standing ---

    def stand(self, dt: float, wanted: tuple[tuple[float, float], ...]) -> None:
        """Not walking: put the feet where she wants them, one small step at a time.

        `wanted` says for each foot where it should be and where the toes should point.
        """
        if self._moved:  # `move` was called in this frame
            self._moved = False
            return
        if self.walking:
            self.walking = False
            for foot in self.feet:
                foot._from = (foot.x, foot.lift, foot.tilt, foot.toes)
                foot._stepping = 0.0
                # Up on the toes, or on the heel: this foot is as good as off the ground.
                foot.in_air = foot.in_air or abs(foot.tilt) > 1
        in_air = [foot for foot in self.feet if foot.in_air]
        if len(in_air) == 2:  # one after the other, the lower one first
            in_air.sort(key=lambda foot: foot.lift)
        for foot in in_air[:1]:
            foot.small_step(*wanted[self.feet.index(foot)], dt)
        if in_air:
            for foot in in_air[1:]:  # it waits, but it comes down already
                foot._stepping = min(0.45, foot._stepping + dt / 0.5)
                foot.small_step(*wanted[self.feet.index(foot)], 0.0)
            return
        wrong = [
            abs(foot.x - x) / 3.5 + abs(foot.toes - toes) / 0.5
            for foot, (x, toes) in zip(self.feet, wanted, strict=True)
        ]
        worst = 0 if wrong[0] > wrong[1] else 1
        if wrong[worst] > 1:
            self.feet[worst].leave()

    def put(self, places: tuple) -> None:
        """She just landed: the feet are here now. `places` are x and toes of both."""
        self.walking = self._moved = False
        for foot, (x, toes) in zip(self.feet, places, strict=True):
            foot.land(x)
            foot.x, foot.lift, foot.tilt, foot.toes = x, 0.0, 0.0, toes
            foot._stepping = 1.0

    # --- the rest of the body moves along ---

    def foot(self, side: int) -> tuple[float, float, float]:
        """In front, height above the ground (0 = it touches it) and tilt of one foot."""
        foot = self.feet[0 if side < 0 else 1]
        return foot.x * self.ahead, foot.lift if foot.in_air else 0.0, foot.tilt

    def bob(self) -> float:
        """How much the hips rise (+) or sink (-), twice per cycle.

        Walking is like a pendulum turned upside down: she is highest when one straight
        leg is below her. Running is like a spring: at that moment she is lowest.
        """
        strength = min(1.0, self.length / 46)
        walk = 1.9 * math.cos(4 * math.pi * (self.phase - 0.33))
        run = -2.6 * math.cos(4 * math.pi * (self.phase - 0.19))
        return strength * mix(walk, run, self.running)

    def arm(self, side: int) -> tuple[float, float]:
        """An arm: angle of the upper arm (+ = to the front) and how bent the elbow is.

        It swings against the leg on the same side, from the shoulder. The elbow opens
        on the way back and closes on the way to the front.
        """
        strength = min(1.0, self.length / 46)
        front = -math.cos(2 * math.pi * (self._own_phase(side) - 0.04)) * strength
        upper = mix(-1 + 21 * front, -10 + 34 * front, self.running)
        return upper, mix(15 + 11 * front, 88 + 14 * front, self.running)

    def twist(self) -> float:
        """The shoulders turn against the hips: -1 to 1."""
        return math.cos(2 * math.pi * self.phase) * min(1.0, self.length / 46)
