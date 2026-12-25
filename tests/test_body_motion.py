"""Tests for how Vicky moves. Only numbers, no window."""

import math
import random

import pytest

from vicky.body.habits import Gadget, Step
from vicky.body.motion import NAP_AFTER_SECONDS, Body
from vicky.body.posing import WALL_GAP, Place, Spring, State
from vicky.body.skeleton import SHIN, THIGH, bend_joint, take_turn
from vicky.body.world import Box, Ledge, World, ledges_of

FPS = 60
LEDGE = Ledge(key=7, left=500, right=900, height=300)


def make_body(seed: int = 1, ledges: tuple = ()) -> Body:
    """A body in the middle of a screen, without ideas of its own."""
    body = Body(random.Random(seed))
    body.world = World(0, 1400, 800, ledges)
    body.x = 700
    body.next_idea = math.inf
    return body


def run(body: Body, seconds: float) -> list:
    """Let time pass. Returns every pose."""
    return [body.update(1 / FPS) for _ in range(int(seconds * FPS))]


def run_until(body: Body, condition, longest: float = 30) -> None:
    """Let time pass until something is true."""
    for _ in range(int(longest * FPS)):
        body.update(1 / FPS)
        if condition():
            return
    raise AssertionError("it never happened")


def busy_with(body: Body, kind: str) -> bool:
    return body.doing is not None and body.doing.kind == kind


# --- joints and steps ---


def test_spring_overshoots_and_settles() -> None:
    spring = Spring(0.0, stiffness=100, damping=6)
    values = [spring.move_to(1.0, 0.02) for _ in range(300)]
    assert max(values) > 1.05
    assert abs(values[-1] - 1.0) < 0.01


@pytest.mark.parametrize("foot", [(10, 50), (-30, 30), (0, 20), (25, 48)])
def test_bones_keep_their_length(foot) -> None:
    knee = bend_joint((0, 0), foot, THIGH, SHIN, (1, 0))
    assert math.dist((0, 0), knee) == pytest.approx(THIGH)
    assert math.dist(knee, foot) == pytest.approx(SHIN, abs=2)


def test_the_knee_bends_to_the_front() -> None:
    assert bend_joint((0, 0), (0, 40), THIGH, SHIN, (1, 0))[0] > 5
    assert bend_joint((0, 0), (0, 40), THIGH, SHIN, (-1, 0))[0] < -5


def test_a_step_starts_in_front_and_ends_behind() -> None:
    assert take_turn(0.0, 40, 0.6)[:2] == (20, 0)
    assert take_turn(0.5999, 40, 0.6)[0] == pytest.approx(-20, abs=0.1)
    assert take_turn(0.8, 40, 0.6)[1] > 0.9  # high up while it swings forward


@pytest.mark.parametrize("kind", ["walk", "run"])
def test_a_standing_foot_does_not_slide(kind: str) -> None:
    body = make_body()
    body.x = 100
    body.plan = [Step(kind, 1300)]
    run(body, 1.5)  # up to speed, and turned to the side
    worst = 0.0
    before = None
    for _ in range(200):
        pose = body.update(1 / FPS)
        phase = body.gait.phase
        spot = body.x + pose.feet[0][0]  # the left foot stands in the first part of the cycle
        standing = 0.05 < phase < body.gait.standing - 0.05
        if standing and before is not None:
            worst = max(worst, abs(spot - before))
        before = spot if standing else None
    assert worst < 0.3  # pixels per frame; she herself moves 1 to 4


def test_walking_has_one_foot_down_and_running_flies() -> None:
    for kind, both_up in (("walk", False), ("run", True)):
        body = make_body()
        body.x = 100
        body.plan = [Step(kind, 1300)]
        run(body, 1.5)
        in_air = []
        for _ in range(120):
            body.update(1 / FPS)
            in_air.append(body.gait.foot(-1)[1] > 0 and body.gait.foot(1)[1] > 0)
        assert any(in_air) is both_up


def test_she_slows_down_and_stops_where_she_wants() -> None:
    body = make_body()
    body.plan = [Step("run", 1100)]
    run_until(body, lambda: abs(body.vx) > 200)
    run_until(body, lambda: body.doing is None)
    assert abs(body.x - 1100) < 2
    assert body.vx == 0


# --- falling and jumping ---


def test_she_falls_lands_and_bends_her_knees() -> None:
    body = make_body()
    body.drag_to(700, 300)
    run(body, 0.5)
    assert body.height == 300  # she stays where you hold her
    body.let_go()
    poses = run(body, 2)
    assert body.place is Place.GROUND and body.height == 0
    assert min(pose.hips for pose in poses) < 48
    assert 58 < poses[-1].hips < 62  # and she stands again


