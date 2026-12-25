"""The start of the packed app. PyInstaller turns this file into HeyVicky.exe.

`HeyVicky.exe --check report.txt` doesn't open her. It tries every part that is easily
forgotten while packing, and writes what it found. The build stops if something is missing.
"""

import sys
import traceback
from pathlib import Path


def check() -> str:
    """Use each part once. An exception means that something wasn't packed."""
    import onnxruntime
    from kokoro_onnx.tokenizer import Tokenizer

    import vicky.config as config

    assert config.HOME != config.PROJECT_ROOT, "your data would be lost with every update"
    phonemes = Tokenizer().phonemize("Hey, it's Vicky!", "en-us")
    assert len(phonemes) > 5, phonemes

    import onnx_asr  # noqa: F401 - only try to load them
    import sounddevice
    import supertonic  # noqa: F401
    from PySide6.QtWidgets import QApplication

    from vicky.body.welcome import Welcome
    from vicky.first_start import TEMPLATE
    from vicky.memory import facts, summaries
    from vicky.persona import character_prompt

    app = QApplication(sys.argv[:1])
    window = Welcome("coral")
    window.show()
    app.processEvents()
    assert not window.grab().isNull()
    assert "Vicky" in character_prompt("Ari")
    assert TEMPLATE.is_file()
    assert facts.FACTS_PROMPT_FILE.is_file()
    assert summaries.SUMMARY_PROMPT_FILE.is_file()
    for name in ("LICENSE", "THIRD_PARTY.md", "licenses"):
        assert (config.PROJECT_ROOT / name).exists(), name
    return (
        f"voice engine {onnxruntime.__version__}, {sounddevice.get_portaudio_version()[1]}, "
        f"pronunciation {phonemes}"
    )


def main() -> int:
    """Check the parts, or start Vicky."""
    if sys.argv[1:2] == ["--check"]:
        try:
            report, code = f"OK: {check()}", 0
        except BaseException:  # noqa: BLE001 - there is no terminal, so write it down
            report, code = traceback.format_exc(), 1
        Path(sys.argv[2]).write_text(report, encoding="utf-8")
        return code
    from vicky.body.__main__ import main as start

    return start()


if __name__ == "__main__":
    sys.exit(main())
