"""Tests for Vicky's window, bubble and thread, on an invisible screen."""

import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tests.test_core import FakeBrain
from tests.test_memory_summaries import FakeMemoryBrain
from vicky.body import drawing
from vicky.body.drawing import draw_vicky
from vicky.body.habits import Gadget
from vicky.body.looks import LOOKS
from vicky.body.motion import Body
from vicky.body.posing import State
from vicky.body.window import VickyWindow
from vicky.body.worker import OOPS, Mind
from vicky.core import Companion
from vicky.memory import facts
from vicky.memory.db import connect
from vicky.persona import Persona
from vicky.scheduler.reminders import add_reminder
from vicky.tools.toolbox import Tool, Toolbox
from vicky.voice.listener import Listener
from vicky.voice.speaker import Speaker

ON_HER = QPoint(165, 165)  # a spot on her body


@pytest.fixture(scope="session")
def app() -> QApplication:
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture
def brain() -> FakeBrain:
    return FakeBrain(pieces=["Hello ", "there!"])


@pytest.fixture
def window(app, brain, tmp_path: Path):
    character = tmp_path / "character.md"
    character.write_text("You are Vicky.", encoding="utf-8")

    def make() -> Companion:  # runs on the second thread, like the real one
        db = connect(tmp_path / "vicky.db")
        facts.save_fact(db, "Likes tea", "preference")
        return Companion(
            Persona("Ari", character_path=character),
            stream_fn=lambda messages: brain(messages),
            db=db,
            memory_ask=FakeMemoryBrain("[]"),
        )

    window = VickyWindow(Mind(make))
    window.show()
    window.mind.start()
    wait_until(lambda: "Ari" in window.bubble._full)
    yield window
    window.mind.shut_down()
    assert window.mind.wait(5000)
    window._timer.stop()
    window._reminder_timer.stop()
    window.bubble.close()
    window.close()


def wait_until(condition, seconds: float = 5.0) -> None:
    """Let Qt work until something is true. Fails if it takes too long."""
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "waited too long"
        QApplication.processEvents()
        time.sleep(0.002)


def send(window: VickyWindow, text: str) -> None:
    """Click her, type, press Enter."""
    window.open_typing()
    window.bubble.typing.setText(text)
    QTest.keyClick(window.bubble.typing, Qt.Key.Key_Return)


def your_turn(window: VickyWindow) -> bool:
    return window.body.state is State.LISTENING and not window.bubble.typing.isHidden()


def test_she_says_hello_with_your_name(window) -> None:
    wait_until(lambda: window.bubble.letters_left == 0)
    assert window.bubble.isVisible()
    assert "Hey Ari!" in window.bubble.words.text()
    assert window.bubble.height() > 60


def test_click_type_and_get_a_reply(window, brain) -> None:
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=ON_HER)
    assert your_turn(window)

    send(window, "hi Vicky")
    assert window.body.state is State.THINKING
    wait_until(lambda: window.body.state is State.TALKING)
    wait_until(lambda: your_turn(window))
    assert window.bubble.words.text() == "Hello there!"
    assert window.bubble.you.text() == "You: hi Vicky"
    assert brain.calls[-1][-1] == {"role": "user", "content": "hi Vicky"}


def test_forgetting_asks_first(window) -> None:
    for click, left in ((window.bubble.no, 1), (window.bubble.yes, 0)):
        send(window, "forget that")
        wait_until(lambda: window.asking)
        assert "Likes tea" in window.bubble.words.text()
        QTest.mouseClick(click, Qt.MouseButton.LeftButton)
        wait_until(lambda: your_turn(window))

        window.say("/memories")
        wait_until(lambda: your_turn(window))
        assert window.bubble.words.text().count("Likes tea") == left


def test_closing_the_bubble_means_no(window) -> None:
    send(window, "forget that")
    wait_until(lambda: window.asking)
    QTest.keyClick(window.bubble, Qt.Key.Key_Escape)
    assert not window.bubble.isVisible()
    window.say("/memories")
    wait_until(lambda: your_turn(window))
    assert "Likes tea" in window.bubble.words.text()


