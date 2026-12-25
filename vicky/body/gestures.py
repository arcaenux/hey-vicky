"""How she talks with her hands, her head and her lips.

The rule is: **one idea, one movement.** Real people don't wave all the time. While they
speak, their hands mostly rest. When something matters, one hand gets ready a moment
before the word, arrives exactly on it, *stays there* until the thought is finished, and
sinks back. The other hand has nothing to do with it and keeps still.

So we read the sentence before she says it, and look for words that can be shown: "big",
"swap", "never", "you". `plan` writes a short list of cues, and `Talking` plays them.
The rest of her body follows the same hand, so that everything belongs together.
"""

import math
import random
import re
from dataclasses import dataclass
from typing import NamedTuple

from vicky.body.arms import ArmPose, reach
from vicky.body.springs import Smooth, clamp, ease, mix
from vicky.voice.timing import Word, letter_at

# What the lips do for a letter: -1 = round, 1 = wide; and how far the mouth may open.
LIPS = {
    "a": (0.2, 1.0), "e": (0.7, 0.75), "i": (0.9, 0.6), "y": (0.8, 0.55),
    "o": (-0.8, 0.9), "u": (-1.0, 0.6), "w": (-1.0, 0.4),
    "m": (0.0, 0.0), "b": (0.0, 0.1), "p": (0.0, 0.1), "f": (0.2, 0.2), "v": (0.2, 0.2),
}  # fmt: skip


class Speech:
    """The rhythm of her voice: how open the mouth is, and when a syllable is stressed."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.mouth = 0.0
        self.wide = Smooth(0.0, 22.0)
        self.stress = False  # True for one frame, when a stressed syllable starts
        self.quiet_for = 1.0  # seconds without sound
        self._usual = 0.2  # how loud she is on average
        self._before = 0.0
        self._since_syllable = self._since_stress = 9.0
        self._shape = 0.0
        self.words: list[Word] = []  # the sentence she's saying
        self.at = 0.0  # seconds since it began
        # Only needed when there is no sound: we make up syllables.
        self._length, self._at, self._loud, self._left = 0.16, 0.0, 0.8, 7

    def update(self, dt: float, talking: bool, loudness: float | None) -> None:
        """Listen for one frame."""
        self.stress = False
        self.at += dt
        made_up = loudness is None
        if not talking and made_up:
            self.mouth, self._before = 0.0, 0.0
            self.quiet_for += dt
            self._shape = 0.0
            self.wide.move_to(0.0, dt)
            return
        loud = self._made_up(dt) if made_up else clamp(loudness, 0.0, 1.0)
        self._since_syllable += dt
        self._since_stress += dt
        self.quiet_for = 0.0 if loud > 0.06 else self.quiet_for + dt
        rising = loud > self._before + 0.02 and loud > max(0.08, self._usual * 0.75)
        if rising and self._since_syllable > 0.13:
            self._since_syllable = 0.0
            self._shape = self.rng.uniform(-0.8, 1.0)  # another vowel
        if rising and loud > self._usual * 1.35 and self._since_stress > 0.45:
            self.stress = True
            self._since_stress = 0.0
        self._usual += (max(0.12, loud) - self._usual) * min(1.0, dt * 0.8)
        self._before = loud
        self.mouth = loud
        letter = letter_at(self.words, self.at)
        if letter in LIPS:  # we know the word, so the lips can match it
            self._shape, opens = LIPS[letter]
            self.mouth = loud * opens
        self.wide.move_to(self._shape if loud > 0.05 else 0.0, dt)

    def _made_up(self, dt: float) -> float:
        """There's no sound yet: syllables of different lengths, with pauses in between."""
        self._at += dt
        if self._at > self._length:
            self._at = 0.0
            self._left -= 1
            pause = self._left < 0
            if pause:
                self._left = self.rng.randint(4, 13)
            self._length = self.rng.uniform(0.2, 0.55) if pause else self.rng.uniform(0.11, 0.23)
            self._loud = 0.0 if pause else self.rng.choice((0.4, 0.55, 0.7, 0.95))
        return self._loud * math.sin(math.pi * min(1.0, self._at / self._length)) ** 0.8


