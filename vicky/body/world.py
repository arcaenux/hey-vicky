"""The space Vicky lives in: the edges of the screen, and ledges to stand on.

Heights count upwards from the floor (the top of the taskbar), because "up is more" is
easier to think with than screen coordinates, where y grows downwards.
"""

from dataclasses import dataclass

HEADROOM = 225.0  # she needs this much space above a ledge to stand on it
NARROWEST = 110.0  # a ledge must be at least this wide


@dataclass(frozen=True)
class Ledge:
    """Something to stand on: the visible part of the top edge of a window."""

    key: int  # which window it belongs to, so she can ride along when it moves
    left: float
    right: float
    height: float


@dataclass(frozen=True)
class World:
    """Everything she can stand on, climb or hang from."""

    left: float = 0.0
    right: float = 1000.0
    top: float = 700.0  # height of the upper screen edge above the floor
    ledges: tuple[Ledge, ...] = ()

    def find(self, key: int | None, x: float) -> Ledge | None:
        """The ledge of this window at position x, if it's still there."""
        for ledge in self.ledges:
            if ledge.key == key and ledge.left - 12 <= x <= ledge.right + 12:
                return ledge
        return None

    def landing(self, x: float, before: float, after: float) -> Ledge | None:
        """The first ledge she meets when falling from one height to another."""
        met = [
            ledge
            for ledge in self.ledges
            if ledge.left <= x <= ledge.right and after <= ledge.height < before
        ]
        return max(met, key=lambda ledge: ledge.height, default=None)


@dataclass(frozen=True)
class Box:
    """A window on the screen, in heights above the floor. We know no more about it."""

    key: int
    left: float
    right: float
    bottom: float
    top: float


def ledges_of(boxes: list[Box], left: float, right: float, top: float) -> tuple[Ledge, ...]:
    """Turn windows into ledges. `boxes` goes from the front window to the back one.

    A part of an edge that is covered by a window in front can't be stood on.
    """
    ledges = []
    for number, box in enumerate(boxes):
        if not 60 < box.top < top - HEADROOM:
            continue
        free = [(max(left, box.left), min(right, box.right))]
        for front in boxes[:number]:
            # Something in front matters if it covers the edge or the space above it.
            if front.bottom < box.top + 60 and front.top > box.top - 5:
                free = [
                    part
                    for start, end in free
                    for part in ((start, min(end, front.left)), (max(start, front.right), end))
                    if part[1] - part[0] >= NARROWEST
                ]
        ledges += [Ledge(box.key, a, b, box.top) for a, b in free if b - a >= NARROWEST]
    return tuple(ledges)
