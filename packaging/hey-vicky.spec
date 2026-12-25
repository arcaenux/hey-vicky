# The recipe for PyInstaller: it packs Python, the libraries and Vicky into one folder.
# Run with:  uv run --no-dev --group package pyinstaller packaging/hey-vicky.spec
# (first run collect_licenses.py, as in .github/workflows/windows-app.yml)
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "character.md"), "."),
    (str(ROOT / ".env.example"), "."),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY.md"), "."),
    (str(ROOT / "build" / "licenses"), "licenses"),
    (str(ROOT / "vicky" / "memory" / "prompts"), "vicky/memory/prompts"),
]
for library in ("kokoro_onnx", "espeakng_loader", "phonemizer", "onnx_asr", "supertonic"):
    datas += collect_data_files(library)
# Some libraries ask Python for their own version number when they start.
for library in ("kokoro-onnx", "onnx-asr", "supertonic", "phonemizer", "onnxruntime", "openai"):
    datas += copy_metadata(library)

analysis = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=collect_dynamic_libs("espeakng_loader") + collect_dynamic_libs("onnxruntime"),
    hiddenimports=collect_submodules("vicky"),
    excludes=["tkinter", "pytest"],
)
program = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="HeyVicky",
    icon=str(ROOT / "packaging" / "vicky.ico"),
    console=False,  # no black terminal window
    upx=False,  # squeezed programs often look suspicious to virus scanners
)
COLLECT(program, analysis.binaries, analysis.datas, name="HeyVicky", upx=False)