@dataclass(frozen=True)
class Gesture:
    """One thing her hands can say.

    `main` is the arm that leads. With two poses, the first one gets ready and the second
    one is the movement on the word. Without `other`, the second arm just rests.
    """

    main: tuple[ArmPose, ...]
    other: tuple[ArmPose, ...] = ()
    tilt: float = 0.0  # her head, in degrees towards the leading hand
    nod: float = 0.35  # her head on the word
    brows: float = 0.1
    look: tuple[float, float] | None = None  # a short look at the hand, x towards it
    roll: float = 0.0  # the hands go round in circles of this size
    wave: float = 0.0  # the hand waves
    shake: bool = False  # her head says no


P = ArmPose
GESTURES = {
    "open": Gesture((P(14, 98, 6, "open"),), (P(14, 97, 6, "open"),), brows=0.3),
    "offer": Gesture((P(12, 106, 4, "open"),), tilt=2),
    "who knows": Gesture(
        (P(14, 104, 14, "open"),), (P(14, 102, 14, "open"),), tilt=6, nod=-0.2, brows=0.85
    ),
    "big": Gesture(
        (P(22, 92, 8, "open"), P(42, 82, 14, "open")), (P(21, 92, 8, "open"), P(41, 80, 14, "open")),
        nod=-0.25, brows=0.7,
    ),
    "small": Gesture((P(13, 143, 8, "pinch"),), tilt=5, nod=0.15, brows=-0.3, look=(0.5, 0.1)),
    "one": Gesture((P(14, 164, 4, "point"),), nod=0.4, brows=0.5),
    "you": Gesture((P(15, 100, 0, "open"),), tilt=3, brows=0.3),
    "me": Gesture((reach(6, -92, -8, "flat"),), tilt=3, brows=0.3),
    "think": Gesture((P(52, 184, 14, "point"),), tilt=5, nod=0.0, brows=0.5, look=(0.4, -0.6)),
    "no": Gesture((P(20, 112, -6, "open"), P(26, 124, 14, "open")), nod=0.0, brows=-0.35, shake=True),
    "great": Gesture((P(15, 128, 0, "thumb_up"),), nod=0.5, brows=0.4),
    "again": Gesture((P(13, 96, 6, "relaxed"),), nod=0.15, roll=17),
    "swap": Gesture(  # one hand goes up while the other goes down
        (P(11, 98, 6, "open"),), (P(11, 98, 6, "open"),), nod=0.2, roll=24, look=(0.5, 0.3)
    ),
    "between": Gesture(  # she holds something between her hands
        (P(19, 104, 14, "flat"), P(7, 116, 14, "flat")), (P(19, 104, 14, "flat"), P(7, 116, 14, "flat")),
        brows=0.2,
    ),
    "up": Gesture((P(12, 66, 4, "open"), P(24, 128, 8, "open")), nod=-0.3, brows=0.4, look=(0.6, -0.3)),
    "down": Gesture((P(24, 118, 4, "flat"), P(17, 66, 26, "flat")), nod=0.5, look=(0.5, 0.6)),
    "hello": Gesture((P(44, 158, 4, "open"),), tilt=5, nod=0.2, brows=0.6, wave=14),
}  # fmt: skip

