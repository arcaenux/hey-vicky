"""Where Vicky goes: walking, climbing, jumping, swinging and flying.

There is no drawing and no window here, only numbers. That makes this file
easy to test, and the same movement could drive a different body later.
Every frame, `Body.update()` moves time forward a little and returns a `Pose`
(see `posing.py`): a list of numbers that says where every part is right now.

Two kinds of coordinates are used:
- Places on the screen: x to the right, `height` upwards from the floor.
- Parts of her body: like the drawing, (0, 0) is between her feet and up is negative.
"""

import math
import random

from vicky.body.gait import Gait
from vicky.body.habits import Gadget, Habits, Step
from vicky.body.posing import ROPE_HAND, WALL_GAP, Place, Pose, Posing, State
from vicky.body.skeleton import Point
from vicky.body.world import World

GRAVITY = 2400.0  # how fast she speeds up while falling, in pixels per second, per second
WALK_SPEED = 68.0  # pixels per second
RUN_SPEED = 215.0
CLIMB_SPEED = 72.0
FLY_SPEED = 270.0
GLIDE_SPEED = 135.0  # falling under the umbrella
NAP_AFTER_SECONDS = 300.0  # she dozes off when nothing happens for 5 minutes
LONGEST_STEP = 0.05  # if the computer hangs for a moment, don't jump ahead

MIDDLE = 95.0  # from her feet to the middle of her body; she turns around this point
TALL = 205.0
TALKING_ROOM = 370.0  # space she needs above her feet for herself and the bubble


def approach(value: float, target: float, step: float) -> float:
    """Move a number towards a target, but never past it."""
    return min(target, value + step) if value < target else max(target, value - step)


def body_axis(angle: float) -> Point:
    """The direction from her feet to her head on the screen, for this angle."""
    turned = math.radians(angle)
    return math.sin(turned), math.cos(turned)


