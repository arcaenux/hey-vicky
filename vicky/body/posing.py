"""How Vicky holds herself: hands, feet, hips and face at every moment.

`motion.py` decides where she is and what she does. This file works out the pose that
belongs to it. First it collects her wishes in a `Goal`: where the arms should go, where
she looks, how far she leans. Then every part moves there softly, each at its own speed.

The helpers: `gait.py` moves her feet, `arms.py` bends her elbows, `face.py` moves her
eyes, `gestures.py` talks with her hands, and `manners.py` knows what people do while they just stand there.
"""

import math
import random
from dataclasses import dataclass, field
from enum import Enum

from vicky.body import manners
from vicky.body.arms import Arm, ArmPose, Hold, shoulder_place, shoulder_x
from vicky.body.face import Blink, Expression, Gaze
from vicky.body.gait import ANKLE
from vicky.body.gestures import Speech, Talking
from vicky.body.habits import Gadget
from vicky.body.manners import Manners
from vicky.body.skeleton import (
    SHIN,
    SOLE,
    THIGH,
    Point,
    knee_place,
    lowest_point,
    take_turn,
    within_reach,
)
from vicky.body.springs import Drift, Smooth, Spring, clamp, ease, mix
from vicky.voice.timing import word_times

WALL_GAP = 43.0  # her feet are this far from the wall while climbing
ROPE_HAND = (39.0, -147.0)  # where she holds the grapple


class State(Enum):
    """What Vicky is doing. The window sets this; the drawing shows it."""

    IDLE = "idle"
    LISTENING = "listening"  # you are typing (later: speaking)
    THINKING = "thinking"  # waiting for the first words of a reply
    TALKING = "talking"
    SLEEPING = "sleeping"


class Place(Enum):
    """What is holding her."""

    GROUND = "ground"  # the floor or a ledge
    AIR = "air"
    WALL = "wall"
    CEILING = "ceiling"  # with her magnet boots
    ROPE = "rope"
    BOARD = "board"


# How a hand can look.
HAND_SHAPES = (
    "relaxed", "open", "point", "fist", "grip", "flat", "pinch", "thumb_up",
    "pocket",  # the hand is in her pocket, so you don't see it
)  # fmt: skip


@dataclass
class Pose:
    """Where every part of Vicky is at one moment."""

    state: State
    place: Place
    glow: float  # 0-1, how strongly the lights shine
    glow_left: float  # the two lights can shine separately (used while thinking)
    glow_right: float
    squash: float  # 1 = normal, less = flattened, more = stretched
    angle: float  # degrees her whole body is turned; 180 = upside down
    lean: float  # degrees her upper body leans, positive = to the right
    turn: float  # where she faces: -1 = left, 0 = to you, 1 = right
    hips: float  # height of the hips above her feet, 60 = standing
    swing: float  # degrees that hair and hoodie strings hang to the side
    look_x: float  # where the eyes point, -1 to 1
    look_y: float
    eyes: float  # 1 = open, 0 = closed
    mouth: float  # 0 = closed, 1 = wide open
    happy: float  # 0-1
    hands: tuple[Point, Point]  # left and right, measured with the hips at 60
    feet: tuple[tuple[float, float, float], ...]  # x, y and tilt of both ankles
    knees_out: float  # 1 = the knees lie at her sides: she sits cross-legged
    gadget: Gadget | None
    mic: str  # "off", "on" or "open"
    gadget_size: float  # 0-1, it grows when she takes it out
    time: float
    # What makes her look like a person. Everything has a neutral value.
    elbows: tuple[Point, Point] | None = None  # like `hands`; None = the drawing works them out
    knees: tuple[Point, Point] | None = None  # like `feet`
    hand_shapes: tuple[str, str] = ("relaxed", "relaxed")  # see HAND_SHAPES
    hand_angles: tuple[float, float] = (0.0, 0.0)  # where the fingers point, in degrees:
    # 0 = down, 90 = to the right of the screen, 180 = up, -90 = to the left
    head_tilt: float = 0.0  # degrees, + = towards the right of the screen
    head_nod: float = 0.0  # -1 = chin up, 1 = chin down
    shoulder_tilt: float = 0.0  # degrees, + = the shoulder on the right is lower
    hip_shift: float = 0.0  # pixels: her weight is on the leg on that side
    breath: float = 0.0  # 0 = breathed out, 1 = breathed in
    brow_left: float = 0.0  # -1 = pulled down, 1 = raised (left on the screen)
    brow_right: float = 0.0
    smile: float = 0.3  # -1 = sad, 0 = neutral, 1 = big smile
    squint: float = 0.0  # 0-1, the lower lids come up, as in a real smile
    mouth_wide: float = 0.0  # -1 = round as in "oo", 1 = wide as in "ee"
    head_turn: float = 0.0  # her face points this much further than `turn`, -1 to 1
    toes: tuple[float, float] | None = None  # where the feet point: -1 = left, 0 = to you


