"""Copy the licence of every packed library into one folder: whoever shares them has to.

Run with:  uv run --no-dev --group package python packaging/collect_licenses.py build/licenses
"""

import sys
from importlib.metadata import distributions
from pathlib import Path

WORDS = ("licen", "copying", "notice", "authors")


def main(target: Path) -> None:
    """Write one text file for each library."""
    target.mkdir(parents=True, exist_ok=True)
    for library in distributions():
        about = library.metadata
        kind = about.get("License-Expression") or (about.get("License") or "").split("\n")[0]
        parts = [f"{about['Name']} {library.version}", f"Licence: {kind or 'see below'}", ""]
        for file in library.files or []:
            if any(word in file.name.lower() for word in WORDS) and file.suffix not in (".py", ".pyc"):
                place = Path(str(library.locate_file(file)))
                if place.is_file():
                    parts.append(place.read_text(encoding="utf-8", errors="replace"))
        text = "\n".join([*parts, *(about.get_all("Project-URL") or [])])
        (target / f"{about['Name']}.txt").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
