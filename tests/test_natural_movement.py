"""Does she move like a person? These tests watch her joints on every single frame."""

import math
import random
from collections.abc import Callable
from itertools import pairwise

import pytest

from vicky.body.arms import FULLY_BENT, HEAD, WRIST_LIMIT, angles_to, arm_points
from vicky.body.gestures import GESTURES, MEANING, RANK, Speech, plan
from vicky.body.habits import Gadget, Step
from vicky.body.motion import Body
from vicky.body.posing import Place, Pose, State, shoulder_place
from vicky.body.skeleton import FOREARM, SHIN, THIGH, UPPER_ARM, lowest_point
from vicky.body.springs import Smooth
from vicky.body.world import Ledge, World
from vicky.voice.timing import letter_at, word_times

FPS = 60
LEDGE = Ledge(key=7, left=500, right=900, height=300)
FASTEST = 15.0  # pixels per frame: no hand, elbow, knee or foot moves faster than this


def make_body(seed: int, x: float = 700) -> Body:
    body = Body(random.Random(seed))
    body.world = World(0, 1400, 800, (LEDGE,))
    body.x = x
    body.next_idea = math.inf
    return body


def _work(body: Body) -> None:
    body.tool = Gadget.TABLET
    body.set_state(State.THINKING)


def _drop(body: Body) -> None:
    body.drag_to(700, 350)
    body.update(1 / FPS)
    body.let_go()


ACTIONS: dict[str, Callable[[Body], None]] = {
    "idle": lambda body: None,
    "listening": lambda body: body.set_state(State.LISTENING),
    "thinking": lambda body: body.set_state(State.THINKING),
    "talking": lambda body: body.set_state(State.TALKING),
    "working": _work,
    "cheering": lambda body: body.cheer(4),
    "walking": lambda body: body.plan.extend([Step("walk", 1100), Step("walk", 400)]),
    "running": lambda body: body.plan.extend([Step("run", 1200), Step("run", 200)]),
    "falling": _drop,
    "nap": lambda body: body.do("nap"),
    **{name: (lambda body, name=name: body.do(name)) for name in ("sit", "climb", "ledge")},
    **{g.value: (lambda body, g=g: body.use(g)) for g in Gadget if g is not Gadget.TABLET},
}


def hips_of(pose: Pose, side: int) -> tuple[float, float]:
    return side * 8.5 * (1 - 0.6 * abs(pose.turn)) + pose.hip_shift, -pose.hips


def check_bones(pose: Pose) -> None:
    """Bones keep their length. Legs seen from the front may look shorter, never longer."""
    for number, side in enumerate((-1, 1)):
        shoulder = shoulder_place(side, pose.turn, pose.shoulder_tilt)
        elbow, hand = pose.elbows[number], pose.hands[number]
        assert math.dist(shoulder, elbow) == pytest.approx(UPPER_ARM, abs=0.01)
        assert math.dist(elbow, hand) == pytest.approx(FOREARM, abs=0.01)
        knee, foot = pose.knees[number], pose.feet[number][:2]
        assert math.dist(hips_of(pose, side), knee) < THIGH + 0.2
        assert math.dist(knee, foot) < SHIN + 0.2


def bend_of(pose: Pose, number: int) -> float:
    """How far the elbow is bent. The sign says to which side."""
    side = -1 if number == 0 else 1
    (sx, sy) = shoulder_place(side, pose.turn, pose.shoulder_tilt)
    (ex, ey), (hx, hy) = pose.elbows[number], pose.hands[number]
    ax, ay, bx, by = ex - sx, ey - sy, hx - ex, hy - ey
    return -math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by))


def check_joints(pose: Pose) -> None:
    """Elbows and wrists only go as far as real ones, and knees bend to the front."""
    for number, side in enumerate((-1, 1)):
        bend = bend_of(pose, number)
        assert abs(bend) <= FULLY_BENT + 1
        (ex, ey), (hx, hy) = pose.elbows[number], pose.hands[number]
        fore = math.degrees(math.atan2(hx - ex, hy - ey))
        wrist = (pose.hand_angles[number] - fore + 180) % 360 - 180
        assert abs(wrist) < WRIST_LIMIT + 40  # a bit more when the head pushes a hand away
        if abs(pose.turn) > 0.97:
            ahead = 1 if pose.turn > 0 else -1
            assert bend * ahead > -8  # seen from the side, elbows close to the front
            hip, knee, foot = hips_of(pose, side), pose.knees[number], pose.feet[number]
            across = (foot[0] - hip[0]) * (knee[1] - hip[1]) - (foot[1] - hip[1]) * (knee[0] - hip[0])
            assert across * ahead < 1  # the knee is in front of the line from hip to foot


