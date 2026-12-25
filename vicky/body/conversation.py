"""The conversation: your message, her reply, questions, news. A part of `VickyWindow`."""

import random
import time
from collections.abc import Callable

from PySide6.QtGui import QCursor

from vicky.body.habits import Gadget
from vicky.body.posing import State
from vicky.body.requests import gadget_for_job, look_in, wish_in
from vicky.body.worker import OOPS
from vicky.persona import DEFAULT_LANGUAGE
from vicky.voice.quick import QUICK
from vicky.voice.sentences import Sentence, SentenceCutter

# Short words she says at once when the answer takes longer. A person does that too.
THINKING = ("Hm, let me think.", "Let me see.", "Okay, one moment.")
CHECKING = ("Let me check.", "Let me have a look.", "One second, I'm looking.")
FILL_AFTER = 1.3  # silence of this many seconds feels long

ANSWER_SECONDS = 8.0  # time to go on talking without saying her name
STAY_SECONDS = 14.0  # how long a finished bubble stays when you do nothing


class Conversation:
    """Who says what, and when."""

    def on_using(self, name: str) -> None:
        """She uses a tool: her body takes something that suits it."""
        if not self.waiting_for_mind:
            return  # one of her own thoughts, not your question
        on_computer = name in (
            "open_app", "open_website", "show_in_browser", "find_files", "open_file",
        )  # fmt: skip
        self.body.tool = Gadget.LAPTOP if on_computer else Gadget.TABLET
        self._fill_silence(CHECKING)

    def _practise_fillers(self) -> None:
        """Make the sounds of the short words in advance, so they can come at once."""
        words = [Sentence("", text) for text in THINKING + CHECKING]
        self.speaker.rehearse(words, DEFAULT_LANGUAGE)

    def _fill_silence(self, words: tuple[str, ...]) -> None:
        """Say something short, at most once for each of your messages."""
        if self._filled or self.unsaid or not self.waiting_for_mind or not self.speaker.on:
            return
        choices = [text for text in words if text != self._last_filler]
        sentence = Sentence("", random.choice(choices))
        if self.language == DEFAULT_LANGUAGE and self.speaker.knows(sentence, self.language):
            self._filled, self._last_filler = True, sentence.spoken
            self.speaker.say(self.turn, sentence, self.language)

    def on_thought(self, text: str) -> None:
        """Something came to her mind. She only says it if nothing else is going on."""
        if self.free and self.isVisible():
            self.body.cheer(0.6)
            self._own_turn()
            self._tell(text)

    def _own_turn(self) -> None:
        """A number for something that isn't an answer. These count downwards from -1."""
        self.turn = min(self.turn, 0) - 1

    def on_reminder(self, text: str) -> None:
        """It's time. She tells you as soon as nothing else is going on."""
        self.due.append(text)
        if not self.isVisible():
            self.toggle_hidden()  # a reminder is important enough to come back for

    def _tell_reminder(self) -> None:
        text = self.due.pop(0)
        self.close_bubble()
        self.body.cheer(1.0)
        self._stays = True  # after _tell, so that you can't miss it
        self._tell(text)

    def _ask(self, question: str, on_yes: Callable[[], None]) -> None:
        """A yes/no question from the window itself, not from the core."""
        self.close_bubble()
        self._own_question = on_yes
        self.on_question(question)

    def on_ready(self, name: str) -> None:
        """The core has started: say hello. No model is needed for this."""
        self.body.cheer(2.5)
        self.bubble.set_you("")
        self._tell(f"Hey {name}! I'm here. Click me when you want to talk.")

    def _tell(self, text: str) -> None:
        """Say something of her own, not from the model. Always in English."""
        self._be_quiet()
        self.bubble.start_words()
        self.bubble.show_controls()
        self._show_bubble()
        self.speaking = True
        cutter = SentenceCutter()
        for sentence in cutter.add(text) + cutter.finish():
            self.unsaid.append(sentence.text)
            self.speaker.say(self.turn, sentence, DEFAULT_LANGUAGE)
        self.speaker.end(self.turn)

    def _be_quiet(self) -> None:
        """Stop the voice. Sentences that weren't started are dropped."""
        self.speaker.stop()
        self.speaking = False
        self.unsaid.clear()

    def open_typing(self) -> None:
        """Show the typing line and put the cursor in it."""
        if self.leaving or self.asking:
            return
        if not self.isVisible():
            self.toggle_hidden()
        self._hide_bubble_at = None
        self._stays = False
        if not self.waiting_for_mind:
            if self.hearing:  # you'd rather type
                self.hearing = False
                self.listener.cancel()
                self.bubble.start_words()
            if self.speaking:  # you want to talk: she stops, and shows the rest as text
                rest = "".join(self.unsaid)
                self._be_quiet()
                self.bubble.add_words(rest)
            self.body.set_state(State.LISTENING)
            self.bubble.show_controls(typing=True)
        self._show_bubble()
        self.bubble.activateWindow()
        self.bubble.typing.setFocus()

    def say(self, text: str) -> None:
        """Send a message to Vicky and start waiting for her reply."""
        if self.leaving or self.waiting_for_mind:
            return
        if self.mind.isFinished():  # it couldn't start, so nobody would answer
            self.on_notice(0, OOPS)
            return
        if not self.isVisible():
            self.toggle_hidden()
        self._be_quiet()
        self.cutter = SentenceCutter()
        self.turn = self.mind.say(text)
        self._filled = False
        self._asked_at = self._talked_at = time.monotonic()
        self.waiting_for_mind = True
        self._stays = False
        self._hide_bubble_at = None
        command = text.startswith("/")
        if not command and (look := look_in(text)):
            self.choose_look(look)
        self.wish = None if command else wish_in(text)
        self.body.tool = None if command or self.wish else gadget_for_job(text)
        self.body.set_state(State.THINKING)
        self.bubble.set_you("" if text.startswith("/") else text)
        self.bubble.start_words()
        self.bubble.show_controls(stop=True)
        self._show_bubble()

    def on_language(self, language: str) -> None:
        """The next reply is in this language."""
        self.language = language

    def on_piece(self, turn: int, piece: str) -> None:
        """The next piece of her reply has arrived. Complete sentences go to the speaker."""
        if turn == self.turn and self.waiting_for_mind:
            self._speak(self.cutter.add(piece))

    def on_reply_done(self, turn: int) -> None:
        """The whole reply has arrived. She may still be speaking."""
        if turn == self.turn and self.waiting_for_mind:
            self.waiting_for_mind = False
            self._speak(self.cutter.finish())
            self.speaking = True  # until the speaker reports that it's finished
            self.speaker.end(turn)

    def _speak(self, sentences: list[Sentence]) -> None:
        """Give sentences to the speaker. It reports back when each one starts."""
        if sentences and self.speaker.takes(sentences[0]) > FILL_AFTER:
            self._fill_silence(THINKING)  # the first words take a while on this computer
        for sentence in sentences:
            self.speaking = True
            self.unsaid.append(sentence.text)
            self.speaker.say(self.turn, sentence, self.language)

    def on_sentence_started(self, turn: int, text: str, seconds: float) -> None:
        """She starts a sentence: now its words appear in the bubble."""
        if turn != self.turn or not self.unsaid or self.unsaid[0] != text:
            return  # a late report from something that was stopped
        self.unsaid.pop(0)
        self.body.say(text, seconds)  # so that her hands and lips match the words
        if self.body.state is not State.TALKING:
            self.body.set_state(State.TALKING)
            text = text.lstrip()
        self.bubble.add_words(text, seconds)

    def on_speech_finished(self, turn: int) -> None:
        """She said everything."""
        if turn == self.turn and not self.unsaid:
            self.speaking = False

    def on_voice_news(self, what: str, percent: int) -> None:
        """The voice is being downloaded, is ready, or doesn't work."""
        name = "Speak out loud"
        if what == "downloading" and percent < 100:
            self.voice_action.setText(f"{name} (downloading, {percent}%)")
            self.tray.setToolTip(f"Vicky (getting her voice, {percent}%)")
            if not self._voice_was_downloaded:
                size = 400 if self.settings.voice.startswith(QUICK) else 120
                self._announce(
                    f"I'm downloading this voice. It's about {size} MB, only this once. "
                    "We can write in the meantime."
                )
            self._voice_was_downloaded = True
            return
        self.voice_action.setText(name)
        self.tray.setToolTip("Vicky")
        if what == "ready":
            self._practise_fillers()
        if what == "ready" and self._voice_was_downloaded:
            self._voice_was_downloaded = False  # another voice may follow later
            self._announce("There we go. Now you can hear me!")
        if what == "broken":
            self.voice_action.setChecked(False)
            self.speaker.set_on(False)
            self._announce(
                "My voice isn't working, so I'll write. To try again, right-click me "
                "and choose Speak out loud."
            )

    @property
    def free(self) -> bool:
        """Is nothing going on in the conversation?"""
        busy = self.waiting_for_mind or self.speaking or self.asking or self.leaving or self.hearing
        return not busy and not self.bubble.typing.text()

    def _announce(self, text: str) -> None:
        """Tell some news, but never in the middle of a conversation."""
        if self.free and self.isVisible():
            self._tell(text)

    def on_notice(self, turn: int, text: str) -> None:
        """The answer to a command, for example the list of memories."""
        if turn not in (0, self.turn):
            return
        self.waiting_for_mind = False
        self.asking = False
        self._be_quiet()  # lists of memories are only shown, never read aloud
        self.body.set_state(State.TALKING)
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1]  # the brackets are for the terminal
        self.bubble.start_words(text)
        self._show_bubble()

    def on_question(self, text: str) -> None:
        """Vicky needs a yes or no, for example before forgetting something."""
        self._be_quiet()
        self.asking = True
        self.body.set_state(State.LISTENING)
        self.bubble.start_words(text, at_once=True)
        self.bubble.show_controls(ask=True)
        self._show_bubble()

    def answer(self, yes: bool) -> None:
        """You clicked Yes or No."""
        if self.asking:
            self.asking = False
            if self.hearing:
                self.hearing = False
                self.listener.cancel()
            if self._own_question:
                on_yes, self._own_question = self._own_question, None
                self.close_bubble()
                if yes:
                    on_yes()
                return
            self.body.set_state(State.THINKING)
            self.bubble.start_words()  # the question makes room for her reply
            self.bubble.show_controls(stop=True)
            self.mind.answer(yes)

    def stop_talking(self) -> None:
        """You clicked Stop: she stops right away."""
        self.mind.interrupt()
        self.waiting_for_mind = False
        self.wish = None
        self._be_quiet()
        self.bubble.cut_words()
        self._finish_talking()

    def _finish_talking(self) -> None:
        """She has said everything: your turn again."""
        if self.wish and not self.bubble.typing.text():
            wish, self.wish = self.wish, None
            self.close_bubble()
            self.body.do(wish)
            return
        if self.turn == 0 and not self._stays:  # only her greeting so far
            self.body.set_state(State.IDLE)
            self._hide_bubble_soon()
            return
        self._talked_at = time.monotonic()
        if self.settings.always:  # go on talking, without saying her name every time
            self._answer_until = time.monotonic() + ANSWER_SECONDS
        self.body.set_state(State.LISTENING)
        self.bubble.show_controls(typing=True)
        if self.bubble.isActiveWindow():
            self.bubble.typing.setFocus()
        self._hide_bubble_soon()

    def close_bubble(self) -> None:
        """Put the bubble away. This also stops a reply and means "no" to a question."""
        if self.asking:
            self.answer(False)
        if self.waiting_for_mind:
            self.mind.interrupt()
            self.waiting_for_mind = False
        if self.hearing:
            self.hearing = False
            self.listener.cancel()
        self.wish = None
        self._stays = False
        self._be_quiet()
        self._hide_bubble_at = None
        self.bubble.hide()
        if self.body.state is not State.SLEEPING:
            self.body.set_state(State.IDLE)

    def _show_bubble(self) -> None:
        self._place_bubble()
        self.bubble.show()

    def _hide_bubble_soon(self) -> None:
        if self._stays:
            return
        # Longer texts stay a little longer.
        reading = len(self.bubble.words.text()) / 18
        self._hide_bubble_at = time.monotonic() + STAY_SECONDS + reading

    def _you_are_busy_with_bubble(self) -> bool:
        """True while you point at the bubble or have started to type."""
        pointing = self.bubble.geometry().contains(QCursor.pos())
        return pointing or bool(self.bubble.typing.text())
