"""What Vicky feels like doing when nobody needs her.

She has two needs: energy, and the wish for something new. Every possible activity gets
points for how well it fits right now. Then she picks one by chance, where more points
mean a better chance. Games call this *utility AI*. It makes her choices understandable
(tired -> she sits down) but not predictable.

An activity is a plan: a list of steps that `motion.py` carries out one by one.
"""

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # only for the type hints; a real import would go round in a circle
    from vicky.body.motion import Body


class Gadget(Enum):
    """The things in her backpack."""

    BOARD = "hoverboard"
    GRAPPLE = "grapple"
    BOOTS = "magnet boots"
    UMBRELLA = "umbrella"
    LAPTOP = "laptop"
    DRONE = "drone"
    COFFEE = "coffee"
    TABLET = "tablet"


@dataclass(frozen=True)
class Step:
    """One step of a plan. Which numbers matter depends on the kind."""

    kind: str
    x: float = 0.0
    height: float = 0.0
    seconds: float = 0.0
    gadget: Gadget | None = None


class Habits:
    """Her needs, and how she decides."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.energy = 0.8  # 0 = tired, 1 = full of energy
        self.restless = 0.5  # 0 = content, 1 = wants something new
        self.last: dict[str, float] = {}  # when she last did each activity

    def pass_time(self, dt: float, moving: bool) -> None:
        """Moving costs energy, resting brings it back and makes her restless."""
        if moving:
            self.energy = max(0.0, self.energy - dt / 90)
            self.restless = max(0.0, self.restless - dt / 40)
        else:
            self.energy = min(1.0, self.energy + dt / 60)
            self.restless = min(1.0, self.restless + dt / 45)

    def scores(self, body: "Body") -> dict[str, float]:
        """Points for everything she could do now."""
        lively = self.energy * (0.35 + self.restless)
        tired = 1.2 - self.energy
        points = {
            "coffee": 0.35 + 0.5 * tired,
            "laptop": 0.4 + 0.5 * tired,
            "drone": 0.3 + 0.4 * self.restless,
            "sit": 0.2 + 0.7 * tired,
        }
        if body.may_walk:
            points |= {
                "stroll": 0.9,
                "run": 0.7 * lively,
                "climb": 1.0 * lively,
                "ceiling": 0.8 * lively,
                "grapple": 0.8 * lively,
                "board": 0.8 * lively,
            }
            if body.world.ledges:
                points["ledge"] = 1.3 * lively
            if body.ledge is not None:
                points["down"] = 0.6
        for name, when in self.last.items():
            if name in points:  # what she just did is less interesting
                points[name] *= min(1.0, 0.1 + (body.time - when) / 90)
        return points

    def choose(self, body: "Body") -> list[Step]:
        """Pick an activity and make a plan for it."""
        points = self.scores(body)
        name = self.rng.choices(list(points), weights=list(points.values()))[0]
        self.last[name] = body.time
        return self.plan(name, body)

    def plan(self, name: str, body: "Body") -> list[Step]:
        """The steps of an activity."""
        rng, world = self.rng, body.world
        left, right = body.room_to_walk()
        width = world.right - world.left

        if name in ("stroll", "run"):
            far = rng.uniform(90, 380) if name == "stroll" else rng.uniform(300, 900)
            way = rng.choice((-1, 1))
            if not left <= body.x + way * far <= right:
                way = -way  # not enough space here, so the other way
            return [Step("walk" if name == "stroll" else "run", max(left, min(right, body.x + way * far)))]

        if name in ("climb", "ceiling"):
            side = -1 if body.x - world.left < world.right - body.x else 1
            wall = world.left if side < 0 else world.right
            hurry = "run" if abs(wall - body.x) > 350 else "walk"
            steps = [Step("off")] if body.ledge is not None else []
            steps += [Step(hurry, wall), Step("grab", side)]
            if name == "climb":
                steps += [Step("climb", height=rng.uniform(0.3, 0.75) * world.top)]
                steps += [Step("hang", seconds=rng.uniform(2, 6))]
                steps += [Step("push_off", x=rng.uniform(140, 420))]
                return steps
            x = wall - side * rng.uniform(0.25, 0.75) * width
            return steps + [
                Step("climb", height=world.top - 235),
                Step("flip", x=wall - side * 110),
                Step("walk", x),
                Step("wait", seconds=rng.uniform(1, 4)),
                Step("drop"),
            ]
        if name == "grapple":
            x = body.x + rng.choice((-1, 1)) * rng.uniform(80, 320)
            x = max(world.left + 160, min(world.right - 160, x))
            return [Step("grapple", x, seconds=rng.uniform(4, 8)), Step("drop")]
        if name == "board":
            stops = [
                Step(
                    "fly",
                    rng.uniform(world.left + 140, world.right - 140),
                    rng.uniform(0.12, 0.62) * world.top,
                )
                for _ in range(rng.randint(3, 5))
            ]
            return [Step("board"), *stops, Step("land", stops[-1].x)]
        if name == "ledge":
            goal = self._reachable_ledge(body)
            if goal is None:
                return self.plan("stroll", body)
            x = max(goal.left + 45, min(goal.right - 45, rng.uniform(goal.left, goal.right)))
            run_up = max(left, min(right, x - math.copysign(130, x - body.x)))
            steps = [Step("run", run_up), Step("jump", x, goal.height)]
            return steps + [Step("sit", seconds=rng.uniform(5, 15))] * rng.randint(0, 1)
        if name == "down":
            return [Step("off")]
        seconds = {"sit": rng.uniform(8, 20), "laptop": rng.uniform(12, 30)}.get(name, rng.uniform(8, 14))
        if name == "sit":
            return [Step("sit", seconds=seconds)]
        kind = "sit" if name == "laptop" else "wait"
        return [Step(kind, seconds=seconds, gadget=Gadget(name))]

    def _reachable_ledge(self, body: "Body"):
        """A ledge she can jump to from here."""
        near = [
            ledge
            for ledge in body.world.ledges
            if ledge.key != body.ledge and ledge.height - body.height < 520
        ]
        return self.rng.choice(near) if near else None
