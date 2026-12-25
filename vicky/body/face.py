"""Her eyes and her expression.

Three facts about real eyes make her look awake:
- Eyes don't glide, they *jump* from one point to the next (a saccade) and then rest.
- The eyes go first. The head follows a moment later, and only a part of the way.
- People blink every few seconds, more often when they talk, and often when they look at
  something else.
"""

import random

from vicky.body.skeleton import Point
from vicky.body.springs import Smooth, clamp

BLINK = 0.2  # seconds: closing is faster than opening


class Gaze:
    """Where she looks."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.eyes = (Smooth(0.0, 42.0), Smooth(0.0, 42.0))
        self.head = (Smooth(0.0, 6.5), Smooth(0.0, 6.5))
        self.jumped = False  # True for one frame after a big jump
        self._time = 0.0
        self._target: Point = (0.0, 0.0)
        self._tremble: Point = (0.0, 0.0)
        self._next_tremble = 0.5
        self._until = 1.5
        self._kind = "you"
        self._spot: Point = (0.0, 0.0)

    def wander(self, mouse: Point, choices: dict[str, float]) -> Point:
        """Nothing special to look at: choose something for a while.

        `choices` says how much she likes each kind: "you" (straight ahead), "mouse",
        "away" (somewhere in the room), "up" (what people do while they think), "down".
        """
        if self._time > self._until or self._kind not in choices:
            names = [k for k in choices if k != self._kind] or list(choices)
            self._kind = self.rng.choices(names, [choices[k] for k in names])[0]
            r = self.rng.uniform
            self._spot = {
                "you": (r(-0.06, 0.06), r(-0.05, 0.05)),
                "away": (self.rng.choice((-1, 1)) * r(0.35, 0.95), r(-0.35, 0.3)),
                "up": (self.rng.choice((-1, 1)) * r(0.3, 0.8), r(-0.95, -0.5)),
                "down": (r(-0.5, 0.5), r(0.5, 0.9)),
                "mouse": (0.0, 0.0),
            }[self._kind]
            long = {"you": (1.6, 4.5), "mouse": (1.0, 3.0), "away": (0.7, 2.2)}
            self._until = self._time + r(*long.get(self._kind, (0.8, 2.4)))
        return mouse if self._kind == "mouse" else self._spot

    def look_at(self, target: Point, dt: float) -> None:
        """Move the eyes there now, and the head a bit later."""
        self._time += dt
        x, y = clamp(target[0], -1, 1), clamp(target[1], -1, 1)
        moved = abs(x - self._target[0]) + abs(y - self._target[1])
        self.jumped = moved > 0.55
        if moved > 0.12:  # smaller changes don't need a new jump
            self._target = (x, y)
        if self._time > self._next_tremble:  # even a steady look has tiny jumps
            self._tremble = (self.rng.uniform(-0.05, 0.05), self.rng.uniform(-0.04, 0.04))
            self._next_tremble = self._time + self.rng.uniform(0.35, 1.5)
        for n in (0, 1):
            goal = self._target[n]
            head = self.head[n].move_to(goal, dt)
            # As the head arrives, the eyes turn back towards the middle.
            self.eyes[n].move_to(goal - 0.3 * head + self._tremble[n], dt)


class Blink:
    """When she blinks, and how open the eyes are."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.count = 0

    def open(self, time: float, start: float) -> float:
        """1 = open, 0 = closed. The blink began at `start`."""
        part = (time - start) / BLINK
        if not 0 <= part < 1:
            return 1.0
        if part < 0.35:
            return 1 - part / 0.35
        return 0.0 if part < 0.45 else ((part - 0.45) / 0.55) ** 0.7

    def next(self, time: float, talking: bool) -> float:
        """The moment of the next blink."""
        self.count += 1
        if self.rng.random() < 0.14:
            return time + 0.09  # a double blink
        return time + (self.rng.uniform(1.0, 3.6) if talking else self.rng.uniform(1.9, 6.0))


class Expression:
    """Eyebrows, smile and eyelids: everything follows softly."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.brows = (Smooth(0.0, 13.0), Smooth(0.0, 13.0))
        self.smile = Smooth(0.3, 7.0)
        self.squint = Smooth(0.0, 8.0)
        self._time = 0.0
        self._flash: tuple[float, float, float] = (0.0, 0.0, 0.0)  # left, right, smile
        self._flash_until = 0.0
        self._next_flash = 3.0

    def update(self, dt: float, brows: Point, smile: float, squint: float, lively: float) -> None:
        """One frame. `lively` = how often something small flashes over her face."""
        self._time += dt
        if self._time > self._next_flash:
            both = self.rng.uniform(-0.25, 0.7)
            one = self.rng.choice((0.0, 0.0, 0.5))  # sometimes only one eyebrow
            self._flash = (both, both + one, self.rng.uniform(-0.1, 0.4))
            self._flash_until = self._time + self.rng.uniform(0.25, 0.9)
            self._next_flash = self._time + self.rng.uniform(2.0, 6.0) / max(0.2, lively)
        flash = self._flash if self._time < self._flash_until else (0.0, 0.0, 0.0)
        for spring, wish, extra in zip(self.brows, brows, flash, strict=False):
            spring.move_to(clamp(wish + extra * min(1.0, lively), -1, 1), dt)
        wanted = clamp(smile + flash[2] * min(1.0, lively), -1, 1)
        self.smile.move_to(wanted, dt)
        # In a real smile the cheeks push up the lower eyelids.
        self.squint.move_to(clamp(max(squint, (wanted - 0.55) * 1.1), 0, 1), dt)