def in_head(hand: tuple[float, float]) -> bool:
    x, y, wide, high = HEAD
    return ((hand[0] - x) / wide) ** 2 + ((hand[1] - y) / high) ** 2 < 0.97


def moving_parts(pose: Pose) -> list[tuple[float, float]]:
    return [*pose.hands, *pose.elbows, *pose.knees, *(foot[:2] for foot in pose.feet)]


@pytest.mark.parametrize("name", ACTIONS)
def test_every_joint_is_believable_all_the_time(name: str) -> None:
    for seed in range(4):
        body = make_body(seed)
        for _ in range(30):
            before = body.update(1 / FPS)
        ACTIONS[name](body)
        for frame in range(25 * FPS):
            if frame == 20 * FPS:  # you come first, whatever she does
                body.set_state(State.LISTENING)
            pose = body.update(1 / FPS)
            check_bones(pose)
            check_joints(pose)
            for old, new in zip(moving_parts(before), moving_parts(pose), strict=True):
                assert math.dist(old, new) < FASTEST, (name, seed, frame, body.place)
            assert abs(pose.lean - before.lean) < 2 and abs(pose.turn - before.turn) < 0.13
            assert abs(pose.hips - before.hips) < 9
            for number in (0, 1):  # an elbow can only change its side when it's straight
                old, new = bend_of(before, number), bend_of(pose, number)
                assert old * new >= 0 or abs(old) + abs(new) < 40
                if not (pose.gadget is Gadget.COFFEE and number == 1):  # she drinks
                    assert not in_head(pose.hands[number]), (name, seed, frame)
            if body.place is Place.GROUND and body.ledge is None:
                for _, y, tilt in pose.feet:
                    assert y + lowest_point(tilt) < 0.3  # not through the floor
            before = pose


@pytest.mark.parametrize("name", ["idle", "talking", "walking", "running", "listening"])
def test_feet_on_the_ground_do_not_slide(name: str) -> None:
    for seed in range(3):
        body = make_body(seed)
        body.update(1 / FPS)
        ACTIONS[name](body)
        stood: dict[int, float] = {}
        for frame in range(20 * FPS):
            pose = body.update(1 / FPS)
            for number, foot in enumerate(body.gait.feet):
                flat = body.place is Place.GROUND and not foot.in_air and abs(foot.tilt) < 0.01
                if not flat or pose.hips < 50:
                    stood.pop(number, None)
                    continue
                spot = body.x + pose.feet[number][0]
                assert abs(spot - stood.setdefault(number, spot)) < 1.0, (name, seed, frame)


def test_walking_legs_are_nearly_straight_while_they_carry_her() -> None:
    body = make_body(1, x=100)
    body.plan = [Step("walk", 1300)]
    straight, bent = [], []
    for frame in range(5 * FPS):
        pose = body.update(1 / FPS)
        if frame < 2 * FPS:
            continue
        for number, side in enumerate((-1, 1)):
            long = math.dist(hips_of(pose, side), pose.feet[number][:2]) / (THIGH + SHIN)
            foot = body.gait.feet[number]
            (bent if foot.in_air else straight).append(long)
    assert sum(straight) / len(straight) > 0.955
    assert min(bent) < 0.88  # and the knee bends while the leg swings


def test_turning_goes_through_the_front_and_takes_steps() -> None:
    body = make_body(1)
    body.plan = [Step("walk", 900), Step("walk", 600)]
    turns = [body.update(1 / FPS).turn for _ in range(8 * FPS)]
    assert max(turns) > 0.97 and min(turns) < -0.97
    assert any(abs(turn) < 0.1 for turn in turns[120:])


# --- talking ---


SENTENCES = (
    "How would you sort a messy row of books, if you could only look at two at a time?",
    "If they stand the wrong way round, you swap them.",
    "Imagine a huge library, with a million books.",
    "Remember: small steps, again and again, never one big jump.",
    "Good night, and thanks for watching.",
)


def names_for(text: str) -> list[str]:
    return [cue.name for cue in plan(word_times(text))]


def test_her_hands_show_what_she_says() -> None:
    assert names_for("Then you swap them.") == ["swap"]
    assert "big" in names_for("It was a huge library.")
    assert names_for("No, never do that.")[0] == "no"
    assert names_for("What would happen?") == ["who knows"]
    assert names_for("Hi.") == ["hello"]
    assert names_for("") == names_for("Fine.") == []
    known = set(GESTURES)
    assert set(MEANING.values()) <= known and set(RANK) <= known


def test_one_movement_for_one_thought_with_breaks_in_between() -> None:
    for text in SENTENCES:
        words = word_times(text)
        cues = plan(words)
        assert len(cues) <= sum(word.pause for word in words) + 2
        for cue in cues:
            assert cue.start < cue.hit < cue.end
        for one, following in pairwise(cues):
            assert following.start - one.end > 0.7 and following.name != one.name