def test_a_long_pause_does_not_break_anything() -> None:
    body = make_body()
    body.hop()
    body.update(30.0)  # the computer was asleep
    run(body, 2)
    assert body.height == 0


def test_a_jump_lands_exactly_on_the_goal() -> None:
    body = make_body(ledges=(LEDGE,))
    body.x = 450
    body.plan = [Step("jump", 600, LEDGE.height)]
    run_until(body, lambda: body.ledge == 7)
    assert abs(body.x - 600) < 8
    assert body.height == LEDGE.height


def test_a_throw_against_the_wall_ends_in_a_grip() -> None:
    body = make_body()
    body.drag_to(1200, 300)
    for step in range(8):
        body.drag_to(1200 + step * 15, 300)
        body.update(1 / FPS)
    body.let_go()
    run_until(body, lambda: body.place is Place.WALL, 2)
    run_until(body, lambda: body.place is Place.GROUND)


# --- climbing and gadgets ---


def test_she_climbs_and_her_hands_hold_on() -> None:
    body = make_body()
    body.x = 1300
    body.plan = [Step("walk", 1400), Step("grab", 1), Step("climb", height=400)]
    run_until(body, lambda: busy_with(body, "climb") and body.doing_for > 0.6)
    assert body.x == 1400 - WALL_GAP
    before = None
    for _ in range(100):
        pose = body.update(1 / FPS)
        holding = 0.05 < body.climbed % 1 < 0.55  # the right hand
        spot = body.height - pose.hands[1][1] - (60 - pose.hips)
        if holding and before is not None:
            assert abs(spot - before) < 1.0
        before = spot if holding else None


def test_the_ceiling_with_magnet_boots() -> None:
    body = make_body()
    body.use(Gadget.BOOTS)
    run_until(body, lambda: body.place is Place.CEILING)
    assert abs(body.angle) == pytest.approx(180)
    assert body.head()[1] < body.world.top - 200  # she hangs down from it
    run_until(body, lambda: body.place is Place.GROUND, 60)
    assert body.angle == 0


@pytest.mark.parametrize("gadget", list(Gadget))
def test_every_gadget_is_used_and_put_away(gadget: Gadget) -> None:
    if gadget is Gadget.TABLET:
        pytest.skip("only while thinking")
    body = make_body()
    body.use(gadget)
    run_until(body, lambda: body.gadget is gadget, 60)
    run_until(body, lambda: body.gadget is None and body.place is Place.GROUND, 60)


def test_the_grapple_pulls_her_up() -> None:
    body = make_body()
    body.plan = [Step("grapple", 850, seconds=5)]
    run_until(body, lambda: body.place is Place.ROPE)
    run_until(body, lambda: body.height > 300)
    hand, hook = body.rope_ends()
    assert hook == (850, 800)
    assert math.dist(hand, hook) < 400


# --- ledges ---


def test_only_the_visible_part_of_a_window_is_a_ledge() -> None:
    back = Box(1, 100, 900, 100, 400)
    front = Box(2, 300, 500, 50, 450)
    ledges = ledges_of([front, back], 0, 1400, 800)
    assert Ledge(2, 300, 500, 450) in ledges
    assert Ledge(1, 100, 300, 400) in ledges and Ledge(1, 500, 900, 400) in ledges
    assert len(ledges) == 3


def test_windows_without_space_are_no_ledges() -> None:
    full_screen = Box(1, 0, 1400, 0, 800)
    narrow = Box(2, 0, 60, 0, 300)
    assert ledges_of([narrow, full_screen], 0, 1400, 800) == ()


def test_she_rides_along_and_falls_when_the_window_closes() -> None:
    body = make_body(ledges=(LEDGE,))
    body.ledge, body.height = 7, 300
    body.world = World(0, 1400, 800, (Ledge(7, 520, 920, 340),))
    body.update(1 / FPS)
    assert body.height == 340
    body.world = World(0, 1400, 800)
    run_until(body, lambda: body.place is Place.AIR, 1)
    run_until(body, lambda: body.place is Place.GROUND)
    assert body.height == 0


def test_stepping_off_a_ledge_goes_down_at_once() -> None:
    body = make_body(ledges=(LEDGE,))
    body.ledge, body.height = 7, 300
    body.plan = [Step("off")]
    run(body, 1.2)
    assert body.place is Place.GROUND and body.height == 0


def test_a_cancelled_grapple_leaves_no_rope() -> None:
    body = make_body()
    body.plan = [Step("grapple", 850, seconds=5)]
    run_until(body, lambda: body.rope is not None)
    body.set_state(State.LISTENING)
    assert body.rope is None


