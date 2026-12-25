"""Vicky on your desktop: her window, your mouse, and what happens in every frame.

`motion.py` says where everything is, `drawing.py` paints it, `bubble.py` holds the words,
`worker.py` does the thinking, `voice/speaker.py` speaks and `voice/listener.py` hears you.

The window has many jobs, so they are spread over files: `menu.py`, `ears.py` and
`conversation.py`. Here they come together in one class.
"""

import math
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from vicky.body.bubble import Bubble
from vicky.body.conversation import FILL_AFTER, THINKING, Conversation
from vicky.body.drawing import draw_shadow, draw_vicky, wear
from vicky.body.ears import Ears
from vicky.body.habits import Gadget
from vicky.body.menu import LOOK_AROUND_MS, Menu
from vicky.body.motion import MIDDLE, Body
from vicky.body.other_windows import SUPPORTED, window_rects
from vicky.body.posing import Place, State
from vicky.body.rope import RopeWindow
from vicky.body.worker import Mind
from vicky.body.world import Box, World, ledges_of
from vicky.persona import DEFAULT_LANGUAGE
from vicky.settings import Settings
from vicky.voice.listener import Listener
from vicky.voice.sentences import SentenceCutter
from vicky.voice.speaker import Speaker

# Size of her window. The space around her is needed for raised hands, the umbrella,
# the drone and somersaults.
# The middle of her body is always in the middle of the window, however she is turned.
WINDOW = 330

CLICK_DISTANCE = 6  # moving the mouse less than this is a click, not a drag
STROKES_TO_CHEER = 420  # pixels of stroking over her head that make her happy
REMINDERS_MS = 5000  # how often she checks the clock