def test_stop_cuts_the_reply_and_she_remembers_what_she_said(window, monkeypatch) -> None:
    go = threading.Event()

    class SlowStream:
        provider = "groq"

        def __iter__(self):
            yield "First part. "
            go.wait(5)
            yield "Second part."
            yield "Never shown."

    calls = []

    def slow_brain(self, messages):
        calls.append(messages)
        return SlowStream()

    monkeypatch.setattr(FakeBrain, "__call__", slow_brain)
    send(window, "tell me a story")
    wait_until(lambda: "First" in window.bubble.words.text())
    QTest.mouseClick(window.bubble.stop, Qt.MouseButton.LeftButton)
    assert your_turn(window)
    go.set()
    send(window, "what were you saying?")
    wait_until(lambda: len(calls) == 2)
    said = [m["content"] for m in calls[1] if m["role"] == "assistant"]
    assert "First part" in said[-1]
    assert "Never shown" not in said[-1]


def test_the_window_stays_alive_while_she_thinks(window, monkeypatch) -> None:
    go = threading.Event()
    original = FakeBrain.__call__

    def waiting(self, messages):
        go.wait(5)
        return original(self, messages)

    monkeypatch.setattr(FakeBrain, "__call__", waiting)
    send(window, "think hard")
    time_before = window.body.time
    wait_until(lambda: window.body.time > time_before + 0.3)  # frames keep coming
    assert window.body.state is State.THINKING
    go.set()
    wait_until(lambda: your_turn(window))


def test_drag_and_drop(window) -> None:
    window.close_bubble()
    window.body.may_walk = False
    wait_until(lambda: window.body.height == 0)  # she may still be hopping after her greeting
    window._place()
    floor = window.pos()
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=ON_HER)
    window.body.drag_to(window.body.x - 100, 200)
    wait_until(lambda: window.pos().y() < floor.y() - 150)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=ON_HER)
    assert not window.bubble.isVisible()  # a drag is not a click
    wait_until(lambda: window.pos().y() == floor.y())


def test_first_click_only_wakes_her(window) -> None:
    window.nap()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=ON_HER)
    assert window.body.state is State.IDLE
    assert not window.bubble.isVisible()


def test_hide_and_show(window) -> None:
    window.toggle_hidden()
    assert not window.isVisible() and not window.bubble.isVisible()
    window.toggle_hidden()
    assert window.isVisible()


def test_leaving_waits_for_the_memories(window) -> None:
    window.leave()
    assert "Saving our memories" in window.bubble.words.text()
    wait_until(window.mind.isFinished)


def test_a_core_that_cannot_start_is_reported(app) -> None:
    def broken() -> Companion:
        raise RuntimeError("no database")

    window = VickyWindow(Mind(broken))
    window.show()
    window.mind.start()
    wait_until(lambda: window.bubble._full == OOPS)
    wait_until(window.mind.isFinished)
    window.say("hello?")
    assert window.bubble._full == OOPS
    window._timer.stop()
    window.bubble.close()
    window.close()