class Body(Posing):
    """Vicky's position, state and movement. `Posing` adds how her limbs follow."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()  # tests pass one with a fixed seed
        self.world = World()
        self.state = State.IDLE
        self.may_walk = True
        self.habits = Habits(self.rng)

        # Where she is.
        self.place = Place.GROUND
        self.x = 0.0  # her feet
        self.height = 0.0
        self.angle = 0.0
        self.vx = 0.0  # speed in pixels per second
        self.vy = 0.0  # + = up
        self.ledge: int | None = None  # the window she stands on; None = the floor
        self._left: int | None = None  # the ledge she just stepped off
        self.wall = 1  # which wall she climbs: -1 = left, 1 = right
        self.held = False  # True while you drag her
        self.rope: Point | None = None  # where the grapple is attached
        self.rope_out = 0.0  # 0-1, how far the hook has flown
        self._rope_length = 0.0
        self._rope_angle = 0.0
        self._rope_speed = 0.0
        self._flip: tuple | None = None

        # What she is up to.
        self.plan: list[Step] = []
        self.doing: Step | None = None
        self.doing_for = 0.0
        self.gadget: Gadget | None = None
        self.tool: Gadget | None = None  # what she works with while she answers you

        self.time = 0.0
        self.quiet_for = 0.0  # seconds since you did something with her
        self.happy_until = 0.0
        self.mic = "off"  # "off", "on" (she may hear you) or "open" (she hears you now)
        self.loudness: float | None = None  # her voice, 0 to 1; None = no sound
        self.next_blink = 2.0
        self.next_idea = 5.0
        self.heading = 0  # -1 or 1 while she goes somewhere, 0 = facing you
        self.gait = Gait()
        self.climbed = 0.0  # phase of the climbing cycle
        self.speed_x = 0.0  # smoothed speed, used to make things trail behind
        self.speed_y = 0.0
        self._last_middle = (0.0, MIDDLE)
        self._make_springs()

    # --- things that happen to her ---

    def touch(self) -> None:
        """Something happened: she isn't bored, and wakes up if she was asleep."""
        self.quiet_for = 0.0
        if self.state is State.SLEEPING:
            self.state = State.IDLE
            self.hop(260)

    def set_state(self, state: State) -> None:
        """Change what she is doing. She drops her own plans, because you come first."""
        self.touch()
        self.state = state
        self.cancel_plan()
        if state not in (State.THINKING, State.TALKING):
            self.tool = None  # the job is done

    def cancel_plan(self) -> None:
        """Stop what she is doing, wherever she is."""
        self.plan.clear()
        self._next_step()
        self.heading = 0
        self.rope = None
        if self.gadget is not Gadget.UMBRELLA:
            self.gadget = None
        if self.place in (Place.BOARD, Place.ROPE, Place.CEILING) or self._flip:
            self._fall()

    def do(self, wish: Gadget | str) -> None:
        """You asked her for something: a gadget, or an activity such as "climb"."""
        if isinstance(wish, Gadget):
            self.use(wish)
        elif wish == "nap":
            self.nap()
        else:
            self._get_ready()
            self.plan = self.habits.plan(wish, self)

    def _get_ready(self) -> None:
        """Drop everything for something new."""
        self.touch()
        self.state = State.IDLE
        self.cancel_plan()

    def use(self, gadget: Gadget) -> None:
        """Use one of her gadgets now."""
        self._get_ready()
        name = {
            Gadget.BOOTS: "ceiling",
            Gadget.GRAPPLE: "grapple",
            Gadget.BOARD: "board",
            Gadget.UMBRELLA: "grapple",  # she needs some height first
        }.get(gadget, gadget.value)
        self.plan = self.habits.plan(name, self)
        if gadget is Gadget.UMBRELLA:
            self.plan = [*self.plan[:-1], Step("glide")]

    def nap(self) -> None:
        """Go to sleep now. From a wall or the ceiling she comes down first."""
        self.cancel_plan()
        self.state = State.SLEEPING
        if self.place is Place.WALL:
            self._fall(-self.wall * 90)

    def cheer(self, seconds: float = 2.0) -> None:
        """Be happy for a moment."""
        self.touch()
        self.happy_until = self.time + seconds
        self.hop()

    def hop(self, strength: float = 420.0) -> None:
        """A little jump, if she is standing."""
        if self.place is Place.GROUND and not self.held and self.doing is None:
            self.place = Place.AIR
            self.vx, self.vy = 0.0, strength

    def drag_to(self, x: float, height: float) -> None:
        """You are holding her here."""
        if not self.held:
            self.cancel_plan()
            self.gadget = None
        self.held = True
        self.place = Place.AIR
        self.ledge = None
        self.x = self._inside(x)
        self.height = max(0.0, height)
        self.vx = self.vy = 0.0

    def let_go(self) -> None:
        """You released her: she keeps the speed of your hand, and gravity does the rest."""
        self.held = False
        self.quiet_for = 0.0
        self.vx = max(-1300.0, min(1300.0, self.speed_x * 0.8))
        self.vy = max(-600.0, min(900.0, self.speed_y * 0.8))

    @property
    def resting(self) -> bool:
        """True when nothing moves, so the window may draw less often."""
        still = self.doing is None or self.doing.kind in ("wait", "sit", "hang")
        return self.place in (Place.GROUND, Place.WALL) and still and not self.held

    def middle(self) -> Point:
        """The middle of her body on the screen."""
        up_x, up_y = body_axis(self.angle)
        return self.x + MIDDLE * up_x, self.height + MIDDLE * up_y

    def head(self) -> Point:
        """The top of her head on the screen."""
        up_x, up_y = body_axis(self.angle)
        return self.x + 212 * up_x, self.height + 212 * up_y

    def rope_ends(self) -> tuple[Point, Point] | None:
        """From her hand to the hook, or None if the grapple isn't out."""
        if self.rope is None:
            return None
        hand = self._hand_on_screen()
        out = self.rope_out
        hook = tuple(a + (b - a) * out for a, b in zip(hand, self.rope, strict=True))
        return hand, hook

    def room_to_walk(self) -> tuple[float, float]:
        """The furthest she can go to both sides on what she stands on."""
        ledge = self.world.find(self.ledge, self.x)
        if self.ledge is not None and ledge:
            return ledge.left + 22, ledge.right - 22
        return self.world.left + WALL_GAP, self.world.right - WALL_GAP

    # --- one frame ---

    def update(self, dt: float, look_x: float = 0.0, look_y: float = 0.0) -> Pose:
        """Move time forward by `dt` seconds. `look_x/y` says where the pointer is (-1 to 1)."""
        dt = min(dt, LONGEST_STEP)
        self.time += dt
        self._follow_habits(dt)
        self._stay_on_ledge()
        self._make_room_to_talk()
        if self.tool and self.gadget is None and self.place is Place.GROUND and not self.held:
            self.gadget = self.tool  # as soon as she stands, she gets to work
        if not self.held:
            self._run_plan(dt)
            if self.place is Place.AIR and not self._flip:
                self._fly_through_air(dt)
        elif self.angle:
            self._turn_upright(dt)
        middle = self.middle()
        if dt > 0:
            # Smooth the speed a little, because the mouse moves in jumps.
            smooth = min(1.0, dt * 14)
            self.speed_x += ((middle[0] - self._last_middle[0]) / dt - self.speed_x) * smooth
            self.speed_y += ((middle[1] - self._last_middle[1]) / dt - self.speed_y) * smooth
        self._last_middle = middle
        return self._pose(dt, look_x, look_y)

    def _follow_habits(self, dt: float) -> None:
        """When nobody needs her: do what she feels like, or fall asleep."""
        moving = not self.resting
        self.habits.pass_time(dt, moving)
        if self.state is not State.IDLE or self.held:
            return
        self.quiet_for += dt
        if self.doing or self.plan or self.place is not Place.GROUND:
            return
        if self.quiet_for > NAP_AFTER_SECONDS:
            self.nap()
        elif self.time > self.next_idea:
            self.next_idea = self.time + self.rng.uniform(4, 11)
            self.plan = self.habits.choose(self)

    def _stay_on_ledge(self) -> None:
        """Ride along with the window she stands on, or fall when it's gone."""
        if self.ledge is None or self.place is not Place.GROUND:
            return
        ledge = self.world.find(self.ledge, self.x)
        if ledge is None:
            self.cancel_plan()
            self._fall()
        else:
            self.height = ledge.height

    def _make_room_to_talk(self) -> None:
        """High up there's no space for the bubble, so she comes down to talk."""
        settled = self.place in (Place.GROUND, Place.WALL) and not self.held
        busy = self.state in (State.LISTENING, State.THINKING, State.TALKING)
        if busy and settled and self.height > max(0.0, self.world.top - TALKING_ROOM):
            self._fall(-self.wall * 120 if self.place is Place.WALL else 0)

    # --- carrying out a plan ---

    def _next_step(self) -> None:
        self.doing = None
        self.doing_for = 0.0

    def _run_plan(self, dt: float) -> None:
        """Do the current step. When it's finished, the next frame starts the next one."""
        landed = self.place is not Place.AIR  # in the air she has to wait
        stands = self._sit.value < 0.06 or not self.plan or self.plan[0].kind == "sit"
        if self.doing is None and self.plan and landed and stands:  # first she gets up
            self.doing = self.plan.pop(0)
            self.doing_for = 0.0
            self.gadget = self.doing.gadget
        if self.doing is None:
            if self.place is Place.GROUND:
                self._walk_out(dt)
            return
        self.doing_for += dt
        work = getattr(self, f"_do_{self.doing.kind}")
        if work(self.doing, dt):
            self._next_step()
            if not self.plan:
                self.heading = 0
                if self.gadget is not Gadget.UMBRELLA:
                    self.gadget = None

    def _walk_out(self, dt: float) -> None:
        """Nobody can stop at once: she needs a step or two to stand still."""
        self.vx = approach(self.vx, 0, 480 * dt)
        if abs(self.vx) < 12:
            self.vx = 0.0
        low, high = self.room_to_walk()
        x = max(min(low, self.x), min(max(high, self.x), self.x + self.vx * dt))
        if x != self.x:
            self.gait.move(x - self.x, abs(self.vx))
            self.x = x

    def _do_walk(self, step: Step, dt: float, speed: float = WALK_SPEED) -> bool:
        if self.place is Place.CEILING:
            low, high = self.world.left + 110, self.world.right - 110
            self.gadget = Gadget.BOOTS
        else:
            low, high = self.room_to_walk()
        way = max(low, min(high, step.x)) - self.x
        if abs(way) < 1.5 or self.place not in (Place.GROUND, Place.CEILING):
            self.vx = 0.0
            return True
        self.heading = 1 if way > 0 else -1
        # Slow down in time: this is the highest speed from which she can still stop.
        brake = 170 if speed < 100 else 420
        fastest = min(speed, math.sqrt(2 * brake * abs(way)) + 6)
        # First she turns, then she goes. Nobody walks sideways.
        upside_down = -1 if self.place is Place.CEILING else 1
        if self._turn.value * self.heading * upside_down < 0.35:
            fastest = 0.0
        push = 260 if speed < 100 else 520
        if fastest < abs(self.vx) or fastest == 0:
            push = 900
        self.vx = approach(self.vx, self.heading * fastest, push * dt)
        move = min(abs(self.vx * dt), abs(way)) * (1 if self.vx > 0 else -1)
        if self.vx:
            self.x += move
            self.gait.move(move * upside_down, abs(self.vx))
        return False

    def _do_run(self, step: Step, dt: float) -> bool:
        return self._do_walk(step, dt, RUN_SPEED)

    def _do_wait(self, step: Step, dt: float) -> bool:
        self.heading = 0
        self.vx = 0.0
        return self.doing_for > step.seconds

    def _do_sit(self, step: Step, dt: float) -> bool:
        return self._do_wait(step, dt)

    def _do_grab(self, step: Step, dt: float) -> bool:
        """From the floor to the wall."""
        self.wall = 1 if step.x > 0 else -1
        self.heading = self.wall
        edge = self.world.right if self.wall > 0 else self.world.left
        self.x = approach(self.x, edge - self.wall * WALL_GAP, 200 * dt)
        if self.doing_for < 0.25:
            return False
        self.x = edge - self.wall * WALL_GAP
        self.place, self.ledge, self.vx = Place.WALL, None, 0.0
        return True

    def _do_climb(self, step: Step, dt: float) -> bool:
        if self.place is not Place.WALL:
            return True
        self.heading = self.wall
        goal = max(10.0, min(self.world.top - 235, step.height))
        # Climbing goes in pulls: fast while the arms pull, slower while they reach.
        speed = CLIMB_SPEED * (1 + 0.45 * math.sin(4 * math.pi * self.climbed))
        before = self.height
        self.height = approach(self.height, goal, speed * dt)
        self.climbed += (self.height - before) / 50
        return self.height == goal

    def _do_hang(self, step: Step, dt: float) -> bool:
        return self.doing_for > step.seconds or self.place is not Place.WALL

    def _do_push_off(self, step: Step, dt: float) -> bool:
        """Jump away from the wall."""
        if self.doing_for < 0.22:  # first a crouch against the wall
            return False
        self.place = Place.AIR
        self.heading = -self.wall
        self.vx, self.vy = -self.wall * step.x, 420.0
        return True

    def _do_off(self, step: Step, dt: float) -> bool:
        """Step off a ledge."""
        if self.place is Place.GROUND and self.ledge is not None:
            self._fall(self.rng.choice((-60, 60)), 260)
            return False
        return self.place is Place.GROUND

    def _do_drop(self, step: Step, dt: float) -> bool:
        self.rope = None
        self._fall()
        return True

    def _do_glide(self, step: Step, dt: float) -> bool:
        self._do_drop(step, dt)
        self.gadget = Gadget.UMBRELLA
        return True

    def _do_jump(self, step: Step, dt: float) -> bool:
        """Jump so that she lands exactly at the goal."""
        if self.place is Place.AIR:
            return False  # on her way
        if self.vy or self.doing_for > 3:  # landed
            self.vy = 0.0
            return True
        self.heading = 1 if step.x > self.x else -1
        if self.doing_for < 0.17:  # animators call this anticipation: down before up
            return False
        # The highest point is a bit above the goal. The rest follows from gravity.
        peak = max(self.height, step.height) + 65
        self.vy = math.sqrt(2 * GRAVITY * (peak - self.height))
        fall = math.sqrt(2 * (peak - step.height) / GRAVITY)
        self.vx = (step.x - self.x) / (self.vy / GRAVITY + fall)
        self.place, self.ledge = Place.AIR, None
        return False

    def _do_flip(self, step: Step, dt: float) -> bool:
        """A somersault from the wall to the ceiling. The magnet boots catch her."""
        self.gadget = Gadget.BOOTS
        if self._flip is None:
            self.place = Place.AIR
            self._flip = self.middle()
        u = min(1.0, self.doing_for / 0.55)
        smooth = u * u * (3 - 2 * u)
        start, end = self._flip, (step.x, self.world.top - MIDDLE)
        # The middle of her body swings a bit lower on the way, or she'd hit the edge.
        x = start[0] + (end[0] - start[0]) * smooth
        y = start[1] + (end[1] - start[1]) * smooth - 28 * math.sin(math.pi * u)
        self._stand_at((x, y), -self.wall * 180 * smooth)
        if u < 1:
            return False
        self._flip = None
        self.place, self.height, self.vx = Place.CEILING, self.world.top, 0.0
        return True

    def _do_grapple(self, step: Step, dt: float) -> bool:
        """Shoot a hook at the ceiling, get pulled up, and swing."""
        self.gadget = Gadget.GRAPPLE
        self.heading = 1 if step.x > self.x else -1
        if self.rope is None:
            self.rope, self.rope_out = (step.x, self.world.top), 0.0
        if self.place is not Place.ROPE:
            self.rope_out = min(1.0, max(0.0, self.doing_for - 0.25) / 0.22)
            if self.rope_out < 1:
                return False
            hand = self._hand_on_screen()
            dx, dy = hand[0] - self.rope[0], self.rope[1] - hand[1]
            self._rope_length = math.hypot(dx, dy)
            self._rope_angle = math.atan2(dx, dy)
            self._rope_speed = 0.0
            self.place, self.ledge = Place.ROPE, None
            self.doing_for = 1.0
        # A pendulum: gravity always pulls it back to the lowest point.
        self._rope_speed -= 900 / self._rope_length * math.sin(self._rope_angle) * dt
        self._rope_speed *= 1 - 0.12 * dt
        self._rope_angle += self._rope_speed * dt
        shortest = min(170.0, self.world.top * 0.35)
        winding = 330 * min(1.0, (self.doing_for - 1) * 2.5)  # the motor starts softly
        self._rope_length = max(shortest, self._rope_length - winding * dt)
        self.angle = -math.degrees(self._rope_angle) * 0.6
        hand = (
            self.rope[0] + self._rope_length * math.sin(self._rope_angle),
            self.rope[1] - self._rope_length * math.cos(self._rope_angle),
        )
        now = self._hand_on_screen()
        x, height = self.x + hand[0] - now[0], self.height + hand[1] - now[1]
        self.vx, self.vy = (x - self.x) / max(dt, 1e-3), (height - self.height) / max(dt, 1e-3)
        self.x, self.height = x, max(0.0, height)
        return self.doing_for > 1 + step.seconds

    def _hand_on_screen(self) -> Point:
        """Where the hand with the grapple is."""
        up_x, up_y = body_axis(self.angle)
        side, up = ROPE_HAND[0], -ROPE_HAND[1]
        return self.x + side * up_y + up * up_x, self.height - side * up_x + up * up_y

    def _do_board(self, step: Step, dt: float) -> bool:
        """Put the hoverboard down and step on it."""
        self.gadget = Gadget.BOARD
        if self.doing_for < 0.5:
            return False
        self.place, self.ledge = Place.BOARD, None
        return True

    def _do_fly(self, step: Step, dt: float, land: bool = False) -> bool:
        """Steer the hoverboard to a point."""
        self.gadget = Gadget.BOARD
        dx, dy = step.x - self.x, step.height - self.height
        distance = math.hypot(dx, dy)
        if abs(dx) > 25:
            self.heading = 1 if dx > 0 else -1
        speed = min(FLY_SPEED, distance * 2.2 + 25)
        push = 420 * dt
        self.vx = approach(self.vx, dx / max(distance, 1) * speed, push)
        self.vy = approach(self.vy, dy / max(distance, 1) * speed, push)
        self.x = self._inside(self.x + self.vx * dt)
        self.height = max(0.0, min(self.world.top - TALL - 20, self.height + self.vy * dt))
        return distance < (4 if land else 45) or self.doing_for > 12

    def _do_land(self, step: Step, dt: float) -> bool:
        if not self._do_fly(Step("fly", step.x, 0.0), dt, land=True):
            return False
        self.height = self.vx = self.vy = 0.0
        self.place = Place.GROUND
        return True

    # --- falling ---

    def _fall(self, push: float = 0.0, up: float = 0.0) -> None:
        """Let go of whatever holds her."""
        if self.place in (Place.GROUND, Place.WALL, Place.CEILING):
            self.vx, self.vy = push, up
        self.rope = None
        self._flip = None
        self._left = self.ledge  # she must not land on it again right away
        self.ledge = None
        self.place = Place.AIR
        self.gadget = None
        # From high up, the umbrella makes a nicer landing. Not when you're waiting.
        if self.state is State.IDLE and self.height > 330 and self.rng.random() < 0.7:
            self.gadget = Gadget.UMBRELLA

    def _stand_at(self, middle: Point, angle: float) -> None:
        """Place her with the middle of her body here, turned by this angle."""
        up_x, up_y = body_axis(angle)
        self.angle = angle
        self.x, self.height = middle[0] - MIDDLE * up_x, middle[1] - MIDDLE * up_y

    def _turn_upright(self, dt: float) -> None:
        """In the air she turns back onto her feet, around the middle of her body."""
        self._stand_at(self.middle(), approach(self.angle, 0.0, 520 * dt))

    def _fly_through_air(self, dt: float) -> None:
        before = self.height
        if self.angle:
            self._turn_upright(dt)
            before = max(before, self.height)
        gliding = self.gadget is Gadget.UMBRELLA and self.vy < 0 and self.angle == 0
        self.vy -= GRAVITY * dt
        if gliding:
            self.vy = max(self.vy, min(-GLIDE_SPEED, self.vy + (GRAVITY + 1500) * dt))
            self.vx = approach(self.vx, 55 * math.sin(self.time * 1.7), 260 * dt)
        self.x += self.vx * dt
        self.height += self.vy * dt
        self._meet_wall()
        ledge = self.world.landing(self.x, before, self.height) if self.vy < 0 else None
        if ledge and ledge.key == self._left:
            ledge = None
        ground = ledge.height if ledge else 0.0
        if self.vy < 0 and self.height <= ground and (self.angle == 0 or not ledge):
            self._land(ledge.key if ledge else None, ground)

    def _meet_wall(self) -> None:
        """At the edge of the screen she stops. With enough speed, she grabs hold."""
        low, high = self.world.left + WALL_GAP, self.world.right - WALL_GAP
        if low <= self.x <= high:
            return
        side = -1 if self.x < low else 1
        fast = self.vx * side > 260 and self.height > 60 and self.angle == 0
        self.x = max(low, min(high, self.x))
        self.vx = 0.0
        if fast and self.state is State.IDLE and self.height < self.world.top - TALL:
            self.place, self.wall, self.vy = Place.WALL, side, 0.0
            self.gadget = None
            self.plan = [Step("hang", seconds=1.2), Step("push_off", x=240)]
            self._next_step()

    def _land(self, ledge: int | None, height: float) -> None:
        """Landing: the faster she fell, the deeper she bends her knees."""
        hard = min(1.0, -self.vy / 1300)
        self._crouch.speed += 540 * hard
        self._squash.speed -= 5.5 * hard
        self.place, self.ledge, self._left = Place.GROUND, ledge, None
        self.height, self.angle = height, 0.0
        self.vx = 0.0
        if self.doing is None or self.doing.kind != "jump":
            self.vy = 0.0
            self.heading = 0
            self.gadget = None

    def _inside(self, x: float) -> float:
        """Keep a position between the edges of the screen."""
        return max(self.world.left + WALL_GAP, min(self.world.right - WALL_GAP, x))
