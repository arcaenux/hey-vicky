"""What her body does by itself: how she stands, and the small things people do.

Nobody stands like a soldier for ten minutes. She puts her weight on the other leg,
crosses her arms, pushes up her glasses or yawns. Two things keep that natural:

- Everything is chosen by chance, and never the same thing twice in a row.
- She takes her time. Between two small acts nothing much happens for a while.

A *posture* is a way to stand for some time. An *act* is short: a list of steps.
"""

import math
import random
from dataclasses import dataclass

from vicky.body.arms import ArmPose, reach
from vicky.body.springs import Smooth, clamp

P = ArmPose


@dataclass(frozen=True)
class Posture:
    """A way to stand (or sit). `main` is her right or her left arm, by chance."""

    name: str
    main: ArmPose
    other: ArmPose
    chance: float = 1.0
    tilt: float = 0.0  # her head, towards the main arm


@dataclass(frozen=True)
class Beat:
    """One step of an act."""

    seconds: float
    main: ArmPose | None = None
    other: ArmPose | None = None
    nod: float = 0.0
    tilt: float = 0.0  # degrees towards the main arm
    look: tuple[float, float] | None = None  # x = towards the main arm
    mouth: float = 0.0
    eyes: float = 1.0
    smile: float = 0.0
    lean: float = 0.0


@dataclass(frozen=True)
class Act:
    """Something short."""

    name: str
    beats: tuple[Beat, ...]
    chance: float = 1.0
    side: int = 0  # 1 or -1 = always this arm, 0 = by chance


HANGING, LOOSE = P(9, 2), P(11, 4)
POCKET = reach(23, -61, 0, "pocket")
HIP = reach(27, -65, 12, "relaxed")

STANDING = (
    Posture("arms hanging", HANGING, LOOSE, 3.0),
    Posture("hands in her pockets", POCKET, reach(22, -60, 0, "pocket"), 1.6),
    Posture("one hand in her pocket", POCKET, HANGING, 2.0),
    Posture("hand on her hip", HIP, LOOSE, 1.2, -2),
    Posture("arms crossed", reach(-6, -83, 8, "flat"), reach(-8, -78, 6, "flat"), 0.9),
    Posture("hands together", reach(3, -63, 4), reach(5, -61, 4), 0.9),
    Posture("holding her arm", reach(-15, -77, -8, "grip"), P(7, 1), 0.7, 2),
)
LISTENING = (
    Posture("hands together", reach(3, -63, 4), reach(5, -61, 4), 1.6, 3),
    Posture("arms hanging", HANGING, LOOSE, 1.6, 4),
    Posture("one hand in her pocket", POCKET, LOOSE, 1.6, -3),
    Posture("hand on her hip", HIP, LOOSE, 0.9, -4),
    Posture("holding her arm", reach(-15, -77, -8, "grip"), P(7, 1), 0.8, 4),
    Posture("arms crossed", reach(-6, -83, 8, "flat"), reach(-8, -78, 6, "flat"), 0.4, 3),
    # Close to her ear. Nice now and then, but not all the time.
    Posture("hand on her headphones", reach(47, -128, 4, "relaxed"), LOOSE, 0.35, 5),
)
SUPPORT = reach(-13, -73, 0, "relaxed")  # the forearm that carries the other elbow
THINKING = (
    Posture("hand on her chin", reach(9, -109, 10, "pinch"), SUPPORT, 2.0, 4),
    Posture("finger on her cheek", P(20, 168, 16, "point"), reach(-17, -76, 0, "relaxed"), 1.6, 5),
    Posture("arms crossed", reach(-6, -83, 8, "flat"), reach(-8, -78, 6, "flat"), 0.7, -3),
    Posture("hand on her hip, finger up", P(17, 164, 12, "point"), HIP, 0.7, 4),
)
SITTING = (
    Posture("hands on her knees", reach(33, -60, -10), reach(32, -59, -10), 2.0),
    Posture("hands in her lap", reach(4, -66, 4), reach(6, -64, 4), 1.4),
    Posture("chin on her hand", reach(8, -110, 6, "fist"), reach(9, -67, 4), 0.9, 6),
    Posture("one hand on her knee", reach(33, -60, -10), reach(8, -66, 4), 1.2),
)
ON_LEDGE = (
    Posture("hands on the edge", reach(30, -54, 14, "flat"), reach(29, -54, 14, "flat"), 2.0),
    Posture("hands in her lap", reach(4, -64, 4), reach(6, -62, 4), 1.2),
    Posture("one hand on the edge", reach(30, -54, 14, "flat"), reach(9, -65, 4), 1.4),
)
SLEEPING = (Posture("asleep", reach(5, -64, 4), reach(8, -62, 4), 1.0, 0),)