# --- you come first ---


def test_she_keeps_her_laptop_open_while_she_works_for_you() -> None:
    body = make_body()
    body.tool = Gadget.LAPTOP
    body.set_state(State.THINKING)
    run(body, 1)
    body.set_state(State.TALKING)
    pose = run(body, 1)[-1]
    assert pose.gadget is Gadget.LAPTOP and pose.hips < 20
    body.set_state(State.LISTENING)
    assert body.gadget is None and body.tool is None


@pytest.mark.parametrize("wish", ["climb", "ceiling", "sit", "stroll", "run", "nap"])
def test_she_does_what_you_ask(wish: str) -> None:
    body = make_body()
    body.do(wish)
    assert body.plan or body.state is State.SLEEPING
    run(body, 60)


def test_she_stops_walking_to_listen() -> None:
    body = make_body()
    body.plan = [Step("walk", 1200)]
    run(body, 1)
    body.set_state(State.LISTENING)
    run(body, 1)
    x = body.x
    run(body, 30)
    assert body.x == x


@pytest.mark.parametrize("name", ["ceiling", "grapple", "board", "climb"])
def test_she_comes_down_to_talk(name: str) -> None:
    body = make_body()
    body.plan = {
        "climb": [Step("walk", 1400), Step("grab", 1), Step("climb", height=550)],
        "board": [Step("board"), Step("fly", 700, 550), Step("land", 700)],
    }.get(name) or body.habits.plan(name, body)
    run_until(body, lambda: body.height > 480)
    body.set_state(State.LISTENING)
    run(body, 2.5)
    assert body.height < 450
    assert body.place in (Place.GROUND, Place.WALL)


def test_she_stands_still_when_moving_is_off() -> None:
    body = make_body()
    body.may_walk = False
    body.next_idea = 0
    run(body, 120)
    assert body.x == 700 and body.height == 0


def test_she_dozes_off_and_wakes_up() -> None:
    body = make_body()
    pose = run(body, NAP_AFTER_SECONDS + 2)[-1]
    assert body.state is State.SLEEPING
    assert pose.eyes == 0
    assert pose.hips < 20  # she sat down
    body.touch()
    assert body.state is State.IDLE


def test_only_talking_moves_the_mouth() -> None:
    body = make_body()
    assert all(pose.mouth == 0 for pose in run(body, 2))
    body.set_state(State.TALKING)
    assert max(pose.mouth for pose in run(body, 2)) > 0.5


def test_the_lights_take_turns_while_thinking() -> None:
    body = make_body()
    body.set_state(State.THINKING)
    poses = run(body, 3)
    assert any(pose.glow_left > 0.9 and pose.glow_right < 0.1 for pose in poses)
    assert any(pose.glow_right > 0.9 and pose.glow_left < 0.1 for pose in poses)


def test_loose_things_trail_behind_when_she_moves() -> None:
    body = make_body()
    for step in range(20):
        body.drag_to(100 + step * 40, 200)
        pose = body.update(0.02)
    assert pose.swing < -10  # moving right, so hair and strings hang to the left
    body.let_go()
    run(body, 0.1)
    body.cancel_plan()


# --- her own life ---


def test_being_tired_makes_her_rest() -> None:
    body = make_body()
    body.habits.energy, body.habits.restless = 1.0, 1.0
    lively = body.habits.scores(body)
    body.habits.energy = 0.05
    tired = body.habits.scores(body)
    assert lively["climb"] > lively["sit"]
    assert tired["climb"] < tired["sit"]


def test_what_she_just_did_is_less_interesting() -> None:
    body = make_body()
    before = body.habits.scores(body)["stroll"]
    body.habits.last["stroll"] = body.time
    assert body.habits.scores(body)["stroll"] < before / 5


@pytest.mark.parametrize("seed", range(6))
def test_ten_minutes_of_her_life(seed: int) -> None:
    """She does many different things, stays on the screen, and never gets stuck."""
    body = make_body(seed, ledges=(LEDGE, Ledge(8, 950, 1250, 480)))
    body.next_idea = 0
    places, in_air = set(), 0.0
    for _ in range(10 * 60 * FPS):
        pose = body.update(1 / FPS)
        body.quiet_for = 0  # keep her awake
        places.add(body.place)
        in_air = in_air + 1 / FPS if body.place is Place.AIR else 0.0
        x, height = body.middle()
        assert 0 <= x <= 1400 and 0 <= height <= 800
        assert in_air < 8
        assert math.dist(pose.feet[0][:2], (0, -pose.hips)) < 62
    assert len(body.habits.last) >= 7
    assert len(places) >= 5
