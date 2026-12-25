"""Vicky's colour sets. Choose one in her menu, or add your own at the bottom."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Look:
    """One set of colours, written as #RRGGBB: how much red, green and blue."""

    title: str
    hoodie: str
    hoodie_light: str
    hoodie_dark: str
    shirt: str
    jeans: str
    jeans_dark: str
    cuff: str  # the turned-up edge of her jeans
    accent: str  # the one strong colour: zip, hair ends, shoes and buttons
    accent_dark: str  # the same, a little darker
    hair: str
    hair_light: str
    talking: str  # her lights while she talks


LOOKS = {
    "coral": Look(
        "Graphite and coral",
        "#39424f",
        "#56626f",
        "#232a34",
        "#10191b",
        "#4d6f94",
        "#375473",
        "#8fb0cc",
        "#ef6a4c",
        "#d9573a",
        "#2a1a26",
        "#5b3745",
        "#ff8a66",
    ),
    "emerald": Look(
        "Emerald and gold",
        "#0f5c48",
        "#1c7f64",
        "#093a2e",
        "#0e1614",
        "#2c3436",
        "#1c2325",
        "#5d6b6c",
        "#f2b33d",
        "#dc9c22",
        "#14211c",
        "#2f5a49",
        "#ffcf6b",
    ),
    "copper": Look(
        "Copper and cream",
        "#e9dcc3",
        "#fbf3e2",
        "#b9a684",
        "#2a211b",
        "#4a3a2f",
        "#33271f",
        "#8a7360",
        "#e2872c",
        "#c9721b",
        "#7a3418",
        "#b5592b",
        "#ffa94f",
    ),
    "lime": Look(
        "Silver and lime",
        "#2a2e33",
        "#444a52",
        "#16191c",
        "#0d0f10",
        "#3a4148",
        "#262b30",
        "#76808a",
        "#b6e33a",
        "#9fcb26",
        "#c9ced3",
        "#eef1f3",
        "#c8f25a",
    ),
}
DEFAULT_LOOK = "coral"