UP, WATCH = P(140, 158, 4, "fist"), reach(1, -90, -4, "relaxed")
ACTS = (
    Act("pushes up her glasses", (
        Beat(0.55, reach(27, -120, 4, "pinch"), nod=0.25, look=(0, 0.1)),
        Beat(0.35, reach(27, -123, 8, "pinch"), nod=0.05, look=(0, 0), eyes=0.75),
        Beat(0.25, reach(29, -117, 0, "relaxed")),
    ), 2.2),
    Act("tucks her hair away", (
        Beat(0.6, reach(39, -118, 6, "relaxed"), tilt=-3, look=(-0.4, 0.2)),
        Beat(0.55, reach(43, -123, 14, "relaxed"), tilt=-5, look=(-0.3, 0.3), smile=0.2),
        Beat(0.3, reach(40, -108, 0), tilt=-2),
    ), 1.3),
    Act("checks her watch", (
        Beat(0.7, WATCH, nod=0.5, look=(0.15, 0.75)),
        Beat(1.1, WATCH, P(12, 4), nod=0.55, look=(0.1, 0.85)),
        Beat(0.3, WATCH, nod=0.1, look=(0, 0)),
    ), 1.2, -1),  # she wears it on the left of the picture
    Act("stretches", (
        Beat(0.7, P(105, 140, 0, "fist"), P(100, 138, 0, "fist"), nod=-0.3, eyes=0.7),
        Beat(1.2, UP, P(146, 160, 6, "fist"), nod=-0.6, tilt=4, eyes=0.1, lean=2.5),
        Beat(0.7, P(70, 90, 0), P(66, 84, 0), nod=0.1, smile=0.3),
    ), 0.5),
    Act("yawns", (
        Beat(0.5, reach(8, -95, 4, "relaxed"), nod=-0.1, eyes=0.7, mouth=0.15),
        Beat(1.3, reach(8, -108, 14, "flat"), nod=-0.45, eyes=0.12, mouth=0.85, tilt=2),
        Beat(0.5, reach(8, -95, 4, "relaxed"), nod=0.15, eyes=0.6, mouth=0.1),
    ), 0.25),
    Act("moves her neck", (
        Beat(0.8, tilt=9, nod=0.2, eyes=0.45), Beat(0.7, nod=0.55, eyes=0.3),
        Beat(0.8, tilt=-9, nod=0.2, eyes=0.45), Beat(0.3),
    ), 0.7),
    Act("fixes her headphones", (
        Beat(0.6, reach(47, -126, 6, "grip"), tilt=-2, look=(0.2, -0.2)),
        Beat(0.6, reach(48, -129, 8, "grip"), tilt=2, look=(0.1, -0.1)),
    ), 1.0),
    Act("rubs her neck", (
        Beat(0.6, reach(36, -114, 10, "relaxed"), nod=0.2, tilt=5, look=(-0.5, 0.2)),
        Beat(0.9, reach(34, -112, 14, "relaxed"), nod=0.3, tilt=7, look=(-0.4, 0.4), eyes=0.7),
    ), 0.6),
    Act("follows the beat of a song", (Beat(5.0, smile=0.35, eyes=0.85),), 1.0),
    Act("looks around", (
        Beat(1.1, look=(0.8, -0.1)), Beat(0.5, look=(0.3, -0.3)), Beat(1.3, look=(-0.8, 0.0)),
    ), 1.6),
    Act("pulls her sleeve straight", (
        Beat(0.6, reach(-9, -76, 0, "pinch"), P(17, -20, 0), nod=0.45, look=(-0.35, 0.8)),
        Beat(0.6, reach(-13, -72, 0, "pinch"), P(16, -10, 0), nod=0.45, look=(-0.4, 0.8)),
    ), 0.8),
)  # fmt: skip
QUIET_ACTS = ("pushes up her glasses", "tucks her hair away", "fixes her headphones")