# Which words can be shown.
WORDS_FOR = {
    "offer": "look watch see here notice mira aquí",
    "big": "big huge large giant whole entire everything everyone all million billion thousand "
    "massive enormous world many grande todo todos enorme",
    "small": "small tiny little bit slightly detail nearly almost pequeño poco",
    "one": "one first once only single key important remember rule secret uno primero solo",
    "you": "you your yours tú tu",
    "me": "i i'm i'll i've me my mine myself honestly love feel sorry thanks yo gracias",
    "think": "think thinking guess imagine idea wonder why clever brain know mind suppose piensa",
    "no": "no not never nobody nothing don't doesn't can't won't isn't stop wrong without nunca nada",
    "great": "great perfect exactly correct done yes easy brilliant works perfecto exacto",
    "again": "again repeat repeats loop loops over around keeps cycle every otra repite",
    "swap": "swap swaps switch exchange change changes trade turns cambia",
    "between": "between inside pair neighbours neighbors together compare box part piece middle "
    "two both connect dos entre juntos",
    "up": "up rise rises rising grow grows higher more faster climb increase sube más",
    "down": "down fall falls lower less smaller sink sinks slow slower decrease baja menos",
    "hello": "hello hi hey welcome bye goodbye hola adiós",
}
MEANING = {word: name for name, words in reversed(WORDS_FOR.items()) for word in words.split()}
# The clearest pictures come first. "You" is in nearly every sentence, so it comes last.
RANK = ("hello", "swap", "offer", "no", "big", "small", "think", "again", "up", "down", "between",
        "one", "great", "me", "you")  # fmt: skip

READY = 0.38  # seconds: the hand starts this long before the word
SHORTEST, LONGEST = 1.0, 2.6  # how long a gesture stays
BREATHER = 0.75  # her hands rest at least this long between two gestures


class Cue(NamedTuple):
    """Do this gesture now. Seconds from the beginning of the sentence."""

    name: str
    start: float  # the hand gets ready
    hit: float  # the word
    end: float


