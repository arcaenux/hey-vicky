"""Her menu: a right click on her, or on the icon near the clock.

This is a *mixin*: a class that is never used alone. `VickyWindow` inherits from it, so
these functions work as if they were written there. That keeps each file short.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QMenu, QSystemTrayIcon

from vicky.body.drawing import draw_vicky, wear
from vicky.body.habits import Gadget
from vicky.body.looks import LOOKS
from vicky.body.motion import Body
from vicky.body.other_windows import SUPPORTED
from vicky.body.welcome import Welcome
from vicky.brain import forget_providers
from vicky.config import HOME, load_voice_settings
from vicky.tools.computer import open_with_default
from vicky.voice.kokoro import VOICE_CHOICES

LOOK_AROUND_MS = 350  # how often she checks where your windows are (if she may)
EARS = "Let her hear me"  # the line in her menu


class Menu:
    """The menu, and what each line does."""

    def _make_menu(self, voice_on: bool) -> None:
        """The menu for a right click, also behind the icon near the clock."""
        self.menu = QMenu()
        self._add("Talk to Vicky", self.open_typing)
        self._add("What do you remember?", lambda: self.say("/memories"))
        self._add("New conversation", lambda: self.say("/new"))
        self.menu.addSeparator()
        self.voice_action = self._add("Speak out loud", self._set_voice)
        self.voice_action.setCheckable(True)
        self.voice_action.setChecked(voice_on)
        self.ears_action = self._add(EARS, self._set_ears)
        self.ears_action.setCheckable(True)
        self.ears_action.setChecked(self.settings.ears)
        self.always_action = self._add("Always listen for her name", self._set_always)
        self.always_action.setCheckable(True)
        self.always_action.setChecked(self.settings.always)
        self.always_action.setEnabled(self.settings.ears)
        chosen = self.settings.voice or load_voice_settings().english
        self._add_choices("Voice", VOICE_CHOICES, chosen, self.choose_voice)
        self.idea_action = self._add("Let her speak up on her own", self._set_initiative)
        self.idea_action.setCheckable(True)
        self.idea_action.setChecked(self.settings.initiative)
        looks = {name: look.title for name, look in LOOKS.items()}
        self._look_items = self._add_choices("Colours", looks, self.settings.look, self.choose_look)
        self.menu.addSeparator()
        gadgets = self.menu.addMenu("Gadgets")
        for gadget in Gadget:
            if gadget is not Gadget.TABLET:  # she takes that one herself, while thinking
                item = gadgets.addAction(gadget.value.capitalize())
                item.triggered.connect(lambda checked=False, g=gadget: self.use_gadget(g))
        self.walk_action = self._add("Let her move around", self._set_walking)
        self.walk_action.setCheckable(True)
        self.walk_action.setChecked(self.settings.roam)
        self.climb_action = self._add("Let her climb on my windows", self._set_climbing)
        self.climb_action.setCheckable(True)
        self.climb_action.setChecked(self.settings.windows and SUPPORTED)
        self.climb_action.setVisible(SUPPORTED)
        self.menu.addSeparator()
        self._add("Add a folder she may use…", self.add_folder)
        self._add("Name and key…", self.change_setup)
        self._add("Open the folder with her data", self.open_home)
        self.menu.addSeparator()
        self._add("Take a nap", self.nap)
        self.hide_action = self._add("Hide", self.toggle_hidden)
        self.menu.addSeparator()
        self._add("Quit", self.leave)

        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip("Vicky")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_clicked)
        self.tray.show()

    def _set_initiative(self) -> None:
        self.settings.initiative = self.idea_action.isChecked()
        self.settings.save()

    def add_folder(self) -> None:
        """Choose one more folder where she may find and open files."""
        chosen = QFileDialog.getExistingDirectory(None, "A folder Vicky may use")
        if chosen:
            self.allow_folder(Path(chosen))

    def allow_folder(self, folder: Path) -> None:
        """Remember a folder. The tools use the same list, so it works at once."""
        folder = folder.resolve()
        if folder not in self.folders:
            self.folders.append(folder)
            self.settings.folders.append(str(folder))
            self.settings.save()
        self._announce(f"Got it. I can use the files in {folder.name or folder} now.")

    def change_setup(self) -> None:
        """Another name or key. The key works at once, the name from the next start."""
        if Welcome(self.settings.look).exec():
            forget_providers()
            self._announce("Got it. If you changed your name, I'll use it from the next start.")

    def open_home(self) -> None:
        """Show the folder with your settings and her memories."""
        open_with_default(HOME)

    def _add(self, text: str, action) -> QAction:
        item = self.menu.addAction(text)
        item.triggered.connect(lambda checked=False: action())
        return item

    def _add_choices(self, title: str, choices: dict[str, str], chosen: str, action) -> dict:
        """A submenu where exactly one line is ticked. Returns its lines."""
        submenu = self.menu.addMenu(title)
        group = QActionGroup(submenu)  # ticking one unticks the others
        items = {}
        for name, text in choices.items():
            item = submenu.addAction(text)
            item.setCheckable(True)
            item.setChecked(name == chosen)
            item.triggered.connect(lambda checked=False, name=name: action(name))
            group.addAction(item)
            items[name] = item
        return items

    def choose_voice(self, name: str) -> None:
        """Another voice. She says something, so you hear the difference at once."""
        self.speaker.choose_voice(name)
        self._practise_fillers()
        self.settings.voice = name
        self.settings.save()
        self._announce("How about this one? This is how I sound now.")

    def choose_look(self, name: str) -> None:
        """Other colours, for her and for the bubble."""
        wear(name)
        self.bubble.use_colors()
        self.tray.setIcon(make_icon())
        self.settings.look = name
        self.settings.save()
        self._look_items[self.settings.look].setChecked(True)  # you may also have asked aloud
        self.body.cheer(1.2)

    def use_gadget(self, gadget: Gadget) -> None:
        """You chose something from her backpack."""
        if self.waiting_for_mind or self.asking or self.leaving:
            return
        self.close_bubble()
        if not self.isVisible():
            self.toggle_hidden()
        self.body.use(gadget)

    def _set_climbing(self) -> None:
        """May she know where your windows are, and climb on them?"""
        self.settings.windows = self.climb_action.isChecked()
        self.settings.save()
        if self.settings.windows:
            self._look_timer.start(LOOK_AROUND_MS)
        else:
            self._look_timer.stop()
        self.look_around()

    def _tray_clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:  # a normal left click
            self.toggle_hidden()

    def _set_voice(self) -> None:
        """Voice on or off. The words of the current reply keep coming either way."""
        self.speaker.set_on(self.voice_action.isChecked())

    def _set_ears(self) -> None:
        """May she use the microphone? The first time, she asks before downloading."""
        on = self.ears_action.isChecked()
        if on and self.ears_missing():
            self.ears_action.setChecked(False)  # until you've said yes
            self._ask(
                "To hear you, I need a download of about 660 MB, only this once. While I'm "
                "running, it takes about 1.2 GB of memory. Your voice stays on this computer; "
                "only the text goes to my brain. Shall I get it?",
                lambda: self._switch_ears(True),
            )
        else:
            self._switch_ears(on)

    def _switch_ears(self, on: bool) -> None:
        self.ears_action.setChecked(on)
        self.always_action.setEnabled(on)
        self.settings.ears = on
        self.settings.save()
        if not on:
            self.ears_ready = self.bubble.can_talk = False
            self.body.mic = "off"
        self.listener.set_on(on)

    def _set_always(self) -> None:
        """Keep the microphone open and wait for her name, or only listen after Talk."""
        self.settings.always = self.always_action.isChecked()
        self.settings.save()
        self.listener.set_always(self.settings.always)

    def _set_walking(self) -> None:
        self.body.may_walk = self.settings.roam = self.walk_action.isChecked()
        self.settings.save()
        if not self.body.may_walk:
            self.body.cancel_plan()

    def toggle_hidden(self) -> None:
        """Hide her completely, or bring her back."""
        if self.isVisible():
            self.close_bubble()
            self.hide()
            self.rope.hide()
            self.listener.pause(True)  # hidden means: not listening either
            self._timer.stop()
        else:
            self.show()
            self._clock.restart()
            self._timer.start(16)
            self.body.cheer(1.2)
        self.hide_action.setText("Hide" if self.isVisible() else "Show")

    def nap(self) -> None:
        """Send her to sleep."""
        self.close_bubble()
        self.body.nap()


def make_icon() -> QIcon:
    """Vicky's face as a small picture for the icon near the clock."""
    picture = QPixmap(128, 128)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.scale(1.3, 1.3)
    painter.translate(49, 204)  # only her head fits, and that's what we want
    pose = Body().update(0.0)
    draw_vicky(painter, pose)
    painter.end()
    return QIcon(picture)