class Manners:
    """Decides how she stands and which small things she does."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.group: tuple[Posture, ...] = STANDING
        self.posture = STANDING[0]
        self.side = 1
        self.weight = 1.0  # -1 = on the left leg, 1 = on the right one, 0 = on both
        self.act: Act | None = None
        self.act_side = 1
        self.beat: Beat | None = None
        self.nod = Smooth(0.0, 9.0)
        self._nods: list[float] = []  # moments at which she nods
        self._recent: list[str] = []
        self._time = 0.0
        self._act_since = 0.0
        self._next_posture = 6.0
        self._next_weight = 4.0
        self._next_act = self.rng.uniform(3.5, 8.0)
        self._next_nod = 1.0

    def be(self, group: tuple[Posture, ...]) -> None:
        """Another situation, for example: now she listens."""
        if group is self.group:
            return
        self.group = group
        self.act = self.beat = None
        self._choose_posture()
        self._next_act = max(self._next_act, self._time + self.rng.uniform(3, 7))
        self._next_nod = self._time + self.rng.uniform(0.6, 1.6)
        self._nods.clear()

    def update(self, dt: float, tired: float, acts: bool = True) -> None:
        """One frame. `tired` goes from 0 to 1."""
        self._time += dt
        if self._time > self._next_posture and self.act is None:
            self._choose_posture()
        if self._time > self._next_weight:
            self.weight = self.rng.choice([w for w in (-1.0, 1.0, 0.0) if w != self.weight])
            self._next_weight = self._time + self.rng.uniform(5, 14)
        if self.act:
            self._go_on_with_act()
        elif acts and self._time > self._next_act:
            self._begin_act(tired)
        self._nod_along(dt)

    def _choose_posture(self) -> None:
        options = [p for p in self.group if p.name != self.posture.name] or list(self.group)
        self.posture = self.rng.choices(options, [p.chance for p in options])[0]
        self.side = self.rng.choice((-1, 1))
        self._next_posture = self._time + self.rng.uniform(9, 24)

    def _begin_act(self, tired: float) -> None:
        options = [a for a in ACTS if a.name not in self._recent]
        if self.group is not STANDING:
            options = [a for a in options if a.name in QUIET_ACTS] or [ACTS[0]]
        chances = [a.chance + (2.5 * tired if a.name == "yawns" else 0) for a in options]
        self.start_act(self.rng.choices(options, chances)[0])

    def start_act(self, act: Act) -> None:
        """Do this now."""
        self.act, self._act_since = act, self._time
        self.beat = act.beats[0]
        self.act_side = act.side or self.rng.choice((-1, 1))
        self._recent = [*self._recent[-3:], act.name]
        if act.name == "follows the beat of a song":
            rest = self.rng.uniform(0.46, 0.6)
            self._nods = [self._time + 0.3 + rest * i for i in range(8)]

    def _go_on_with_act(self) -> None:
        left = self._time - self._act_since
        for beat in self.act.beats:
            if left < beat.seconds:
                self.beat = beat
                return
            left -= beat.seconds
        self.act = self.beat = None
        self._next_act = self._time + self.rng.uniform(6, 17)

    def stop_act(self) -> None:
        """Something more important happens."""
        if self.act:
            self.act = self.beat = None
            self._next_act = self._time + self.rng.uniform(5, 12)

    def _nod_along(self, dt: float) -> None:
        """Small nods: while she listens, or to the rhythm of a song."""
        if self.group is LISTENING and self._time > self._next_nod:
            times = self.rng.choice((1, 1, 2, 2, 3))
            self._nods = [self._time + 0.34 * i for i in range(times)]
            self._next_nod = self._time + self.rng.uniform(1.8, 5.5)
        down = any(0 <= self._time - moment < 0.13 for moment in self._nods)
        self.nod.move_to(0.75 if down else 0.0, dt)
        if self._nods and self._time - self._nods[-1] > 1:
            self._nods.clear()

    @property
    def tapping(self) -> float:
        """0-1: how far the toes are up while she taps her foot to a song."""
        if self.act is None or self.act.name != "follows the beat of a song" or not self._nods:
            return 0.0
        since = [self._time - moment for moment in self._nods]
        near = min((abs(s) for s in since), default=9.0)
        return clamp(math.sin(math.pi * clamp(near / 0.25, 0, 1)), 0, 1)

    def arm(self, side: int) -> ArmPose:
        """What this arm should do."""
        if self.beat:
            pose = self.beat.main if side == self.act_side else self.beat.other
            if pose:
                return pose
        posture = self.posture
        return posture.main if side == self.side else posture.other
