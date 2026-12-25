"""Get the models for her voice and ears: big files, downloaded once into data/voice/.

They are too big for git, and they aren't ours, so they don't belong in the repo.
After the download no internet is needed: she speaks and listens on this computer.
"""

import hashlib
import logging
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# Each address points to one fixed version, so the files can never change behind our back.
PLACE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
QUICK_PLACE = (
    "https://huggingface.co/Supertone/supertonic-3/resolve/3cadd1ee6394adea1bd021217a0e650ede09a323/"
)
EARS_PLACE = (
    "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/"
    "14bad591109f9512ad41f964d38c55b3c5d4a67e/"
)
DETECTOR_PLACE = (
    "https://huggingface.co/istupakov/silero-vad-onnx/resolve/4eb445749f1adca3812a6a971e870c7d344d733d/"
)
CHUNK = 256 * 1024  # read a quarter of a megabyte at a time
TIMEOUT = 30  # seconds without any data before we give up


@dataclass(frozen=True)
class VoiceFile:
    """One file to download, and how to know that it arrived undamaged."""

    name: str
    size: int
    sha256: str  # a fingerprint: any change in the file gives a different one
    place: str = PLACE


MODEL = VoiceFile(
    "kokoro-v1.0.int8.onnx",
    92_361_271,
    "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
)
VOICES = VoiceFile(
    "voices-v1.0.bin",
    28_214_398,
    "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
)
FILES = (MODEL, VOICES)

# The quick voices: the Supertonic model (OpenRAIL-M licence).
QUICK_FILES = tuple(
    VoiceFile(name, size, sha256, QUICK_PLACE)
    for name, size, sha256 in (
        ("onnx/duration_predictor.onnx", 3700147, "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db"),
        ("onnx/text_encoder.onnx", 36416150, "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff"),
        ("onnx/tts.json", 8253, "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09"),
        ("onnx/unicode_indexer.json", 277676, "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f"),
        ("onnx/vector_estimator.onnx", 256534781, "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c"),
        ("onnx/vocoder.onnx", 101424195, "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba"),
        ("voice_styles/F1.json", 292046, "bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2"),
        ("voice_styles/F2.json", 292423, "7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6"),
        ("voice_styles/F3.json", 290794, "12f6ef2573baa2defa1128069cb59f203e3ab67c92af77b42df8a0e3a2f7c6ab"),
        ("voice_styles/F4.json", 291808, "c2fa764c1225a76dfc3e2c73e8aa4f70d9ee48793860eb34c295fff01c2e032b"),
        ("voice_styles/F5.json", 291479, "45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d"),
    )
)  # fmt: skip

# Her ears: Parakeet writes down what you say (CC-BY 4.0 licence, by NVIDIA).
EARS_FILES = tuple(
    VoiceFile(name, size, sha256, EARS_PLACE)
    for name, size, sha256 in (
        ("encoder-model.int8.onnx", 636386400, "9aae7296cc0207f48dab8f983a8a359ec21cf7bdc224d0e70af1a817681cc441"),
        ("decoder_joint-model.int8.onnx", 23543873, "4a4a463225c6fb65618ce2d26b4a38e825a372a170b7dcbc1cd23a3e6d6dc5b0"),
        ("nemo128.onnx", 138778, "52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07"),
        ("vocab.txt", 93939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
        ("config.json", 221, "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c"),
    )
)  # fmt: skip

# Silero notices when somebody speaks (MIT licence).
DETECTOR = VoiceFile(
    "silero_vad.onnx",
    2204103,
    "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
    DETECTOR_PLACE,
)
# Smart Turn hears if you've finished your sentence (BSD licence).
TURNS_PLACE = (
    "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/"
)
TURNS = VoiceFile(
    "smart-turn-v3.2-cpu.onnx",
    8679182,
    "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f",
    TURNS_PLACE,
)
ALL_EARS = (*EARS_FILES, DETECTOR, TURNS)


def missing_files(folder: Path, files: tuple[VoiceFile, ...] = FILES) -> list[VoiceFile]:
    """The files that still have to be downloaded."""
    return [
        file
        for file in files
        if not (folder / file.name).is_file() or (folder / file.name).stat().st_size != file.size
    ]


def download_files(
    folder: Path,
    on_progress: Callable[[int], None],
    files: tuple[VoiceFile, ...] = FILES,
) -> None:
    """Download what is missing. `on_progress` gets the percentage that is done.

    An unfinished file is called "….part", so it's never mistaken for a complete
    one. If the connection breaks, the next try continues where it stopped.
    """
    wanted = missing_files(folder, files)
    total = sum(file.size for file in wanted)
    before = 0  # bytes of the files that are already finished
    for file in wanted:
        part = folder / (file.name + ".part")
        part.parent.mkdir(parents=True, exist_ok=True)
        for have in _download(file.place + file.name, part, file.size):
            on_progress(int(100 * (before + have) / total))
        if _fingerprint(part) != file.sha256:
            part.unlink()  # our own broken download; it can't be continued
            raise OSError(f"{file.name} arrived damaged")
        part.replace(folder / file.name)
        before += file.size
        logger.info("Downloaded %s", file.name)


def _download(url: str, part: Path, size: int):
    """Add the rest of the file to `part`. Yields how many bytes we have so far."""
    have = part.stat().st_size if part.exists() else 0
    if have >= size:
        yield have
        return
    request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        if answer.status != 206:  # 206 = "here is the part you asked for"
            have = 0  # the server sends everything again
        with part.open("ab" if have else "wb") as target:
            while chunk := answer.read(CHUNK):
                target.write(chunk)
                have += len(chunk)
                yield have


def _fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
