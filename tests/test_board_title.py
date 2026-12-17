"""The board's title is as big as fits the room it has: with a drawing
beside it, half the board - it was cut off ("…ctions as shapes")."""
import re

from ovos_teacher_core import board


def _title_size(svg):
    return int(re.search(r'font-size="(\d+)" font-weight="bold" fill="[^"]+" text-anchor="middle">Fractions as shapes', svg).group(1))


def test_a_title_beside_a_drawing_fits_its_half():
    drawing = {"kind": "svg", "svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'}
    svg = board.svg({"title": "Fractions as shapes", "lines": ["x"], "drawing": drawing})
    room = 960 * (1 - board.PANEL) - 2 * 40
    assert _title_size(svg) * 0.62 * len("Fractions as shapes") <= room


def test_a_short_title_is_big():
    svg = board.svg({"title": "Fractions as shapes", "lines": ["x"]})
    assert _title_size(svg) == 72