@pytest.mark.parametrize("state", list(State))
def test_every_state_can_be_drawn(app, state: State) -> None:
    body = Body()
    body.state = state
    picture = QImage(250, 270, QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.translate(125, 256)
    draw_vicky(painter, body.update(0.02))
    painter.end()
    assert picture.pixelColor(125, 170).alpha() == 255  # there she is
    assert picture.pixelColor(2, 2).alpha() == 0  # and around her you see the desktop


# --- her voice ---


class SlowSpeaker(Speaker):
    """A speaker where the test decides when a sentence starts."""

    def start(self, on_started, on_finished, on_news, on=True) -> None:
        self.started, self.finished = on_started, on_finished
        self.said, self.stops = [], 0

    def say(self, turn, sentence, language) -> None:
        self.said.append((turn, sentence.text, language))

    def end(self, turn) -> None:
        self.said.append((turn, "END", ""))

    def stop(self) -> None:
        self.stops += 1

    def start_next(self) -> None:
        turn, text, _ = self.said.pop(0)
        self.finished(turn) if text == "END" else self.started(turn, text, 0.05)


@pytest.fixture
def spoken(window) -> VickyWindow:
    """A window with a speaker that waits for the test."""
    wait_until(lambda: not window.speaking)
    speaker = SlowSpeaker()
    speaker.start(window.sentence_started.emit, window.speech_finished.emit, window.voice_news.emit)
    window.speaker = speaker
    return window


def test_words_appear_when_they_are_spoken(spoken, brain) -> None:
    brain.pieces = ["Hello Ari! ", "This is my second sentence."]
    send(spoken, "hi")
    wait_until(lambda: len(spoken.speaker.said) == 3)
    assert spoken.bubble._full == ""
    assert spoken.body.state is State.THINKING
    spoken.speaker.start_next()
    wait_until(lambda: spoken.bubble._full == "Hello Ari!")
    assert spoken.body.state is State.TALKING
    spoken.speaker.start_next()
    spoken.speaker.start_next()
    wait_until(lambda: your_turn(spoken))
    assert spoken.bubble._full == "Hello Ari! This is my second sentence."


def test_stop_silences_her(spoken, brain) -> None:
    brain.pieces = ["Hello Ari! ", "This is my second sentence."]
    send(spoken, "hi")
    wait_until(lambda: len(spoken.speaker.said) == 3)
    spoken.speaker.start_next()
    wait_until(lambda: spoken.bubble.words.text() == "Hello Ari!")
    before = spoken.speaker.stops
    QTest.mouseClick(spoken.bubble.stop, Qt.MouseButton.LeftButton)
    assert spoken.speaker.stops > before
    spoken.speaker.start_next()  # a report that was already on its way
    QApplication.processEvents()
    assert spoken.bubble._full == "Hello Ari!"
    assert your_turn(spoken)


def test_clicking_her_stops_the_voice_but_shows_the_rest(spoken, brain) -> None:
    brain.pieces = ["Hello Ari! ", "This is my second sentence."]
    send(spoken, "hi")
    wait_until(lambda: len(spoken.speaker.said) == 3)
    spoken.speaker.start_next()
    wait_until(lambda: spoken.bubble._full != "")
    QTest.mouseClick(spoken, Qt.MouseButton.LeftButton, pos=ON_HER)
    assert spoken.bubble._full == "Hello Ari! This is my second sentence."
    assert your_turn(spoken)


def test_memories_are_never_read_aloud(spoken) -> None:
    spoken.say("/memories")
    wait_until(lambda: "Likes tea" in spoken.bubble._full)
    assert spoken.speaker.said == []


def test_the_language_reaches_the_voice(spoken) -> None:
    send(spoken, "Spanish mode")
    wait_until(lambda: len(spoken.speaker.said) > 1)
    assert spoken.speaker.said[0][2] == "Spanish"


def test_news_about_the_voice(spoken) -> None:
    spoken.voice_news.emit("downloading", 0)
    assert "120 MB" in "".join(text for _, text, _ in spoken.speaker.said)
    spoken.voice_news.emit("downloading", 40)
    assert "40%" in spoken.voice_action.text()
    spoken._be_quiet()
    spoken.speaker.said.clear()
    spoken.voice_news.emit("ready", 100)
    assert "hear me" in "".join(text for _, text, _ in spoken.speaker.said)
    assert spoken.voice_action.text() == "Speak out loud"


# --- her menu ---


def menu_item(menu, *path: str):
    """Find a line in the menu, also inside submenus."""
    for action in menu.actions():
        if action.text() == path[0]:
            return menu_item(action.menu(), *path[1:]) if len(path) > 1 else action
    raise AssertionError(f"{path} is not in the menu")


def test_every_colour_set_can_be_worn(window) -> None:
    seen = set()
    for name, colors in LOOKS.items():
        menu_item(window.menu, "Colours", colors.title).trigger()
        assert window.settings.look == name
        assert colors.accent in window.bubble.styleSheet()
        seen.add(drawing.look.hoodie.name())
    assert len(seen) == len(LOOKS)
    drawing.wear("coral")


def test_choosing_a_voice(spoken) -> None:
    chosen = []
    spoken.speaker.choose_voice = chosen.append
    menu_item(spoken.menu, "Voice", "Bella (bright)").trigger()
    assert chosen == ["af_bella"] == [spoken.settings.voice]
    assert "sound now" in "".join(text for _, text, _ in spoken.speaker.said)


def test_gadgets_from_the_menu(window) -> None:
    menu_item(window.menu, "Gadgets", "Laptop").trigger()
    wait_until(lambda: window.body.gadget is Gadget.LAPTOP)
    assert not window.bubble.isVisible()
    send(window, "hi")  # you come first
    assert window.body.gadget is not Gadget.LAPTOP


def test_the_rope_is_visible_only_while_she_uses_it(window) -> None:
    window.close_bubble()
    window.use_gadget(Gadget.GRAPPLE)
    wait_until(window.rope.isVisible)
    window.body.cancel_plan()
    wait_until(lambda: not window.rope.isVisible())


def test_your_windows_are_only_looked_at_if_you_allow_it(window, monkeypatch) -> None:
    asked = []

    def rects():
        asked.append(True)
        area = window._floor()
        return [(5, int(area.left()) + 100, 300, int(area.left()) + 500, 500)]

    monkeypatch.setattr("vicky.body.window.window_rects", rects)
    window.look_around()
    assert asked == [] and window.body.world.ledges == ()
    window.settings.windows = True
    window.look_around()
    (ledge,) = window.body.world.ledges
    assert ledge.key == 5 and ledge.right - ledge.left == 400
    assert window._on_screen(0, ledge.height).y() == 300


def test_she_is_drawn_where_her_body_is(window) -> None:
    window.close_bubble()
    window.body.may_walk = False
    window.body.angle = 180
    window.body.held = True
    window._place()
    middle = window.pos() + QPoint(165, 165)
    wanted = window._on_screen(*window.body.middle())
    assert (QPoint(round(wanted.x()), round(wanted.y())) - middle).manhattanLength() <= 2
    window.body.held, window.body.angle = False, 0


def test_asking_for_a_gadget_in_the_chat(window) -> None:
    send(window, "ride your hoverboard")
    assert window.bubble.isVisible()  # first she answers
    wait_until(lambda: window.body.gadget is Gadget.BOARD)
    assert not window.bubble.isVisible()


def test_she_uses_her_laptop_for_a_job(window, monkeypatch) -> None:
    go = threading.Event()
    original = FakeBrain.__call__

    def waiting(self, messages):
        go.wait(5)
        return original(self, messages)

    monkeypatch.setattr(FakeBrain, "__call__", waiting)
    send(window, "help me fix this python bug")
    wait_until(lambda: window.body.gadget is Gadget.LAPTOP)
    go.set()
    wait_until(lambda: your_turn(window))
    assert window.body.gadget is None


# --- her ears ---


class FakeListener(Listener):
    """Ears that only write down what the window asks of them."""

    def start(self, on_heard, on_news, on_open) -> None:
        self.asked = []

    def set_on(self, on) -> None:
        self.asked.append(("on", on))

    def set_always(self, always) -> None:
        self.asked.append(("always", always))

    def listen_once(self) -> None:
        self.asked.append("listen")

    def finish(self) -> None:
        self.asked.append("finish")

    def cancel(self) -> None:
        self.asked.append("cancel")

    def pause(self, paused) -> None:
        pass


@pytest.fixture
def hearing(window) -> VickyWindow:
    """A window whose ears are ready."""
    window.listener = FakeListener()
    window.listener.start(None, None, None)
    window.settings.ears = True
    window.ears_news.emit("ready", 100)
    window.close_bubble()
    return window


def test_the_microphone_is_off_until_you_allow_it(window) -> None:
    window.listener = FakeListener()
    window.listener.start(None, None, None)
    window.ears_missing = lambda: True
    menu_item(window.menu, "Let her hear me").trigger()
    assert "660 MB" in window.bubble._full and window.asking
    window.answer(False)
    assert ("on", True) not in window.listener.asked and not window.settings.ears
    menu_item(window.menu, "Let her hear me").trigger()
    window.answer(True)
    assert ("on", True) in window.listener.asked and window.settings.ears


def test_you_talk_and_she_answers(hearing, brain) -> None:
    QTest.mouseClick(hearing, Qt.MouseButton.LeftButton, pos=ON_HER)
    QTest.mouseClick(hearing.bubble.talk, Qt.MouseButton.LeftButton)
    assert hearing.listener.asked[-1] == "listen"
    assert "listening" in hearing.bubble._full
    hearing.heard.emit("Hey Vicky, how are you?", True)
    assert hearing.waiting_for_mind
    wait_until(lambda: your_turn(hearing))
    assert brain.calls[-1][-1]["content"] == "how are you?"


def test_what_is_not_for_her_is_forgotten(hearing) -> None:
    hearing.heard.emit("The weather is nice.", False)
    assert not hearing.waiting_for_mind and not hearing.bubble.isVisible()
    hearing.heard.emit("Vicky, how are you?", False)
    assert hearing.waiting_for_mind


def test_after_her_question_you_can_just_answer(hearing, brain) -> None:
    brain.pieces = ["Shall we start?"]
    hearing.settings.always = True
    send(hearing, "hi")
    wait_until(lambda: your_turn(hearing))
    hearing.heard.emit("Let us begin", False)
    assert hearing.waiting_for_mind


def test_closing_the_bubble_stops_listening(hearing) -> None:
    hearing.talk()
    hearing.close_bubble()
    assert hearing.listener.asked[-1] == "cancel"
    hearing.heard.emit("too late", True)
    assert not hearing.waiting_for_mind


def test_nothing_was_said(hearing) -> None:
    hearing.talk()
    hearing.heard.emit("", True)
    assert "didn't catch" in hearing.bubble._full
    assert not hearing.waiting_for_mind


def test_yes_with_your_voice(hearing) -> None:
    done = []
    hearing._ask("Really?", lambda: done.append(1))
    hearing.heard.emit("Yes.", False)  # maybe the television
    assert hearing.asking
    hearing.talk()
    hearing.heard.emit("Yes, but later", True)
    assert hearing.asking
    hearing.talk()
    hearing.heard.emit("Yes.", True)
    assert done == [1] and not hearing.asking


# --- reminders and tools ---


def test_a_reminder_waits_for_its_moment_and_stays(window, brain) -> None:
    send(window, "hi")
    window.mind.reminder.emit("Reminder: call mom.")
    assert "call mom" not in window.bubble._full
    wait_until(lambda: "call mom" in window.bubble._full)
    wait_until(lambda: window.body.state is State.LISTENING)
    assert window._hide_bubble_at is None  # it doesn't disappear by itself


def test_a_reminder_brings_her_back(window) -> None:
    window.toggle_hidden()
    window.mind.reminder.emit("Reminder: call mom.")
    assert window.isVisible()


def test_reminders_come_from_the_database(window, tmp_path) -> None:
    with closing(connect(tmp_path / "vicky.db")) as db:
        add_reminder(db, "tea", datetime(2026, 1, 1, 9, 0))
    window.mind.check_reminders()
    wait_until(lambda: "tea" in window.bubble._full)
    assert "I wasn't there" in window.bubble._full


def test_a_tool_that_asks_first(window) -> None:
    done = []
    tool = Tool("wipe", "", lambda: done.append(1) or "ok", question=lambda: "Wipe it?")
    box = Toolbox([tool], confirm=window.mind._ask_you)
    answers = []
    worker = threading.Thread(target=lambda: answers.append(box.use("wipe", "{}")))
    worker.start()
    wait_until(lambda: window.asking)
    assert window.bubble._full == "Wipe it?" and done == []
    QTest.mouseClick(window.bubble.yes, Qt.MouseButton.LeftButton)
    wait_until(lambda: answers == ["ok"])
    worker.join()
    assert done == [1]


def test_she_fills_a_long_silence_once(window, monkeypatch) -> None:
    said = []
    monkeypatch.setattr(window.speaker, "knows", lambda *a: True)
    monkeypatch.setattr(window.speaker, "say", lambda turn, sentence, language: said.append(sentence))
    window.speaker.on = True
    window.waiting_for_mind, window._filled = True, False
    window.on_using("search_web")
    window.on_using("read_page")
    assert len(said) == 1 and said[0].text == "" and said[0].spoken
    window.waiting_for_mind = False


def test_a_new_folder_works_at_once(window, tmp_path: Path) -> None:
    window.allow_folder(tmp_path)
    window.allow_folder(tmp_path)
    assert window.folders == [tmp_path.resolve()]
    assert window.settings.folders == [str(tmp_path.resolve())]


def test_you_can_go_on_talking_without_her_name(hearing) -> None:
    hearing.settings.always = True
    hearing.heard.emit("Vicky, how are you?", False)
    wait_until(lambda: your_turn(hearing))
    hearing.heard.emit("Tell me more.", False)
    assert hearing.waiting_for_mind