class VickyWindow(Menu, Ears, Conversation, QWidget):
    """The small see-through window she lives in."""

    # The speaker works on other threads. Signals bring its reports safely to this one.
    sentence_started = Signal(int, str, float)
    speech_finished = Signal(int)
    voice_news = Signal(str, int)
    heard = Signal(str, bool)
    ears_news = Signal(str, int)
    mic_opened = Signal(bool)
    keys_pressed = Signal()  # the hotkey

    def __init__(
        self,
        mind: Mind,
        body: Body | None = None,
        speaker: Speaker | None = None,
        voice_on: bool = False,
        settings: Settings | None = None,
        listener: Listener | None = None,
        ears_missing: Callable[[], bool] = lambda: False,
        folders: list[Path] | None = None,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,  # she never steals your keyboard
        )
        self.setWindowTitle("Vicky")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)  # tell us about the mouse even when no button is down

        self.mind = mind
        self.settings = settings or Settings()
        wear(self.settings.look)
        self.body = body or Body()
        self.body.may_walk = self.settings.roam
        self.setFixedSize(WINDOW, WINDOW)
        self.rope = RopeWindow()
        self.bubble = Bubble()
        self.speaker = speaker or Speaker()  # without a voice model it stays silent
        if self.settings.voice:
            self.speaker.choose_voice(self.settings.voice)
        self.cutter = SentenceCutter()
        self.language = DEFAULT_LANGUAGE
        self.speaking = False  # she still has something to say
        self.listener = listener or Listener()
        self.ears_missing = ears_missing  # must her ears still be downloaded?
        self.ears_ready = False
        self.folders = [] if folders is None else folders  # the same list as the tools have
        self._filled = False  # she already said "let me think" for this message
        self._last_filler = ""
        self._asked_at = self._talked_at = time.monotonic()
        self._mouse_moved_at = time.monotonic()
        self._mouse_was = QPoint()
        self.hearing = False  # you pressed Talk and she listens to you now
        self.due: list[str] = []  # reminders she still has to tell you
        self.wish: Gadget | str | None = None  # what you asked her to do after her reply
        self.unsaid: list[str] = []  # sentences given to the speaker, not started yet
        self.turn = 0  # the turn we are showing; older ones are ignored
        self.waiting_for_mind = False  # a reply is still arriving
        self.asking = False  # a yes/no question is open
        self.leaving = False
        self._voice_was_downloaded = False
        self._ears_were_downloaded = False
        self._own_question: Callable[[], None] | None = None  # what to do after a yes
        self._answer_until = 0.0  # after her question you may answer without her name
        self._spoke_at = 0.0
        self._stays = False  # a reminder stays until you've seen it
        self._hide_bubble_at: float | None = None
        self._press: QPoint | None = None  # where the mouse button went down
        self._grip = QPointF()  # which part of her you are holding
        self._stroke = 0.0
        self._last_mouse: QPointF | None = None

        self._connect()
        self._make_menu(voice_on)
        self._stand_in_corner()
        self.pose = self.body.update(0.0)

        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.tick)
        self._timer.start(16)  # about 60 times a second
        self._look_timer = QTimer(self)
        self._look_timer.timeout.connect(self.look_around)
        if self.settings.windows and SUPPORTED:
            self._look_timer.start(LOOK_AROUND_MS)
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._every_few_seconds)
        self._reminder_timer.start(REMINDERS_MS)
        self.listener.start(self.heard.emit, self.ears_news.emit, self.mic_opened.emit)
        self.listener.set_always(self.settings.always)
        self.listener.set_on(self.settings.ears)
        self.speaker.start(
            self.sentence_started.emit, self.speech_finished.emit, self.voice_news.emit, voice_on
        )

    def _connect(self) -> None:
        """Say what happens for each signal."""
        self.mind.ready.connect(self.on_ready)
        self.mind.language.connect(self.on_language)
        self.mind.piece.connect(self.on_piece)
        self.mind.reply_done.connect(self.on_reply_done)
        self.mind.notice.connect(self.on_notice)
        self.mind.question.connect(self.on_question)
        self.mind.quit_asked.connect(self.leave)
        self.mind.finished.connect(self.on_mind_finished)
        self.sentence_started.connect(self.on_sentence_started)
        self.speech_finished.connect(self.on_speech_finished)
        self.voice_news.connect(self.on_voice_news)
        self.heard.connect(self.on_heard)
        self.ears_news.connect(self.on_ears_news)
        self.mic_opened.connect(self.on_mic_opened)
        self.keys_pressed.connect(self.talk)
        self.mind.using.connect(self.on_using)
        self.mind.reminder.connect(self.on_reminder)
        self.mind.thought.connect(self.on_thought)
        self.bubble.talk_clicked.connect(self.talk)
        self.bubble.done_clicked.connect(self.listener.finish)
        self.bubble.said.connect(self.say)
        self.bubble.stop_clicked.connect(self.stop_talking)
        self.bubble.answered.connect(self.answer)
        self.bubble.closed.connect(self.close_bubble)

    # --- every few seconds ---

    def _every_few_seconds(self) -> None:
        """Look at the clock for reminders, and give her a chance to think of something."""
        self.mind.check_reminders()
        now = time.monotonic()
        if QCursor.pos() != self._mouse_was:
            self._mouse_was, self._mouse_moved_at = QCursor.pos(), now
        here = now - self._mouse_moved_at < 240  # the mouse moved, so you're probably there
        awake = self.isVisible() and self.body.state is not State.SLEEPING
        if self.settings.initiative and here and awake and self.free:
            self.mind.maybe_think(now - self._talked_at)

    # --- every frame ---

    def tick(self) -> None:
        """One frame: move, draw, and check the bubble."""
        dt = self._clock.restart() / 1000
        self.body.loudness = self.speaker.loudness
        self.pose = self.body.update(dt, *self._look_at_mouse())
        self._place()
        now = time.monotonic()
        if self.speaking:
            self._spoke_at = now
        self.listener.pause(now - self._spoke_at < 0.4)  # or she would hear herself
        if self.waiting_for_mind and now - self._asked_at > FILL_AFTER:
            self._fill_silence(THINKING)
        if self.free and self.due:
            self._tell_reminder()
        self.update()  # asks Qt to call paintEvent

        if self.bubble.isVisible():
            self._place_bubble()
            self.bubble.reveal(dt)
            busy = self.waiting_for_mind or self.speaking
            done = not busy and self.bubble.letters_left <= 0
            if self.body.state is State.TALKING and done:
                self._finish_talking()
            if self._hide_bubble_at is not None:
                if self._you_are_busy_with_bubble():
                    self._hide_bubble_soon()
                elif time.monotonic() > self._hide_bubble_at:
                    self.close_bubble()

        pause = self._pause_between_frames()
        if self._timer.interval() != pause:
            self._timer.setInterval(pause)

    def _pause_between_frames(self) -> int:
        """Milliseconds until the next frame. Drawing less often saves power."""
        body = self.body
        if self.speaker.making and not body.held:
            return 33  # leave more of the computer to her voice
        if not body.resting or self.bubble.isVisible() or body.gadget:
            return 16  # moving or talking: about 60 frames a second
        if body.state is State.SLEEPING:
            return 66  # about 15
        return 33  # just standing there: about 30

    def _look_at_mouse(self) -> tuple[float, float]:
        """The direction from her face to the pointer, from -1 to 1."""
        head_x, head_height = self.body.head()
        way = QPointF(QCursor.pos()) - self._on_screen(head_x, head_height - 66)
        distance = math.hypot(way.x(), way.y())
        if distance < 1:
            return 0.0, 0.0
        strength = min(1.0, distance / 160)
        return way.x() / distance * strength, way.y() / distance * strength

    # --- where things are ---
    #
    # The body counts heights upwards from the floor. The screen counts downwards from
    # the top. These functions translate.

    def _center(self) -> QPointF:
        """The middle of the window: that's where the middle of her body is."""
        return QPointF(self.width() / 2, self.height() / 2)

    def _screen(self):
        """The screen she is on."""
        middle = self.pos() + self._center().toPoint()
        return QGuiApplication.screenAt(middle) or QGuiApplication.primaryScreen()

    def _floor(self) -> QRectF:
        """The part of the screen she may use: everything except the taskbar."""
        return QRectF(self._screen().availableGeometry())

    def _on_screen(self, x: float, height: float) -> QPointF:
        """From her coordinates to a point on the screen."""
        return QPointF(x, self._floor().bottom() - height)

    def _stand_in_corner(self) -> None:
        """Start at the bottom right of the main screen."""
        area = QRectF(QGuiApplication.primaryScreen().availableGeometry())
        self.body.x = area.right() - 190
        self.move((QPointF(self.body.x, area.bottom() - MIDDLE) - self._center()).toPoint())
        self.look_around()

    def look_around(self) -> None:
        """Find the edges of the screen and, if you allow it, the tops of your windows."""
        area = self._floor()
        ledges = ()
        if self.settings.windows:
            ledges = ledges_of(self._boxes(), area.left(), area.right(), area.height())
        self.body.world = World(area.left(), area.right(), area.height(), ledges)

    def _boxes(self) -> list[Box]:
        """Your windows, in her coordinates."""
        screen = self._screen()
        corner, zoom = screen.geometry().topLeft(), screen.devicePixelRatio()
        floor = self._floor().bottom()

        def x_of(pixel: int) -> float:
            # Windows counts real pixels. Qt counts bigger ones when the screen is zoomed.
            return corner.x() + (pixel - corner.x()) / zoom

        def height_of(pixel: int) -> float:
            return floor - (corner.y() + (pixel - corner.y()) / zoom)

        return [
            Box(key, x_of(left), x_of(right), height_of(bottom), height_of(top))
            for key, left, top, right, bottom in window_rects()
        ]

    def _place(self) -> None:
        """Move the window to where her body is, and the rope to where it belongs."""
        area = self._floor()
        world = self.body.world
        if (world.left, world.right, world.top) != (area.left(), area.right(), area.height()):
            self.look_around()  # another screen, or the taskbar moved
        x, height = self.body.middle()
        self.move((self._on_screen(x, height) - self._center()).toPoint())
        rope = self.body.rope_ends()
        if rope and self.isVisible():
            self.rope.stretch(self._on_screen(*rope[0]), self._on_screen(*rope[1]))
        elif self.rope.isVisible():
            self.rope.hide()

    def _place_bubble(self) -> None:
        head = self._on_screen(*self.body.head())
        self.bubble.place(round(head.x()), round(head.y()), self._floor())

    def paintEvent(self, event) -> None:  # noqa: N802
        """Draw her. Qt calls this after every update()."""
        painter = QPainter(self)
        painter.translate(self._center())
        painter.rotate(self.pose.angle)
        painter.translate(0, MIDDLE)
        if self.body.place is Place.GROUND:
            draw_shadow(painter, 0)
        draw_vicky(painter, self.pose)

    # --- the mouse ---

    def mousePressEvent(self, event) -> None:  # noqa: N802
        """The button went down. We don't know yet if it's a click or a drag."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._grip = event.position() - self._center()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        """Dragging her, or stroking her head."""
        spot = event.globalPosition()
        if self._press is not None:
            moved = (spot.toPoint() - self._press).manhattanLength()
            if self.body.held or moved > CLICK_DISTANCE:
                middle = spot - self._grip
                height = self._floor().bottom() - middle.y() - MIDDLE
                self.body.drag_to(middle.x(), height)
            return
        if self._last_mouse is not None and event.position().y() < self.height() * 0.55:
            step = spot - self._last_mouse
            self._stroke += math.hypot(step.x(), step.y())
            if self._stroke > STROKES_TO_CHEER:
                self._stroke = 0.0
                self.body.cheer()
        self._last_mouse = spot

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        """The button came up: let go of her, or treat it as a click."""
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        if self.body.held:
            self.body.let_go()
        elif self.body.state is State.SLEEPING:
            self.body.touch()  # the first click only wakes her
        else:
            self.open_typing()

    def leaveEvent(self, event) -> None:  # noqa: N802
        """The pointer left her window: start counting strokes from zero."""
        self._stroke = 0.0
        self._last_mouse = None

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """A right click opens the menu."""
        self.menu.popup(event.globalPos())

    # --- goodbye ---

    def leave(self) -> None:
        """Say goodbye, save memories, then quit."""
        if self.leaving:
            return
        self.leaving = True
        self.listener.set_on(False)
        self._be_quiet()
        self.waiting_for_mind = False
        self.asking = False
        self._hide_bubble_at = None
        self.body.set_state(State.IDLE)
        self.bubble.set_you("")
        self.bubble.start_words("Saving our memories. See you soon!", at_once=True)
        self.bubble.show_controls()
        if self.isVisible():
            self._show_bubble()
        self.mind.shut_down()
        if self.mind.isFinished():
            self.on_mind_finished()

    def on_mind_finished(self) -> None:
        """Everything is saved. If you asked to quit, close the program."""
        if self.leaving:
            self.tray.hide()
            self.rope.hide()
            QApplication.quit()
