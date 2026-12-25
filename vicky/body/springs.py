"""Numbers that move like something real: softly, and never in jumps."""

import math
import random


class Spring:
    """A number that moves to its target like something on a spring.

    It speeds up, overshoots a little and settles. We use it for loose things, such as
    her hair and the strings of her hoodie.
    """

    def __init__(self, value: float, stiffness: float = 120.0, damping: float = 14.0) -> None:
        self.value = value
        self.speed = 0.0
        self.stiffness = stiffness  # higher = pulls harder towards the target
        self.damping = damping  # higher = stops wobbling sooner

    def move_to(self, target: float, dt: float) -> float:
        """Move a little towards `target` and return the new value."""
        pull = (target - self.value) * self.stiffness
        brake = self.speed * self.damping
        self.speed += (pull - brake) * dt
        self.value += self.speed * dt
        return self.value


class Smooth:
    """A number that glides to its target and stops there, without wobbling.

    Engineers call this *critically damped*: the brake is exactly so strong that it
    arrives as fast as possible without going too far. Muscles work like that too, so
    we use it for her body. `quick` is how fast it goes: it is there after about
    5 / quick seconds.
    """

    def __init__(self, value: float, quick: float = 10.0) -> None:
        self.value = value
        self.speed = 0.0
        self.quick = quick

    def move_to(self, target: float, dt: float, quick: float | None = None) -> float:
        """Move a little towards `target` and return the new value."""
        quick = quick or self.quick
        # This is the exact solution of the equation for a spring, so it stays calm
        # even when the computer is slow and `dt` is large.
        away = self.value - target
        push = (self.speed + quick * away) * dt
        fade = math.exp(-quick * dt)
        self.value = target + (away + push) * fade
        self.speed = (self.speed - quick * push) * fade
        return self.value

    def put(self, value: float) -> None:
        """Be there at once."""
        self.value, self.speed = value, 0.0


class Drift:
    """Tiny movements that nobody holds back. A person is never as still as a photo.

    Three slow waves that don't fit together, so the sum never visibly repeats.
    """

    def __init__(self, rng: random.Random) -> None:
        self.waves = [(rng.uniform(0.25, 1.3), rng.uniform(0, 6.3)) for _ in range(3)]

    def at(self, time: float) -> float:
        """The value at this time, from -1 to 1."""
        return sum(math.sin(time * speed + start) for speed, start in self.waves) / 3


def clamp(value: float, low: float, high: float) -> float:
    """The nearest number between `low` and `high`."""
    return max(low, min(high, value))


def ease(part: float) -> float:
    """From 0 to 1, but with a soft start and a soft end."""
    part = clamp(part, 0.0, 1.0)
    return part * part * (3 - 2 * part)


def mix(start: float, end: float, part: float) -> float:
    """0 = start, 1 = end, in between = a bit of both."""
    return start + (end - start) * part