@dataclass
class Goal:
    """What she wants to look like now. The body needs a moment to get there."""

    arms: list[ArmPose | Hold] = field(default_factory=lambda: [manners.HANGING] * 2)
    look: Point = (0.0, 0.0)
    turn: float = 0.0
    lean: float = 0.0
    nod: float = 0.0
    tilt: float = 0.0
    shoulders: float = 0.0
    weight: float = 0.0  # -1 = on the left leg, 1 = on the right one
    brows: Point = (0.0, 0.0)
    smile: float = 0.3
    squint: float = 0.0
    eyes: float = 1.0  # the widest they open
    mouth: float = 0.0
    hurry: float = 1.0  # how fast the arms go
    at_face: bool = False  # the hand may touch her face


class Posing:
    """The part of `Body` that turns what she does into a pose."""

    def _make_springs(self) -> None:
        """Everything that moves softly, and the helpers with their own memory."""
        rng = random.Random(self.rng.random())
        self._own_rng = rng
        self._squash = Smooth(1.0, 14)
        self._crouch = Smooth(0.0, 11)
        self._sit = Smooth(0.0, 5.5)
        self._lean = Smooth(0.0, 6.5)
        self._turn = Smooth(0.0, 9.0)
        self._base = Smooth(60.0, 11)  # height of the hips
        self._tilt = Smooth(0.0, 6.0)
        self._nod = Smooth(0.0, 9.0)
        self._shoulders = Smooth(0.0, 5.0)
        self._weight = Smooth(0.0, 4.5)
        self._widest = Smooth(1.0, 14)
        self._yawn = Smooth(0.0, 9)
        # Loose springs: hair and hoodie strings keep swinging after every movement.
        self._swing = Spring(0.0, 85, 6)
        self._size = Spring(0.0, 220, 17)
        self._happy = Smooth(0.0, 12)
        self._glow = Smooth(0.8, 8)

        self._arms = (Arm(-1), Arm(1))
        self._gaps = tuple(tuple(Smooth(0.0, 11) for _ in range(3)) for _ in range(2))
        self._feet_shown = [(-11.0, -ANKLE, 0.0), (11.0, -ANKLE, 0.0)]
        self._feet_mode = "ground"
        self._hips = 60.0
        self._on_edge = False  # does she sit on a ledge, with her legs hanging down?
        self._drifts = tuple(Drift(rng) for _ in range(5))
        self._gaze = Gaze(rng)
        self._blinks = Blink(rng)
        self._face = Expression(rng)
        self._speech = Speech(rng)
        self._talking = Talking(rng)
        self._manners = Manners(rng)
        self._before = State.IDLE
        self._aha_until = 0.0
        self._blink_at = -1.0
        self._breath = self._breath_phase = 0.0
        self._cheer = "arms up"
        self._cheering = False
        self._next_sip, self._sip = 1.5, Smooth(0.0, 5.0)
        self._keys_until, self._busy_hand = 0.0, 0.0

    # --- one frame ---

    def _pose(self, dt: float, look_x: float, look_y: float) -> Pose:
        """Work out where every part should be, and let it move there."""
        state, place = self.state, self.place
        asleep = state is State.SLEEPING
        kind = self.doing.kind if self.doing else ""
        flat = math.cos(math.radians(self.angle))  # 1 = upright, -1 = upside down
        on_feet = place in (Place.GROUND, Place.CEILING)
        self._notice_changes()
        self._speech.update(dt, state is State.TALKING, self.loudness)
        self._talking.update(dt, self._speech)
        # On the ceiling, "to the right" on the screen is to her left.
        ahead = self.heading * (1 if flat >= 0 else -1)
        if not ahead and on_feet and abs(self.vx) > 25:  # she still walks out
            ahead = 1 if self.vx * flat > 0 else -1

        mouse = (look_x, look_y) if flat >= 0 else (-look_x, -look_y)
        goal = self._goal(dt, ahead, kind, mouse)
        turn = clamp(self._turn.move_to(goal.turn, dt), -1.0, 1.0)

        # The parts of her trunk.
        lean = self._lean.move_to(goal.lean, dt, 10 if self.held else None)
        self._breathe(dt, asleep)
        nod = self._nod.move_to(goal.nod, dt)
        self._gaze.look_at(goal.look, dt)
        head_x, head_y = (part.value for part in self._gaze.head)
        # The drawing turns her head half as far as her body leans. She takes that back,
        # because people keep their eyes level.
        tilt = self._tilt.move_to(goal.tilt - 0.9 * goal.lean, dt) + 0.7 * self._drifts[0].at(self.time)
        shoulders = self._shoulders.move_to(goal.shoulders, dt)

        # Legs.
        about_to_jump = kind == "jump" and place is Place.GROUND or kind == "push_off"
        crouch = clamp(self._crouch.move_to(17.0 if about_to_jump else 0.0, dt), -1.0, 30.0)
        sitting = place is Place.GROUND and (asleep or kind == "sit" or self.gadget is Gadget.LAPTOP)
        if place is Place.GROUND:  # in the air she still unfolds the way she sat
            self._on_edge = self.ledge is not None
        sit = clamp(self._sit.move_to(1.0 if sitting else 0.0, dt), 0.0, 1.0)
        weight = self._weight.move_to(goal.weight * (1 - sit), dt)
        hip_shift = 3.2 * weight * (1 - abs(turn))
        hips = self._hip_height(dt, crouch, sit, weight)
        feet, hips = self._foot_places(dt, turn, sit, hips, hip_shift)
        knees = self._knee_places(feet, turn, sit, hips, hip_shift, crouch)

        # Arms.
        elbows, hands, angles = [], [], []
        for number, arm in enumerate(self._arms):
            wish = goal.arms[number]
            shoulder = shoulder_place(arm.side, turn, shoulders)
            if isinstance(wish, Hold) and wish.tight:  # not moved by her body
                x, y = wish.place
                wish = wish._replace(place=(x, y - (60 - hips)))
            elif isinstance(wish, ArmPose):  # nobody is perfectly still
                alive = 1.3 * self._drifts[number + 1].at(self.time) + 0.8 * self._breath
                wish = wish._replace(upper=wish.upper + alive, fore=wish.fore + 1.4 * alive)
            arm.follow(wish, shoulder, turn, dt, goal.hurry)
            elbow, hand, angle = arm.points(shoulder, goal.at_face)
            elbows.append(elbow)
            hands.append(hand)
            angles.append(angle)

        # Loose things stay behind when she moves: right = they hang to the left.
        swing = self._swing.move_to(clamp(-self.speed_x * 0.09, -28, 28) * flat, dt)
        squash = 1 + 0.18 * (self._squash.move_to(1.0, dt) - 1)
        lights = (1.0, 1.0)
        if state is State.THINKING:  # the two lights take turns
            left = 0.5 + 0.5 * math.sin(self.time * 6)
            lights = (left, 1 - left)
        happy = self._happy.move_to(1.0 if self._is_happy() else 0.0, dt)
        self._face.update(dt, goal.brows, goal.smile, goal.squint, 0.0 if asleep else self._lively())
        front = 1 - abs(turn)
        yawn = self._yawn.move_to(goal.mouth, dt)
        return Pose(
            state=state,
            place=place,
            glow=self._glow.move_to(0.25 if asleep else 0.85 + 0.15 * math.sin(self.time * 2), dt),
            glow_left=lights[0],
            glow_right=lights[1],
            squash=clamp(squash, 0.96, 1.03),
            angle=self.angle,
            lean=lean,
            turn=turn,
            hips=hips,
            swing=swing,
            look_x=clamp(self._gaze.eyes[0].value, -1, 1),
            look_y=clamp(self._gaze.eyes[1].value, -1, 1),
            eyes=0.0 if asleep else self._eyelids(goal, dt),
            mouth=max(self._speech.mouth, yawn if yawn > 0.01 else 0.0),
            happy=clamp(happy, 0.0, 1.0),
            hands=(hands[0], hands[1]),
            feet=feet,
            knees_out=0.0 if self._on_edge else sit,
            gadget=self.gadget,
            mic=self.mic,
            gadget_size=self._gadget_size(dt),
            time=self.time,
            elbows=(elbows[0], elbows[1]),
            knees=knees,
            hand_shapes=(self._arms[0].shape, self._arms[1].shape),
            hand_angles=(angles[0], angles[1]),
            head_tilt=tilt,
            head_nod=clamp(nod + 0.35 * head_y, -1, 1),
            shoulder_tilt=shoulders,
            hip_shift=hip_shift,
            breath=self._breath,
            brow_left=self._face.brows[0].value,
            brow_right=self._face.brows[1].value,
            smile=self._face.smile.value,
            squint=self._face.squint.value,
            mouth_wide=clamp(self._speech.wide.value, -1, 1),
            head_turn=0.38 * head_x * front + 0.12 * head_x * (1 - front),
            toes=self._toes(sit),
        )

    def say(self, text: str, seconds: float = 0.0) -> None:
        """She starts this sentence now. Knowing the words, hands and lips can match them."""
        words = word_times(text, seconds)
        if seconds or not self._speech.words:
            self._speech.words, self._speech.at = words, 0.0
        self._talking.hear(words, follows=not seconds)

    def _notice_changes(self) -> None:
        """React when her state changes, once."""
        if self.state is self._before:
            return
        if self._before is State.TALKING:
            self._speech.words = []
            self._talking.stop()
        if self.state is State.TALKING:
            if self._before is State.THINKING:
                self._aha_until = self.time + 0.9  # she has found it
        self._manners.stop_act()
        self._before = self.state

    def _breathe(self, dt: float, asleep: bool) -> None:
        """In is a bit faster than out. Slow and deep when she sleeps."""
        speed = 0.21 if asleep else 0.27 + 0.2 * (1 - self.habits.energy) + 0.35 * self.gait.running
        self._breath_phase = (self._breath_phase + speed * dt) % 1.0
        part = self._breath_phase
        self._breath = ease(part / 0.42) if part < 0.42 else 1 - ease((part - 0.42) / 0.5)

    def _lively(self) -> float:
        return {State.TALKING: 1.3, State.LISTENING: 0.8}.get(self.state, 0.5)

    def _eyelids(self, goal: Goal, dt: float) -> float:
        """Blinks, and eyes that are half closed when she is tired or enjoys something."""
        t = self.time
        if self._gaze.jumped and t - self._blink_at > 0.9 and self._own_rng.random() < 0.35:
            self.next_blink = min(self.next_blink, t)  # we often blink when we look elsewhere
        if t >= self.next_blink:
            self._blink_at = t
            self.next_blink = self._blinks.next(t + 0.2, self.state is State.TALKING)
        return self._blinks.open(t, self._blink_at) * self._widest.move_to(goal.eyes, dt)

    def _is_happy(self) -> bool:
        return self.time < self.happy_until or self.held

    # --- what she wants ---

    def _goal(self, dt: float, ahead: int, kind: str, mouse: Point) -> Goal:
        """Collect everything that belongs to what she does now."""
        goal = Goal(turn=float(ahead))
        walking = self.gait.walking and self.place in (Place.GROUND, Place.CEILING)
        cheering = self._is_happy() and not self.held
        if cheering and not self._cheering:
            self._cheer = self._own_rng.choice(("arms up", "arms up", "fist", "wave", "thumb"))
        self._cheering = cheering
        if self.held:
            self._dangle(goal)
        elif self._flip:
            goal.arms = [Hold((-13.0, -70.0)), Hold((13.0, -70.0))]
            goal.hurry = 1.8
        elif self.place in (Place.ROPE, Place.WALL, Place.BOARD, Place.AIR):
            by_place = {
                Place.ROPE: self._on_rope,
                Place.WALL: self._on_wall,
                Place.BOARD: self._on_board,
                Place.AIR: self._in_air,
            }
            by_place[self.place](goal, ahead)
            if self.place is Place.AIR and cheering:
                self._celebrate(goal)
        elif self.state is State.SLEEPING:
            self._sleep(goal)
        elif kind == "grapple" and self.gadget is Gadget.GRAPPLE:  # she aims
            goal.arms = [manners.HANGING, Hold(ROPE_HAND)]
            goal.turn = 0.28 * ahead
            goal.look = (0.3 * ahead, -0.9)
            goal.hurry = 1.5
        elif walking or ahead:
            self._stride(goal, ahead)
        elif cheering and self.gadget is None:
            self._celebrate(goal)
        elif self.gadget is not None:
            self._use_gadget(goal, dt)
        else:
            self._stand(goal, dt, kind, mouse)
        self._share_the_mood(goal)
        return goal

    def _stand(self, goal: Goal, dt: float, kind: str, mouse: Point) -> None:
        """Standing or sitting, with nothing in her hands."""
        state = self.state
        groups = {State.LISTENING: manners.LISTENING, State.THINKING: manners.THINKING}
        resting = manners.STANDING
        if kind == "sit":
            resting = manners.SITTING if self.ledge is None else manners.ON_LEDGE
        polite = self._manners
        polite.be(groups.get(state, resting))
        acts = state in (State.IDLE, State.LISTENING)
        polite.update(dt, 1 - self.habits.energy, acts)
        goal.weight = polite.weight if kind != "sit" else 0.0
        goal.arms = [polite.arm(-1), polite.arm(1)]
        goal.tilt = polite.posture.tilt * polite.side - 1.2 * goal.weight
        goal.nod = polite.nod.value
        goal.shoulders = 2.2 * goal.weight
        goal.lean = -0.9 * goal.weight
        if state is State.TALKING:
            self._talk(goal, dt)
            likes = {"you": 2.5, "away": 0.3, "up": 0.1}
            goal.look = self._talking.glance() or self._gaze.wander(mouse, likes)
        elif state is State.LISTENING:
            goal.lean += 1.6 * (1 if polite.posture.tilt * polite.side > 0 else -1)
            goal.nod += 0.12
            goal.brows = (0.25, 0.3)
            goal.smile = 0.5
            goal.look = self._gaze.wander(mouse, {"you": 1.0, "mouse": 0.5, "away": 0.07})
        elif state is State.THINKING:
            self._think(goal, mouse)
        else:
            likes = {"you": 0.5, "mouse": 0.28, "away": 1.0, "down": 0.15}
            goal.look = self._gaze.wander(mouse, likes)
        goal.at_face = True  # her poses are planned so that the hands stay outside
        if polite.beat:
            self._act(goal, polite.beat, polite.act_side)

    def _act(self, goal: Goal, beat: manners.Beat, side: int) -> None:
        """Add one step of a small act."""
        goal.nod += beat.nod
        goal.tilt += beat.tilt * side
        goal.lean += beat.lean * side
        goal.eyes = beat.eyes
        goal.mouth = beat.mouth
        goal.smile += beat.smile
        if beat.look:
            goal.look = (beat.look[0] * side, beat.look[1])

    def _think(self, goal: Goal, mouse: Point) -> None:
        """Eyes away, and now and then a tapping finger."""
        goal.look = self._gaze.wander(mouse, {"up": 1.4, "away": 0.4, "down": 0.3})
        side = self._manners.side
        number = 0 if side < 0 else 1
        pose = goal.arms[number]
        if pose.shape == "point" and math.sin(self.time * 0.9) > 0.1:
            tap = 9 * max(0.0, math.sin(self.time * 11))
            goal.arms[number] = pose._replace(wrist=pose.wrist + tap)
        goal.brows = (-0.35, 0.45) if side > 0 else (0.45, -0.35)
        goal.smile = 0.0
        goal.squint = 0.25
        goal.nod -= 0.1

    def _talk(self, goal: Goal, dt: float) -> None:
        """Hands, head and body follow her words, and they all belong to the same movement."""
        hands = self._talking
        goal.arms = [hands.arm(-1), hands.arm(1)]
        nod, tilt, brows = hands.head()
        lead = hands.side * hands.strength.value
        one_hand = hands.now is None or not hands.now.other
        goal.nod += nod
        goal.tilt += tilt + 0.9 * self._drifts[3].at(self.time)
        goal.brows = (brows + 0.25 * hands.beat.value, brows + 0.25 * hands.beat.value)
        goal.smile = 0.35 + 0.15 * self._drifts[4].at(self.time * 0.7 + 9)
        if one_hand:  # her body goes with the hand: shoulder up, a little turn, weight behind it
            goal.shoulders -= 2.4 * lead
            goal.lean += 1.6 * lead
            goal.turn += 0.1 * lead
        goal.turn += 0.13 * hands.shaking()

    def _stride(self, goal: Goal, ahead: int) -> None:
        """Walking and running: arms against legs, shoulders against hips, eyes ahead."""
        run = self.gait.running
        goal.turn = float(ahead)
        goal.lean = ahead * (2.0 + 6.0 * run)
        goal.look = (0.75 * ahead, 0.05)
        goal.shoulders = 1.6 * self.gait.twist()
        goal.hurry = 1.8
        if self.place is Place.CEILING:  # upside down, her arms hang towards the floor
            sway = 7 * math.sin(2 * math.pi * self.gait.phase)
            goal.arms = [ArmPose(s * ahead * (112 + s * sway), s * ahead * (141 + s * sway)) for s in (-1, 1)]
            return
        front = 1 - abs(self._turn.value)
        for number, side in enumerate((-1, 1)):
            upper, bend = self.gait.arm(side)
            # `ArmPose` counts away from her body, the gait counts to the front.
            way = side * ahead
            pose = ArmPose(way * upper, way * (upper + bend), 0, "fist" if run > 0.5 else "relaxed")
            goal.arms[number] = _mixed(pose, manners.HANGING, front)

    def _sleep(self, goal: Goal) -> None:
        self._manners.be(manners.SLEEPING)
        goal.arms = [self._manners.arm(-1), self._manners.arm(1)]
        goal.look = (0.0, 0.3)
        goal.tilt = 7.0 + 1.5 * self._breath
        goal.nod = 0.75 - 0.2 * self._breath
        goal.lean = 2.0
        goal.smile, goal.hurry = 0.15, 0.6

    def _celebrate(self, goal: Goal) -> None:
        """She is happy. Not always in the same way."""
        t = self.time
        up = ArmPose(136, 156, 4, "fist")
        side = 1 if self._cheer != "wave" else -1
        rest = manners.LOOSE
        if self._cheer == "arms up":
            pump = 6 * math.sin(t * 11)
            one, other = _turned(up, pump, pump), _turned(up, -8 + 0.6 * pump, -14 + 0.6 * pump)
        elif self._cheer == "fist":
            one, other = ArmPose(30 + 10 * math.sin(t * 9), 152, 0, "fist"), rest
        elif self._cheer == "wave":
            one, other = ArmPose(48, 158 + 17 * math.sin(t * 12), 6 * math.sin(t * 12 - 0.7), "open"), rest
        else:
            one, other = ArmPose(16, 126, 0, "thumb_up"), manners.HIP
        goal.arms = [other, one] if side > 0 else [one, other]
        goal.tilt = 4.0 * side
        goal.nod = -0.15
        goal.hurry = 1.4

    def _share_the_mood(self, goal: Goal) -> None:
        """What shows in her face, whatever she does."""
        if self._is_happy():
            goal.smile, goal.squint, goal.brows = 0.95, 0.7, (0.6, 0.6)
        elif self.time < self._aha_until:
            goal.brows = (0.9, 0.9)
            goal.nod -= 0.4
            goal.smile = 0.7
        if self.habits.energy < 0.2 and self.state is State.IDLE:
            goal.eyes = min(goal.eyes, 0.82)

    # --- gadgets ---

    def _use_gadget(self, goal: Goal, dt: float) -> None:
        """Hands on the thing she uses. When she talks, she looks at you."""
        self._manners.update(dt, 0.0, False)
        t = self.time
        gadget = self.gadget
        look = (0.0, 0.75)
        goal.weight = 0.7 * self._manners.weight
        if gadget is Gadget.LAPTOP:
            goal.arms = self._typing()
            goal.nod = 0.25
            goal.weight = 0.0
            if t > self._keys_until:  # she reads, or looks up to think
                look = (0.1, 0.55) if math.sin(t * 0.37) > 0 else (0.45, -0.5)
        elif gadget is Gadget.TABLET:
            tap = max(0.0, math.sin(t * 5.3)) * (math.sin(t * 0.9) > -0.2)
            swipe = 5 * math.sin(t * 1.1)
            goal.arms = [Hold((-17.0, -68.0), 10), Hold((9.0 + swipe, -67.0 - 3 * tap), 12, "point")]
            goal.nod = 0.35
        elif gadget is Gadget.DRONE:
            x, y = drone_place(t)
            look = (clamp(x / 75, -1, 1), clamp((y + 146) / 75, -1, 1))
            thumb = 1.4 * math.sin(t * 3.1)
            goal.arms = [Hold((-11.0, -67.0 + thumb)), Hold((11.0, -67.0 - thumb))]
            goal.nod = -0.2
            goal.tilt = 3 * look[0]
        elif gadget is Gadget.COFFEE:
            look = self._drink(goal, dt)
        elif gadget is Gadget.BOOTS:  # hanging head down, looking around
            goal.arms = [ArmPose(150, 163), ArmPose(146, 160)]
            look = self._gaze.wander((0.0, 0.0), {"you": 0.6, "away": 1.0})
        else:
            look = (0.0, 0.2)
        if self.state is State.TALKING:
            look = self._gaze.wander((0.0, 0.0), {"you": 1.5, "down": 0.4})
            goal.nod = 0.12 * self._talking.beat.value
        goal.look = look

    def _typing(self) -> list[Hold]:
        """Fast little movements in bursts, and pauses to read."""
        t = self.time
        if t > self._busy_hand:  # a new burst after a pause
            self._keys_until = t + self._own_rng.uniform(0.8, 3.2)
            self._busy_hand = self._keys_until + self._own_rng.uniform(0.4, 1.7)
        busy = 1.0 if t < self._keys_until else 0.0
        taps = [busy * 1.6 * math.sin(t * speed + side) for speed, side in ((23, 0.0), (19, 2.0))]
        across = [busy * 1.8 * self._drifts[n].at(t * 4) for n in (1, 2)]
        return [
            Hold((-19.0 + across[0], -60.0 + taps[0]), 6, "flat"),
            Hold((19.0 + across[1], -60.0 + taps[1]), 6, "flat"),
        ]

    def _drink(self, goal: Goal, dt: float) -> Point:
        """A mug in front of her. Now and then a slow sip."""
        t = self.time
        if t > self._next_sip + 2.6:
            self._next_sip = t + self._own_rng.uniform(3.0, 7.5)
        sipping = self._next_sip < t < self._next_sip + 1.9
        up = clamp(self._sip.move_to(1.0 if sipping else 0.0, dt), 0.0, 1.0)
        other = self._manners.posture.other
        if other.shape != "pocket":
            other = manners.HANGING
        goal.arms = [other, Hold((mix(15, 8, up), mix(-86, -118, up)), mix(34, 24, up))]
        goal.hurry = 1.1
        goal.at_face = True
        goal.nod = -0.3 * up
        goal.eyes = 1 - 0.55 * up
        goal.smile = 0.45
        return (0.0, 0.5) if up > 0.3 else self._gaze.wander((0, 0), {"you": 0.6, "away": 1.0})

    # --- off the ground ---

    def _dangle(self, goal: Goal) -> None:
        """You carry her: arms and legs hang loose and follow late."""
        pull = clamp(self.speed_x * 0.03, -20, 20)
        goal.lean = pull
        sway = 5 * math.sin(self.time * 2.1)
        goal.arms = [ArmPose(58 + pull + sway, 74 + pull), ArmPose(52 - pull + sway, 80 - pull)]
        goal.look = (0.2, -0.6)
        goal.hurry = 0.9

    def _on_rope(self, goal: Goal, ahead: int) -> None:
        """One hand holds the grapple, the other arm hangs."""
        goal.arms = [ArmPose(20 + 0.05 * abs(self.speed_x), 30), Hold(ROPE_HAND, 0, "grip")]
        goal.turn = 0.28 * ahead  # not more, or that arm would be behind her head
        goal.look = (0.6 * ahead, -0.4)
        goal.hurry = 1.6

    def _on_wall(self, goal: Goal, ahead: int) -> None:
        """Both hands on the wall. To talk to you she lets go with one."""
        talks = self.state is not State.IDLE
        goal.turn = float(self.wall) if not talks else 0.5 * self.wall
        moving = self.doing is not None and self.doing.kind == "climb"
        goal.look = (0.5 * self.wall, -0.8 if moving else -0.2)
        if self.doing and self.doing.kind == "hang":
            goal.look = self._gaze.wander((0, 0), {"you": 0.7, "away": 1.0})
        for number, side in enumerate((-1, 1)):
            if talks and side != self.wall:
                goal.arms[number] = manners.HANGING
                continue
            along, off = self._climb_cycle(side < 0)
            x, y = self.wall * (WALL_GAP - 5 - 6 * off), -(104 + along)
            goal.arms[number] = Hold((x, y), 30, "flat", tight=True)
        if talks:
            goal.look = (0.0, 0.0)

    def _on_board(self, goal: Goal, ahead: int) -> None:
        """Knees soft, arms out: she keeps her balance."""
        push = clamp(self.vx * 0.05, -14, 14)
        sway = 5 * self._drifts[3].at(self.time * 1.5)
        goal.lean = clamp(self.vx * 0.03, -9, 9)
        goal.turn = 0.65 * ahead
        goal.arms = [
            ArmPose(48 + push + sway, 74 + push + sway, 10, "open"),
            ArmPose(48 - push - sway, 80 - push - sway, 10, "open"),
        ]
        goal.look = (0.8 * ahead, 0.1)

    def _in_air(self, goal: Goal, ahead: int) -> None:
        """Jumping and falling: the arms swing up, and brake on the way down."""
        goal.lean = clamp(self.vx * 0.012, -8, 8)
        if self.gadget is Gadget.UMBRELLA:
            sway = 5 * math.sin(self.time * 1.7)
            goal.arms = [ArmPose(24 + sway, 36 + sway), Hold((45.0, -146.0), 0, "grip")]
            goal.look = self._gaze.wander((0, 0), {"away": 1.0, "down": 1.0, "you": 0.5})
            return
        falling = clamp(-self.vy / 700, -1.0, 1.0)
        goal.arms = [ArmPose(56 + 22 * falling, 86 + 22 * falling, 8, "open"),
                     ArmPose(50 + 26 * falling, 74 + 28 * falling, 8, "open")]  # fmt: skip
        goal.look = (0.7 * ahead, 0.7 if falling > 0.2 else -0.3)
        goal.brows = (0.5, 0.5)
        goal.hurry = 1.3

    def _climb_cycle(self, second: bool) -> tuple[float, float]:
        """Like walking, but upwards: hold on, then reach for the next spot."""
        along, off, _ = take_turn(self.climbed + (0.5 if second else 0.0), 30, 0.6)
        return along, off

    # --- legs ---

    def _hip_height(self, dt: float, crouch: float, sit: float, weight: float) -> float:
        """How high her hips are above her feet."""
        base, bob = 60.0 - 0.4 * abs(weight), 0.0
        if self.gait.walking and self.place in (Place.GROUND, Place.CEILING):
            base, bob = 59.5 - 3.0 * self.gait.running, self.gait.bob()
        elif self.place is Place.BOARD:
            base = 52.0 + 1.2 * math.sin(self.time * 2.3)
        elif self.place is Place.WALL:
            base = 58.0
        standing = self._base.move_to(base, dt) + bob - crouch
        self._hips = mix(standing, 13.0, sit)
        return self._hips

    def _feet_now(self) -> str:
        """What her feet do. Each of these has its own rule below."""
        if self.held:
            return "dangle"
        if self._flip:
            return "flip"
        if self.place is Place.AIR:
            return "hang" if self.gadget is Gadget.UMBRELLA else "air"
        if self.place in (Place.WALL, Place.BOARD, Place.ROPE):
            return {Place.WALL: "wall", Place.BOARD: "board", Place.ROPE: "hang"}[self.place]
        if self._sit.value > 0.3 and self.place is Place.GROUND:
            return "ledge" if self._on_edge else "sit"
        return "ground"

    def _foot_places(
        self, dt: float, turn: float, sit: float, hips: float, hip_shift: float
    ) -> tuple[tuple, float]:
        """Where both ankles are, and hips that are not too high for them."""
        mode = self._feet_now()
        changed = mode != self._feet_mode
        self._feet_mode = mode
        if mode == "ground":
            if changed:
                places = [foot[0] for foot in self._feet_shown]
                self.gait.put(tuple(zip(places, self._toes(sit), strict=True)))
            self.gait.stand(dt, self._stance(turn))
        else:
            self.gait.walking = False
        quick = {"ground": 24, "air": 8}.get(mode, 11)
        feet = []
        for number, side in enumerate((-1, 1)):
            goal = self._foot_goal(mode, side, turn)
            shown = []
            for part, gap in enumerate(self._gaps[number]):
                if changed:  # start from where the foot is, and close the gap softly
                    gap.put(self._feet_shown[number][part] - goal[part])
                shown.append(goal[part] + gap.move_to(0.0, dt, quick))
            x, y, tilt = shown
            if mode in ("ground", "sit"):  # never through the floor
                y = min(y, SOLE - ANKLE - lowest_point(tilt))
            feet.append((x, y, tilt))
        if mode == "ground" and sit < 0.05:
            hips = self._low_enough(feet, turn, hips, hip_shift)
        for number, side in enumerate((-1, 1)):
            x, y, tilt = feet[number]
            hip = (self._hip_x(side, turn, hip_shift), -hips)
            feet[number] = (*within_reach(hip, (x, y), THIGH + SHIN), tilt)
        self._feet_shown = list(feet)
        return tuple(feet), hips

    @staticmethod
    def _hip_x(side: int, turn: float, hip_shift: float) -> float:
        return side * 8.5 * (1 - 0.6 * abs(turn)) + hip_shift

    def _low_enough(self, feet: list, turn: float, hips: float, hip_shift: float) -> float:
        """Legs can't get longer: when a foot stands far away, the hips have to sink."""
        for foot, side, (x, y, _) in zip(self.gait.feet, (-1, 1), feet, strict=True):
            if not foot.in_air:
                away = min(40.0, abs(x - self._hip_x(side, turn, hip_shift)))
                hips = min(hips, -y + math.sqrt((THIGH + SHIN - 0.15) ** 2 - away**2))
        return hips

    def _stance(self, turn: float) -> tuple[tuple[float, float], ...]:
        """Where the feet belong when she stands, and where the toes point."""
        side_view = abs(turn)
        places = []
        for side in (-1, 1):
            toes = side * 0.42 if side_view < 0.5 else math.copysign(1.0, turn)
            places.append((side * mix(11.0, 4.0, side_view), toes))
        return tuple(places)

    def _toes(self, sit: float) -> tuple[float, float]:
        """Where both feet point."""
        if self._feet_mode == "ground":
            return self.gait.feet[0].toes, self.gait.feet[1].toes
        turn = self._turn.value
        if self._feet_mode in ("sit", "ledge"):
            return (-0.42, 0.42)
        return tuple(clamp(side * 0.42 * (1 - abs(turn)) + turn, -1, 1) for side in (-1, 1))

    def _foot_goal(self, mode: str, side: int, turn: float) -> tuple[float, float, float]:
        """x, y and tilt of one ankle. Here every situation has its own rule."""
        t = self.time
        if mode == "ground":
            foot = self.gait.feet[0 if side < 0 else 1]
            tilt = foot.tilt
            lift = foot.lift
            if side == self._manners.side and not self.gait.walking and not foot.in_air:
                tap = 13 * self._manners.tapping
                tilt, lift = tilt + tap, lift + 0.13 * tap
            return foot.x, -ANKLE - lift, tilt
        if mode == "sit":  # cross-legged
            return side * 1.0, -7.0, 0.0
        if mode == "ledge":  # her legs hang over the edge and swing a little
            swing = math.sin(t * 1.9 + side * 0.9) * (0.6 + 0.4 * self._drifts[3].at(t))
            return side * 11 + 2.2 * swing, 32.0 - self._hips - abs(swing), -9.0
        if mode == "wall":
            along, off = self._climb_cycle(side > 0)
            return self.wall * (WALL_GAP - 8 - 7 * off), -(30 + along), 72.0
        if mode == "board":
            return side * 15.0, -ANKLE, 0.0
        if mode == "flip":  # rolled up for the somersault
            return side * 5.0 + turn * 10, -36.0, -20.0
        if mode == "hang":
            trail = clamp(-self.speed_x * 0.03, -12, 12) + 2.5 * math.sin(t * 2.1 + 0.7 * side)
            return side * 6.5 + trail, -8.0 - 5 * (side > 0), -32.0
        if mode == "dangle":
            trail = clamp(-self.speed_x * 0.02, -12, 12)
            kick = 4 * math.sin(t * 4.1 + 1.6 * side)
            return side * 9.0 + trail + kick, -8.0 - 4 * (side > 0) - abs(kick), -34.0
        # Jumping: one knee up on the way up, both feet ready on the way down.
        rising = clamp(self.vy / 500, 0.0, 1.0)
        near = ease(0.5 + 0.9 * turn * side)  # 1 = this leg goes up in front
        x = side * 9 + turn * mix(-11, 13, near) * rising
        return x, -ANKLE - mix(9, 25, near) * rising, -30.0 * rising

    def _knee_places(
        self, feet: tuple, turn: float, sit: float, hips: float, hip_shift: float, crouch: float
    ) -> tuple[Point, Point]:
        """Knees point where she goes. From the front, the resting leg falls inwards."""
        front = 1 - abs(turn)
        knees = []
        for (x, y, _), side in zip(feet, (-1, 1), strict=True):
            hip = (self._hip_x(side, turn, hip_shift), -hips)
            resting = clamp(-self._weight.value * side, 0.0, 1.0)
            outwards = side * (0.1 + 0.02 * max(0.0, crouch) - 0.65 * resting) * front
            to_side = clamp(outwards + clamp(turn * 1.25, -1, 1), -1, 1)
            knee = knee_place(hip, (x, y), to_side)
            if sit > 0:  # cross-legged, or over the edge
                seat = (side * 11.5, 6 - hips) if self._on_edge else (side * 27.0, 4 - hips)
                knee = (mix(knee[0], seat[0], sit), mix(knee[1], seat[1], sit))
                knee = within_reach((x, y), knee, SHIN)
            knees.append(knee)
        return knees[0], knees[1]

    # --- gadgets pop up ---

    def _gadget_size(self, dt: float) -> float:
        """Gadgets come out of her backpack: they grow with a small bounce."""
        # A laptop needs a lap, so it waits until she has nearly sat down.
        too_early = self.gadget is Gadget.LAPTOP and self._sit.value < 0.7
        if self.gadget is None or too_early:
            self._size.value = self._size.speed = 0.0
            return 0.0
        return max(0.0, self._size.move_to(1.0, dt))


def _mixed(one: ArmPose, other: ArmPose, part: float) -> ArmPose:
    """A pose between two poses. The fingers belong to the first one."""
    return one._replace(upper=mix(one.upper, other.upper, part), fore=mix(one.fore, other.fore, part))


def _turned(pose: ArmPose, upper: float, fore: float) -> ArmPose:
    """The same pose with both bones turned a little."""
    return pose._replace(upper=pose.upper + upper, fore=pose.fore + fore)


def drone_place(time: float) -> Point:
    """Her little drone flies a figure of eight around her head."""
    return 62 * math.sin(time * 1.3), -186 + 24 * math.sin(time * 2.6)


# Other files import some of these from here.
__all__ = [
    "Gadget",
    "Place",
    "Pose",
    "Posing",
    "Spring",
    "State",
    "drone_place",
    "shoulder_place",
    "shoulder_x",
]