def test_only_one_hand_moves_unless_both_belong_together() -> None:
    for seed in range(3):
        body = make_body(seed)
        body.set_state(State.TALKING)
        resting = frames = 0
        for text in SENTENCES * 2:
            words = word_times(text)
            body.say(text, words[-1].end)
            for _ in range(int((words[-1].end + 0.3) * FPS)):
                pose = body.update(1 / FPS)
                frames += 1
                hands = body._talking
                resting += hands.now is None
                if hands.now and not hands.now.other:
                    # Away from her side: only the leading hand may be raised.
                    other = pose.hands[0 if hands.side > 0 else 1]
                    raised = other[1] < -75 and body.time > 3
                    assert not raised or hands.strength.value < 0.9
        assert 0.2 < resting / frames < 0.7


def test_the_hand_arrives_on_the_word() -> None:
    body = make_body(1)
    body.set_state(State.TALKING)
    body.update(1 / FPS)
    text = "And that is really huge."
    body.say(text, 2.0)
    hit = plan(word_times(text, 2.0))[0].hit
    spread = []
    for _ in range(int(2.2 * FPS)):
        pose = body.update(1 / FPS)
        spread.append(pose.hands[1][0] - pose.hands[0][0])
    there = next(i for i, wide in enumerate(spread) if wide > 0.8 * max(spread))
    assert abs(there / FPS - hit) < 0.3


def test_the_lips_close_for_an_m() -> None:
    speech = Speech(random.Random(1))
    speech.words = word_times("mmm aaa", 1.0)
    heard = []
    for _ in range(FPS):
        speech.update(1 / FPS, True, 0.8)
        heard.append(speech.mouth)
    assert heard[10] == 0 and max(heard) == pytest.approx(0.8)


def test_words_are_spread_over_the_sound() -> None:
    words = word_times("One, two three", 3.0)
    assert words[0].start == 0 and words[-1].end == pytest.approx(3.0)
    assert words[1].start > words[0].end  # a breath at the comma
    assert word_times("") == []
    assert letter_at(words, 99) == ""


def test_the_mouth_follows_a_real_voice() -> None:
    body = make_body(1)
    body.set_state(State.TALKING)
    body.loudness = 0.7
    assert body.update(1 / FPS).mouth == pytest.approx(0.7)
    body.loudness = 0.0
    assert body.update(1 / FPS).mouth == 0


# --- alive, but calm ---


def test_idle_is_alive_calm_and_repeatable() -> None:
    def life(seed: int) -> tuple[list, set, set]:
        body = make_body(seed)
        hands, acts, postures = [], set(), set()
        for _ in range(120 * FPS):
            hands.append(body.update(1 / FPS).hands[1])
            postures.add(body._manners.posture.name)
            if body._manners.act:
                acts.add(body._manners.act.name)
        return hands, acts, postures

    hands, acts, postures = life(4)
    assert len(acts) >= 5 and len(postures) >= 4
    busy = sum(math.dist(a, b) > 1.0 for a, b in pairwise(hands))
    assert busy < 0.35 * len(hands)  # most of the time she just stands there
    assert life(4)[0] == hands  # the same seed gives the same life
    assert life(5)[0] != hands


def test_she_blinks_more_when_she_talks() -> None:
    counts = {}
    for state in (State.IDLE, State.TALKING):
        body = make_body(3)
        body.set_state(state)
        for _ in range(60 * FPS):
            body.update(1 / FPS)
        counts[state] = body._blinks.count
    assert 8 < counts[State.IDLE] < counts[State.TALKING] < 60


# --- the tools below it ---


def test_smooth_arrives_without_going_too_far() -> None:
    value = Smooth(0.0, 10)
    way = [value.move_to(1.0, 1 / FPS) for _ in range(120)]
    assert way == sorted(way) and max(way) <= 1.0 and way[-1] > 0.999


@pytest.mark.parametrize("way", [-1, 1])
def test_angles_bring_the_hand_to_its_goal(way: int) -> None:
    upper, bend = angles_to((21, -101), (30, -65), way)
    assert arm_points((21, -101), upper, bend)[1] == pytest.approx((30, -65), abs=0.01)
    assert bend * way > 0


def test_the_laptop_waits_for_her_lap():
    body = Body(random.Random(5))
    body.next_idea = 1e9
    body.plan.append(Step("sit", seconds=20, gadget=Gadget.LAPTOP))
    sizes = [body.update(1 / 60).gadget_size for _ in range(180)]
    assert max(sizes[:12]) == 0
    assert sizes[-1] > 0.9
