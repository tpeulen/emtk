"""The test window measures and draws text in the interface face, as a real window does."""

from __future__ import annotations

import pytest

from emtk import im, theme
from emtk.testing import Driver, png_decode


@pytest.fixture(autouse=True)
def _theme_back():
    before = theme.current_theme()
    yield
    theme.apply_theme(before)


def _gui():
    im.text("Illinois")
    im.button("Press")


def _width_of_the_text(theme_name: str) -> float:
    driver = Driver(_gui, (200, 100))
    theme.apply_theme(theme_name)
    driver.frame(2)
    return driver.painter.text_width("Illinois")


def test_the_face_is_that_of_the_theme():
    # eight narrow letters: half as wide in Inter as in a face with one width for all
    assert _width_of_the_text("dark") < 0.8 * _width_of_the_text("classic_dark")


def test_a_picture_is_measured_like_the_frames_before_it():
    theme.apply_theme("dark")
    driver = Driver(_gui, (200, 100))
    theme.apply_theme("dark")
    driver.frame(2)
    measured = driver.painter.text_width("Illinois")
    driver.screenshot()
    assert driver.painter.text_width("Illinois") == pytest.approx(measured, abs=0.01)


def test_a_sharp_picture_has_twice_the_pixels_and_the_same_places():
    driver = Driver(_gui, (200, 100))
    theme.apply_theme("dark")
    driver.frame(2)
    place = driver.rect("Press")
    width, height, _pixels = png_decode(driver.screenshot(scale=2))
    assert (width, height) == (400, 200)
    assert driver.rect("Press") == place