def plan(words: list[Word], last: str = "", free_at: float = 0.0) -> list[Cue]:
    """Read a sentence and choose what can be shown: seldom more than one thing for each thought."""
    cues: list[Cue] = []
    thoughts: list[list[Word]] = [[]]
    for word in words:
        thoughts[-1].append(word)
        if word.pause:
            thoughts.append([])
    question = bool(words) and words[-1].text.endswith("?")
    found = []
    for number, thought in enumerate(thoughts):
        for word in thought:
            plain = re.sub(r"[^\w']", "", word.text.replace("’", "'")).lower()
            if name := MEANING.get(plain):
                found.append((RANK.index(name), word.start, name, number))
    used = {last}
    for _, hit, name, number in sorted(found):
        if (
            name not in used
            and number not in used
            and _add(cues, name, hit, thoughts[number][-1].end, free_at)
        ):
            used |= {name, number}  # one for each thought, and none of them twice
    if question and words[-1].end - max([free_at, *(cue.end for cue in cues)]) > 1.0:
        _add(cues, "who knows", words[-1].start, words[-1].end + 0.6, free_at)
    long = words and words[-1].end > 2.6
    if long and not cues:  # nothing to show, but standing still for so long looks stiff
        name = "offer" if last != "offer" else "open"
        middle = words[len(words) // 3]
        _add(cues, name, middle.start, words[-1].end, free_at)
    return cues


def _add(cues: list[Cue], name: str, hit: float, end: float, free_at: float) -> bool:
    """Add a cue if her hands have time for it."""
    start = max(0.0, hit - READY)
    after = min((cue.start for cue in cues if cue.start > hit), default=1e9) - BREATHER
    end = min(hit + clamp(end - hit, SHORTEST, LONGEST), after)
    before = max([free_at, *(cue.end + BREATHER for cue in cues if cue.start <= hit)])
    if start < before or end - hit < 0.6:
        return False
    cues.append(Cue(name, start, hit, end))
    cues.sort(key=lambda cue: cue.start)
    return True


REST = P(9, 14, 2)  # hanging, with a soft elbow


class Talking:
    """Plays the cues, and moves her head and body along."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.now: Gesture | None = None
        self.last = ""  # the name of the latest gesture
        self.side = 1  # the leading arm
        self.count = 0  # how many gestures so far
        self.beat = Smooth(0.0, 13.0)
        self.strength = Smooth(0.0, 7.0)  # 0 = resting, 1 = in the middle of a gesture
        self._time = 0.0
        self._cues: list[Cue] = []  # with the times of our own clock
        self._cue: Cue | None = None
        self._busy_until = 0.0  # the end of the sentence we know about
        self._own = (0.0, 0.0)  # small differences, so that nothing looks copied
        self._hit = False
        self._turned = 0.0
        self._tap_until = -1.0

    def stop(self) -> None:
        """She has finished: the hands sink."""
        self._cues, self._cue, self.now = [], None, None
        self._busy_until = self._time

    def hear(self, words: list[Word], follows: bool = False) -> None:
        """She begins this sentence. `follows`: it waits until the one before is over."""
        begin = max(self._time, self._busy_until) if follows else self._time
        if not follows:
            self._cues = []
        resting = self._cue.end + BREATHER if self._cue else self._time
        for cue in plan(words, self.last, max(0.0, resting - begin)):
            moved = Cue(cue.name, *(begin + value for value in cue[1:]))
            self._cues.append(moved)
        self._busy_until = begin + (words[-1].end if words else 0.0)

    def update(self, dt: float, speech: Speech) -> None:
        """One frame."""
        self._time += dt
        if self._cue and self._time > self._cue.end:
            self._cue, self.now = None, None
        if self._cue is None and self._cues and self._time >= self._cues[0].start:
            self._begin(self._cues.pop(0))
        on_word = self._cue is not None and self._time >= self._cue.hit
        tap = on_word and not self._hit or speech.stress and self.now is None
        self._hit = on_word
        if tap:
            self._tap_until = self._time + 0.1
        self.beat.move_to(1.0 if self._time < self._tap_until else 0.0, dt)
        self.strength.move_to(1.0 if self.now else 0.0, dt)
        if self.now and on_word:
            self._turned += dt

    def _begin(self, cue: Cue) -> None:
        self.last = cue.name
        self.count += 1
        self._cue, self.now = cue, GESTURES[cue.name]
        # One hand does most of the talking.
        self.side = 1 if self.rng.random() < 0.85 else -1
        self._own = (self.rng.uniform(-2.5, 2.5), self.rng.uniform(-5, 5))
        self._hit, self._turned = False, 0.0

    def arm(self, side: int) -> ArmPose:
        """What this arm should do now."""
        poses = () if self.now is None else self.now.main if side == self.side else self.now.other
        if not poses:
            # The resting arm only moves with her body.
            return REST._replace(upper=REST.upper + 2.5 * self.strength.value)
        pose = poses[0]
        if len(poses) > 1:
            part = ease((self._time - self._cue.hit + 0.22) / 0.4)
            pose = P(
                *(mix(a, b, part) for a, b in zip(poses[0][:3], poses[1][:3], strict=True)), poses[1].shape
            )
        upper, fore = pose.upper + self._own[0], pose.fore + self._own[1] - 5 * self.beat.value
        wrist = pose.wrist
        if self.now.roll:
            # Two hands go round each other, so one of them is half a circle later.
            turned = self._turned * 7.5 + (0.0 if side == self.side else math.pi)
            upper += 0.45 * self.now.roll * math.cos(turned)
            fore += self.now.roll * math.sin(turned)
        if self.now.wave:
            fore += self.now.wave * math.sin(self._turned * 12)
            wrist += 0.6 * self.now.wave * math.sin(self._turned * 12 - 0.7)
        return ArmPose(max(-4.0, upper), fore, wrist, pose.shape)

    def head(self) -> tuple[float, float, float]:
        """What her head adds: nod, tilt and eyebrows."""
        beat = self.beat.value
        if self.now is None:
            return 0.16 * beat, 0.0, 0.0
        return self.now.nod * beat, self.now.tilt * self.side, self.now.brows

    def shaking(self) -> float:
        """Her head says no: -1 to 1."""
        if self.now is None or not self.now.shake or self._turned > 0.9:
            return 0.0
        return math.sin(self._turned * 2 * math.pi / 0.45) * (1 - self._turned / 0.9)

    def glance(self) -> tuple[float, float] | None:
        """A short look at her own hand, just when it arrives."""
        if self.now is None or self.now.look is None or not -0.15 < self._time - self._cue.hit < 0.75:
            return None
        return self.now.look[0] * self.side, self.now.look[1]
