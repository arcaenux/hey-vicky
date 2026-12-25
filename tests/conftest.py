"""Shared pytest setup. pytest loads this file automatically."""

import os

import pytest

from vicky.brain import COOLDOWNS

# Tests draw on an invisible screen, so no windows pop up. Must be set before Qt starts.
os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture(autouse=True)
def clear_cooldowns():
    """Start every test with no providers on cooldown.

    COOLDOWNS is shared by the whole program, so without this a 429 in one
    test would make a provider "rest" during the next test too.
    autouse=True means every test uses this fixture automatically.
    """
    COOLDOWNS.clear()
    yield
    COOLDOWNS.clear()
