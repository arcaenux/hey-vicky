"""Hearing you: the Talk button, the keys, and her name. A part of `VickyWindow`."""

import time

from vicky.body.menu import EARS
from vicky.body.posing import State
from vicky.voice.hearing import said_to_her, yes_or_no
from vicky.voice.hotkey import KEYS
from vicky.voice.hotkey import SUPPORTED as HAS_HOTKEY


class Ears:
    """What happens when you say something."""

    def talk(self) -> None:
        """You pressed Talk or the keys: she listens until you pause. Again: you're done."""
        if self.leaving:
            return
        if self.hearing:
            self.listener.finish()
            return
        if not self.isVisible():
            self.toggle_hidden()
        if not self.ears_ready:
            loading = self.settings.ears
            self._announce(
                "My ears aren't ready yet. Give me a moment."
                if loading
                else f"I can't hear you yet. Right-click me and choose {EARS}."
            )
            return
        self.hearing = True
        self._stays = False
        if not self.asking:  # her question must stay in view
            if self.waiting_for_mind:
                self.stop_talking()
            self._be_quiet()
            self._hide_bubble_at = None
            self.wish = None
            self.body.set_state(State.LISTENING)
            self.bubble.set_you("")
            self.bubble.start_words("I'm listening…", at_once=True)
            self.bubble.show_controls(hearing=True)
            self._show_bubble()
        self.listener.listen_once()

    def on_heard(self, text: str, asked: bool) -> None:
        """What you said. `asked` = you pressed Talk; otherwise you must have said her name."""
        now = time.monotonic()
        named = said_to_her(text)
        if asked:
            if not self.hearing:
                return  # you closed the bubble in the meantime
            self.hearing = False
        elif self.hearing or self.waiting_for_mind or self.speaking or self.leaving:
            return
        elif named is None and (now > self._answer_until or self.asking):
            return  # not meant for her, so forget it
        if self.asking:
            answer = yes_or_no(text if named is None else named)
            if answer is not None:
                self.answer(answer)
            return
        message = text if named is None else named
        if message:
            self.say(message)
        elif not asked:  # only her name: "Yes?"
            self.talk()
        else:
            self.bubble.start_words("I didn't catch that.", at_once=True)
            self.bubble.show_controls(typing=True)
            self._hide_bubble_soon()

    def on_mic_opened(self, is_open: bool) -> None:
        """The tip of her microphone is red while it's open."""
        self.body.mic = "open" if is_open else "on" if self.ears_ready else "off"

    def on_ears_news(self, what: str, percent: int) -> None:
        """Her ears are being downloaded, are ready, or don't work."""
        if what == "downloading" and percent < 100:
            self.ears_action.setText(f"{EARS} (downloading, {percent}%)")
            self.tray.setToolTip(f"Vicky (getting her ears, {percent}%)")
            if not self._ears_were_downloaded:
                self._announce("I'm downloading my ears. The menu shows how far I am.")
            self._ears_were_downloaded = True
            return
        self.ears_action.setText(EARS)
        self.tray.setToolTip("Vicky")
        if what == "ready" and self.settings.ears:
            self.ears_ready = self.bubble.can_talk = True
            self.body.mic = "open" if self.body.mic == "open" else "on"
            if self._ears_were_downloaded:
                keys = f" or press {KEYS}" if HAS_HOTKEY else ""
                self._announce(f"I can hear you now! Click Talk{keys}, and say something.")
        elif what == "broken":
            self._switch_ears(False)
            self._announce(
                "I couldn't get my ears working. If the download stopped, choose "
                f"{EARS} again and I'll continue where I was."
            )
        elif what == "no microphone":
            self.hearing = False
            self.always_action.setChecked(False)
            self.settings.always = False
            self.body.set_state(State.IDLE)
            self._announce(
                "I can't reach a microphone. Is it connected? In the Windows settings, under "
                "Privacy and Microphone, desktop apps must be allowed to use it."
            )
