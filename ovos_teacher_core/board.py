"""The board: what the teacher says, written on the screen as it is said.

Hearing and reading go well together. While a lesson runs, the screen shows
the problem big at the top and, under it, the working so far – one line per
thing said, the newest one lit up – like a teacher writing on the board
while talking.

A board is plain data, so every front end can draw it its own way::

    {"title": "37 + 31 = ?",                # the problem (or the topic)
     "lines": ["30 + 30 = 60", "7 + 1 = 8"],  # the working so far, newest last
     "asking": True,                          # the newest line is a question
     "current": "7 + 1 = ?",                  # the line being said now, written
     "drawing": {...},                        # the problem's own drawing data, if any
     "step": 1,                               # the last worked step said (-1: none yet)
     "ask_step": None,                        # the step asked about now, together
     "solving": False}                        # the learner is working it out alone

``drawing``, ``step``, ``ask_step`` and ``solving`` let a teacher draw the
working the way it is written by hand – a sum set out in columns, filled in
step by step with the carry above – rather than as lines of text.

:func:`svg` draws the plain board in Emkay's colours, for OpenVoiceOS' image page.
"""
from html import escape
from textwrap import wrap
from typing import List, Optional

KEEP = 6            # lines kept on the board, newest last

# Emkay's colours (emkay-voice/design, docs.md)
BACKGROUND = "#05070a"
CARD = "#141b24"
LINE = "#2c3846"
TEXT = "#ffffff"
DIM = "#c7d0dc"
ACCENT = "#22a7f0"
AMBER = "#ffb347"


class Board:
    def __init__(self, title: Optional[str] = None):
        self.clear(title)

    def clear(self, title: Optional[str] = None, drawing: Optional[dict] = None):
        self.title, self.lines, self.drawing = title, [], drawing
        self.step, self.ask_step, self.solving = -1, None, False

    def write(self, text: str):
        """Add a line – unless it is the title, or the line just written."""
        text = (text or "").strip()
        if not text or text == self.title or (self.lines and self.lines[-1] == text):
            return
        self.lines = (self.lines + [text])[-KEEP:]

    def snapshot(self, current: Optional[str] = None) -> dict:
        """The board while ``current`` is said (written as on the board)."""
        last = current if current is not None else (self.lines[-1] if self.lines else "")
        return {"title": self.title, "lines": list(self.lines), "asking": last.strip().endswith("?"),
                "current": last,
                "drawing": self.drawing, "step": self.step, "ask_step": self.ask_step,
                "solving": self.solving}


def svg(board: dict, width: int = 960, height: int = 600) -> str:
    """The board as an SVG picture: the title big, the working under it."""
    pad, title_size, size = 40, 72, 34
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">',
           f'<rect width="{width}" height="{height}" fill="{BACKGROUND}"/>',
           f'<rect x="16" y="16" width="{width - 32}" height="{height - 32}" rx="28" fill="{CARD}" '
           f'stroke="{LINE}" stroke-width="3"/>']
    font = 'font-family="DejaVu Sans, Arial, sans-serif"'
    y = pad + title_size + 10
    title = board.get("title")
    if title:
        tsize = title_size if len(title) <= 22 else max(40, int(title_size * 22 / len(title)))
        out.append(f'<text x="{width / 2}" y="{y}" {font} font-size="{tsize}" font-weight="bold" '
                   f'fill="{TEXT}" text-anchor="middle">{escape(title)}</text>')
        y += 30
        out.append(f'<line x1="{pad + 20}" y1="{y}" x2="{width - pad - 20}" y2="{y}" stroke="{LINE}" stroke-width="3"/>')
    y += 20
    lines = board.get("lines") or []
    chars = int((width - 2 * pad - 40) / (size * 0.56))
    rows = []
    for i, line in enumerate(lines):
        newest = i == len(lines) - 1
        for part in wrap(line, chars) or [""]:
            rows.append((part, newest))
    room = int((height - y - pad) / (size * 1.45))
    rows = rows[-room:] if room > 0 else []
    for text, newest in rows:
        y += int(size * 1.45)
        colour = (AMBER if board.get("asking") else ACCENT) if newest else DIM
        weight = ' font-weight="bold"' if newest else ""
        out.append(f'<text x="{pad + 20}" y="{y}" {font} font-size="{size}"{weight} fill="{colour}">'
                   f'{escape(text)}</text>')
    out.append("</svg>")
    return "".join(out)
